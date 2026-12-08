"""Events calendar (Phase 6, PRD 5.9). Rules in ``app.events.service``."""

import datetime as dt
import uuid
from datetime import date, datetime, time, timedelta
from typing import Any

from flask import Blueprint, request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.audit import service as audit
from app.church.routes import TIME_RE
from app.common.http import current_user, parse_body, parse_uuid, require
from app.common.time import NAIROBI, utcnow
from app.errors import ApiError, conflict, not_found
from app.events import service as ev
from app.extensions import db
from app.models import Department, Event, User

bp = Blueprint("events", __name__, url_prefix="/api/v1")


def _validation(message: str) -> ApiError:
    return ApiError(422, "validation_error", message)


def _hhmm(v: str | None) -> str | None:
    if v is not None and not TIME_RE.match(v):
        raise ValueError("Use a 24-hour time like 16:00.")
    return v


def _time(v: str) -> time:
    hh, mm = (int(x) for x in v.split(":"))
    return time(hh, mm)


def _at(day: date, hhmm: str) -> datetime:
    return datetime.combine(day, _time(hhmm), tzinfo=NAIROBI).astimezone(NAIROBI)


class EventBody(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    department_id: uuid.UUID | None = None
    date: dt.date
    time: str
    end_time: str | None = None
    venue: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("time", "end_time")
    @classmethod
    def _t(cls, v: str | None) -> str | None:
        return _hhmm(v)


class EventChange(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=120)
    department_id: uuid.UUID | None = None
    date: dt.date | None = None
    time: str | None = None
    end_time: str | None = None
    venue: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("time", "end_time")
    @classmethod
    def _t(cls, v: str | None) -> str | None:
        return _hhmm(v)


class ReminderBody(BaseModel):
    send_at: datetime | None = None


def _times(day: date, start: str, end: str | None) -> tuple[datetime, datetime | None]:
    starts = _at(day, start)
    if end is None:
        return starts, None
    ends = _at(day, end)
    if ends <= starts:  # "9:00 pm to 12:30 am" ends the next day
        ends += timedelta(days=1)
    return starts, ends


def _check_date(day: date) -> None:
    today = utcnow().astimezone(NAIROBI).date()
    if day < today - timedelta(days=366) or day > today + timedelta(days=731):
        raise _validation("Choose a date from a year ago to two years ahead.")


def _check_department(user: User, department_id: uuid.UUID | None) -> None:
    if department_id is not None:
        d = db.session.get(Department, department_id)
        depts = ev.visible_departments(user)
        if d is None or d.deleted_at is not None or (depts is not None and d.id not in depts):
            raise not_found("Department not found.")
    if not ev.can_manage(user, department_id):
        raise ApiError(
            403,
            "forbidden",
            "Only the office can add whole-church events."
            if department_id is None
            else "You do not have permission to do this.",
        )


def _snapshot(e: Event) -> dict[str, Any]:
    return {
        "title": e.title,
        "department_id": str(e.department_id) if e.department_id else None,
        "starts_at": e.starts_at.isoformat(),
        "ends_at": e.ends_at.isoformat() if e.ends_at else None,
        "venue": e.venue,
    }


def _date_arg(name: str, default: date) -> date:
    raw = request.args.get(name)
    if not raw:
        return default
    try:
        return date.fromisoformat(raw)
    except ValueError as err:
        raise _validation(f"`{name}` must be a date like 2026-12-01.") from err


@bp.get("/events")
@require(*ev.VIEW_PERMS)
def list_events() -> dict[str, Any]:
    user = current_user()
    today = utcnow().astimezone(NAIROBI).date()
    start = _date_arg("from", today.replace(day=1))
    end = _date_arg("to", start + timedelta(days=41))
    if end < start or (end - start).days > 100:
        raise _validation("Choose a range of at most 100 days.")
    first = datetime.combine(start, time(0, 0), tzinfo=NAIROBI)
    last = datetime.combine(end + timedelta(days=1), time(0, 0), tzinfo=NAIROBI)
    events = list(
        db.session.scalars(
            select(Event)
            .where(
                Event.deleted_at.is_(None),
                Event.starts_at >= first,
                Event.starts_at < last,
                ev.visible_clause(user),
            )
            .order_by(Event.starts_at)
        )
    )
    return {
        "items": ev.serialise_many(events, user),
        "can_add": ev.can_manage(user, None) or bool(_manageable(user)),
        "can_add_church": ev.can_manage(user, None),
        "departments": _manageable(user),
    }


def _manageable(user: User) -> list[dict[str, str]]:
    """Departments the user may add events for (for the form)."""
    from app.authz.core import CHURCH, scope_for

    s = scope_for(user, "events.manage")
    if s is None:
        return []
    stmt = select(Department.id, Department.name).where(Department.deleted_at.is_(None))
    if s != CHURCH:
        stmt = stmt.where(Department.id.in_(list(s)))
    return [
        {"id": str(i), "name": n} for i, n in db.session.execute(stmt.order_by(Department.name))
    ]


@bp.post("/events")
@require("events.manage")
def create_event() -> tuple[dict[str, Any], int]:
    user = current_user()
    body = parse_body(EventBody)
    _check_department(user, body.department_id)
    _check_date(body.date)
    starts, ends = _times(body.date, body.time, body.end_time)
    e = Event(
        title=body.title.strip(),
        department_id=body.department_id,
        starts_at=starts,
        ends_at=ends,
        venue=(body.venue or "").strip() or None,
        description=(body.description or "").strip() or None,
        reminder_status="none",
        created_by=user.id,
    )
    db.session.add(e)
    db.session.flush()
    audit.record("event.created", "event", e.id, after=_snapshot(e))
    db.session.commit()
    return ev.serialise(e, user), 201


@bp.get("/events/<event_id>")
@require(*ev.VIEW_PERMS)
def get_event(event_id: str) -> dict[str, Any]:
    user = current_user()
    return ev.serialise(ev.get_event(user, parse_uuid(event_id)), user)


@bp.patch("/events/<event_id>")
@require("events.manage")
def change_event(event_id: str) -> dict[str, Any]:
    user = current_user()
    e = ev.get_event(user, parse_uuid(event_id))
    _check_department(user, e.department_id)
    body = parse_body(EventChange)
    changes = body.model_dump(exclude_unset=True)
    before = _snapshot(e)
    if "department_id" in changes and changes["department_id"] != e.department_id:
        _check_department(user, changes["department_id"])
        e.department_id = changes["department_id"]
    if changes.get("title") is not None:
        e.title = changes["title"].strip()
    if "venue" in changes:
        e.venue = (changes["venue"] or "").strip() or None
    if "description" in changes:
        e.description = (changes["description"] or "").strip() or None
    if {"date", "time", "end_time"} & changes.keys():
        local = e.starts_at.astimezone(NAIROBI)
        day = changes.get("date") or local.date()
        _check_date(day)
        start = changes.get("time") or local.strftime("%H:%M")
        if "end_time" in changes:
            end = changes["end_time"]
        else:
            end = e.ends_at.astimezone(NAIROBI).strftime("%H:%M") if e.ends_at else None
        e.starts_at, e.ends_at = _times(day, start, end)
        if (
            e.reminder_status == "scheduled"
            and e.reminder_scheduled_for
            and e.reminder_scheduled_for >= e.starts_at
        ):
            e.reminder_scheduled_for = max(utcnow(), e.starts_at - timedelta(days=1))
    audit.record("event.updated", "event", e.id, before=before, after=_snapshot(e))
    db.session.commit()
    return ev.serialise(e, user)


@bp.delete("/events/<event_id>")
@require("events.manage")
def delete_event(event_id: str) -> tuple[str, int]:
    user = current_user()
    e = ev.get_event(user, parse_uuid(event_id))
    _check_department(user, e.department_id)
    e.deleted_at = utcnow()
    audit.record("event.deleted", "event", e.id, before=_snapshot(e))
    db.session.commit()
    return "", 204


@bp.post("/events/<event_id>/reminder")
@require("events.manage")
def schedule_reminder(event_id: str) -> dict[str, Any]:
    """Record a reminder to the event's audience; Phase 8 sends it (R-32)."""
    user = current_user()
    e = ev.get_event(user, parse_uuid(event_id))
    _check_department(user, e.department_id)
    body = parse_body(ReminderBody)
    now = utcnow()
    if e.starts_at <= now:
        raise _validation("This event has already started.")
    if e.reminder_status == "sent":
        raise conflict("The reminder for this event has already been sent.")
    send_at = body.send_at or now
    if send_at.tzinfo is None:
        raise _validation("Give the reminder time with a time zone.")
    send_at = max(send_at, now)
    if send_at >= e.starts_at:
        raise _validation("The reminder must go out before the event starts.")
    e.reminder_status = "scheduled"
    e.reminder_scheduled_for = send_at
    e.reminder_requested_by = user.id
    audit.record(
        "event.reminder_scheduled",
        "event",
        e.id,
        after={"send_at": send_at.isoformat(), "audience": ev.audience_size(e.department_id)},
    )
    db.session.commit()
    return ev.serialise(e, user)


@bp.delete("/events/<event_id>/reminder")
@require("events.manage")
def cancel_reminder(event_id: str) -> dict[str, Any]:
    user = current_user()
    e = ev.get_event(user, parse_uuid(event_id))
    _check_department(user, e.department_id)
    if e.reminder_status == "sent":
        raise conflict("The reminder for this event has already been sent.")
    if e.reminder_status == "scheduled":
        e.reminder_status = "none"
        e.reminder_scheduled_for = None
        e.reminder_requested_by = None
        audit.record("event.reminder_cancelled", "event", e.id)
        db.session.commit()
    return ev.serialise(e, user)
