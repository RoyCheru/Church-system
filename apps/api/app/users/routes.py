"""Users & role assignment (ADR-011, ADR-020, ADR-026)."""

import re
import uuid
from typing import Any, Literal

from flask import Blueprint
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from app.audit import service as audit
from app.auth import sessions
from app.auth.me import serialise_user
from app.auth.passwords import hash_password, temporary_password
from app.authz.catalogue import SENSITIVE_KEYS
from app.authz.core import invalidate_permissions_cache
from app.authz.grants import announce_sensitive_change, check_role_assignment
from app.authz.leadership import sync_leadership_for_user
from app.bishop.service import ensure_bishop_remains
from app.common.http import current_user, paginate, parse_body, parse_uuid, require
from app.common.phone import normalise_phone
from app.errors import ApiError, conflict, forbidden, not_found
from app.extensions import db
from app.models import Department, Member, Role, User, UserRole, UserRoleDepartment, normalise_name

bp = Blueprint("users", __name__, url_prefix="/api/v1/users")

# ADR-026: holders of sensitive permissions may view users/roles so they can grant them.
ROLE_ADMIN_VIEW = ("roles.manage", *sorted(SENSITIVE_KEYS))
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _email(v: str | None) -> str | None:
    if v is None or v.strip() == "":
        return None
    v = v.strip().lower()
    if not EMAIL_RE.match(v):
        raise ValueError("Enter a valid email address.")
    return v


def _phone(v: str | None) -> str | None:
    if v is None or v.strip() == "":
        return None
    p = normalise_phone(v)
    if p is None:
        raise ValueError("Enter a Kenyan mobile number, e.g. 0712 345 678.")
    return p


class RoleAssignment(BaseModel):
    role_id: uuid.UUID
    scope: Literal["church", "departments"] = "church"
    department_ids: list[uuid.UUID] = Field(default_factory=list)

    @model_validator(mode="after")
    def _scope(self) -> "RoleAssignment":
        if self.scope == "departments" and not self.department_ids:
            raise ValueError("Choose at least one department for a department-scoped role.")
        if self.scope == "church":
            self.department_ids = []
        return self


class InviteBody(BaseModel):
    member_id: uuid.UUID | None = None
    full_name: str | None = Field(default=None, max_length=200)
    gender: Literal["male", "female"] | None = None
    location: str | None = Field(default=None, max_length=120)
    email: str | None = None
    phone: str | None = None
    role: RoleAssignment | None = None

    _v_email = field_validator("email")(_email)
    _v_phone = field_validator("phone")(_phone)

    @model_validator(mode="after")
    def _check(self) -> "InviteBody":
        if not self.email and not self.phone:
            raise ValueError("Give a phone number or an email to log in with.")
        if self.member_id is None and not (self.full_name and self.full_name.strip()):
            raise ValueError("Choose an existing member or enter the person's full name.")
        if self.member_id is None and self.gender is None:
            raise ValueError("Gender is required for a new member.")
        return self


class UpdateBody(BaseModel):
    email: str | None = None
    phone: str | None = None

    _v_email = field_validator("email")(_email)
    _v_phone = field_validator("phone")(_phone)


def _get_user(user_id: str) -> User:
    user = db.session.get(User, parse_uuid(user_id))
    if user is None:
        raise not_found("User not found.")
    return user


def _check_identifiers_free(
    email: str | None, phone: str | None, exclude: uuid.UUID | None
) -> None:
    conds = []
    if email:
        conds.append(User.email == email)
    if phone:
        conds.append(User.phone == phone)
    if not conds:
        return
    stmt = select(User.id).where(or_(*conds))
    if exclude:
        stmt = stmt.where(User.id != exclude)
    if db.session.scalar(stmt) is not None:
        raise conflict("Another user already logs in with this phone or email.")


def assign_role(actor: User, target: User, body: RoleAssignment) -> UserRole:
    role = db.session.get(Role, body.role_id)
    if role is None:
        raise not_found("Role not found.")
    if target.member_id is None and role.system_key != "super_admin":
        raise ApiError(422, "member_required", "Link this user to a member record first (ADR-020).")
    check_role_assignment(actor, target, role, removing=False)
    if body.department_ids:
        found = set(
            db.session.scalars(
                select(Department.id).where(
                    Department.id.in_(body.department_ids), Department.deleted_at.is_(None)
                )
            )
        )
        if found != set(body.department_ids):
            raise ApiError(422, "validation_error", "Unknown department.")
    if body.scope == "church":
        dup = db.session.scalar(
            select(UserRole.id).where(
                UserRole.user_id == target.id,
                UserRole.role_id == role.id,
                UserRole.scope == "church",
            )
        )
        if dup is not None:
            raise conflict("This user already has this role.")
    ur = UserRole(user_id=target.id, role_id=role.id, scope=body.scope, granted_by=actor.id)
    ur.departments = [UserRoleDepartment(department_id=d) for d in body.department_ids]
    db.session.add(ur)
    db.session.flush()
    audit.record(
        "user_role.granted",
        "user",
        target.id,
        after={
            "role": role.name,
            "scope": body.scope,
            "department_ids": [str(d) for d in body.department_ids],
        },
    )
    announce_sensitive_change(
        actor,
        f"{role.name} role given to {target.display_name}",
        role.permission_keys,
        "user",
        str(target.id),
    )
    invalidate_permissions_cache()
    return ur


