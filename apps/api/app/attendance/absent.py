"""Who missed a Sunday, and why (R-50 C, ADR-053).

Absent on a Sunday = an active member who had joined by then, or a visitor present on a Sunday in
the previous ``absent_visitor_weeks`` weeks, who was at no service that date. Inactive, removed and
placeholder people are never listed. Scope follows ``followups.view``.
"""

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select

from app.audit import service as audit
from app.authz.core import CHURCH, can, department_subtree, scope_for
from app.common.time import utcnow
from app.errors import ApiError, forbidden, not_found
from app.extensions import db
from app.followups import engine
from app.members.scope import in_scope
from app.members.serialise import ContactPolicy, departments_by_member
from app.models import Followup, Member, Service, ServiceAbsenceReason, User
from app.reports import metrics as mx

REASONS = {
    "sick": "Sick",
    "travel": "Travel",
    "work": "Work",
    "family": "Family",
    "no_reason": "No reason given",
    "other": "Other",
}
HISTORY_WEEKS = 52


def visitor_weeks() -> int:
    return mx.rule("absent_visitor_weeks", 8)


def population(user: User, department_id: uuid.UUID | None) -> mx.Population:
    scope = scope_for(user, "followups.view")
    if scope is None:
        raise forbidden()
    if department_id is not None:
        if not can(user, "followups.view", department_id):
            raise not_found("Department not found.")
        return frozenset(department_subtree({department_id}))
    return None if scope == CHURCH else frozenset(scope)


def _start(m: Member) -> date:
    return m.first_visit_date or mx.local_date(m.became_member_at or m.created_at)


def _joined(m: Member) -> date:
    return mx.local_date(m.became_member_at or m.created_at)


def reasons_on(day: date, member_ids: list[uuid.UUID]) -> dict[uuid.UUID, ServiceAbsenceReason]:
    if not member_ids:
        return {}
    rows = db.session.scalars(
        select(ServiceAbsenceReason)
        .join(Service, Service.id == ServiceAbsenceReason.service_id)
        .where(Service.date == day, ServiceAbsenceReason.member_id.in_(member_ids))
        .order_by(ServiceAbsenceReason.recorded_at)
    )
    return {r.member_id: r for r in rows}  # the latest wins


def absent_people(
    day: date, pop: mx.Population, today: date
) -> tuple[list[Member], dict[uuid.UUID, list[date]], list[date]]:
    """Absent people for ``day``, their presence dates (oldest first), and counted Sundays."""
    since = day - timedelta(weeks=HISTORY_WEEKS)
    history = [d for d in mx.sundays(since, day, today) if d <= day]
    counted = engine.counted_sundays(history, engine.go_live_date())
    people = list(
        db.session.scalars(
            select(Member).where(mx.people_clause(pop), Member.status.in_(("member", "visitor")))
        )
    )
    seen: dict[uuid.UUID, list[date]] = {}
    for mid, d in sorted(
        mx.member_presence([p.id for p in people], since, day), key=lambda r: r[1]
    ):
        seen.setdefault(mid, []).append(d)
    recent = day - timedelta(weeks=visitor_weeks())
    out = []
    for p in people:
        days = seen.get(p.id, [])
        if day in days:
            continue
        if p.status == "member" and _joined(p) > day:
            continue
        if p.status == "visitor" and not any(recent <= d < day for d in days):
            continue
        out.append(p)
    return out, seen, counted


def consecutive(day: date, start: date, present: list[date], counted: list[date]) -> int:
    n = 0
    here = set(present)
    for d in reversed(counted):
        if d > day:
            continue
        if d < start or d in here:
            break
        n += 1
    return n


