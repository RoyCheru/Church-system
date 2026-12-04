"""Refresh-token sessions with rotation and reuse detection (ADR-005)."""

import hashlib
import secrets
import uuid
from datetime import timedelta

from flask import current_app, request
from sqlalchemy import select, update

from app.common.time import utcnow
from app.config import Settings
from app.errors import ApiError
from app.extensions import db
from app.models import AuthSession, User

COOKIE_NAME = "bhma_refresh"
COOKIE_PATH = "/api/v1/auth/refresh"
CSRF_HEADER = "X-Requested-With"
CSRF_VALUE = "bhma"


def _settings() -> Settings:
    s: Settings = current_app.extensions["settings"]
    return s


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def issue(user: User, family_id: uuid.UUID | None = None) -> str:
    raw = secrets.token_urlsafe(48)
    db.session.add(
        AuthSession(
            user_id=user.id,
            token_hash=_hash(raw),
            family_id=family_id or uuid.uuid4(),
            expires_at=utcnow() + timedelta(days=_settings().refresh_token_days),
            user_agent=(request.headers.get("User-Agent") or "")[:300],
            ip=request.remote_addr,
        )
    )
    return raw


def _unauthorised(message: str = "Your session has ended. Please log in again.") -> ApiError:
    return ApiError(401, "unauthorized", message)


def revoke_family(family_id: uuid.UUID) -> None:
    db.session.execute(
        update(AuthSession)
        .where(AuthSession.family_id == family_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def revoke_all(user_id: uuid.UUID) -> None:
    db.session.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def rotate(raw: str | None) -> tuple[User, str]:
    if not raw:
        raise _unauthorised()
    session = db.session.scalar(
        select(AuthSession).where(AuthSession.token_hash == _hash(raw)).with_for_update()
    )
    if session is None or session.revoked_at is not None:
        raise _unauthorised()
    if session.rotated_at is not None:
        # A rotated token was presented again: assume theft, end the whole family.
        revoke_family(session.family_id)
        db.session.commit()
        raise _unauthorised()
    if session.expires_at <= utcnow():
        raise _unauthorised()
    user = db.session.get(User, session.user_id)
    if user is None or not user.is_active:
        raise _unauthorised("Your account is not active.")
    session.rotated_at = utcnow()
    new_raw = issue(user, family_id=session.family_id)
    return user, new_raw


def revoke_token(raw: str | None) -> None:
    if not raw:
        return
    session = db.session.scalar(select(AuthSession).where(AuthSession.token_hash == _hash(raw)))
    if session is not None:
        revoke_family(session.family_id)


def check_csrf() -> None:
    """Refresh/logout: custom header + Origin must equal APP_ORIGIN (ADR-005)."""
    if request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        raise ApiError(403, "csrf_failed", "Missing request header.")
    origin = request.headers.get("Origin")
    if origin is None or origin.rstrip("/") != _settings().app_origin.rstrip("/"):
        raise ApiError(403, "csrf_failed", "Request origin not allowed.")
