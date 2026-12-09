"""Flask application factory."""

import uuid
from datetime import timedelta
from typing import Any

from flask import Flask, Response, g, jsonify, request

from app.config import Settings, get_settings
from app.errors import error_body, register_error_handlers
from app.extensions import cors, db, jwt, limiter
from app.logging import configure_logging
from app.providers import init_providers


def _register_jwt_handlers() -> None:
    @jwt.expired_token_loader
    def expired(_h: dict[str, Any], _p: dict[str, Any]) -> tuple[Response, int]:
        return jsonify(error_body("token_expired", "Your session expired.")), 401

    @jwt.invalid_token_loader
    def invalid(reason: str) -> tuple[Response, int]:
        return jsonify(error_body("unauthorized", "Invalid token.")), 401

    @jwt.unauthorized_loader
    def missing(reason: str) -> tuple[Response, int]:
        return jsonify(error_body("unauthorized", "Please log in.")), 401


def create_app(settings: Settings | None = None) -> Flask:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=settings.secret_key,
        SQLALCHEMY_DATABASE_URI=settings.effective_database_url,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        TESTING=settings.app_env == "test",
        JWT_SECRET_KEY=settings.jwt_secret_key,
        JWT_ACCESS_TOKEN_EXPIRES=timedelta(minutes=settings.access_token_minutes),
        JWT_TOKEN_LOCATION=["headers"],
        RATELIMIT_ENABLED=settings.ratelimit_enabled,
        RATELIMIT_HEADERS_ENABLED=True,
        MAX_CONTENT_LENGTH=64 * 1024 * 1024,  # whole request; per-file limits in app/imports
    )
    app.json.sort_keys = False  # type: ignore[attr-defined]
    app.extensions["settings"] = settings

    db.init_app(app)
    jwt.init_app(app)
    limiter.init_app(app)
    cors.init_app(
        app,
        resources={r"/api/*": {"origins": [settings.app_origin]}},
        supports_credentials=True,
        allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
        methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        expose_headers=["Content-Disposition", "X-Request-ID"],
        max_age=600,
    )
    register_error_handlers(app)
    init_providers(app, settings)
    _register_jwt_handlers()

    @app.before_request
    def assign_request_id() -> None:
        g.request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex

    @app.after_request
    def security_headers(resp: Response) -> Response:
        resp.headers["X-Request-Id"] = g.get("request_id", "")
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("Cache-Control", "no-store")
        if settings.app_env == "production":
            resp.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return resp

    from app.attendance.routes import bp as attendance_bp
    from app.audit.routes import bp as audit_bp
    from app.auth.routes import bp as auth_bp
    from app.bishop.routes import bp as bishop_bp
    from app.church.routes import bp as settings_bp
    from app.dashboard.routes import bp as dashboard_bp
    from app.departments.routes import bp as departments_bp
    from app.events.routes import bp as events_bp
    from app.finance.routes import bp as finance_bp
    from app.followups.routes import bp as followups_bp
    from app.forms.routes import bp as forms_bp
    from app.forms.routes import public_bp as public_forms_bp
    from app.health import bp as health_bp
    from app.households.routes import bp as households_bp
    from app.imports.files import bp as files_bp
    from app.imports.routes import bp as imports_bp
    from app.jobs.routes import bp as cron_bp
    from app.meetings.routes import bp as meetings_bp
    from app.members.deletion import bp as deletion_bp
    from app.members.routes import bp as members_bp
    from app.messaging.routes import bp as messaging_bp
    from app.notifications.routes import bp as notifications_bp
    from app.reports.routes import bp as reports_bp
    from app.roles.routes import bp as roles_bp
    from app.users.routes import bp as users_bp

    for bp in (
        health_bp,
        auth_bp,
        users_bp,
        roles_bp,
        settings_bp,
        notifications_bp,
        audit_bp,
        bishop_bp,
        members_bp,
        deletion_bp,
        households_bp,
        departments_bp,
        imports_bp,
        files_bp,
        attendance_bp,
        meetings_bp,
        dashboard_bp,
        events_bp,
        followups_bp,
        messaging_bp,
        finance_bp,
        forms_bp,
        public_forms_bp,
        reports_bp,
        cron_bp,
    ):
        app.register_blueprint(bp)

    from app.cli import register_cli

    register_cli(app)
    return app