def absent_view(user: User, service: Service, pop: mx.Population, today: date) -> dict[str, Any]:
    day = service.date
    people, seen, counted = absent_people(day, pop, today)
    ids = [p.id for p in people]
    reasons = reasons_on(day, ids)
    depts = departments_by_member(ids)
    contacts = ContactPolicy(user)
    last_seen: dict[Any, Any] = (
        dict(
            db.session.execute(
                select(mx.sunday_presence.c.member_id, func.max(mx.sunday_presence.c.date))
                .where(mx.sunday_presence.c.member_id.in_(ids), mx.sunday_presence.c.date < day)
                .group_by(mx.sunday_presence.c.member_id)
            ).all()
        )
        if ids
        else {}
    )
    visits: dict[Any, Any] = (
        dict(
            db.session.execute(
                select(mx.sunday_presence.c.member_id, func.count())
                .where(mx.sunday_presence.c.member_id.in_(ids), mx.sunday_presence.c.date <= day)
                .group_by(mx.sunday_presence.c.member_id)
            ).all()
        )
        if ids
        else {}
    )
    open_followups: dict[Any, Any] = (
        dict(
            db.session.execute(
                select(Followup.member_id, Followup.id).where(
                    Followup.member_id.in_(ids),
                    Followup.status == "open",
                    Followup.kind.in_(engine.SUNDAY_KINDS),
                )
            ).all()
        )
        if ids
        else {}
    )
    rows: list[dict[str, Any]] = []
    for p in people:
        r = reasons.get(p.id)
        mine = depts.get(p.id, [])
        rows.append(
            {
                "id": str(p.id),
                "full_name": p.full_name,
                "category": p.category,
                "status": p.status,
                "consecutive_missed": consecutive(day, _start(p), seen.get(p.id, []), counted),
                "last_seen": last_seen[p.id].isoformat() if p.id in last_seen else None,
                "visits": int(visits.get(p.id, 0)) if p.status == "visitor" else None,
                "reason": (
                    {
                        "reason": r.reason,
                        "label": REASONS[r.reason],
                        "note": r.note,
                        "service_id": str(r.service_id),
                    }
                    if r
                    else None
                ),
                "departments": [{"id": d["id"], "name": d["name"]} for d in mine],
                "phone": p.phone if contacts.allows(mine) else None,
                "followup_id": str(open_followups[p.id]) if p.id in open_followups else None,
                "can_add_reason": in_scope(
                    user, "followups.manage", p, {uuid.UUID(d["id"]) for d in mine}
                ),
            }
        )
    rows.sort(key=lambda x: (-int(x["consecutive_missed"]), str(x["full_name"])))
    return {
        "date": day.isoformat(),
        "service_id": str(service.id),
        "visitor_weeks": visitor_weeks(),
        "count": len(rows),
        "people": rows,
    }


def set_reason(
    user: User, service: Service, member: Member, reason: str, note: str | None
) -> ServiceAbsenceReason:
    """Record why someone missed this service; a later reason replaces the earlier one."""
    if not in_scope(user, "followups.manage", member):
        raise not_found("Member not found.")
    if reason not in REASONS:
        raise ApiError(422, "validation_error", "Choose a reason.")
    note = (note or "").strip() or None
    if reason == "other" and not note:
        raise ApiError(422, "validation_error", "Add a note for “Other”.")
    row = db.session.scalar(
        select(ServiceAbsenceReason).where(
            ServiceAbsenceReason.service_id == service.id,
            ServiceAbsenceReason.member_id == member.id,
        )
    )
    before = {"reason": row.reason, "note": row.note} if row else None
    if row is None:
        row = ServiceAbsenceReason(id=uuid.uuid4(), service_id=service.id, member_id=member.id)
        db.session.add(row)
    row.reason, row.note = reason, note
    row.recorded_by, row.recorded_at = user.id, utcnow()
    db.session.flush()
    audit.record(
        "service_absence.reason_set",
        "service_absence_reason",
        row.id,
        before=before,
        after={"service_id": str(service.id), "member_id": str(member.id), "reason": reason},
    )
    return row


def last_missed_service(member: Member, today: date) -> Service | None:
    """The first service of the most recent completed Sunday the person missed."""
    days = [d for d in mx.sundays(today - timedelta(weeks=HISTORY_WEEKS), today, today)]
    here = {d for _m, d in mx.member_presence([member.id], days[0], today)} if days else set()
    for d in reversed(days):
        if d in here:
            return None  # they came on the latest Sunday: nothing missed since
        return db.session.scalar(
            select(Service).where(Service.date == d).order_by(Service.start_time).limit(1)
        )
    return None
