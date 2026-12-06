"""POST /internal/cron/tick, called every 10-15 minutes by the external cron (ADR-006)."""

import hmac

from flask import Blueprint, current_app, jsonify, request
from flask.typing import ResponseReturnValue

from app.config import Settings
from app.errors import not_found
from app.extensions import limiter
from app.jobs.runner import tick

bp = Blueprint("cron", __name__, url_prefix="/internal/cron")


@bp.post("/tick")
@limiter.exempt
def cron_tick() -> ResponseReturnValue:
    settings: Settings = current_app.extensions["settings"]
    expected = settings.cron_secret
    given = request.headers.get("X-Cron-Secret", "")
    # Unset or wrong secret: the route doesn't exist as far as callers can tell.
    if not expected or not hmac.compare_digest(given, expected):
        raise not_found()
    return jsonify(tick(settings.cron_time_budget_seconds))
