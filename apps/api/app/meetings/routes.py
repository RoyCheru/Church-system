"""Department meetings and registers (Phase 5, PRD 5.7).

- Schedules and meetings are changed with ``meetings.manage`` for that department.
- Registers are read and taken with ``meetings.take_register`` (or ``meetings.manage``) for that
  department. A meeting outside the user's scope is a 404, never a hint that it exists.
- A locked register (ADR-038) changes only with ``meetings.manage`` and a note; each changed mark
  is audited.
"""

import datetime as dt
import uuid
from datetime import date, datetime, time, timedelta
from typing import Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.audit import service as audit
from app.church.routes import TIME_RE
from app.common.http import current_user, parse_body, parse_uuid, require
from app.common.time import NAIROBI, utcnow
from app.errors import ApiError, forbidden, not_found
from app.extensions import db
from app.meetings import service as mtg
from app.models import Meeting, MeetingGuest, MeetingSchedule, Member, User, normalise_name

bp = Blueprint("meetings", __name__, url_prefix="/api/v1")

MeetingType = Literal["practice", "fellowship", "meeting", "prayer", "other"]
Status = Literal["present", "late", "absent"]
Reason = Literal["sick", "travel", "work", "family", "no_reason", "other"]


def _hhmm(v: str) -> str:
    if not TIME_RE.match(v):
        raise ValueError("Use a 24-hour time like 16:00.")
    return v


def _time(v: str) -> time:
    hh, mm = (int(x) for x in v.split(":"))
    return time(hh, mm)


# --- schedules ------------------------------------------------------------------------------


class NewSchedule(BaseModel):
    title: str = Field(min_length=2, max_length=80)
    type: MeetingType = "practice"
    weekday: int = Field(ge=0, le=6)  # 0 = Monday … 6 = Sunday
    time: str
    venue: str | None = Field(default=None, max_length=120)

    @field_validator("time")
    @classmethod
    def _t(cls, v: str) -> str:
        return _hhmm(v)


class ScheduleChange(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=80)
    type: MeetingType | None = None
    weekday: int | None = Field(default=None, ge=0, le=6)
    time: str | None = None
    venue: str | None = Field(default=None, max_length=120)
    active: bool | None = None

    @field_validator("time")
    @classmethod
    def _t(cls, v: str | None) -> str | None:
        return None if v is None else _hhmm(v)


def _schedule(user: User, schedule_id: str) -> MeetingSchedule:
    s = db.session.get(MeetingSchedule, parse_uuid(schedule_id))
    if s is None or s.deleted_at is not None or not mtg.can_take(user, s.department_id):
        raise not_found("Schedule not found.")
    return s


@bp.get("/departments/<department_id>/meeting-schedules")
@require("meetings.manage", "meetings.take_register")
def list_schedules(department_id: str) -> dict[str, Any]:
    user = current_user()
    dept = mtg.get_department(parse_uuid(department_id))
    if not mtg.can_take(user, dept.id):
        raise not_found("Department not found.")
    rows = db.session.scalars(
        select(MeetingSchedule)
        .where(MeetingSchedule.department_id == dept.id, MeetingSchedule.deleted_at.is_(None))
        .order_by(MeetingSchedule.weekday, MeetingSchedule.time)
    )
    return {"items": [mtg.serialise_schedule(s) for s in rows]}


@bp.post("/departments/<department_id>/meeting-schedules")
@require("meetings.manage")
def create_schedule(department_id: str) -> tuple[dict[str, Any], int]:
    user = current_user()
    dept = mtg.get_department(parse_uuid(department_id))
    if not mtg.can_take(user, dept.id):
        raise not_found("Department not found.")
    mtg.require_manage(user, dept.id)
    body = parse_body(NewSchedule)
    s = MeetingSchedule(
        department_id=dept.id,
        title=body.title.strip(),
        type=body.type,
        weekday=body.weekday,
        time=_time(body.time),
        venue=(body.venue or "").strip() or None,
        active=True,
        created_by=user.id,
    )
    db.session.add(s)
    db.session.flush()
    mtg.ensure_meetings(utcnow().astimezone(NAIROBI).date(), schedule_id=s.id)
    audit.record(
        "meeting_schedule.created", "meeting_schedule", s.id, after=mtg.serialise_schedule(s)
    )
    db.session.commit()
    return mtg.serialise_schedule(s), 201


