"""Hand over the Bishop role: Bishop starts, Super Admin confirms, new Bishop places the old one
(ADR-031). These steps are about the Bishop role itself, so they check system roles directly."""

import uuid
from typing import Any

from flask import Blueprint
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.audit import service as audit
from app.authz.catalogue import RESERVED_GRANT_KEYS
from app.authz.core import has_role, invalidate_permissions_cache
from app.authz.grants import announce_sensitive_change
from app.bishop.service import bishop_role, is_bishop, transfer_bishop
from app.common.http import authenticated, current_user, parse_body, parse_uuid
from app.common.time import utcnow
from app.errors import ApiError, conflict, forbidden, not_found
from app.extensions import db
from app.models import BishopHandover, Member, Role, User, UserRole
from app.notifications.service import notify, users_with_role

bp = Blueprint("bishop", __name__, url_prefix="/api/v1/bishop-handovers")

OPEN = ("pending", "confirmed")


class StartBody(BaseModel):
    to_member_id: uuid.UUID
    note: str | None = Field(default=None, max_length=500)


class DecideBody(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class PlaceBody(BaseModel):
    role_id: uuid.UUID | None = None


def _person(user: User) -> dict[str, Any]:
    return {"user_id": str(user.id), "name": user.display_name}


def serialise(h: BishopHandover) -> dict[str, Any]:
    decider = db.session.get(User, h.decided_by) if h.decided_by else None
    role = db.session.get(Role, h.previous_role_id) if h.previous_role_id else None
    return {
        "id": str(h.id),
        "status": h.status,
        "from": _person(h.from_user),
        "to": _person(h.to_user),
        "note": h.note,
        "decided_by": _person(decider) if decider else None,
        "decided_at": h.decided_at.isoformat() if h.decided_at else None,
        "previous_role": {"id": str(role.id), "name": role.name} if role else None,
        "completed_at": h.completed_at.isoformat() if h.completed_at else None,
        "created_at": h.created_at.isoformat(),
    }


def _get(handover_id: str) -> BishopHandover:
    h = db.session.get(BishopHandover, parse_uuid(handover_id))
    if h is None:
        raise not_found("Handover not found.")
    return h


def _involved(user: User) -> bool:
    return is_bishop(user) or has_role(user, "super_admin")


def placement_roles() -> list[Role]:
    """Roles the new Bishop may give the previous Bishop: church-wide, not Bishop/Super Admin."""
    roles = db.session.scalars(select(Role).order_by(Role.is_system.desc(), Role.name))
    return [
        r
        for r in roles
        if r.system_key not in {"bishop", "super_admin"}
        and not (r.permission_keys & RESERVED_GRANT_KEYS)
    ]


@bp.get("")
@authenticated
def list_handovers() -> dict[str, Any]:
    user = current_user()
    if not _involved(user):
        raise forbidden()
    rows = db.session.scalars(
        select(BishopHandover).order_by(BishopHandover.created_at.desc()).limit(10)
    ).all()
    current = next((h for h in rows if h.status in OPEN), None)
    return {
        "current": serialise(current) if current else None,
        "items": [serialise(h) for h in rows],
        "placement_roles": [{"id": str(r.id), "name": r.name} for r in placement_roles()],
    }


@bp.post("")
@authenticated
def start() -> tuple[dict[str, Any], int]:
    actor = current_user()
    if not is_bishop(actor):
        raise forbidden("Only the Bishop can start a handover.")
    body = parse_body(StartBody)
    member = db.session.get(Member, body.to_member_id)
    if member is None or member.deleted_at is not None:
        raise not_found("Member not found.")
    to_user = db.session.scalar(select(User).where(User.member_id == member.id))
    if to_user is None or not to_user.is_active:
        raise ApiError(
            422,
            "login_required",
            "This member has no active login. Ask the Super Admin to invite them first.",
        )
    if to_user.id == actor.id or is_bishop(to_user):
        raise ApiError(422, "validation_error", "Choose someone who is not already the Bishop.")
    if db.session.scalar(select(BishopHandover.id).where(BishopHandover.status.in_(OPEN))):
        raise conflict("A handover is already in progress.")
    h = BishopHandover(from_user_id=actor.id, to_user_id=to_user.id, note=body.note)
    db.session.add(h)
    db.session.flush()
    audit.record(
        "bishop_handover.started", "bishop_handover", h.id, after={"to_user_id": str(to_user.id)}
    )
    notify(
        users_with_role("super_admin"),
        "bishop_handover",
        "Bishop handover needs your confirmation",
        f"{actor.display_name} wants to hand over the Bishop role to {to_user.display_name}.",
        link="/settings",
    )
    db.session.commit()
    return serialise(h), 201


@bp.post("/<handover_id>/cancel")
@authenticated
def cancel(handover_id: str) -> dict[str, Any]:
    actor = current_user()
    h = _get(handover_id)
    if h.from_user_id != actor.id:
        raise forbidden("Only the Bishop who started this handover can cancel it.")
    if h.status != "pending":
        raise conflict("Only a pending handover can be cancelled.")
    h.status, h.decided_by, h.decided_at = "cancelled", actor.id, utcnow()
    audit.record("bishop_handover.cancelled", "bishop_handover", h.id)
    notify(
        users_with_role("super_admin"),
        "bishop_handover",
        "Bishop handover cancelled",
        f"{actor.display_name} cancelled the handover to {h.to_user.display_name}.",
        link="/settings",
    )
    db.session.commit()
    return serialise(h)


def _decide(handover_id: str) -> tuple[User, BishopHandover]:
    actor = current_user()
    if not has_role(actor, "super_admin"):
        raise forbidden("Only a Super Admin can confirm or reject a handover.")
    h = _get(handover_id)
    if actor.id in {h.from_user_id, h.to_user_id}:
        raise forbidden("A second person must confirm: you are part of this handover.")
    if h.status != "pending":
        raise conflict("This handover is no longer pending.")
    return actor, h


@bp.post("/<handover_id>/confirm")
@authenticated
def confirm(handover_id: str) -> dict[str, Any]:
    actor, h = _decide(handover_id)
    body = parse_body(DecideBody)
    if not is_bishop(h.from_user):
        raise conflict("The person who started this is no longer the Bishop.")
    if not h.to_user.is_active:
        raise conflict("The incoming Bishop's login is no longer active.")
    transfer_bishop([h.from_user_id], h.to_user, actor)
    h.status, h.decided_by, h.decided_at = "confirmed", actor.id, utcnow()
    if body.note:
        h.note = f"{h.note}\n{body.note}" if h.note else body.note
    audit.record(
        "bishop_handover.confirmed",
        "bishop_handover",
        h.id,
        after={"from_user_id": str(h.from_user_id), "to_user_id": str(h.to_user_id)},
    )
    announce_sensitive_change(
        actor,
        f"Bishop role handed over from {h.from_user.display_name} to {h.to_user.display_name}",
        bishop_role().permission_keys,
        "user",
        str(h.to_user_id),
    )
    notify(
        {h.from_user_id, h.to_user_id} | users_with_role("super_admin"),
        "bishop_handover",
        "Bishop role handed over",
        f"{h.to_user.display_name} is now the Bishop. "
        f"They will choose {h.from_user.display_name}'s new role.",
        link="/settings",
    )
    db.session.commit()
    return serialise(h)


@bp.post("/<handover_id>/reject")
@authenticated
def reject(handover_id: str) -> dict[str, Any]:
    actor, h = _decide(handover_id)
    body = parse_body(DecideBody)
    h.status, h.decided_by, h.decided_at = "rejected", actor.id, utcnow()
    if body.note:
        h.note = f"{h.note}\n{body.note}" if h.note else body.note
    audit.record("bishop_handover.rejected", "bishop_handover", h.id)
    notify(
        [h.from_user_id],
        "bishop_handover",
        "Bishop handover not confirmed",
        f"{actor.display_name} did not confirm the handover to {h.to_user.display_name}.",
        link="/settings",
    )
    db.session.commit()
    return serialise(h)


@bp.post("/<handover_id>/place-previous")
@authenticated
def place_previous(handover_id: str) -> dict[str, Any]:
    actor = current_user()
    h = _get(handover_id)
    if h.to_user_id != actor.id or not is_bishop(actor):
        raise forbidden("Only the new Bishop can choose the previous Bishop's role.")
    if h.status != "confirmed":
        raise conflict("This handover is not waiting for a role choice.")
    body = parse_body(PlaceBody)
    role: Role | None = None
    if body.role_id is not None:
        role = next((r for r in placement_roles() if r.id == body.role_id), None)
        if role is None:
            raise ApiError(422, "validation_error", "Choose a church-wide role other than Bishop.")
        has = db.session.scalar(
            select(UserRole.id).where(
                UserRole.user_id == h.from_user_id,
                UserRole.role_id == role.id,
                UserRole.scope == "church",
            )
        )
        if has is None:
            db.session.add(
                UserRole(
                    user_id=h.from_user_id, role_id=role.id, scope="church", granted_by=actor.id
                )
            )
        announce_sensitive_change(
            actor,
            f"{role.name} role given to {h.from_user.display_name} after the Bishop handover",
            role.permission_keys,
            "user",
            str(h.from_user_id),
        )
    h.previous_role_id = role.id if role else None
    h.status, h.completed_at = "completed", utcnow()
    audit.record(
        "bishop_handover.completed",
        "bishop_handover",
        h.id,
        after={"previous_role": role.name if role else None},
    )
    notify(
        [h.from_user_id],
        "bishop_handover",
        "Your new role",
        f"{actor.display_name} gave you the {role.name} role."
        if role
        else f"{actor.display_name} completed the handover; you keep your member record.",
        link="/more",
    )
    db.session.commit()
    invalidate_permissions_cache()
    return serialise(h)
