"""Who may change which permissions (ADR-011, ADR-026).

- Non-sensitive permission changes need ``roles.manage``.
- Sensitive permission changes (finance.*, pastoral_notes.*, members.approve_deletion) need the
  actor to already hold that permission at church scope; ``roles.manage`` alone is not enough.
- Nobody can grant a sensitive permission to themselves (directly or via a role they hold).
- Every sensitive change is audited and notifies the Bishop.
"""

import uuid
from collections.abc import Iterable

from sqlalchemy import select

from app.audit import service as audit
from app.authz.catalogue import SENSITIVE_KEYS
from app.authz.core import can, can_church
from app.errors import forbidden
from app.extensions import db
from app.models import Role, User, UserRole
from app.notifications.service import bishop_user_ids, notify


def _require_holder(actor: User, perms: Iterable[str]) -> None:
    missing = sorted(p for p in perms if not can_church(actor, p))
    if missing:
        raise forbidden(
            "Only someone who already holds a sensitive permission can grant or remove it.",
            permissions=missing,
        )


def _actor_holds_role(actor: User, role_id: uuid.UUID) -> bool:
    return (
        db.session.scalar(
            select(UserRole.id).where(UserRole.user_id == actor.id, UserRole.role_id == role_id)
        )
        is not None
    )


def check_role_permission_change(
    actor: User, role: Role | None, added: set[str], removed: set[str]
) -> None:
    changed = added | removed
    if changed - SENSITIVE_KEYS and not can(actor, "roles.manage"):
        raise forbidden()
    sensitive = changed & SENSITIVE_KEYS
    _require_holder(actor, sensitive)
    if role is not None and (added & SENSITIVE_KEYS) and _actor_holds_role(actor, role.id):
        raise forbidden("You cannot grant a sensitive permission to a role you hold yourself.")


def check_role_assignment(actor: User, target: User, role: Role, *, removing: bool) -> None:
    perms = role.permission_keys
    if (perms - SENSITIVE_KEYS or not perms) and not can(actor, "roles.manage"):
        raise forbidden()
    sensitive = perms & SENSITIVE_KEYS
    _require_holder(actor, sensitive)
    if sensitive and not removing and target.id == actor.id:
        raise forbidden("You cannot give yourself a role with sensitive permissions.")


def announce_sensitive_change(
    actor: User | None, summary: str, permissions: Iterable[str], entity: str, entity_id: str
) -> None:
    perms = sorted(set(permissions) & SENSITIVE_KEYS)
    if not perms:
        return
    audit.record(
        "sensitive_permission_changed",
        entity,
        entity_id,
        after={"summary": summary, "permissions": perms},
        actor=actor,
    )
    notify(
        bishop_user_ids(),
        "sensitive_permission_changed",
        "Sensitive permission changed",
        f"{summary} ({', '.join(perms)})"
        + (f" — by {actor.display_name}" if actor is not None else " — by server command"),
        link="/settings",
    )