@bp.get("")
@require(*ROLE_ADMIN_VIEW)
def list_users() -> dict[str, Any]:
    stmt = (
        select(User)
        .outerjoin(Member, Member.id == User.member_id)
        .options(selectinload(User.roles).selectinload(UserRole.role))
        .order_by(Member.full_name.nulls_last(), User.email)
    )
    items, meta = paginate(stmt)
    return {"items": [serialise_user(u) for u in items], **meta}


@bp.post("")
@require("roles.manage")
def invite_user() -> tuple[dict[str, Any], int]:
    actor = current_user()
    body = parse_body(InviteBody)
    _check_identifiers_free(body.email, body.phone, None)

    if body.member_id is not None:
        member = db.session.get(Member, body.member_id)
        if member is None or member.deleted_at is not None:
            raise not_found("Member not found.")
        if db.session.scalar(select(User.id).where(User.member_id == member.id)) is not None:
            raise conflict("This member already has a login.")
    else:
        assert body.full_name is not None and body.gender is not None  # noqa: S101 (validated)
        name = " ".join(body.full_name.split())
        member = Member(
            full_name=name,
            name_normalised=normalise_name(name),
            phone=body.phone,
            location=body.location,
            gender=body.gender,
            age_group="adult",
            status="member",
            source="manual",
            created_by=actor.id,
        )
        db.session.add(member)
        db.session.flush()
        audit.record("member.created", "member", member.id, after={"via": "invite"})

    temp = temporary_password()
    user = User(
        member_id=member.id,
        email=body.email,
        phone=body.phone,
        password_hash=hash_password(temp),
        must_change_password=True,
    )
    db.session.add(user)
    db.session.flush()
    audit.record("user.invited", "user", user.id, after={"email": user.email, "phone": user.phone})
    if body.role is not None:
        assign_role(actor, user, body.role)
    sync_leadership_for_user(user, actor)
    db.session.commit()
    db.session.refresh(user)
    return {"user": serialise_user(user), "temporary_password": temp}, 201


@bp.get("/<user_id>")
@require(*ROLE_ADMIN_VIEW)
def get_user(user_id: str) -> dict[str, Any]:
    return serialise_user(_get_user(user_id))


@bp.patch("/<user_id>")
@require("roles.manage")
def update_user(user_id: str) -> dict[str, Any]:
    user = _get_user(user_id)
    body = parse_body(UpdateBody)
    fields = body.model_fields_set
    new_email = body.email if "email" in fields else user.email
    new_phone = body.phone if "phone" in fields else user.phone
    if not new_email and not new_phone:
        raise ApiError(422, "validation_error", "A user needs a phone number or an email.")
    _check_identifiers_free(new_email, new_phone, user.id)
    before = {"email": user.email, "phone": user.phone}
    user.email, user.phone = new_email, new_phone
    audit.record(
        "user.updated",
        "user",
        user.id,
        before=before,
        after={"email": new_email, "phone": new_phone},
    )
    db.session.commit()
    return serialise_user(user)


@bp.post("/<user_id>/deactivate")
@require("roles.manage")
def deactivate(user_id: str) -> dict[str, Any]:
    actor = current_user()
    user = _get_user(user_id)
    if user.id == actor.id:
        raise forbidden("You cannot deactivate your own account.")
    ensure_bishop_remains([user.id])
    user.is_active = False
    sessions.revoke_all(user.id)
    audit.record("user.deactivated", "user", user.id)
    db.session.commit()
    return serialise_user(user)


@bp.post("/<user_id>/activate")
@require("roles.manage")
def activate(user_id: str) -> dict[str, Any]:
    user = _get_user(user_id)
    user.is_active = True
    audit.record("user.activated", "user", user.id)
    db.session.commit()
    return serialise_user(user)


@bp.post("/<user_id>/reset-password")
@require("roles.manage")
def reset_password(user_id: str) -> dict[str, Any]:
    actor = current_user()
    user = _get_user(user_id)
    if user.id == actor.id:
        raise forbidden("Use Change password for your own account.")
    temp = temporary_password()
    user.password_hash = hash_password(temp)
    user.must_change_password = True
    sessions.revoke_all(user.id)
    audit.record("user.password_reset", "user", user.id)
    db.session.commit()
    return {"user": serialise_user(user), "temporary_password": temp}


@bp.post("/<user_id>/roles")
@require(*ROLE_ADMIN_VIEW)
def add_role(user_id: str) -> tuple[dict[str, Any], int]:
    actor = current_user()
    user = _get_user(user_id)
    assign_role(actor, user, parse_body(RoleAssignment))
    db.session.commit()
    db.session.refresh(user)
    return serialise_user(user), 201


@bp.delete("/<user_id>/roles/<user_role_id>")
@require(*ROLE_ADMIN_VIEW)
def remove_role(user_id: str, user_role_id: str) -> dict[str, Any]:
    actor = current_user()
    user = _get_user(user_id)
    ur = db.session.get(UserRole, parse_uuid(user_role_id))
    if ur is None or ur.user_id != user.id:
        raise not_found("Role assignment not found.")
    if ur.derived_from_leadership:
        raise conflict("This role comes from department leadership. Change it under Departments.")
    check_role_assignment(actor, user, ur.role, removing=True)
    audit.record(
        "user_role.revoked", "user", user.id, before={"role": ur.role.name, "scope": ur.scope}
    )
    announce_sensitive_change(
        actor,
        f"{ur.role.name} role removed from {user.display_name}",
        ur.role.permission_keys,
        "user",
        str(user.id),
    )
    db.session.delete(ur)
    db.session.commit()
    db.session.refresh(user)
    invalidate_permissions_cache()
    return serialise_user(user)
