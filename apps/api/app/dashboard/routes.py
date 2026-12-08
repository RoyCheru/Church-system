"""``GET /api/v1/dashboard``: only the widgets the user may see (brief §6.7, ADR-042)."""

from typing import Any

from flask import Blueprint, request

from app.authz.core import can, can_church
from app.common.http import current_user, parse_uuid, require
from app.dashboard import widgets as w
from app.errors import not_found
from app.extensions import db
from app.models import Department

bp = Blueprint("dashboard", __name__, url_prefix="/api/v1")


@bp.get("/dashboard")
@require("dashboard.church", "dashboard.department")
def dashboard() -> dict[str, Any]:
    user = current_user()
    church = can_church(user, "dashboard.church")
    options = w.dashboard_departments(user)
    department: Department | None = None
    raw = request.args.get("department_id")
    if raw:
        d = db.session.get(Department, parse_uuid(raw))
        if d is None or d.deleted_at is not None or not can(user, "dashboard.department", d.id):
            raise not_found("Department not found.")
        department = d
    elif not church:
        department = options[0] if options else None
        if department is None:
            raise not_found("You do not lead a department yet.")
    ctx = w.Context(
        user=user,
        scope=w.DEPT_SCOPE if department else w.CHURCH_SCOPE,
        department=department,
    )
    switcher = ([{"id": None, "name": "Whole church"}] if church else []) + [
        {"id": str(d.id), "name": d.name} for d in options
    ]
    if department is not None and all(o["id"] != str(department.id) for o in switcher):
        switcher.append({"id": str(department.id), "name": department.name})
    return {
        "scope": ctx.scope,
        "viewing": {"id": str(department.id), "name": department.name} if department else None,
        "switcher": switcher if len(switcher) > 1 else [],
        "month": ctx.month.isoformat(),
        "widgets": w.build(ctx),
    }
