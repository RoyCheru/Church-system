from collections.abc import Callable

import pytest
from flask.testing import FlaskClient
from sqlalchemy import func, select

from app import create_app
from app.auth.sessions import COOKIE_NAME, COOKIE_PATH
from app.extensions import db
from app.models import AuditLog, AuthSession, User
from tests.conftest import APP_ORIGIN, Headers, make_settings
from tests.factories import PASSWORD, make_user

CSRF = {"X-Requested-With": "bhma", "Origin": APP_ORIGIN}


def login(client: FlaskClient, identifier: str, password: str = PASSWORD):  # type: ignore[no-untyped-def]
    return client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password})


def refresh_cookie(client: FlaskClient) -> str | None:
    c = client.get_cookie(COOKIE_NAME, path=COOKIE_PATH)
    return c.value if c else None


def test_login_with_email_returns_token_me_and_refresh_cookie(client: FlaskClient) -> None:
    user = make_user("secretary", email="Ruth@Example.test")
    res = login(client, "ruth@example.test")
    assert res.status_code == 200
    body = res.get_json()
    assert body["access_token"]
    assert body["expires_in"] == 15 * 60
    assert body["user"]["id"] == str(user.id)
    assert body["permissions"]["members.edit"] == "church"
    assert body["home"] == "/dashboard"
    set_cookie = res.headers["Set-Cookie"]
    assert f"{COOKIE_NAME}=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert f"Path={COOKIE_PATH}" in set_cookie
    assert "SameSite=Lax" in set_cookie
    assert "Domain=" not in set_cookie  # host-only


def test_login_with_any_phone_format(client: FlaskClient) -> None:
    make_user("gate_usher", phone="+254711222333")
    for ident in ["0711222333", "+254711222333", "254 711 222 333", "711222333"]:
        assert login(client, ident).status_code == 200, ident


def test_usher_home_is_gate(client: FlaskClient) -> None:
    make_user("gate_usher", email="usher@example.test")
    assert login(client, "usher@example.test").get_json()["home"] == "/gate"


def test_wrong_password_and_unknown_user_look_the_same(client: FlaskClient) -> None:
    make_user("secretary", email="a@example.test")
    wrong = login(client, "a@example.test", "nope")
    unknown = login(client, "nobody@example.test")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.get_json()["error"]["code"] == unknown.get_json()["error"]["code"]


def test_deactivated_user_cannot_log_in(client: FlaskClient) -> None:
    make_user("secretary", email="gone@example.test", is_active=False)
    res = login(client, "gone@example.test")
    assert res.status_code == 401
    assert res.get_json()["error"]["code"] == "account_inactive"


def test_secure_cookie_flag_in_production_like_settings() -> None:
    app = create_app(make_settings(cookie_secure=True))
    with app.app_context():
        make_user("secretary", email="s@example.test")
        res = app.test_client().post(
            "/api/v1/auth/login", json={"identifier": "s@example.test", "password": PASSWORD}
        )
        assert "Secure" in res.headers["Set-Cookie"]


def test_refresh_rotates_token(client: FlaskClient) -> None:
    make_user("secretary", email="r@example.test")
    login(client, "r@example.test")
    first = refresh_cookie(client)
    res = client.post("/api/v1/auth/refresh", headers=CSRF)
    assert res.status_code == 200
    assert res.get_json()["access_token"]
    second = refresh_cookie(client)
    assert second and second != first


def test_reusing_a_rotated_refresh_token_revokes_the_family(client: FlaskClient) -> None:
    make_user("secretary", email="r@example.test")
    login(client, "r@example.test")
    stolen = refresh_cookie(client)
    assert client.post("/api/v1/auth/refresh", headers=CSRF).status_code == 200
    # attacker replays the old token
    client.set_cookie(COOKIE_NAME, stolen or "", path=COOKIE_PATH)
    assert client.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401
    # and the legitimate newer token is dead too
    live = db.session.scalar(
        select(func.count()).select_from(AuthSession).where(AuthSession.revoked_at.is_(None))
    )
    assert live == 0


