"""Leader live view: who from my teams has arrived today (PRD 5.6, ADR-013)."""

import uuid
from typing import Any

from sqlalchemy import select

from app.attendance import services as svc
from app.authz.core import CHURCH, can, department_subtree, scope_for
from app.errors import forbidden, not_found
from app.extensions import db
from app.members.scope import live_member, members_in_departments
from app.models import Department, Member, ServiceAttendance, User


def _visible_departments(user: User) -> list[Department]:
    s = scope_for(user, "attendance.view_live")
    if s is None:
        raise forbidden()
    stmt = select(Department).where(Department.deleted_at.is_(None))
    if s != CHURCH:
        stmt = stmt.where(Department.id.in_(s))
    return list(db.session.scalars(stmt.order_by(Department.name)))


def _top_level(depts: list[Department]) -> list[Department]:
    """Departments whose parent is not also visible: a leader's own teams."""
    ids = {d.id for d in depts}
    return [d for d in depts if d.parent_id not in ids]


def _members(dept_id: uuid.UUID) -> list[Member]:
    tree = department_subtree({dept_id})
    return list(
        db.session.scalars(
            select(Member)
            .where(live_member(), members_in_departments(tree))
            .order_by(Member.name_normalised)
        )
    )


def _arrivals(service_ids: list[uuid.UUID]) -> dict[uuid.UUID, ServiceAttendance]:
    """Earliest live check-in per member across today's services."""
    if not service_ids:
        return {}
    rows = db.session.scalars(
        select(ServiceAttendance)
        .where(ServiceAttendance.service_id.in_(service_ids), ServiceAttendance.voided_at.is_(None))
        .order_by(ServiceAttendance.checked_in_at)
    )
    out: dict[uuid.UUID, ServiceAttendance] = {}
    for r in rows:
        out.setdefault(r.member_id, r)
    return out


def live(user: User, department_id: uuid.UUID | None) -> dict[str, Any]:
    depts = _visible_departments(user)
    today = svc.nairobi_today()
    svc.ensure_services(today)
    services = svc.services_on(today)
    arrived = _arrivals([s.id for s in services])

    teams = _top_level(depts)
    summaries = []
    for d in teams:
        people = _members(d.id)
        summaries.append(
            {
                "id": str(d.id),
                "name": d.name,
                "arrived": sum(1 for p in people if p.id in arrived),
                "total": len(people),
            }
        )

    chosen: Department | None = None
    if department_id is not None:
        chosen = next((d for d in depts if d.id == department_id), None)
        if chosen is None:
            raise not_found("Department not found.")
    elif len(teams) == 1:
        chosen = teams[0]

    detail = None
    if chosen is not None:
        contacts = can(user, "members.view_contacts", chosen.id)
        can_mark = can(user, "attendance.mark_early_arrival", chosen.id)
        people = _members(chosen.id)
        detail = {
            "id": str(chosen.id),
            "name": chosen.name,
            "can_mark_early": can_mark,
            "arrived": sum(1 for p in people if p.id in arrived),
            "total": len(people),
            "people": [
                {
                    "id": str(p.id),
                    "full_name": p.full_name,
                    "category": p.category,
                    "phone": p.phone if contacts else None,
                    "arrived_at": arrived[p.id].checked_in_at.isoformat()
                    if p.id in arrived
                    else None,
                    "method": arrived[p.id].method if p.id in arrived else None,
                }
                for p in people
            ],
        }
    db.session.commit()  # ensure_services may have created today's services
    return {
        "date": today.isoformat(),
        "services": [svc.serialise(s) for s in services],
        "teams": summaries,
        "detail": detail,
    }
