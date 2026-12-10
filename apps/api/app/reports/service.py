"""Monthly attendance report and a member's attendance (PRD 5.10, 5.11; ADR-041)."""

import uuid
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select

from app.authz.core import department_subtree
from app.extensions import db
from app.members.scope import members_in_departments
from app.models import Department, Member, Service, ServiceAttendance
from app.reports import metrics as mx

TOP = 10
REASON_LABELS = {
    "sick": "Sick",
    "travel": "Travel",
    "work": "Work",
    "family": "Family",
    "no_reason": "No reason given",
    "other": "Other",
}


def _pop(department: Department | None) -> mx.Population:
    return None if department is None else frozenset(department_subtree({department.id}))


def _services(month: date, today: date, pop: mx.Population) -> list[dict[str, Any]]:
    end = min(mx.month_end(month), today)
    services = list(
        db.session.scalars(
            select(Service)
            .where(Service.date >= month, Service.date <= end)
            .order_by(Service.date, Service.start_time)
        )
    )
    counts: dict[uuid.UUID, int] = {}
    if services:
        stmt = (
            select(
                ServiceAttendance.service_id, func.count(func.distinct(ServiceAttendance.member_id))
            )
            .join(Member, Member.id == ServiceAttendance.member_id)
            .where(
                ServiceAttendance.service_id.in_([s.id for s in services]),
                ServiceAttendance.voided_at.is_(None),
                mx.people_clause(pop),
            )
            .group_by(ServiceAttendance.service_id)
        )
        counts = {sid: n for sid, n in db.session.execute(stmt)}
    return [
        {
            "id": str(s.id),
            "date": s.date.isoformat(),
            "time": s.start_time.strftime("%H:%M"),
            "title": s.title,
            "status": s.status,
            "present": counts.get(s.id, 0),
        }
        for s in services
    ]


def _visitors(month: date, today: date, pop: mx.Population) -> dict[str, Any]:
    end = mx.month_end(month)
    count, need = mx.visitors_needing_followup(month, end, pop, today)
    stmt = select(Member.id).where(
        mx.people_clause(None), Member.first_visit_date >= month, Member.first_visit_date <= end
    )
    if pop is not None:
        inviters = select(Member.id).where(members_in_departments(pop))
        stmt = stmt.where(Member.invited_by_member_id.in_(inviters))
    new_ids = list(db.session.scalars(stmt))
    returned = 0
    if new_ids:
        sp = mx.sunday_presence
        returned = (
            db.session.scalar(
                select(func.count()).select_from(
                    select(sp.c.member_id)
                    .where(sp.c.member_id.in_(new_ids))
                    .group_by(sp.c.member_id)
                    .having(func.count() >= 2)
                    .subquery()
                )
            )
            or 0
        )
    became = db.session.scalar(
        select(func.count())
        .select_from(Member)
        .where(
            mx.people_clause(pop),
            Member.status == "member",
            Member.became_member_at >= mx.local_midnight(month),
            Member.became_member_at < mx.local_midnight(end + timedelta(days=1)),
        )
    )
    return {
        "new": count,
        "need_followup": need,
        "returned": returned,
        "became_members": became or 0,
    }


def _people_rows(
    days: list[date], members: dict[uuid.UUID, mx.Person], pres: mx.Presence
) -> list[dict[str, Any]]:
    rows = []
    for p in members.values():
        eligible = [d for d in days if p.joined <= d]
        here = sum(1 for d in eligible if p.id in pres.present(d))
        rows.append(
            {
                "member_id": str(p.id),
                "full_name": p.full_name,
                "category": p.category,
                "present": here,
                "sundays": len(eligible),
            }
        )
    return rows