@bp.patch("/meeting-schedules/<schedule_id>")
@require("meetings.manage")
def change_schedule(schedule_id: str) -> dict[str, Any]:
    user = current_user()
    s = _schedule(user, schedule_id)
    mtg.require_manage(user, s.department_id)
    body = parse_body(ScheduleChange)
    before = mtg.serialise_schedule(s)
    changes = body.model_dump(exclude_unset=True)
    if "title" in changes and changes["title"] is not None:
        s.title = changes["title"].strip()
    if changes.get("type") is not None:
        s.type = changes["type"]
    if changes.get("weekday") is not None:
        s.weekday = changes["weekday"]
    if changes.get("time") is not None:
        s.time = _time(changes["time"])
    if "venue" in changes:
        s.venue = (changes["venue"] or "").strip() or None
    if changes.get("active") is not None:
        s.active = changes["active"]
    after = mtg.serialise_schedule(s)
    if after != before:
        # Future meetings nobody has marked follow the schedule; marked ones stay as they were.
        mtg.retire_future(s)
        db.session.flush()
        if s.active:
            mtg.ensure_meetings(utcnow().astimezone(NAIROBI).date(), schedule_id=s.id)
        audit.record(
            "meeting_schedule.updated", "meeting_schedule", s.id, before=before, after=after
        )
    db.session.commit()
    return after


@bp.delete("/meeting-schedules/<schedule_id>")
@require("meetings.manage")
def delete_schedule(schedule_id: str) -> tuple[str, int]:
    user = current_user()
    s = _schedule(user, schedule_id)
    mtg.require_manage(user, s.department_id)
    mtg.retire_future(s)
    s.deleted_at = utcnow()
    s.active = False
    audit.record(
        "meeting_schedule.deleted", "meeting_schedule", s.id, before=mtg.serialise_schedule(s)
    )
    db.session.commit()
    return "", 204


# --- meetings -------------------------------------------------------------------------------


def _date_arg(name: str, default: date) -> date:
    raw = request.args.get(name)
    if not raw:
        return default
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise mtg.validation(f"{name} must be a date like 2026-12-05.") from exc


@bp.get("/meetings")
@require("meetings.manage", "meetings.take_register")
def list_meetings() -> dict[str, Any]:
    """Meetings in the user's departments, with register counts. Default: 14 days either side."""
    user = current_user()
    today = utcnow().astimezone(NAIROBI).date()
    mtg.ensure_meetings(today)
    db.session.commit()
    start = _date_arg("from", today - timedelta(days=14))
    end = _date_arg("to", today + timedelta(days=14))
    if end < start or (end - start).days > 120:
        raise mtg.validation("Choose a range of at most 120 days.")
    depts = mtg.register_departments(user)
    stmt = select(Meeting).where(
        Meeting.deleted_at.is_(None),
        Meeting.starts_at >= mtg.local_start(start, time(0, 0)),
        Meeting.starts_at < mtg.local_start(end + timedelta(days=1), time(0, 0)),
    )
    dept_arg = request.args.get("department_id")
    if dept_arg:
        dept_id = parse_uuid(dept_arg)
        if not mtg.can_take(user, dept_id):
            raise not_found("Department not found.")
        stmt = stmt.where(Meeting.department_id == dept_id)
    elif depts is not None:
        stmt = stmt.where(Meeting.department_id.in_(depts or [None]))
    meetings = list(db.session.scalars(stmt.order_by(Meeting.starts_at)))
    marks = mtg.marks_of([m.id for m in meetings])
    guests = mtg.outside_guests_of([m.id for m in meetings])
    hours = mtg.lock_hours()
    names: dict[uuid.UUID, str] = {}
    items = []
    for m in meetings:
        if m.department_id not in names:
            names[m.department_id] = mtg.get_department(m.department_id).name
        mine = [a for a in marks if a.meeting_id == m.id]
        total = len(mtg.roster(m, mine))
        items.append(
            {
                **mtg.serialise(m, hours),
                "department_name": names[m.department_id],
                "counts": mtg.counts(mine, total, sum(1 for g in guests if g.meeting_id == m.id)),
            }
        )
    return {"items": items, "from": start.isoformat(), "to": end.isoformat()}


