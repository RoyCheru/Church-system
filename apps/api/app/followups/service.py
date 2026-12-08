"""Who sees which follow-ups and visitors, and how they are serialised (Phase 7).

Church scope sees everything. A department scope (leaders) sees follow-ups of its departments,
of people in them, and of visitors invited by people in them.
"""

import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, and_, false, or_, select, true

from app.authz.core import CHURCH, Scope, scope_for
from app.extensions import db
from app.followups import config
from app.members.scope import members_in_departments
from app.members.serialise import departments_by_member
from app.models import (
    Department,
    Followup,
    FollowupLog,
    Member,
    Notification,
    User,
)
from app.reports import metrics as mx

VISITOR_WINDOW = 6  # Sundays on the visitors screen


def reach(scope: Scope | None) -> ColumnElement[bool]:
    """People a scope covers: its departments' people and the visitors they invited."""
    if scope is None:
        return false()
    if scope == CHURCH:
        return true()
    ids = list(scope)
    inviters = select(Member.id).where(members_in_departments(ids))
    return or_(members_in_departments(ids), Member.invited_by_member_id.in_(inviters))


def visible_clause(user: User, perm: str = "followups.view") -> ColumnElement[bool]:
    """Follow-ups the user may see (``perm`` at the right scope). Needs a join on Member."""
    scope = scope_for(user, perm)
    if scope is None:
        return false()
    if scope == CHURCH:
        return true()
    return or_(
        Followup.department_id.in_(list(scope)),
        and_(Followup.department_id.is_(None), reach(scope)),
    )


def get_followup(
    user: User, followup_id: uuid.UUID, perm: str = "followups.view"
) -> Followup | None:
    return db.session.scalar(
        select(Followup)
        .join(Member, Member.id == Followup.member_id)
        .where(Followup.id == followup_id, visible_clause(user, perm))
    )


class Phones:
    """Phone numbers only with ``members.view_contacts`` covering the person (ADR-012)."""

    def __init__(self, user: User, member_ids: list[uuid.UUID]) -> None:
        scope = scope_for(user, "members.view_contacts")
        self.allowed: set[uuid.UUID] = set()
        if scope is None or not member_ids:
            return
        stmt = select(Member.id).where(Member.id.in_(member_ids), reach(scope))
        self.allowed = set(db.session.scalars(stmt))

    def of(self, m: Member) -> str | None:
        return m.phone if m.id in self.allowed else None


