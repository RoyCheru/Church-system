from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from flask import Flask
from flask.testing import FlaskClient
from flask_jwt_extended import create_access_token
from sqlalchemy import text

from app import create_app
from app.authz.seed import sync_permissions
from app.config import Settings
from app.extensions import db
from app.models import User

API_DIR = Path(__file__).resolve().parents[1]
APP_ORIGIN = "http://localhost:3000"


def make_settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "app_env": "test",
        "ratelimit_enabled": False,
        "cookie_secure": False,
        "app_origin": APP_ORIGIN,
    }
    base.update(overrides)
    return Settings(**base)


@pytest.fixture(scope="session")
def app() -> Iterator[Flask]:
    """App on the real Postgres test DB, migrated from empty with Alembic."""
    application = create_app(make_settings())
    with application.app_context():
        with db.engine.begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
        cfg = Config(str(API_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(API_DIR / "migrations"))
        cfg.set_main_option("sqlalchemy.url", db.engine.url.render_as_string(hide_password=False))
        command.upgrade(cfg, "head")
        yield application


@pytest.fixture(autouse=True)
def clean_db(app: Flask) -> Iterator[None]:
    sync_permissions()
    yield
    db.session.rollback()
    # DELETE is much faster than TRUNCATE for tiny tables. FK triggers are paused because
    # members <-> users reference each other (test DB user is the container superuser).
    db.session.execute(text("SET session_replication_role = replica"))
    for table in reversed(db.metadata.sorted_tables):
        db.session.execute(table.delete())
    db.session.execute(text("SET session_replication_role = DEFAULT"))
    db.session.commit()
    db.session.remove()


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


Headers = dict[str, str]


@pytest.fixture
def auth() -> Callable[[User], Headers]:
    def _auth(user: User) -> Headers:
        return {"Authorization": f"Bearer {create_access_token(identity=str(user.id))}"}

    return _auth
