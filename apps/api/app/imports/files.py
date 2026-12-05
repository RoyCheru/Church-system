"""Signed file URLs for mock storage (development only; Supabase serves its own)."""

from flask import Blueprint, Response, current_app, request

from app.errors import not_found
from app.providers import storage
from app.providers.storage import MockStorage, StorageError

bp = Blueprint("files", __name__, url_prefix="/api/v1/files")


@bp.get("/<path:key>")
def serve(key: str) -> Response:
    s = storage()
    if not isinstance(s, MockStorage):
        raise not_found()
    try:
        expires = int(request.args.get("expires", "0"))
    except ValueError as exc:
        raise not_found() from exc
    if not s.verify(key, expires, request.args.get("sig", "")):
        raise not_found("This link has expired.")
    try:
        data = s.get(key)
    except StorageError as exc:
        raise not_found() from exc
    mimetype = (
        "image/png"
        if key.endswith(".png")
        else "image/webp"
        if key.endswith(".webp")
        else "image/jpeg"
    )
    resp = current_app.response_class(data, mimetype=mimetype)
    resp.headers["Cache-Control"] = "private, max-age=300"
    return resp