def monthly(month: date, today: date, department: Department | None) -> dict[str, Any]:
    month = mx.month_start(month)
    pop = _pop(department)
    prev = mx.add_months(month, -1)
    days = mx.sundays(month, mx.month_end(month), today)
    prev_days = mx.sundays(prev, mx.month_end(prev), today)
    members = mx.members_of(pop)
    pres = mx.presence(days + prev_days, pop)
    heads = {d: pres.headcount(d) for d in days}
    avg = mx.average([h["total"] for h in heads.values()])
    prev_avg = mx.average([pres.headcount(d)["total"] for d in prev_days])
    rate = mx.rate(days, members, pres)
    services = _services(month, today, pop)

    start, end = (
        mx.local_midnight(month),
        mx.local_midnight(mx.month_end(month) + timedelta(days=1)),
    )
    marks = mx.meeting_marks(pop, start, end)
    reasons = Counter(r[3] for r in marks if r[2] == "absent" and r[3])
    meeting_by_member: dict[uuid.UUID, list[int]] = {}
    for _dept, mid, status, *_ in marks:
        tally = meeting_by_member.setdefault(mid, [0, 0])
        tally[1] += 1
        tally[0] += status in ("present", "late")

    people = _people_rows(days, members, pres)
    for row in people:
        here, total = meeting_by_member.get(uuid.UUID(row["member_id"]), [0, 0])
        row["meetings_present"], row["meetings"] = here, total
    counted = [r for r in people if r["sundays"] > 0]
    top = sorted(
        (r for r in counted if r["present"] > 0),
        key=lambda r: (
            -r["present"] / r["sundays"],
            -r["present"],
            -r["meetings_present"],
            r["full_name"],
        ),
    )[:TOP]
    absentees = sorted(
        (r for r in counted if r["sundays"] >= 2 and r["present"] * 2 <= r["sundays"]),
        key=lambda r: (r["present"] / r["sundays"], r["present"], r["full_name"]),
    )[:TOP]

    report: dict[str, Any] = {
        "month": month.isoformat(),
        "previous_month": prev.isoformat(),
        "scope": "department" if department else "church",
        "department": {"id": str(department.id), "name": department.name} if department else None,
        "kpis": {
            "average_attendance": avg,
            "previous_average": prev_avg,
            "change": None if avg is None or prev_avg is None else avg - prev_avg,
            "rate": rate.as_dict(),
            "members": len(members),
            "small": len(members) < mx.SMALL,
            "services_counted": len(services),
            "all_closed": bool(services) and all(s["status"] == "closed" for s in services),
        },
        "sundays": [{"date": d.isoformat(), **heads[d]} for d in days],
        "visitors": _visitors(month, today, pop),
        "absence_reasons": [
            {"reason": key, "label": REASON_LABELS[key], "count": reasons[key]}
            for key in REASON_LABELS
            if reasons[key]
        ],
        "meetings": {
            **mx.meeting_rate(marks),
            "outside_guests": mx.outside_guests(pop, start, end),
        },
        "top_attenders": top,
        "frequent_absentees": absentees,
        "services": services,
    }
    if department is None:
        report["by_department"] = _by_department(days, pres, rate.percent)
    else:
        report["by_member"] = sorted(people, key=lambda r: (-r["present"], r["full_name"]))
    return report


def _by_department(
    days: list[date], church_pres: mx.Presence, church_rate: int | None
) -> list[dict[str, Any]]:
    depts = list(
        db.session.scalars(
            select(Department)
            .where(Department.deleted_at.is_(None), Department.active.is_(True))
            .order_by(Department.name)
        )
    )
    rows = []
    for d in depts:
        pop = frozenset(department_subtree({d.id}))
        members = mx.members_of(pop)
        # Presence for the whole church already holds everyone; members limit it.
        r = mx.rate(days, members, church_pres)
        rows.append(
            {
                "department_id": str(d.id),
                "name": d.name,
                "parent_id": str(d.parent_id) if d.parent_id else None,
                "members": len(members),
                **r.as_dict(),
                "small": len(members) < mx.SMALL,
                "below_church": r.percent is not None
                and church_rate is not None
                and r.percent < church_rate,
            }
        )
    rows.sort(key=lambda r: (r["percent"] is None, -(r["percent"] or 0), r["name"]))
    return rows


# --- one member (PRD 5.11) ------------------------------------------------------------------


PERIODS = ("month", "3months", "year")
MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]


