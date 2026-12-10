"""The dashboard widget registry (brief §6.7, PRD 5.8, ADR-042).

Each widget declares the scopes it appears in and the permissions it needs *in the scope being
viewed*. The server builds only the widgets the user may see, in registry order; the web app
renders whatever comes back. Figures come from ``app.reports.metrics`` (ADR-041).
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import cached_property
from typing import Any

from sqlalchemy import and_, func, or_, select

from app.attendance.services import nairobi_today
from app.authz.core import CHURCH, can, can_church, department_subtree, scope_for
from app.common.time import utcnow
from app.events import service as ev
from app.extensions import db
from app.followups import service as fs
from app.members.scope import live_member
from app.models import Department, DepartmentLeader, DepartmentMember, Followup, Member, User
from app.reports import metrics as mx

CHURCH_SCOPE = "church"
DEPT_SCOPE = "department"


@dataclass
class Context:
    user: User
    scope: str  # "church" | "department"
    department: Department | None
    now: datetime = field(default_factory=utcnow)

    @cached_property
    def today(self) -> date:
        return nairobi_today(self.now)

    @cached_property
    def pop(self) -> mx.Population:
        if self.department is None:
            return None
        return frozenset(department_subtree({self.department.id}))

    def holds(self, perm: str) -> bool:
        """``perm`` in the scope being viewed."""
        if self.department is None:
            return can_church(self.user, perm)
        return can(self.user, perm, self.department.id)

    @cached_property
    def month(self) -> date:
        return mx.current_month(self.today)

    @cached_property
    def members(self) -> dict[uuid.UUID, mx.Person]:
        return mx.members_of(self.pop)

    @cached_property
    def last_sunday(self) -> date | None:
        days = mx.last_sundays(1, self.today)
        return days[0] if days else None

    @cached_property
    def chart_months(self) -> list[date]:
        return [mx.add_months(self.month, -i) for i in range(5, -1, -1)]

    @cached_property
    def chart_sundays(self) -> dict[date, list[date]]:
        return {m: mx.sundays(m, mx.month_end(m), self.today) for m in self.chart_months}

    @cached_property
    def presence(self) -> mx.Presence:
        days = {d for ds in self.chart_sundays.values() for d in ds}
        prev = mx.add_months(self.month, -1)
        days |= set(mx.sundays(prev, mx.month_end(prev), self.today))
        if self.last_sunday:
            days.add(self.last_sunday)
        return mx.presence(days, self.pop)

    def month_rate(self, month: date) -> mx.Rate:
        days = mx.sundays(month, mx.month_end(month), self.today)
        pres = self.presence if set(days) <= set(self.presence.by_date) else None
        return mx.rate(days, self.members, pres or mx.presence(days, self.pop))


Builder = Callable[[Context], dict[str, Any]]


@dataclass(frozen=True)
class Widget:
    key: str
    kind: str
    scopes: frozenset[str]
    needs: tuple[str, ...]  # all required, in the viewed scope
    build: Builder


def _small(n: int) -> bool:
    return n < mx.SMALL


# --- builders -------------------------------------------------------------------------------


def start_gate(ctx: Context) -> dict[str, Any]:
    from app.attendance.services import service_times

    return {"service_times": service_times()}


def total_members(ctx: Context) -> dict[str, Any]:
    c = mx.member_counts(ctx.members.values())
    return {**c, "small": _small(c["total"])}


def last_sunday(ctx: Context) -> dict[str, Any]:
    day = ctx.last_sunday
    if day is None:
        return {"date": None, "present": 0}
    head = ctx.presence.headcount(day)
    members_here = len({m for m, p in ctx.members.items() if p.joined <= day})
    members_present = len(ctx.members.keys() & ctx.presence.present(day).keys())
    return {
        "date": day.isoformat(),
        "present": head["total"],
        "members_present": members_present,
        "members": members_here,
        "small": _small(members_here),
    }


def attendance_rate(ctx: Context) -> dict[str, Any]:
    now = ctx.month_rate(ctx.month)
    prev_month = mx.add_months(ctx.month, -1)
    prev = ctx.month_rate(prev_month)
    trend = None if now.percent is None or prev.percent is None else now.percent - prev.percent
    return {
        "month": ctx.month.isoformat(),
        **now.as_dict(),
        "trend": trend,
        "previous_month": prev_month.isoformat(),
        "members": len(ctx.members),
        "small": _small(len(ctx.members)),
    }


def new_visitors(ctx: Context) -> dict[str, Any]:
    count, need = mx.visitors_needing_followup(
        ctx.month, mx.month_end(ctx.month), ctx.pop, ctx.today
    )
    return {"month": ctx.month.isoformat(), "count": count, "need_followup": need}


def monthly_attendance(ctx: Context) -> dict[str, Any]:
    months = []
    for m in ctx.chart_months:
        days = ctx.chart_sundays[m]
        heads = [ctx.presence.headcount(d) for d in days]
        months.append(
            {
                "month": m.isoformat(),
                "label": m.strftime("%b"),
                "sundays": len(days),
                "average": mx.average([h["total"] for h in heads]),
                "man": mx.average([h["man"] for h in heads]),
                "woman": mx.average([h["woman"] for h in heads]),
                "child": mx.average([h["child"] for h in heads]),
            }
        )
    return {"months": months}


def last_sunday_breakdown(ctx: Context) -> dict[str, Any]:
    day = ctx.last_sunday
    head = ctx.presence.headcount(day) if day else {"total": 0, "man": 0, "woman": 0, "child": 0}
    return {"date": day.isoformat() if day else None, **head, "small": _small(head["total"])}


def _followups(ctx: Context, limit: int = 5) -> dict[str, Any]:
    """Open follow-ups for the population being viewed (replaces the R-30 live list).

    Church scope: every open follow-up. A department: those of the department and of its people
    (and the visitors they invited).
    """
    stmt = (
        select(Followup)
        .join(Member, Member.id == Followup.member_id)
        .where(Followup.status == "open", fs.visible_clause(ctx.user))
    )
    if ctx.pop is not None:
        scope = frozenset(ctx.pop)
        stmt = stmt.where(
            or_(
                Followup.department_id.in_(list(scope)),
                and_(Followup.department_id.is_(None), fs.reach(scope)),
            )
        )
    rows = db.session.scalars(stmt.order_by(Followup.opened_at.desc(), Member.full_name)).all()
    by_kind: dict[str, int] = {}
    for f in rows:
        by_kind[f.kind] = by_kind.get(f.kind, 0) + 1
    items = []
    for item in fs.serialise_many(ctx.user, list(rows[:limit])):
        m = item["member"]
        items.append(
            {
                "followup_id": item["id"],
                "kind": item["kind"],
                "member_id": m["id"],
                "full_name": m["full_name"],
                "location": m["location"],
                "department": (item["department"] or {}).get("name")
                or (m["departments"][0] if m["departments"] else None),
                "missed": item["detail"].get("missed"),
                "visits": item["detail"].get("visits"),
                "phone": m["phone"],
            }
        )
    return {
        "rule": mx.rule("member_absent_sundays", 3),
        "count": len(rows),
        "by_kind": by_kind,
        "items": items,
    }


def _department_names(member_ids: list[uuid.UUID], pop: mx.Population) -> dict[uuid.UUID, str]:
    if not member_ids:
        return {}
    stmt = (
        select(DepartmentMember.member_id, Department.name)
        .join(Department, Department.id == DepartmentMember.department_id)
        .where(
            DepartmentMember.member_id.in_(member_ids),
            DepartmentMember.left_at.is_(None),
            Department.deleted_at.is_(None),
        )
        .order_by(Department.name)
    )
    if pop is not None:
        stmt = stmt.where(Department.id.in_(list(pop)))
    out: dict[uuid.UUID, str] = {}
    for mid, name in db.session.execute(stmt):
        out.setdefault(mid, name)
    return out


def needs_followup(ctx: Context) -> dict[str, Any]:
    return _followups(ctx)


def consent_pending(ctx: Context) -> dict[str, Any]:
    n = db.session.scalar(
        select(func.count())
        .select_from(Member)
        .where(live_member(), Member.is_placeholder.is_(False), Member.consent_status == "pending")
    )
    return {"count": n or 0}


def upcoming_events(ctx: Context) -> dict[str, Any]:
    depts = set(ctx.pop) if ctx.pop is not None else None
    events = ev.upcoming(ctx.user, ctx.now, 4, depts)
    return {"items": ev.serialise_many(events, ctx.user)}


def finance_month(ctx: Context) -> dict[str, Any]:
    from app.finance.service import summary

    s = summary(mx.month_start(ctx.today))
    return {
        "month": mx.month_start(ctx.today).isoformat(),
        "available": True,
        "total_cents": s["total_cents"],
        "change_percent": s["change_percent"],
        "previous_month": s["previous_month"],
        "pending_cents": s["pending_cents"],
        "by_type": s["by_type"],
    }


def meeting_attendance(ctx: Context) -> dict[str, Any]:
    start = ctx.now - timedelta(days=30)
    out = mx.meeting_rate(mx.meeting_marks(ctx.pop, start, ctx.now))
    return {**out, "days": 30, "small": _small(out["marked"])}


def joined_recently(ctx: Context) -> dict[str, Any]:
    if ctx.pop is None:
        return {"days": 30, "count": 0, "items": []}
    since = ctx.today - timedelta(days=30)
    created = func.date(func.timezone("Africa/Nairobi", DepartmentMember.created_at))
    joined = func.coalesce(DepartmentMember.joined_at, created)
    rows = db.session.execute(
        select(Member.id, Member.full_name, func.min(joined))
        .join(DepartmentMember, DepartmentMember.member_id == Member.id)
        .where(
            DepartmentMember.department_id.in_(list(ctx.pop)),
            DepartmentMember.left_at.is_(None),
            joined >= since,
            live_member(),
        )
        .group_by(Member.id, Member.full_name)
        .order_by(func.min(joined).desc())
    ).all()
    return {
        "days": 30,
        "count": len(rows),
        "items": [
            {"member_id": str(mid), "full_name": name, "joined": day.isoformat()}
            for mid, name, day in rows[:5]
        ],
    }


def team_followups(ctx: Context) -> dict[str, Any]:
    return _followups(ctx)


def church_benchmark(ctx: Context) -> dict[str, Any]:
    days = mx.sundays(ctx.month, mx.month_end(ctx.month), ctx.today)
    r = mx.rate(days, mx.members_of(None), mx.presence(days, None))
    return {"month": ctx.month.isoformat(), "percent": r.percent}


def my_attendance(ctx: Context) -> dict[str, Any]:
    member_id = ctx.user.member_id
    if member_id is None:
        return {"percent": None, "present": 0, "sundays": 0}
    return member_year(member_id, ctx.today)


def member_year(member_id: uuid.UUID, today: date) -> dict[str, Any]:
    """Sunday rate this year for one person, from the day they first came or joined."""
    m = db.session.get(Member, member_id)
    if m is None:
        return {"percent": None, "present": 0, "sundays": 0}
    return {"year": today.year, **mx.person_sundays(m, date(today.year, 1, 1), today, today)}


def absent_last_sunday(ctx: Context) -> dict[str, Any]:
    """R-50 C: how many missed last Sunday; links to that service's Absent tab."""
    from app.attendance import absent
    from app.models import Service

    day = ctx.last_sunday
    if day is None:
        return {"date": None, "count": 0, "service_id": None}
    service = db.session.scalar(
        select(Service).where(Service.date == day).order_by(Service.start_time).limit(1)
    )
    people, _seen, _counted = absent.absent_people(day, ctx.pop, ctx.today)
    return {
        "date": day.isoformat(),
        "count": len(people),
        "service_id": str(service.id) if service else None,
        "department_id": str(ctx.department.id) if ctx.department else None,
    }


