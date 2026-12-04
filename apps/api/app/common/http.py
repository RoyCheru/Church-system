"""Request helpers: body parsing, pagination, current user and permission decorators."""

import uuid
from collections.abc import Callable
from functools import wraps
from typing import Any

from flask import g, request
from flask_jwt_extended import get_jwt_identity, verify_jwt_in_request
from pydantic import BaseModel
from sqlalchemy import Select, func, select

from app.authz.core import can
from app.errors import ApiError, forbidden
from app.extensions import db
from app.models import User

_ALLOWED_BEFORE_PASSWORD_CHANGE = {"auth.me", "auth.change_password"}


def parse_body[M: BaseModel](model: type[M]) -> M:
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    return model.model_validate(data)


def parse_uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise ApiError(404, "not_found", "Not found.") from exc


def current_user() -> User:
    user: User | None = g.get("current_user")
    if user is None:
        raise ApiError(401, "unauthorized", "Please log in.")
    return user


def load_current_user() -> User:
    """Verify the access token and load an active user (401 otherwise)."""
    verify_jwt_in_request()
    identity = get_jwt_identity()
    user = db.session.get(User, uuid.UUID(str(identity)))
    if user is None or not user.is_active:
        raise ApiError(401, "unauthorized", "Your account is not active.")
    if user.must_change_password and request.endpoint not in _ALLOWED_BEFORE_PASSWORD_CHANGE:
        raise ApiError(403, "password_change_required", "Please choose a new password first.")
    g.current_user = user
    return user


def authenticated[**P, R](fn: Callable[P, R]) -> Callable[P, R]:
    @wraps(fn)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        load_current_user()
        return fn(*args, **kwargs)

    return wrapper


def require[**P, R](*perms: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Authenticated + holds at least one of ``perms`` (in any scope).

    Department-specific checks happen in the service with ``can(user, perm, department_id)``.
    """

    def decorator(fn: Callable[P, R]) -> Callable[P, R]:
        @wraps(fn)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            user = load_current_user()
            if not any(can(user, p) for p in perms):
                raise forbidden()
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def paginate(stmt: Select[Any]) -> tuple[list[Any], dict[str, int]]:
    try:
        page = max(1, int(request.args.get("page", 1)))
        page_size = min(100, max(1, int(request.args.get("page_size", 25))))
    except ValueError as exc:
        raise ApiError(422, "validation_error", "page and page_size must be numbers.") from exc
    total = db.session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    items = list(db.session.scalars(stmt.limit(page_size).offset((page - 1) * page_size)))
    return items, {"page": page, "page_size": page_size, "total": int(total or 0)}
