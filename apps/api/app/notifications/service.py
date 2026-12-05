"""In-app notifications."""

import uuid
from collections.abc import Iterable

from sqlalchemy import select

from app.extensions import db
from app.models import Notification, Role, RolePermission, User, UserRole


def notify(
    user_ids: Iterable[uuid.UUID],
    kind: str,
    title: str,
    body: str | None = None,
    link: str | None = None,
) -> None:
    for uid in set(user_ids):
        db.session.add(Notification(user_id=uid, kind=kind, title=title, body=body, link=link))


def users_with_role(system_key: str) -> set[uuid.UUID]:
    """Active users holding a system role (any scope)."""
    rows = db.session.scalars(
        select(User.id)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(Role.system_key == system_key, User.is_active.is_(True))
    )
    return set(rows)


def bishop_user_ids() -> set[uuid.UUID]:
    return users_with_role("bishop")


def church_scope_user_ids() -> set[uuid.UUID]:
    """Active users with at least one church-wide role."""
    rows = db.session.scalars(
        select(User.id)
        .join(UserRole, UserRole.user_id == User.id)
        .where(UserRole.scope == "church", User.is_active.is_(True))
    )
    return set(rows)


def church_holders(permission: str) -> set[uuid.UUID]:
    """Active users holding ``permission`` at church scope."""
    rows = db.session.scalars(
        select(User.id)
        .join(UserRole, UserRole.user_id == User.id)
        .join(RolePermission, RolePermission.role_id == UserRole.role_id)
        .where(
            UserRole.scope == "church",
            RolePermission.permission_key == permission,
            User.is_active.is_(True),
        )
    )
    return set(rows)