class NewMeeting(BaseModel):
    department_id: uuid.UUID
    title: str = Field(min_length=2, max_length=80)
    type: MeetingType = "meeting"
    date: dt.date
    time: str
    venue: str | None = Field(default=None, max_length=120)

    @field_validator("time")
    @classmethod
    def _t(cls, v: str) -> str:
        return _hhmm(v)


@bp.post("/meetings")
@require("meetings.manage")
def create_meeting() -> tuple[dict[str, Any], int]:
    user = current_user()
    body = parse_body(NewMeeting)
    dept = mtg.get_department(body.department_id)
    if not mtg.can_take(user, dept.id):
        raise not_found("Department not found.")
    mtg.require_manage(user, dept.id)
    today = utcnow().astimezone(NAIROBI).date()
    if body.date < today - timedelta(days=2) or body.date > today + timedelta(days=90):
        raise mtg.validation("Choose a date from two days ago to three months ahead.")
    m = Meeting(
        department_id=dept.id,
        title=body.title.strip(),
        type=body.type,
        starts_at=mtg.local_start(body.date, _time(body.time)),
        venue=(body.venue or "").strip() or None,
        status="open",
        created_by=user.id,
    )
    db.session.add(m)
    db.session.flush()
    audit.record("meeting.created", "meeting", m.id, after=mtg.serialise(m))
    db.session.commit()
    return mtg.serialise(m), 201


@bp.get("/meetings/offline-pack")
@require("meetings.manage", "meetings.take_register")
def meetings_offline_pack() -> dict[str, Any]:
    return mtg.offline_pack(current_user())


@bp.get("/meetings/<meeting_id>")
@require("meetings.manage", "meetings.take_register")
def get_meeting(meeting_id: str) -> dict[str, Any]:
    user = current_user()
    return mtg.serialise(mtg.get_meeting(user, parse_uuid(meeting_id)))


class MeetingChange(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=80)
    type: MeetingType | None = None
    date: dt.date | None = None
    time: str | None = None
    venue: str | None = Field(default=None, max_length=120)

    @field_validator("time")
    @classmethod
    def _t(cls, v: str | None) -> str | None:
        return None if v is None else _hhmm(v)


@bp.patch("/meetings/<meeting_id>")
@require("meetings.manage")
def change_meeting(meeting_id: str) -> dict[str, Any]:
    user = current_user()
    m = mtg.get_meeting(user, parse_uuid(meeting_id))
    mtg.require_manage(user, m.department_id)
    body = parse_body(MeetingChange)
    before = mtg.serialise(m)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("title"):
        m.title = changes["title"].strip()
    if changes.get("type"):
        m.type = changes["type"]
    if "venue" in changes:
        m.venue = (changes["venue"] or "").strip() or None
    if changes.get("date") or changes.get("time"):
        local = m.starts_at.astimezone(NAIROBI)
        day = changes.get("date") or local.date()
        at = _time(changes["time"]) if changes.get("time") else local.time().replace(tzinfo=None)
        m.starts_at = mtg.local_start(day, at)
        m.schedule_id = None  # moved by hand: no longer one of the schedule's meetings
        m.status, m.locked_at = "open", None
    db.session.flush()
    audit.record("meeting.updated", "meeting", m.id, before=before, after=mtg.serialise(m))
    db.session.commit()
    return mtg.serialise(m)


