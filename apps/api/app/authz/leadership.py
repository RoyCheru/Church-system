"""Department leadership is the source of truth for leader scope (ADR-010).

Assigning a leader/assistant creates a derived, department-scoped user role in the same transaction
(when the member has a login); removing the leader removes it (FK cascade).
"""

import uuid

from sqlalchemy import select

from app.audit import service as audit
from app.authz.catalogue import LEADER_ROLE_BY_KIND
from app.authz.core import invalidate_permissions_cache
from app.errors import ApiError, conflict
from app.extensions import db
from app.models import DepartmentLeader, Role, User, UserRole, UserRoleDepartment


def _leader_role(kind: str) -> Role:
    role = db.session.scalar(select(Role).where(Role.system_key == LEADER_ROLE_BY_KIND[kind]))
    if role is None:
        raise ApiError(500, "internal_error", "Leader roles are missing; run sync-permissions.")
    return role


def _derive(leader: DepartmentLeader, user: User, actor: User | None) -> None:
    exists = db.session.scalar(
        select(UserRole.id).where(UserRole.department_leader_id == leader.id)
    )
    if exists is not None:
        return
    ur = UserRole(
        user_id=user.id,
        role_id=_leader_role(leader.kind).id,
        scope="departments",
        granted_by=actor.id if actor else None,
        derived_from_leadership=True,
        department_leader_id=leader.id,
    )
    ur.departments.append(UserRoleDepartment(department_id=leader.department_id))
    db.session.add(ur)


def assign_leader(
    department_id: uuid.UUID, member_id: uuid.UUID, kind: str, actor: User | None
) -> DepartmentLeader:
    if kind not in LEADER_ROLE_BY_KIND:
        raise ApiError(422, "validation_error", "kind must be leader or assistant.")
    existing = db.session.scalar(
        select(DepartmentLeader).where(
            DepartmentLeader.department_id == department_id,
            DepartmentLeader.member_id == member_id,
        )
    )
    if existing is not None:
        raise conflict("This member already leads this department.")
    leader = DepartmentLeader(department_id=department_id, member_id=member_id, kind=kind)
    db.session.add(leader)
    db.session.flush()
    user = db.session.scalar(select(User).where(User.member_id == member_id))
    if user is not None:
        _derive(leader, user, actor)
    audit.record(
        "department_leader.assigned",
        "department",
        department_id,
        after={"member_id": str(member_id), "kind": kind},
        actor=actor,
    )
    invalidate_permissions_cache()
    return leader


def remove_leader(leader: DepartmentLeader, actor: User | None) -> None:
    audit.record(
        "department_leader.removed",
        "department",
        leader.department_id,
        before={"member_id": str(leader.member_id), "kind": leader.kind},
        actor=actor,
    )
    db.session.delete(leader)  # derived user_role removed by ON DELETE CASCADE
    db.session.flush()
    invalidate_permissions_cache()


def sync_leadership_for_user(user: User, actor: User | None) -> None:
    """Create derived roles for a member who gains a login after being made a leader."""
    if user.member_id is None:
        return
    leaders = db.session.scalars(
        select(DepartmentLeader).where(DepartmentLeader.member_id == user.member_id)
    )
    for leader in leaders:
        _derive(leader, user, actor)
    invalidate_permissions_cache()