C, D = frozenset({CHURCH_SCOPE}), frozenset({DEPT_SCOPE})
BOTH = C | D

REGISTRY: tuple[Widget, ...] = (
    Widget("start_gate", "action", BOTH, ("attendance.gate",), start_gate),
    Widget("total_members", "stat", BOTH, (), total_members),
    Widget("last_sunday", "stat", BOTH, (), last_sunday),
    Widget("attendance_rate", "stat", BOTH, (), attendance_rate),
    Widget("new_visitors", "stat", BOTH, (), new_visitors),
    Widget("absent_last_sunday", "stat", BOTH, ("followups.view",), absent_last_sunday),
    Widget("church_benchmark", "stat", D, (), church_benchmark),
    Widget("meeting_attendance", "stat", D, (), meeting_attendance),
    Widget("monthly_attendance", "chart", BOTH, (), monthly_attendance),
    Widget("last_sunday_breakdown", "chart", BOTH, (), last_sunday_breakdown),
    Widget("needs_followup", "list", C, ("followups.view",), needs_followup),
    Widget("team_followups", "list", D, ("followups.view",), team_followups),
    Widget("joined_recently", "list", D, (), joined_recently),
    Widget("my_attendance", "stat", D, (), my_attendance),
    Widget("consent_pending", "stat", C, ("members.view",), consent_pending),
    Widget("upcoming_events", "list", BOTH, (), upcoming_events),
    Widget("finance_month", "finance", C, ("finance.view_totals",), finance_month),
)