def test_refresh_requires_csrf_header_and_origin(client: FlaskClient) -> None:
    make_user("secretary", email="r@example.test")
    login(client, "r@example.test")
    no_header = client.post("/api/v1/auth/refresh", headers={"Origin": APP_ORIGIN})
    bad_origin = client.post(
        "/api/v1/auth/refresh", headers={"X-Requested-With": "bhma", "Origin": "https://evil.test"}
    )
    no_origin = client.post("/api/v1/auth/refresh", headers={"X-Requested-With": "bhma"})
    for res in (no_header, bad_origin, no_origin):
        assert res.status_code == 403
        assert res.get_json()["error"]["code"] == "csrf_failed"


def test_refresh_without_cookie_is_401(client: FlaskClient) -> None:
    assert client.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401


def test_logout_revokes_session_and_clears_cookie(client: FlaskClient) -> None:
    make_user("secretary", email="r@example.test")
    login(client, "r@example.test")
    token = refresh_cookie(client)
    res = client.delete("/api/v1/auth/refresh", headers=CSRF)
    assert res.status_code == 204
    assert refresh_cookie(client) is None
    client.set_cookie(COOKIE_NAME, token or "", path=COOKIE_PATH)
    assert client.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401


def test_refresh_fails_after_deactivation(client: FlaskClient) -> None:
    user = make_user("secretary", email="r@example.test")
    login(client, "r@example.test")
    user.is_active = False
    db.session.commit()
    assert client.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401


def test_me_requires_token(client: FlaskClient) -> None:
    res = client.get("/api/v1/auth/me")
    assert res.status_code == 401
    assert res.get_json()["error"]["code"] == "unauthorized"


def test_deactivated_user_token_is_rejected(
    client: FlaskClient, auth: Callable[[User], Headers]
) -> None:
    user = make_user("secretary")
    headers = auth(user)
    user.is_active = False
    db.session.commit()
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_must_change_password_blocks_everything_but_me_and_change(
    client: FlaskClient, auth: Callable[[User], Headers]
) -> None:
    user = make_user("super_admin", must_change_password=True, with_member=False)
    h = auth(user)
    assert client.get("/api/v1/auth/me", headers=h).status_code == 200
    blocked = client.get("/api/v1/users", headers=h)
    assert blocked.status_code == 403
    assert blocked.get_json()["error"]["code"] == "password_change_required"
    res = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "A-new-password-9"},
        headers=h,
    )
    assert res.status_code == 200
    assert res.get_json()["user"]["must_change_password"] is False
    assert client.get("/api/v1/users", headers=h).status_code == 200


def test_change_password_validates_current_and_length(
    client: FlaskClient, auth: Callable[[User], Headers]
) -> None:
    h = auth(make_user("secretary"))
    wrong = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "x", "new_password": "Long-enough-1"},
        headers=h,
    )
    assert wrong.status_code == 422
    short = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "short"},
        headers=h,
    )
    assert short.status_code == 422
    assert "new_password" in short.get_json()["error"]["details"]["fields"]


def test_login_is_audited(client: FlaskClient) -> None:
    user = make_user("secretary", email="r@example.test")
    login(client, "r@example.test")
    assert db.session.scalar(
        select(AuditLog.id).where(AuditLog.action == "auth.login", AuditLog.actor_id == user.id)
    )


def test_login_rate_limited() -> None:
    app = create_app(make_settings(ratelimit_enabled=True, login_rate_limit="3 per minute"))
    with app.app_context():
        c = app.test_client()
        codes = [
            c.post(
                "/api/v1/auth/login", json={"identifier": "x@y.test", "password": "p"}
            ).status_code
            for _ in range(4)
        ]
        assert codes[:3] == [401, 401, 401]
        assert codes[3] == 429


@pytest.mark.parametrize(
    ("role_key", "home"),
    [
        ("bishop", "/dashboard"),
        ("secretary", "/dashboard"),
        ("gate_usher", "/gate"),
        ("treasurer", "/finance"),
        ("super_admin", "/settings"),
    ],
)
def test_home_route_per_role(
    role_key: str, home: str, client: FlaskClient, auth: Callable[[User], Headers]
) -> None:
    user = make_user(role_key)
    assert client.get("/api/v1/auth/me", headers=auth(user)).get_json()["home"] == home
