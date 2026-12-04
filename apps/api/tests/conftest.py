from collections.abc import Iterator

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import Settings


@pytest.fixture(scope="session")
def app() -> Iterator[Flask]:
    """App bound to the real Postgres test database (TEST_DATABASE_URL)."""
    application = create_app(Settings(app_env="test"))
    with application.app_context():
        yield application


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()
