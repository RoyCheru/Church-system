from typing import Any

from flask import Blueprint
from sqlalchemy import func, select, update

from app.common.http import authenticated, current_user, paginate, parse_uuid
from app.common.time import utcnow
from app.errors import not_found
from app.extensions import db
from app.models import Notification

bp = Blueprint("notifications", __name__, url_prefix="/api/v1/notifications")


def _serialise(n: Notification) -> dict[str, Any]:
    return {
        "id": str(n.id),
        "kind": n.kind,
        "title": n.title,
        "body": n.body,
        "link": n.link,
        "read_at": n.read_at.isoformat() if n.read_at else None,
        "created_at": n.created_at.isoformat(),
    }


@bp.get("")
@authenticated
def list_notifications() -> dict[str, Any]:
    user = current_user()
    stmt = (
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc())
    )
    items, meta = paginate(stmt)
    unread = db.session.scalar(
        select(func.count()).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    )
    return {"items": [_serialise(n) for n in items], "unread_count": int(unread or 0), **meta}


@bp.post("/<notification_id>/read")
@authenticated
def mark_read(notification_id: str) -> dict[str, Any]:
    user = current_user()
    n = db.session.get(Notification, parse_uuid(notification_id))
    if n is None or n.user_id != user.id:
        raise not_found()
    if n.read_at is None:
        n.read_at = utcnow()
        db.session.commit()
    return _serialise(n)


@bp.post("/read-all")
@authenticated
def mark_all_read() -> dict[str, Any]:
    user = current_user()
    result = db.session.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=utcnow())
    )
    db.session.commit()
    return {"updated": result.rowcount}  # type: ignore[attr-defined]
