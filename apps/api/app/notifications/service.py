"""In-app notifications."""

import uuid
from collections.abc import Iterable

from sqlalchemy import select

from app.extensions import db
from app.models import Notification, Role, User, UserRole


def notify(
    user_ids: Iterable[uuid.UUID],
    kind: str,
    title: str,
    body: str | None = None,
    link: str | None = None,
) -> None:
    for uid in set(user_ids):
        db.session.add(Notification(user_id=uid, kind=kind, title=title, body=body, link=link))


def bishop_user_ids() -> set[uuid.UUID]:
    rows = db.session.scalars(
        select(User.id)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(Role.system_key == "bishop", User.is_active.is_(True))
    )
    return set(rows)
