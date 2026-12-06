"""What the gate may see about people (ADR-012) and the presence rule (ADR-013).

Gate fields only: id, full_name, category, location, phone_last3, status, visit_count
(Sundays present before today).
Never the full phone number, never contacts, notes or departments.
"""

import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, column, func, or_, select, table

from app.common.phone import phone_tail
from app.common.time import utcnow
from app.extensions import db
from app.models import Member, normalise_name

# The SQL view created in migration 0005; the only definition of "present on a date".
sunday_presence = table("sunday_presence", column("member_id"), column("date"))

SEARCH_LIMIT = 20


def visit_counts(
    member_ids: list[uuid.UUID] | None = None, before: date | None = None
) -> dict[uuid.UUID, int]:
    """Distinct dates present (PRD §6: visit count = distinct Sundays present).

    With ``before``, only earlier dates count: the gate shows "2nd visit" for today.
    """
    stmt = select(sunday_presence.c.member_id, func.count()).group_by(sunday_presence.c.member_id)
    if before is not None:
        stmt = stmt.where(sunday_presence.c.date < before)
    if member_ids is not None:
        if not member_ids:
            return {}
        stmt = stmt.where(sunday_presence.c.member_id.in_(member_ids))
    return {m: int(n) for m, n in db.session.execute(stmt)}


def _today() -> date:
    from app.attendance.services import nairobi_today

    return nairobi_today()


def gate_fields(m: Member, visits: int) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "full_name": m.full_name,
        "category": m.category,
        "location": m.location,
        "phone_last3": phone_tail(m.phone),
        "status": m.status,
        "visit_count": visits,
    }


def _live() -> ColumnElement[bool]:
    return (Member.deleted_at.is_(None)) & (Member.anonymised_at.is_(None))


def cache(since: datetime | None) -> dict[str, Any]:
    """Everyone the gate needs, or only changes since ``since`` (plus ids to drop)."""
    as_of = utcnow()
    stmt = select(Member)
    if since is not None:
        # A second of overlap: rows written while the previous call ran are sent again.
        stmt = stmt.where(Member.updated_at >= since - timedelta(seconds=1))
    else:
        stmt = stmt.where(_live())
    members = list(db.session.scalars(stmt.order_by(Member.name_normalised)))
    live = [m for m in members if m.deleted_at is None and m.anonymised_at is None]
    removed = [str(m.id) for m in members if m not in live]
    visits = visit_counts([m.id for m in live] if since is not None else None, _today())
    return {
        "as_of": as_of.isoformat(),
        "full": since is None,
        "people": [gate_fields(m, visits.get(m.id, 0)) for m in live],
        "removed": removed,
    }


def _digits(q: str) -> str:
    return re.sub(r"\D", "", q)


def search(q: str) -> list[dict[str, Any]]:
    """Online search: a name, or phone digits matched against the whole number."""
    q = q.strip()
    digits = _digits(q)
    if len(q) < 2:
        return []
    conds: list[ColumnElement[bool]] = []
    if digits and len(digits) >= 3 and len(digits) >= len(q.replace(" ", "")) - 1:
        # "0711 000 004", "711000", "+254711..." all match +254711000004.
        core = digits[1:] if digits.startswith("0") else digits
        core = core[3:] if core.startswith("254") and len(core) > 9 else core
        conds.append(Member.phone.contains(core))
    else:
        name = normalise_name(q)
        conds.append(Member.name_normalised.contains(name))
        conds.append(func.similarity(Member.name_normalised, name) > 0.4)
    rows = list(
        db.session.scalars(
            select(Member)
            .where(_live(), or_(*conds))
            .order_by(Member.name_normalised)
            .limit(SEARCH_LIMIT)
        )
    )
    visits = visit_counts([m.id for m in rows], _today())
    return [gate_fields(m, visits.get(m.id, 0)) for m in rows]
