"""Events: who sees and manages them, and reminders (Phase 6, PRD 5.9, R-32, R-33).

- Everyone with a dashboard sees whole-church events and their departments' events.
- ``events.manage`` at church scope manages every event; held for departments (leaders, ADR-043)
  it manages those departments' events only. Whole-church events need church scope.
- "Send reminder" records a scheduled reminder with its audience; messaging (Phase 8) sends it.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, or_, select, true

from app.authz.core import CHURCH, can, can_church, department_subtree, scope_for
from app.errors import not_found
from app.extensions import db
from app.models import Department, Event, User
from app.reports.metrics import members_of

VIEW_PERMS = ("dashboard.church", "dashboard.department", "events.manage")


def visible_departments(user: User) -> set[uuid.UUID] | None:
    """Departments whose events the user sees; None = all of them."""
    out: set[uuid.UUID] = set()
    for perm in VIEW_PERMS:
        s = scope_for(user, perm)
        if s == CHURCH:
            return None
        if s:
            out |= set(s)
    return out


def visible_clause(user: User) -> ColumnElement[bool]:
    depts = visible_departments(user)
    if depts is None:
        return true()
    return or_(Event.department_id.is_(None), Event.department_id.in_(list(depts) or [None]))


def can_manage(user: User, department_id: uuid.UUID | None) -> bool:
    if department_id is None:
        return can_church(user, "events.manage")
    return can(user, "events.manage", department_id)


def get_event(user: User, event_id: uuid.UUID) -> Event:
    e = db.session.get(Event, event_id)
    if e is None or e.deleted_at is not None:
        raise not_found("Event not found.")
    depts = visible_departments(user)
    if depts is not None and e.department_id is not None and e.department_id not in depts:
        raise not_found("Event not found.")
    return e


def audience_size(department_id: uuid.UUID | None) -> int:
    """Members the reminder would reach (opt-outs are applied when it is sent, Phase 8)."""
    pop = None if department_id is None else frozenset(department_subtree({department_id}))
    return len(members_of(pop))


def department_names(ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = db.session.execute(select(Department.id, Department.name).where(Department.id.in_(ids)))
    return {i: n for i, n in rows}


def serialise(
    e: Event,
    user: User,
    names: dict[uuid.UUID, str] | None = None,
    audiences: dict[uuid.UUID | None, int] | None = None,
) -> dict[str, Any]:
    names = names if names is not None else department_names({e.department_id} - {None})  # type: ignore[arg-type]
    if audiences is not None and e.department_id in audiences:
        audience = audiences[e.department_id]
    else:
        audience = audience_size(e.department_id)
    return {
        "id": str(e.id),
        "title": e.title,
        "department_id": str(e.department_id) if e.department_id else None,
        "department_name": names.get(e.department_id) if e.department_id else None,
        "starts_at": e.starts_at.isoformat(),
        "ends_at": e.ends_at.isoformat() if e.ends_at else None,
        "venue": e.venue,
        "description": e.description,
        "audience": {
            "name": names.get(e.department_id) if e.department_id else "Everyone",
            "size": audience,
        },
        "reminder": {
            "status": e.reminder_status,
            "scheduled_for": e.reminder_scheduled_for.isoformat()
            if e.reminder_scheduled_for
            else None,
            "sent_at": e.reminder_sent_at.isoformat() if e.reminder_sent_at else None,
            "message_id": str(e.reminder_message_id) if e.reminder_message_id else None,
        },
        "can_manage": can_manage(user, e.department_id),
    }


def serialise_many(events: list[Event], user: User) -> list[dict[str, Any]]:
    dept_ids = {e.department_id for e in events if e.department_id is not None}
    names = department_names(dept_ids)
    audiences: dict[uuid.UUID | None, int] = {}
    for d in {e.department_id for e in events}:
        audiences[d] = audience_size(d)
    return [serialise(e, user, names, audiences) for e in events]


def upcoming(
    user: User, now: datetime, limit: int, depts: set[uuid.UUID] | None = None
) -> list[Event]:
    """Next events the user can see; ``depts`` narrows to whole-church plus those departments."""
    stmt = select(Event).where(
        Event.deleted_at.is_(None), Event.starts_at >= now, visible_clause(user)
    )
    if depts is not None:
        stmt = stmt.where(or_(Event.department_id.is_(None), Event.department_id.in_(list(depts))))
    return list(db.session.scalars(stmt.order_by(Event.starts_at).limit(limit)))
