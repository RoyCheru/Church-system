"""Member payloads. Phone numbers appear only with ``members.view_contacts`` for that member."""

import uuid
from typing import Any

from sqlalchemy import func, select

from app.authz.core import CHURCH, can, scope_for
from app.extensions import db
from app.members.scope import in_scope, visible_ids
from app.models import (
    DeletionRequest,
    Department,
    DepartmentLeader,
    DepartmentMember,
    Followup,
    Household,
    HouseholdMember,
    Member,
    User,
)


def department_names() -> dict[uuid.UUID, tuple[str, uuid.UUID | None]]:
    rows = db.session.execute(
        select(Department.id, Department.name, Department.parent_id).where(
            Department.deleted_at.is_(None)
        )
    )
    return {i: (n, p) for i, n, p in rows}


def department_label(
    dept_id: uuid.UUID, names: dict[uuid.UUID, tuple[str, uuid.UUID | None]]
) -> dict[str, Any] | None:
    if dept_id not in names:
        return None
    name, parent = names[dept_id]
    return {
        "id": str(dept_id),
        "name": name,
        "parent_name": names[parent][0] if parent in names else None,
    }


def departments_by_member(member_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, Any]]]:
    """Active memberships plus leaderships, one entry per department."""
    names = department_names()
    out: dict[uuid.UUID, dict[uuid.UUID, dict[str, Any]]] = {m: {} for m in member_ids}
    if not member_ids:
        return {}
    for dm in db.session.scalars(
        select(DepartmentMember).where(
            DepartmentMember.member_id.in_(member_ids), DepartmentMember.left_at.is_(None)
        )
    ):
        label = department_label(dm.department_id, names)
        if label:
            out[dm.member_id][dm.department_id] = {
                **label,
                "role_in_department": dm.role_in_department,
                "joined_at": dm.joined_at.isoformat() if dm.joined_at else None,
                "leader_kind": None,
                "is_member": True,
            }
    for dl in db.session.scalars(
        select(DepartmentLeader).where(DepartmentLeader.member_id.in_(member_ids))
    ):
        label = department_label(dl.department_id, names)
        if not label:
            continue
        entry = out[dl.member_id].setdefault(
            dl.department_id,
            {
                **label,
                "role_in_department": None,
                "joined_at": None,
                "leader_kind": None,
                "is_member": False,
            },
        )
        entry["leader_kind"] = dl.kind
    return {
        m: sorted(d.values(), key=lambda e: (e["parent_name"] or e["name"], e["name"]))
        for m, d in out.items()
    }


class ContactPolicy:
    """Decides per member whether the caller may see phone numbers."""

    def __init__(self, user: User) -> None:
        self.scope = scope_for(user, "members.view_contacts")

    def allows(self, depts: list[dict[str, Any]]) -> bool:
        if self.scope is None:
            return False
        if self.scope == CHURCH:
            return True
        return any(uuid.UUID(d["id"]) in self.scope for d in depts)

    @property
    def any(self) -> bool:
        return self.scope is not None


def summary(member: Member, depts: list[dict[str, Any]], contacts: ContactPolicy) -> dict[str, Any]:
    show_phone = contacts.allows(depts)
    return {
        "id": str(member.id),
        "full_name": member.full_name,
        "category": member.category,
        "gender": member.gender,
        "age_group": member.age_group,
        "status": member.status,
        "location": member.location,
        "phone": member.phone if show_phone else None,
        "phone_hidden": member.phone is not None and not show_phone,
        "first_visit_date": member.first_visit_date.isoformat()
        if member.first_visit_date
        else None,
        "departments": depts,
    }


def _ref(member: Member | None) -> dict[str, Any] | None:
    if member is None:
        return None
    return {"id": str(member.id), "full_name": member.full_name, "category": member.category}


def _user_name(user_id: uuid.UUID | None) -> str | None:
    if user_id is None:
        return None
    u = db.session.get(User, user_id)
    return u.display_name if u else None


def visit_count(member_id: uuid.UUID) -> int:
    """Sundays this person was present (live check-ins): "Visitor · 2nd visit" (PRD 6.2)."""
    from app.reports.metrics import sunday_presence as sp  # local: reports import members

    n = db.session.scalar(
        select(func.count(func.distinct(sp.c.date))).where(sp.c.member_id == member_id)
    )
    return int(n or 0)


