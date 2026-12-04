from typing import Any

from flask import Blueprint, request
from sqlalchemy import select

from app.common.http import paginate, require
from app.models import AuditLog

bp = Blueprint("audit", __name__, url_prefix="/api/v1/audit-logs")


@bp.get("")
@require("audit.view")
def list_audit_logs() -> dict[str, Any]:
    stmt = select(AuditLog).order_by(AuditLog.at.desc())
    if entity := request.args.get("entity"):
        stmt = stmt.where(AuditLog.entity == entity)
    if entity_id := request.args.get("entity_id"):
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if action := request.args.get("action"):
        stmt = stmt.where(AuditLog.action == action)
    items, meta = paginate(stmt)
    return {
        "items": [
            {
                "id": str(a.id),
                "actor_id": str(a.actor_id) if a.actor_id else None,
                "action": a.action,
                "entity": a.entity,
                "entity_id": a.entity_id,
                "before": a.before,
                "after": a.after,
                "ip": a.ip,
                "at": a.at.isoformat(),
            }
            for a in items
        ],
        **meta,
    }