def _month_label(m: date) -> str:
    return f"{MONTHS[m.month - 1]} {m.year}"


def member_period(member: Member, today: date, kind: str, month: date | None) -> dict[str, Any]:
    """ADR-051: the person's Sundays for a calendar month, the last 3 months or this year."""
    current = mx.month_start(today)
    if kind == "3months":
        start, end = mx.add_months(current, -2), today
        label = f"{MONTHS[start.month - 1][:3]} \u2013 {MONTHS[today.month - 1][:3]} {today.year}"
    elif kind == "year":
        start, end, label = date(today.year, 1, 1), today, str(today.year)
    else:
        kind = "month"
        start = min(mx.month_start(month or today), current)
        end, label = mx.month_end(start), _month_label(start)
    out = {
        "kind": kind,
        "start": start.isoformat(),
        "end": min(end, today).isoformat(),
        "label": label,
        **mx.person_sundays(member, start, end, today),
    }
    if kind == "month":
        out["prev_month"] = mx.add_months(start, -1).strftime("%Y-%m")
        out["next_month"] = mx.add_months(start, 1).strftime("%Y-%m") if start < current else None
    return out


def member_trend(member: Member, today: date, months: int = 6) -> list[dict[str, Any]]:
    current = mx.month_start(today)
    out = []
    for i in range(months - 1, -1, -1):
        m = mx.add_months(current, -i)
        out.append(
            {
                "month": m.strftime("%Y-%m"),
                "label": MONTHS[m.month - 1][:3],
                **mx.person_sundays(member, m, mx.month_end(m), today),
            }
        )
    return out


def member_attendance(
    member: Member, today: date, period: str = "month", month: date | None = None
) -> dict[str, Any]:
    from app.dashboard.widgets import member_year

    first = mx.person_start(member)
    recent = mx.last_sundays(12, today)
    here = {d for _m, d in mx.member_presence([member.id], recent[0], today)} if recent else set()
    grid = [
        {
            "date": d.isoformat(),
            "state": "present" if d in here else ("before" if d < first else "absent"),
        }
        for d in recent
    ]
    since = mx.local_midnight(mx.add_months(mx.month_start(today), -11))
    until = mx.local_midnight(today + timedelta(days=1))
    marks = mx.meeting_marks(None, since, until, [member.id])
    dept_ids = {r[0] for r in marks}
    names = (
        {
            i: n
            for i, n in db.session.execute(
                select(Department.id, Department.name).where(Department.id.in_(dept_ids))
            )
        }
        if dept_ids
        else {}
    )
    per_dept: dict[uuid.UUID, list[int]] = {}
    absences = []
    for dept_id, _mid, status, reason, starts_at, title in sorted(
        marks, key=lambda r: r[4], reverse=True
    ):
        tally = per_dept.setdefault(dept_id, [0, 0])
        tally[1] += 1
        tally[0] += status in ("present", "late")
        if status == "absent":
            absences.append(
                {
                    "date": mx.local_date(starts_at).isoformat(),
                    "starts_at": starts_at.isoformat(),
                    "title": title,
                    "department": names.get(dept_id),
                    "reason": reason,
                    "reason_label": REASON_LABELS.get(reason or ""),
                }
            )
    return {
        "member_id": str(member.id),
        "year": member_year(member.id, today),
        "period": member_period(member, today, period, month),
        "trend": member_trend(member, today),
        "last_12": grid,
        "meetings": sorted(
            (
                {
                    "department_id": str(d),
                    "name": names.get(d, ""),
                    "present": p,
                    "marked": t,
                    "percent": mx.half_up(100 * p / t) if t else None,
                }
                for d, (p, t) in per_dept.items()
            ),
            key=lambda r: r["name"],
        ),
        "absences": absences[:20],
        "since": since.date().isoformat(),
    }


def as_month(raw: str | None, today: date) -> date:
    if not raw:
        return mx.current_month(today)
    try:
        return datetime.strptime(raw, "%Y-%m").date()
    except ValueError as err:
        from app.errors import ApiError

        raise ApiError(422, "validation_error", "`month` must look like 2026-11.") from err
