from typing import Any

from flask import Blueprint, request
from sqlalchemy import select

from app.authz.core import can_church
from app.common.http import current_user, paginate, require
from app.finance.service import finance_audit
from app.models import AuditLog

bp = Blueprint("audit", __name__, url_prefix="/api/v1/audit-logs")


@bp.get("")
@require("audit.view")
def list_audit_logs() -> dict[str, Any]:
    stmt = select(AuditLog).order_by(AuditLog.at.desc())
    if not can_church(current_user(), "finance.view_totals"):
        stmt = stmt.where(~finance_audit())  # ADR-048: no amounts for the Super Admin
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