def _user_names(ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = db.session.execute(
        select(User.id, Member.full_name)
        .join(Member, Member.id == User.member_id, isouter=True)
        .where(User.id.in_(list(ids)))
    )
    return {uid: name or "Someone" for uid, name in rows}


def serialise_logs(logs: list[FollowupLog]) -> list[dict[str, Any]]:
    names = _user_names({lg.by_user for lg in logs if lg.by_user})
    return [
        {
            "id": str(lg.id),
            "method": lg.method,
            "outcome": lg.outcome,
            "note": lg.note,
            "by": names.get(lg.by_user) if lg.by_user else None,
            "at": lg.at.isoformat(),
        }
        for lg in logs
    ]


def logs_for(ids: list[uuid.UUID]) -> dict[uuid.UUID, list[FollowupLog]]:
    out: dict[uuid.UUID, list[FollowupLog]] = defaultdict(list)
    if not ids:
        return out
    for lg in db.session.scalars(
        select(FollowupLog).where(FollowupLog.followup_id.in_(ids)).order_by(FollowupLog.at.desc())
    ):
        out[lg.followup_id].append(lg)
    return out


def serialise_many(
    user: User, rows: list[Followup], *, all_logs: bool = False
) -> list[dict[str, Any]]:
    if not rows:
        return []
    member_ids = list({f.member_id for f in rows})
    members = {m.id: m for m in db.session.scalars(select(Member).where(Member.id.in_(member_ids)))}
    depts = departments_by_member(member_ids)
    dept_names = {
        k: v
        for k, v in db.session.execute(
            select(Department.id, Department.name).where(
                Department.id.in_([f.department_id for f in rows if f.department_id])
            )
        )
    }
    phones = Phones(user, member_ids)
    logs = logs_for([f.id for f in rows])
    closers = _user_names({f.closed_by for f in rows if f.closed_by})
    out = []
    for f in rows:
        m = members[f.member_id]
        flogs = logs.get(f.id, [])
        out.append(
            {
                "id": str(f.id),
                "kind": f.kind,
                "status": f.status,
                "opened_at": f.opened_at.isoformat(),
                "closed_at": f.closed_at.isoformat() if f.closed_at else None,
                "closed_reason": f.closed_reason,
                "closed_by": closers.get(f.closed_by) if f.closed_by else None,
                "detail": f.detail,
                "department": (
                    {"id": str(f.department_id), "name": dept_names.get(f.department_id)}
                    if f.department_id
                    else None
                ),
                "member": {
                    "id": str(m.id),
                    "full_name": m.full_name,
                    "category": m.category,
                    "status": m.status,
                    "location": m.location,
                    "phone": phones.of(m),
                    "departments": [d["name"] for d in depts.get(m.id, [])],
                },
                "last_log": serialise_logs(flogs[:1])[0] if flogs else None,
                "logs": serialise_logs(flogs) if all_logs else None,
                "log_count": len(flogs),
            }
        )
    return out


# --- visitors --------------------------------------------------------------------------------


def _latest_alert(user: User, now: datetime) -> dict[str, Any] | None:
    n = db.session.scalar(
        select(Notification)
        .where(
            Notification.user_id == user.id,
            Notification.kind == "followups.digest",
            Notification.created_at >= now - timedelta(days=7),
        )
        .order_by(Notification.created_at.desc())
        .limit(1)
    )
    if n is None:
        return None
    return {"title": n.title, "body": n.body, "at": n.created_at.isoformat()}


def visitors(user: User, scope: Scope, today: date, now: datetime, filt: str) -> dict[str, Any]:
    window = mx.last_sundays(VISITOR_WINDOW, today)
    completed = [d for d in window if d < today]
    sp = mx.sunday_presence
    vnr = "visitor_not_returned"

    base = and_(
        Member.deleted_at.is_(None),
        Member.anonymised_at.is_(None),
        Member.is_placeholder.is_(False),
        Member.status == "visitor",
        reach(scope),
    )
    open_ids = select(Followup.member_id).where(Followup.status == "open")
    recent = select(sp.c.member_id).where(sp.c.date >= (window[0] if window else today))
    first_from = window[0] if window else today
    rows = db.session.scalars(
        select(Member).where(
            base,
            or_(
                Member.id.in_(recent),
                Member.id.in_(open_ids),
                Member.first_visit_date >= first_from,
            ),
        )
    ).all()
    ids = [m.id for m in rows]

    present: dict[uuid.UUID, list[date]] = defaultdict(list)
    if ids:
        for mid, day in db.session.execute(
            select(sp.c.member_id, sp.c.date)
            .where(sp.c.member_id.in_(ids), sp.c.date <= today)
            .order_by(sp.c.date)
        ):
            present[mid].append(day)

    latest: dict[uuid.UUID, Followup] = {}
    suggestion: dict[uuid.UUID, Followup] = {}
    if ids:
        for row in db.session.scalars(
            select(Followup)
            .where(Followup.member_id.in_(ids), Followup.kind.in_((vnr, "membership_suggestion")))
            .order_by(Followup.opened_at)
        ):
            if row.kind == vnr:
                latest[row.member_id] = row  # the newest wins
            elif row.status == "open":
                suggestion[row.member_id] = row
    logs = logs_for([f.id for f in latest.values()])
    inviter_ids = {m.invited_by_member_id for m in rows if m.invited_by_member_id}
    inviters = {
        k: v
        for k, v in db.session.execute(
            select(Member.id, Member.full_name).where(Member.id.in_(list(inviter_ids)))
        )
    }
    phones = Phones(user, ids)

    items: list[dict[str, Any]] = []
    counts = {"need": 0, "attending": 0, "followed": 0, "all": 0}
    for m in rows:
        days = present.get(m.id, [])
        seen = set(days)
        last_seen = days[-1] if days else None
        f = latest.get(m.id)
        group = "attending"
        if f is not None and f.status == "open":
            group = "need"
        elif (
            f is not None
            and f.closed_reason in ("logged", "dismissed")
            and (last_seen is None or (f.anchor_date is not None and last_seen <= f.anchor_date))
        ):
            group = "followed"
        counts[group] += 1
        counts["all"] += 1
        anchor = last_seen or m.first_visit_date
        missed = len([d for d in completed if anchor is None or d > anchor])
        flogs = logs.get(f.id, []) if f is not None else []
        items.append(
            {
                "id": str(m.id),
                "full_name": m.full_name,
                "category": m.category,
                "location": m.location,
                "phone": phones.of(m),
                "first_visit_date": m.first_visit_date.isoformat() if m.first_visit_date else None,
                "invited_by": inviters.get(m.invited_by_member_id)
                if m.invited_by_member_id
                else None,
                "visits": len(days),
                "last_seen": last_seen.isoformat() if last_seen else None,
                "missed": missed,
                "sundays": [{"date": d.isoformat(), "present": d in seen} for d in window],
                "group": group,
                "followup_id": str(f.id) if f is not None and f.status == "open" else None,
                "last_log": serialise_logs(flogs[:1])[0] if flogs else None,
                "membership_suggestion_id": str(suggestion[m.id].id)
                if m.id in suggestion
                else None,
            }
        )
    order = {"need": 0, "followed": 1, "attending": 2}
    items.sort(key=lambda v: v["last_seen"] or "", reverse=True)  # most recent first
    items.sort(key=lambda v: (order[v["group"]], -v["missed"] if v["group"] == "need" else 0))
    shown = items if filt == "all" else [v for v in items if v["group"] == filt]
    return {
        "window": [d.isoformat() for d in window],
        "counts": counts,
        "items": shown,
        "rule": {"visitor_missed_sundays": config.rules().visitor_missed_sundays},
        "alert": _latest_alert(user, now),
    }
