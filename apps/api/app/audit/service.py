"""Audit trail. Written in the same transaction as the change it records."""

import uuid
from typing import Any

from flask import g, has_request_context, request

from app.extensions import db
from app.models import AuditLog, User


def record(
    action: str,
    entity: str,
    entity_id: uuid.UUID | str | None = None,
    *,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    actor: User | None = None,
) -> AuditLog:
    if actor is None and has_request_context():
        actor = g.get("current_user")
    entry = AuditLog(
        actor_id=actor.id if actor else None,
        action=action,
        entity=entity,
        entity_id=str(entity_id) if entity_id is not None else None,
        before=before,
        after=after,
        ip=request.remote_addr if has_request_context() else None,
        request_id=g.get("request_id") if has_request_context() else None,
    )
    db.session.add(entry)
    return entry