def membership_suggested(member: Member) -> bool:
    """True only when the "Suggest membership" rule has an open suggestion for this visitor."""
    if member.status != "visitor":
        return False
    found = db.session.scalar(
        select(Followup.id)
        .where(
            Followup.member_id == member.id,
            Followup.kind == "membership_suggestion",
            Followup.status == "open",
        )
        .limit(1)
    )
    return found is not None


def detail(user: User, member: Member) -> dict[str, Any]:
    depts = departments_by_member([member.id]).get(member.id, [])
    contacts = ContactPolicy(user)
    data = summary(member, depts, contacts)

    # Related people, shown only when the viewer may see them.
    guardian = (
        db.session.get(Member, member.guardian_member_id) if member.guardian_member_id else None
    )
    inviter = (
        db.session.get(Member, member.invited_by_member_id) if member.invited_by_member_id else None
    )
    children = list(
        db.session.scalars(
            select(Member).where(
                Member.guardian_member_id == member.id, Member.deleted_at.is_(None)
            )
        )
    )
    invited = list(
        db.session.scalars(
            select(Member).where(
                Member.invited_by_member_id == member.id, Member.deleted_at.is_(None)
            )
        )
    )
    hm = db.session.scalar(select(HouseholdMember).where(HouseholdMember.member_id == member.id))
    household_rows: list[tuple[HouseholdMember, Member]] = []
    household: Household | None = None
    if hm is not None and hm.household.deleted_at is None:
        household = hm.household
        household_rows = [(x, x.member) for x in household.members if x.member_id != member.id]
    related = [m.id for m in [guardian, inviter, *children, *invited] if m is not None] + [
        m.id for _, m in household_rows
    ]
    ok = visible_ids(user, related)

    pending = db.session.scalar(
        select(DeletionRequest).where(
            DeletionRequest.member_id == member.id, DeletionRequest.status == "pending"
        )
    )
    login = db.session.scalar(select(User).where(User.member_id == member.id))
    dept_ids = {uuid.UUID(d["id"]) for d in depts}
    data.update(
        {
            "visits": visit_count(member.id),
            "membership_suggested": membership_suggested(member),
            "birth_year": member.birth_year,
            "date_of_birth": member.date_of_birth.isoformat() if member.date_of_birth else None,
            "became_member_at": member.became_member_at.isoformat()
            if member.became_member_at
            else None,
            "membership_approved_by": _user_name(member.membership_approved_by),
            "created_at": member.created_at.isoformat(),
            "source": member.source,
            "sms_opt_out": member.sms_opt_out,
            "consent": {
                "status": member.consent_status,
                "given_at": member.consent_given_at.isoformat()
                if member.consent_given_at
                else None,
                "method": member.consent_method,
                "recorded_by": _user_name(member.consent_recorded_by),
            },
            "guardian": _ref(guardian) if guardian and guardian.id in ok else None,
            "invited_by": _ref(inviter) if inviter and inviter.id in ok else None,
            "children": [_ref(c) for c in children if c.id in ok],
            "invited": [{**(_ref(v) or {}), "status": v.status} for v in invited if v.id in ok],
            "household": {
                "id": str(household.id),
                "name": household.name,
                "relation": hm.relation if hm else None,
                "members": [
                    {**(_ref(m) or {}), "relation": x.relation}
                    for x, m in household_rows
                    if m.id in ok
                ],
            }
            if household is not None
            else None,
            "has_login": login is not None,
            "login_active": bool(login and login.is_active),
            "deletion_request": {
                "id": str(pending.id),
                "status": pending.status,
                "reason": pending.reason,
                "requested_by": _user_name(pending.requested_by),
                "created_at": pending.created_at.isoformat(),
            }
            if pending
            else None,
            "can": {
                "edit": in_scope(user, "members.edit", member, dept_ids),
                "confirm_membership": member.status == "visitor"
                and in_scope(user, "members.approve_membership", member, dept_ids),
                "view_notes": in_scope(user, "pastoral_notes.view", member, dept_ids),
                "edit_notes": in_scope(user, "pastoral_notes.edit", member, dept_ids),
                "export": in_scope(user, "members.export_data", member, dept_ids),
                "request_deletion": in_scope(user, "members.edit", member, dept_ids)
                and pending is None,
                "approve_deletion": pending is not None
                and in_scope(user, "members.approve_deletion", member, dept_ids),
                "manage_household": can(user, "households.manage")
                and scope_for(user, "households.manage") == CHURCH,
                "view_giving": in_scope(user, "finance.view_individual", member, dept_ids),
            },
        }
    )
    return data
