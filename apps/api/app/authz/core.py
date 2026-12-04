"""Central authorisation: ``can()`` and scope helpers (ADR-010).

Effective permissions are computed once per request and cached on ``flask.g``.
A scope is either CHURCH (everything) or a frozenset of department ids that already includes
every descendant department.
"""

import uuid
from dataclasses import dataclass, field
from typing import Literal

from flask import g, has_request_context
from sqlalchemy import select, text

from app.extensions import db
from app.models import Role, RolePermission, User, UserRole, UserRoleDepartment

CHURCH: Literal["church"] = "church"
Scope = Literal["church"] | frozenset[uuid.UUID]


@dataclass
class EffectivePermissions:
    church: set[str] = field(default_factory=set)
    departments: dict[str, set[uuid.UUID]] = field(default_factory=dict)
    role_keys: set[str] = field(default_factory=set)

    def scope(self, perm: str) -> Scope | None:
        if perm in self.church:
            return CHURCH
        depts = self.departments.get(perm)
        return frozenset(depts) if depts else None

    def keys(self) -> set[str]:
        return self.church | set(self.departments)


def department_subtree(roots: set[uuid.UUID]) -> set[uuid.UUID]:
    """All given departments plus every descendant (recursive CTE). Excludes soft-deleted ones."""
    if not roots:
        return set()
    rows = db.session.execute(
        text(
            """
            WITH RECURSIVE tree AS (
                SELECT id FROM departments WHERE id = ANY(:roots) AND deleted_at IS NULL
                UNION
                SELECT d.id FROM departments d JOIN tree t ON d.parent_id = t.id
                WHERE d.deleted_at IS NULL
            )
            SELECT id FROM tree
            """
        ),
        {"roots": list(roots)},
    )
    return {r[0] for r in rows}


def compute_permissions(user: User) -> EffectivePermissions:
    eff = EffectivePermissions()
    if not user.is_active:
        return eff
    rows = db.session.execute(
        select(UserRole.id, UserRole.scope, Role.system_key, RolePermission.permission_key)
        .join(Role, Role.id == UserRole.role_id)
        .outerjoin(RolePermission, RolePermission.role_id == Role.id)
        .where(UserRole.user_id == user.id)
    ).all()
    dept_roles: dict[uuid.UUID, set[str]] = {}
    for user_role_id, scope, system_key, perm in rows:
        if system_key:
            eff.role_keys.add(system_key)
        if perm is None:
            continue
        if scope == CHURCH:
            eff.church.add(perm)
        else:
            dept_roles.setdefault(user_role_id, set()).add(perm)
    if dept_roles:
        links = db.session.execute(
            select(UserRoleDepartment.user_role_id, UserRoleDepartment.department_id).where(
                UserRoleDepartment.user_role_id.in_(dept_roles)
            )
        ).all()
        roots_by_role: dict[uuid.UUID, set[uuid.UUID]] = {}
        for ur_id, dept_id in links:
            roots_by_role.setdefault(ur_id, set()).add(dept_id)
        all_roots = set().union(*roots_by_role.values()) if roots_by_role else set()
        # Expand each root once, then map back.
        expanded = {root: department_subtree({root}) for root in all_roots}
        for ur_id, perms in dept_roles.items():
            ids: set[uuid.UUID] = set()
            for root in roots_by_role.get(ur_id, set()):
                ids |= expanded[root]
            for perm in perms:
                if perm in eff.church:
                    continue
                eff.departments.setdefault(perm, set()).update(ids)
    # Church scope wins over department scope for the same permission.
    for perm in list(eff.departments):
        if perm in eff.church or not eff.departments[perm]:
            del eff.departments[perm]
    return eff


def effective_permissions(user: User) -> EffectivePermissions:
    if has_request_context():
        cache: dict[uuid.UUID, EffectivePermissions] = g.setdefault("_eff_perms", {})
        if user.id not in cache:
            cache[user.id] = compute_permissions(user)
        return cache[user.id]
    return compute_permissions(user)


def invalidate_permissions_cache() -> None:
    if has_request_context():
        g.pop("_eff_perms", None)


def scope_for(user: User, perm: str) -> Scope | None:
    """None = no access; CHURCH = everything; frozenset = these departments (incl. sub-teams)."""
    return effective_permissions(user).scope(perm)


def can(user: User, perm: str, department_id: uuid.UUID | None = None) -> bool:
    """True if the user holds ``perm``.

    Without ``department_id``: held in any scope. With it: held at church scope or for a
    department scope that contains it (including sub-departments).
    """
    s = scope_for(user, perm)
    if s is None:
        return False
    if s == CHURCH or department_id is None:
        return True
    return department_id in s


def can_church(user: User, perm: str) -> bool:
    return scope_for(user, perm) == CHURCH


def has_role(user: User, system_key: str) -> bool:
    return system_key in effective_permissions(user).role_keys
