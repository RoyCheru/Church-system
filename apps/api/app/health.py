"""Liveness/readiness endpoint. Also pinged by the Sunday keep-warm cron (Phase 4)."""

from flask import Blueprint, jsonify
from flask.typing import ResponseReturnValue
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db

bp = Blueprint("health", __name__)


@bp.get("/health")
def health() -> ResponseReturnValue:
    try:
        db.session.execute(text("SELECT 1"))
        db_status = "ok"
    except SQLAlchemyError:
        db_status = "unavailable"
    status = 200 if db_status == "ok" else 503
    return jsonify({"status": "ok" if status == 200 else "degraded", "db": db_status}), status
