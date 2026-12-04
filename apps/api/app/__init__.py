"""Flask application factory."""

from flask import Flask

from app.config import Settings, get_settings
from app.errors import register_error_handlers
from app.extensions import db
from app.logging import configure_logging


def create_app(settings: Settings | None = None) -> Flask:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=settings.secret_key,
        SQLALCHEMY_DATABASE_URI=settings.effective_database_url,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        TESTING=settings.app_env == "test",
    )
    app.json.sort_keys = False  # type: ignore[attr-defined]
    app.extensions["settings"] = settings

    db.init_app(app)
    register_error_handlers(app)

    from app.health import bp as health_bp

    app.register_blueprint(health_bp)
    # Feature blueprints mount under /api/v1 from Phase 1 onward.

    return app
