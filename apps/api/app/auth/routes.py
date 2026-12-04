from typing import Any

from flask import Blueprint, Response, current_app, jsonify, make_response, request
from flask_jwt_extended import create_access_token
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.audit import service as audit
from app.auth import sessions
from app.auth.me import me_payload
from app.auth.passwords import hash_password, verify_password
from app.common.http import authenticated, current_user, parse_body
from app.common.phone import normalise_phone
from app.common.time import utcnow
from app.config import Settings
from app.errors import ApiError
from app.extensions import db, limiter
from app.models import User

bp = Blueprint("auth", __name__, url_prefix="/api/v1/auth")


class LoginBody(BaseModel):
    identifier: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class ChangePasswordBody(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)


def _settings() -> Settings:
    s: Settings = current_app.extensions["settings"]
    return s


def _login_limit() -> str:
    return _settings().login_rate_limit


def find_user_by_identifier(identifier: str) -> User | None:
    ident = identifier.strip()
    if "@" in ident:
        return db.session.scalar(select(User).where(User.email == ident.lower()))
    phone = normalise_phone(ident)
    if phone is None:
        return None
    return db.session.scalar(select(User).where(User.phone == phone))


def _token_response(user: User, refresh_raw: str, body: dict[str, Any]) -> Response:
    s = _settings()
    body = {
        "access_token": create_access_token(identity=str(user.id)),
        "expires_in": s.access_token_minutes * 60,
        **body,
    }
    resp = make_response(jsonify(body))
    resp.set_cookie(
        sessions.COOKIE_NAME,
        refresh_raw,
        max_age=s.refresh_token_days * 86400,
        path=sessions.COOKIE_PATH,
        domain=s.cookie_domain or None,
        secure=s.cookie_secure,
        httponly=True,
        samesite="Lax",
    )
    return resp


def _clear_cookie(resp: Response) -> Response:
    s = _settings()
    resp.delete_cookie(
        sessions.COOKIE_NAME,
        path=sessions.COOKIE_PATH,
        domain=s.cookie_domain or None,
        secure=s.cookie_secure,
        httponly=True,
        samesite="Lax",
    )
    return resp


@bp.post("/login")
@limiter.limit(_login_limit)
def login() -> Response:
    body = parse_body(LoginBody)
    user = find_user_by_identifier(body.identifier)
    ok = verify_password(user.password_hash if user else None, body.password)
    if user is None or not ok:
        raise ApiError(401, "invalid_credentials", "Wrong phone/email or password.")
    if not user.is_active:
        raise ApiError(401, "account_inactive", "This account has been deactivated.")
    user.last_login_at = utcnow()
    raw = sessions.issue(user)
    audit.record("auth.login", "user", user.id, actor=user)
    db.session.commit()
    return _token_response(user, raw, me_payload(user))


@bp.post("/refresh")
def refresh() -> Response:
    sessions.check_csrf()
    user, raw = sessions.rotate(request.cookies.get(sessions.COOKIE_NAME))
    db.session.commit()
    return _token_response(user, raw, {})


@bp.delete("/refresh")
def logout() -> Response:
    """Logout lives on the refresh path because the cookie is path-limited to it (ADR-005)."""
    sessions.check_csrf()
    sessions.revoke_token(request.cookies.get(sessions.COOKIE_NAME))
    db.session.commit()
    return _clear_cookie(make_response("", 204))


@bp.get("/me")
@authenticated
def me() -> dict[str, Any]:
    return me_payload(current_user())


@bp.post("/change-password")
@authenticated
def change_password() -> Response:
    user = current_user()
    body = parse_body(ChangePasswordBody)
    if not verify_password(user.password_hash, body.current_password):
        raise ApiError(
            422,
            "validation_error",
            "Current password is wrong.",
            {"fields": {"current_password": "Current password is wrong."}},
        )
    if body.new_password == body.current_password:
        raise ApiError(
            422,
            "validation_error",
            "Choose a different password.",
            {"fields": {"new_password": "Must differ from the current password."}},
        )
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    sessions.revoke_all(user.id)
    raw = sessions.issue(user)
    audit.record("auth.password_changed", "user", user.id)
    db.session.commit()
    return _token_response(user, raw, me_payload(user))