@bp.delete("/meetings/<meeting_id>")
@require("meetings.manage")
def delete_meeting(meeting_id: str) -> tuple[str, int]:
    """Soft delete; any marks stay (ADR-022)."""
    user = current_user()
    m = mtg.get_meeting(user, parse_uuid(meeting_id))
    mtg.require_manage(user, m.department_id)
    m.deleted_at = utcnow()
    audit.record("meeting.deleted", "meeting", m.id, before=mtg.serialise(m))
    db.session.commit()
    return "", 204


# --- the register ---------------------------------------------------------------------------


@bp.get("/meetings/<meeting_id>/register")
@require("meetings.manage", "meetings.take_register")
def get_register(meeting_id: str) -> dict[str, Any]:
    user = current_user()
    return mtg.register(mtg.get_meeting(user, parse_uuid(meeting_id)), user)


class Mark(BaseModel):
    id: uuid.UUID | None = None  # the phone's UUID for a first mark
    member_id: uuid.UUID
    status: Status
    absence_reason: Reason | None = None
    note: str | None = Field(default=None, max_length=300)
    marked_at: datetime | None = None


class RegisterBody(BaseModel):
    marks: list[Mark] = Field(min_length=1, max_length=500)
    note: str | None = Field(default=None, max_length=500)


@bp.put("/meetings/<meeting_id>/register")
@require("meetings.manage", "meetings.take_register")
def put_register(meeting_id: str) -> dict[str, Any]:
    """Save marks. All or nothing: one invalid mark rejects the request with its reason."""
    user = current_user()
    m = mtg.get_meeting(user, parse_uuid(meeting_id))
    body = parse_body(RegisterBody)
    locked = mtg.is_locked(m)
    edit_note = (body.note or "").strip()
    if locked:
        if not mtg.can_manage(user, m.department_id):
            raise forbidden("This register is locked. Ask someone who manages meetings to edit it.")
        if not edit_note:
            raise ApiError(400, "note_required", "Editing a locked register needs a note.")
    now = utcnow()
    results = []
    for i, mark in enumerate(body.marks):
        try:
            status, row = mtg.apply_mark(
                m,
                mark_id=mark.id or uuid.uuid4(),
                member_id=mark.member_id,
                status=mark.status,
                absence_reason=mark.absence_reason,
                note=mark.note,
                marked_at=now if locked else (mark.marked_at or now),
                user=user,
                locked_edit=locked,
                edit_note=edit_note or None,
            )
        except mtg.MarkRejected as exc:
            db.session.rollback()
            raise ApiError(
                422, "validation_error", exc.reason, {"index": i, "member_id": str(mark.member_id)}
            ) from exc
        results.append(
            {"member_id": str(mark.member_id), "status": status, "mark": mtg.serialise_mark(row)}
        )
    if locked:
        audit.record(
            "meeting.register_locked_edit",
            "meeting",
            m.id,
            after={"marks": len(results), "edit_note": edit_note},
        )
    db.session.commit()
    return {**mtg.register(m, user), "results": results}


@bp.get("/meetings/<meeting_id>/guest-search")
@require("meetings.manage", "meetings.take_register")
def guest_search(meeting_id: str) -> dict[str, Any]:
    user = current_user()
    mtg.get_meeting(user, parse_uuid(meeting_id))
    return {"items": mtg.guest_search(request.args.get("q", ""))}


# --- outside guests (R-49, ADR-050) ---------------------------------------------------------
# The phone adds and removes them through /sync. These routes are for the online register:
# after the lock they need meetings.manage and a note, as locked marks do.


class OutsideGuestBody(BaseModel):
    id: uuid.UUID | None = None
    full_name: str = Field(min_length=2, max_length=120)
    note: str | None = Field(default=None, max_length=200)
    edit_note: str | None = Field(default=None, max_length=500)


class RemoveGuestBody(BaseModel):
    edit_note: str | None = Field(default=None, max_length=500)


def _locked_edit(user: User, m: Meeting, edit_note: str | None) -> tuple[bool, str | None]:
    if not mtg.is_locked(m):
        return False, None
    if not mtg.can_manage(user, m.department_id):
        raise forbidden("This register is locked. Ask someone who manages meetings to edit it.")
    note = (edit_note or "").strip()
    if not note:
        raise ApiError(400, "note_required", "Editing a locked register needs a note.")
    return True, note


