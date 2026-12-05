"""The Bishop role: handover and the "always an active Bishop" invariant (ADR-031)."""

import uuid
from collections.abc import Iterable

from sqlalchemy import delete, select

from app.authz.core import invalidate_permissions_cache
from app.errors import ApiError, conflict
from app.extensions import db
from app.models import Role, User, UserRole
from app.notifications.service import bishop_user_ids


def bishop_role() -> Role:
    role = db.session.scalar(select(Role).where(Role.system_key == "bishop"))
    if role is None:
        raise ApiError(500, "internal_error", "The Bishop role is missing; run sync-permissions.")
    return role


def is_bishop(user: User) -> bool:
    return user.is_active and user.id in bishop_user_ids()


def ensure_bishop_remains(losing: Iterable[uuid.UUID]) -> None:
    """Refuse a change that would leave no active Bishop."""
    current = bishop_user_ids()
    leaving = set(losing) & current
    if leaving and not current - leaving:
        raise conflict(
            "There must always be an active Bishop. Use Hand over Bishop role instead.",
        )


def transfer_bishop(from_user_ids: Iterable[uuid.UUID], to_user: User, actor: User | None) -> None:
    """Move the Bishop role in the current transaction (caller audits and commits)."""
    role = bishop_role()
    db.session.execute(
        delete(UserRole).where(
            UserRole.role_id == role.id,
            UserRole.user_id.in_(list(from_user_ids)),
            UserRole.user_id != to_user.id,
        )
    )
    has = db.session.scalar(
        select(UserRole.id).where(UserRole.role_id == role.id, UserRole.user_id == to_user.id)
    )
    if has is None:
        db.session.add(
            UserRole(
                user_id=to_user.id,
                role_id=role.id,
                scope="church",
                granted_by=actor.id if actor else None,
            )
        )
    db.session.flush()
    db.session.expire_all()
    invalidate_permissions_cache()
