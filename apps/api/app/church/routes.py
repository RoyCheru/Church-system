"""Church settings (profile and service times in Phase 1; rules arrive with their features)."""

import re
from typing import Any, Literal

from flask import Blueprint
from pydantic import BaseModel, Field, field_validator

from app.audit import service as audit
from app.common.http import authenticated, parse_body, require
from app.errors import ApiError
from app.extensions import db
from app.models import ChurchSettings

bp = Blueprint("church_settings", __name__, url_prefix="/api/v1/settings")

Weekday = Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ServiceTime(BaseModel):
    weekday: Weekday = "sunday"
    time: str
    title: str = Field(min_length=1, max_length=80)

    @field_validator("time")
    @classmethod
    def _time(cls, v: str) -> str:
        if not TIME_RE.match(v):
            raise ValueError("Use 24-hour HH:MM, e.g. 09:00.")
        return v


class ImportLimits(BaseModel):
    """Cost controls for reading register photos (PRD 5.5)."""

    max_pages_per_batch: int = Field(ge=1, le=50)
    max_pages_per_day: int = Field(ge=1, le=1000)


class UpdateSettings(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    branch: str | None = Field(default=None, max_length=80)
    location: str | None = Field(default=None, max_length=160)
    logo_url: str | None = Field(default=None, max_length=500)
    sms_sender_id: str | None = Field(default=None, max_length=11, pattern=r"^[A-Za-z0-9]*$")
    sms_rate_cents: int | None = Field(default=None, ge=0, le=100_000)
    service_times: list[ServiceTime] | None = None
    import_limits: ImportLimits | None = None


def get_settings_row() -> ChurchSettings:
    row = db.session.get(ChurchSettings, 1)
    if row is None:
        raise ApiError(500, "internal_error", "Church settings missing; run sync-permissions.")
    return row


def serialise(s: ChurchSettings) -> dict[str, Any]:
    return {
        "name": s.name,
        "branch": s.branch,
        "location": s.location,
        "logo_url": s.logo_url,
        "timezone": s.timezone,
        "sms_sender_id": s.sms_sender_id,
        "sms_rate_cents": s.sms_rate_cents,
        "service_times": s.service_times,
        "rules": s.rules,
        "auto_messages": s.auto_messages,
        "alert_recipients": s.alert_recipients,
        "retention": s.retention,
        "import_limits": s.import_limits,
    }


@bp.get("")
@authenticated
def get_settings() -> dict[str, Any]:
    return serialise(get_settings_row())


@bp.patch("")
@require("settings.manage")
def update_settings() -> dict[str, Any]:
    body = parse_body(UpdateSettings)
    row = get_settings_row()
    before = serialise(row)
    data = body.model_dump(exclude_unset=True)
    for key, value in data.items():
        setattr(row, key, value)
    audit.record("settings.updated", "church_settings", "1", before=before, after=serialise(row))
    db.session.commit()
    return serialise(row)