def _guest(user: User, guest_id: str) -> tuple[MeetingGuest, Meeting]:
    g = db.session.get(MeetingGuest, parse_uuid(guest_id))
    if g is None:
        raise not_found("Guest not found.")
    return g, mtg.get_meeting(user, g.meeting_id)


@bp.post("/meetings/<meeting_id>/outside-guests")
@require("meetings.manage", "meetings.take_register")
def add_outside_guest(meeting_id: str) -> tuple[dict[str, Any], int]:
    user = current_user()
    m = mtg.get_meeting(user, parse_uuid(meeting_id))
    body = parse_body(OutsideGuestBody)
    locked, note = _locked_edit(user, m, body.edit_note)
    try:
        status, g = mtg.add_guest(
            m,
            guest_id=body.id or uuid.uuid4(),
            full_name=body.full_name,
            note=body.note,
            added_at=utcnow(),
            user=user,
            locked_edit=locked,
            edit_note=note,
        )
    except mtg.MarkRejected as exc:
        raise ApiError(422, "validation_error", exc.reason) from exc
    db.session.commit()
    return {**mtg.register(m, user), "guest": mtg.serialise_guest(g)}, (
        201 if status == "ok" else 200
    )


@bp.delete("/meeting-guests/<guest_id>")
@require("meetings.manage", "meetings.take_register")
def remove_outside_guest(guest_id: str) -> dict[str, Any]:
    user = current_user()
    g, m = _guest(user, guest_id)
    body = parse_body(RemoveGuestBody)
    locked, note = _locked_edit(user, m, body.edit_note)
    try:
        mtg.remove_guest(g, m, at=utcnow(), user=user, locked_edit=locked, edit_note=note)
    except mtg.MarkRejected as exc:
        raise ApiError(409, "conflict", exc.reason) from exc
    db.session.commit()
    return mtg.register(m, user)


class ConvertGuestBody(BaseModel):
    gender: Literal["male", "female"]
    age_group: Literal["adult", "child"] = "adult"


@bp.post("/meeting-guests/<guest_id>/convert")
@require("members.edit", "visitors.manage")
def convert_outside_guest(guest_id: str) -> tuple[dict[str, Any], int]:
    """Make an outside guest a visitor (R-49): a member record, marked present at this meeting."""
    user = current_user()
    if not mtg.can_convert_guests(user):
        raise forbidden("Only the church office can add people to the records.")
    # Church-wide permission: no department scope to check (the Secretary has no registers).
    g = db.session.get(MeetingGuest, parse_uuid(guest_id))
    m = db.session.get(Meeting, g.meeting_id) if g is not None else None
    if g is None or m is None or m.deleted_at is not None:
        raise not_found("Guest not found.")
    if g.removed_at is not None or g.converted_member_id is not None:
        raise ApiError(409, "conflict", "This guest has already been removed or added.")
    body = parse_body(ConvertGuestBody)
    now = utcnow()
    member = Member(
        full_name=g.full_name,
        name_normalised=normalise_name(g.full_name),
        gender=body.gender,
        age_group=body.age_group,
        status="visitor",
        first_visit_date=m.starts_at.astimezone(NAIROBI).date(),
        consent_status="pending",
        source="meeting",
        created_by=user.id,
    )
    db.session.add(member)
    db.session.flush()
    g.converted_member_id = member.id
    mtg.apply_mark(
        m,
        mark_id=uuid.uuid4(),
        member_id=member.id,
        status="present",
        absence_reason=None,
        note=None,
        marked_at=min(g.added_at, now),
        user=user,
        locked_edit=mtg.is_locked(m),
        edit_note="Outside guest added to the records as a visitor.",
    )
    audit.record(
        "member.created",
        "member",
        member.id,
        after={"status": "visitor", "source": "meeting", "meeting_guest_id": str(g.id)},
    )
    db.session.commit()
    return {
        **mtg.register(m, user),
        "member": {"id": str(member.id), "full_name": member.full_name},
    }, 201
