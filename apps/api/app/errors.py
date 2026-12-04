"""Consistent error shape for every API error: ``{"error": {"code", "message", "details"}}``."""

from typing import Any

from flask import Flask, jsonify
from flask.typing import ResponseReturnValue
from pydantic import ValidationError
from werkzeug.exceptions import HTTPException


class ApiError(Exception):
    """Raise from any endpoint to return a structured error."""

    def __init__(
        self, status: int, code: str, message: str, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}


def forbidden(message: str = "You do not have permission to do this.", **details: Any) -> ApiError:
    return ApiError(403, "forbidden", message, details)


def not_found(message: str = "Not found.") -> ApiError:
    return ApiError(404, "not_found", message)


def conflict(message: str, **details: Any) -> ApiError:
    return ApiError(409, "conflict", message, details)


def error_body(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details or {}}}


def validation_details(err: ValidationError) -> dict[str, Any]:
    fields: dict[str, str] = {}
    for e in err.errors():
        loc = ".".join(str(p) for p in e["loc"]) or "_body"
        fields.setdefault(loc, e["msg"])
    return {"fields": fields}


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(ApiError)
    def handle_api_error(err: ApiError) -> ResponseReturnValue:
        return jsonify(error_body(err.code, err.message, err.details)), err.status

    @app.errorhandler(ValidationError)
    def handle_validation(err: ValidationError) -> ResponseReturnValue:
        body = error_body("validation_error", "Some fields are invalid.", validation_details(err))
        return jsonify(body), 422

    @app.errorhandler(HTTPException)
    def handle_http_error(err: HTTPException) -> ResponseReturnValue:
        code = (err.name or "error").lower().replace(" ", "_")
        if err.code == 429:
            code = "rate_limited"
        return jsonify(error_body(code, err.description or err.name)), err.code or 500

    @app.errorhandler(Exception)
    def handle_unexpected(err: Exception) -> ResponseReturnValue:
        app.logger.exception("unhandled_error")
        return jsonify(error_body("internal_error", "Something went wrong.")), 500
