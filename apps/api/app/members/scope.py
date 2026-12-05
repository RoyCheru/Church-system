"""Which members a user may see or change (ADR-010, ADR-012).

A department scope already contains every sub-team (see ``authz.core``). A member belongs to a
department through an active ``department_members`` row or a ``department_leaders`` row.
Members outside the caller's scope are reported as 404 so their existence is not revealed.
"""

import uuid
from collections.abc import Iterable

from sqlalchemy import ColumnElement, and_, false, select, true

from app.authz.core import CHURCH, scope_for
from app.errors import forbidden, not_found
from app.extensions import db
from app.models import DepartmentLeader, DepartmentMember, Member, User


def live_member() -> ColumnElement[bool]:
    return and_(Member.deleted_at.is_(None), Member.anonymised_at.is_(None))


def members_in_departments(dept_ids: Iterable[uuid.UUID]) -> ColumnElement[bool]:
    ids = list(dept_ids)
    in_dept = select(DepartmentMember.member_id).where(
        DepartmentMember.department_id.in_(ids), DepartmentMember.left_at.is_(None)
    )
    leads = select(DepartmentLeader.member_id).where(DepartmentLeader.department_id.in_(ids))
    return Member.id.in_(in_dept.union(leads))


def scope_clause(user: User, perm: str) -> ColumnElement[bool]:
    """SQL condition limiting ``Member`` rows to the user's scope for ``perm``."""
    s = scope_for(user, perm)
    if s is None:
        return false()
    if s == CHURCH:
        return true()
    return members_in_departments(s)


def member_department_ids(member_id: uuid.UUID) -> set[uuid.UUID]:
    rows = db.session.scalars(
        select(DepartmentMember.department_id).where(
            DepartmentMember.member_id == member_id, DepartmentMember.left_at.is_(None)
        )
    )
    leads = db.session.scalars(
        select(DepartmentLeader.department_id).where(DepartmentLeader.member_id == member_id)
    )
    return set(rows) | set(leads)


def in_scope(user: User, perm: str, member: Member, dept_ids: set[uuid.UUID] | None = None) -> bool:
    s = scope_for(user, perm)
    if s is None:
        return False
    if s == CHURCH:
        return True
    ids = dept_ids if dept_ids is not None else member_department_ids(member.id)
    return bool(ids & s)


def visible_ids(user: User, ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
    """The subset of ``ids`` the user may view (``members.view``)."""
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return set()
    rows = db.session.scalars(
        select(Member.id).where(
            Member.id.in_(wanted), live_member(), scope_clause(user, "members.view")
        )
    )
    return set(rows)


def get_member(user: User, member_id: uuid.UUID, perm: str = "members.view") -> Member:
    """Load a live member the user may act on with ``perm``; 404 otherwise."""
    member = db.session.get(Member, member_id)
    if member is None or member.deleted_at is not None or member.anonymised_at is not None:
        raise not_found("Member not found.")
    if not in_scope(user, perm, member):
        raise not_found("Member not found.")
    return member


def require_in_scope(user: User, perm: str, member: Member) -> None:
    """403 when the user can see the member but may not do ``perm`` to them."""
    if not in_scope(user, perm, member):
        raise forbidden()