def widget_keys(ctx: Context) -> list[str]:
    return [w.key for w in REGISTRY if ctx.scope in w.scopes and all(ctx.holds(p) for p in w.needs)]


def build(ctx: Context) -> list[dict[str, Any]]:
    out = []
    for w in REGISTRY:
        if ctx.scope in w.scopes and all(ctx.holds(p) for p in w.needs):
            out.append({"key": w.key, "kind": w.kind, "data": w.build(ctx)})
    return out


# --- scope and switcher ---------------------------------------------------------------------


def dashboard_departments(user: User) -> list[Department]:
    """Departments the user can view a department dashboard for, top of each tree first."""
    s = scope_for(user, "dashboard.department")
    if s is None:
        return []
    stmt = select(Department).where(Department.deleted_at.is_(None), Department.active.is_(True))
    if s == CHURCH:
        stmt = stmt.where(Department.parent_id.is_(None))
        return list(db.session.scalars(stmt.order_by(Department.name)))
    depts = list(db.session.scalars(stmt.where(Department.id.in_(list(s)))))
    ids = {d.id for d in depts}
    tops = [d for d in depts if d.parent_id not in ids]
    led: set[uuid.UUID] = set()
    if user.member_id:
        led = set(
            db.session.scalars(
                select(DepartmentLeader.department_id).where(
                    DepartmentLeader.member_id == user.member_id
                )
            )
        )
    tops.sort(key=lambda d: (d.id not in led, d.name))
    return tops
