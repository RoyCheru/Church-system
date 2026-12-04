"""Roles and the permission catalogue (ADR-010, ADR-011, ADR-026)."""

import uuid
from typing import Any

from flask import Blueprint, Response, make_response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select

from app.audit import service as audit
from app.authz.catalogue import ALL_KEYS
from app.authz.core import can, invalidate_permissions_cache
from app.authz.grants import announce_sensitive_change, check_role_permission_change
from app.common.http import current_user, parse_body, parse_uuid, require
from app.errors import ApiError, conflict, forbidden, not_found
from app.extensions import db
from app.models import Permission, Role, RolePermission, UserRole
from app.users.routes import ROLE_ADMIN_VIEW

bp = Blueprint("roles", __name__, url_prefix="/api/v1")


def _keys(v: list[str] | None) -> list[str] | None:
    if v is None:
        return None
    unknown = sorted(set(v) - ALL_KEYS)
    if unknown:
        raise ValueError(f"Unknown permissions: {', '.join(unknown)}")
    return sorted(set(v))


class CreateRole(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    permissions: list[str] = Field(default_factory=list)

    _v = field_validator("permissions")(_keys)


class UpdateRole(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    permissions: list[str] | None = None

    _v = field_validator("permissions")(_keys)


def _serialise(role: Role, user_count: int) -> dict[str, Any]:
    return {
        "id": str(role.id),
        "name": role.name,
        "description": role.description,
        "is_system": role.is_system,
        "system_key": role.system_key,
        "permissions": sorted(role.permission_keys),
        "user_count": user_count,
    }


def _user_count(role_id: uuid.UUID) -> int:
    return int(db.session.scalar(select(func.count()).where(UserRole.role_id == role_id)) or 0)


def _name_free(name: str, exclude: uuid.UUID | None) -> None:
    stmt = select(Role.id).where(func.lower(Role.name) == name.strip().lower())
    if exclude:
        stmt = stmt.where(Role.id != exclude)
    if db.session.scalar(stmt) is not None:
        raise conflict("A role with this name already exists.")


@bp.get("/permissions")
@require(*ROLE_ADMIN_VIEW)
def list_permissions() -> dict[str, Any]:
    rows = db.session.scalars(select(Permission).order_by(Permission.group, Permission.key))
    return {
        "items": [
            {
                "key": p.key,
                "group": p.group,
                "description": p.description,
                "is_sensitive": p.is_sensitive,
            }
            for p in rows
        ]
    }


@bp.get("/roles")
@require(*ROLE_ADMIN_VIEW)
def list_roles() -> dict[str, Any]:
    rows = db.session.execute(select(UserRole.role_id, func.count()).group_by(UserRole.role_id))
    counts: dict[uuid.UUID, int] = {role_id: n for role_id, n in rows}
    roles = db.session.scalars(select(Role).order_by(Role.is_system.desc(), Role.name))
    return {"items": [_serialise(r, counts.get(r.id, 0)) for r in roles]}


@bp.post("/roles")
@require("roles.manage")
def create_role() -> tuple[dict[str, Any], int]:
    actor = current_user()
    body = parse_body(CreateRole)
    _name_free(body.name, None)
    check_role_permission_change(actor, None, set(body.permissions), set())
    role = Role(name=body.name.strip(), description=body.description, is_system=False)
    role.permissions = [RolePermission(permission_key=k) for k in body.permissions]
    db.session.add(role)
    db.session.flush()
    audit.record("role.created", "role", role.id, after=_serialise(role, 0))
    announce_sensitive_change(
        actor, f"New role {role.name} created", body.permissions, "role", str(role.id)
    )
    db.session.commit()
    return _serialise(role, 0), 201


@bp.patch("/roles/<role_id>")
@require(*ROLE_ADMIN_VIEW)
def update_role(role_id: str) -> dict[str, Any]:
    actor = current_user()
    role = db.session.get(Role, parse_uuid(role_id))
    if role is None:
        raise not_found("Role not found.")
    body = parse_body(UpdateRole)
    before = _serialise(role, _user_count(role.id))

    renamed = body.name is not None and body.name.strip() != role.name
    redescribed = "description" in body.model_fields_set and body.description != role.description
    if (renamed or redescribed) and not can(actor, "roles.manage"):
        raise forbidden()
    if renamed:
        assert body.name is not None  # noqa: S101
        _name_free(body.name, role.id)
        role.name = body.name.strip()
    if redescribed:
        role.description = body.description

    if body.permissions is not None:
        current = role.permission_keys
        wanted = set(body.permissions)
        added, removed = wanted - current, current - wanted
        check_role_permission_change(actor, role, added, removed)
        role.permissions = [rp for rp in role.permissions if rp.permission_key in wanted] + [
            RolePermission(permission_key=k) for k in sorted(added)
        ]
        if added or removed:
            announce_sensitive_change(
                actor,
                f"Permissions changed on role {role.name}",
                added | removed,
                "role",
                str(role.id),
            )
    db.session.flush()
    after = _serialise(role, before["user_count"])
    if after != before:
        audit.record("role.updated", "role", role.id, before=before, after=after)
    db.session.commit()
    invalidate_permissions_cache()
    return after


@bp.delete("/roles/<role_id>")
@require("roles.manage")
def delete_role(role_id: str) -> Response:
    role = db.session.get(Role, parse_uuid(role_id))
    if role is None:
        raise not_found("Role not found.")
    if role.is_system:
        raise ApiError(409, "conflict", "System roles can be edited but not deleted.")
    if _user_count(role.id):
        raise conflict("Remove this role from every user before deleting it.")
    check_role_permission_change(current_user(), None, set(), role.permission_keys)
    audit.record("role.deleted", "role", role.id, before=_serialise(role, 0))
    db.session.delete(role)
    db.session.commit()
    return make_response("", 204)
