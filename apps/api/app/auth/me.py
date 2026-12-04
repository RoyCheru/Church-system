"""The /auth/me payload: who the user is and what they may do.

UI hints only; the server enforces every permission.
"""

import uuid
from typing import Any

from sqlalchemy import select

from app.authz.catalogue import SENSITIVE_KEYS
from app.authz.core import CHURCH, effective_permissions
from app.extensions import db
from app.models import Department, User


def home_route(keys: set[str]) -> str:
    """First screen the user can actually open (gate ushers land on the gate register)."""
    if {"dashboard.church", "dashboard.department"} & keys:
        return "/dashboard"
    if "attendance.gate" in keys:
        return "/gate"
    if {"finance.view_totals", "finance.record", "finance.verify"} & keys:
        return "/finance"
    if {"settings.manage", "roles.manage"} & keys or keys & SENSITIVE_KEYS:
        return "/settings"
    if "members.view" in keys:
        return "/members"
    return "/more"


def serialise_user_roles(user: User) -> list[dict[str, Any]]:
    dept_ids = {d for ur in user.roles for d in ur.department_ids}
    names: dict[uuid.UUID, str] = {}
    if dept_ids:
        rows = db.session.execute(
            select(Department.id, Department.name).where(Department.id.in_(dept_ids))
        )
        names = {dept_id: name for dept_id, name in rows}
    return [
        {
            "id": str(ur.id),
            "role_id": str(ur.role_id),
            "name": ur.role.name,
            "system_key": ur.role.system_key,
            "scope": ur.scope,
            "departments": [
                {"id": str(d), "name": names.get(d, "")} for d in sorted(ur.department_ids, key=str)
            ],
            "derived": ur.derived_from_leadership,
        }
        for ur in sorted(user.roles, key=lambda r: r.role.name)
    ]


def serialise_user(user: User) -> dict[str, Any]:
    return {
        "id": str(user.id),
        "display_name": user.display_name,
        "email": user.email,
        "phone": user.phone,
        "member_id": str(user.member_id) if user.member_id else None,
        "is_active": user.is_active,
        "must_change_password": user.must_change_password,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "roles": serialise_user_roles(user),
    }


def me_payload(user: User) -> dict[str, Any]:
    eff = effective_permissions(user)
    perms: dict[str, Any] = {k: CHURCH for k in sorted(eff.church)}
    for k, ids in sorted(eff.departments.items()):
        perms[k] = sorted(str(i) for i in ids)
    return {
        "user": serialise_user(user),
        "permissions": perms,
        "home": home_route(eff.keys()),
    }
