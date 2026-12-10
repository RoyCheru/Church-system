"""Church settings (profile and service times in Phase 1; rules arrive with their features)."""

import datetime as dt
import re
import uuid
from typing import Any, Literal

from flask import Blueprint
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.audit import service as audit
from app.authz.core import can_church
from app.common.http import authenticated, current_user, parse_body, require
from app.common.phone import normalise_phone
from app.errors import ApiError, forbidden
from app.extensions import db
from app.models import ChurchSettings, Member, User
from app.notifications.service import church_holders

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


class Rules(BaseModel):
    """Automatic rules (PRD 5.12, §6.2-6.4). Every field optional: only those sent change."""

    visitor_missed_sundays: int | None = Field(default=None, ge=1, le=12)
    membership_after_visits: int | None = Field(default=None, ge=2, le=52)
    member_absent_sundays: int | None = Field(default=None, ge=1, le=26)
    inactive_after_weeks: int | None = Field(default=None, ge=2, le=104)
    dept_meetings_missed: int | None = Field(default=None, ge=1, le=12)
    register_lock_hours: int | None = Field(default=None, ge=1, le=720)
    backfill_previous_months: int | None = Field(default=None, ge=0, le=3)
    absent_visitor_weeks: int | None = Field(default=None, ge=1, le=26)
    visitor_followup_on: bool | None = None
    membership_suggestion_on: bool | None = None
    member_absence_on: bool | None = None
    inactive_on: bool | None = None
    dept_meetings_on: bool | None = None


class AutoMessages(BaseModel):
    """Sent by messaging (Phase 8, R-35)."""

    welcome_visitor_sms: bool | None = None
    birthday_sms: bool | None = None
    child_birthday_sms: bool | None = None
    we_missed_you_sms: bool | None = None
    event_reminders: bool | None = None
    digest_sms: bool | None = None


class AlertRecipients(BaseModel):
    """ADR-023: user ids per alert type; an empty list means every eligible person."""

    visitor_not_returned: list[uuid.UUID] | None = None
    member_absent_sundays: list[uuid.UUID] | None = None
    membership_suggestion: list[uuid.UUID] | None = None
    digest: list[uuid.UUID] | None = None


class UpdateSettings(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    branch: str | None = Field(default=None, max_length=80)
    location: str | None = Field(default=None, max_length=160)
    logo_url: str | None = Field(default=None, max_length=500)
    sms_sender_id: str | None = Field(default=None, max_length=11, pattern=r"^[A-Za-z0-9]*$")
    sms_rate_cents: int | None = Field(default=None, ge=0, le=100_000)
    # The church phone that sends SMS (ADR-046); "" clears it (the gateway's number is used).
    sms_phone_number: str | None = Field(default=None, max_length=20)
    service_times: list[ServiceTime] | None = None
    import_limits: ImportLimits | None = None
    rules: Rules | None = None
    auto_messages: AutoMessages | None = None
    alert_recipients: AlertRecipients | None = None
    # ADR-052: absence rules start here; null clears it.
    go_live_date: dt.date | None = None

    @field_validator("sms_phone_number")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return v
        phone = normalise_phone(v)
        if phone is None:
            raise ValueError("Enter a Kenyan phone number, e.g. 0712 345 678.")
        return phone


MERGED = ("rules", "auto_messages", "alert_recipients")
# R-39: holders of ``settings.rules`` (the Bishop by default) change only these; anything else
# in the body needs ``settings.manage``.
RULE_KEYS = frozenset({*MERGED, "go_live_date"})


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
        "sms_phone_number": s.sms_phone_number,
        "service_times": s.service_times,
        "rules": s.rules,
        "auto_messages": s.auto_messages,
        "alert_recipients": s.alert_recipients,
        "retention": s.retention,
        "import_limits": s.import_limits,
        "go_live_date": s.go_live_date.isoformat() if s.go_live_date else None,
    }


@bp.get("")
@authenticated
def get_settings() -> dict[str, Any]:
    return serialise(get_settings_row())


@bp.get("/alert-recipients/options")
@require("settings.manage", "settings.rules")
def alert_recipient_options() -> dict[str, Any]:
    """Who can receive follow-up alerts: church-wide ``followups.manage`` holders (ADR-023)."""
    ids = church_holders("followups.manage")
    rows = db.session.execute(
        select(User.id, Member.full_name, User.email)
        .join(Member, Member.id == User.member_id, isouter=True)
        .where(User.id.in_(list(ids)))
    )
    items = [{"id": str(uid), "name": name or email or "User"} for uid, name, email in rows]
    return {"items": sorted(items, key=lambda i: i["name"])}


@bp.patch("")
@require("settings.manage", "settings.rules")
def update_settings() -> dict[str, Any]:
    body = parse_body(UpdateSettings)
    user = current_user()
    if not can_church(user, "settings.manage") and (
        not can_church(user, "settings.rules") or set(body.model_fields_set) - RULE_KEYS
    ):
        raise forbidden()
    row = get_settings_row()
    before = serialise(row)
    data = body.model_dump(exclude_unset=True, mode="json")
    for key, value in data.items():
        if key in MERGED:  # only the keys sent change; the rest keep their values
            value = {
                **dict(getattr(row, key) or {}),
                **{k: v for k, v in value.items() if v is not None},
            }
        if key == "sms_phone_number" and not value:
            value = None
        if key == "go_live_date":
            value = body.go_live_date
        setattr(row, key, value)
    audit.record("settings.updated", "church_settings", "1", before=before, after=serialise(row))
    db.session.commit()
    return serialise(row)
