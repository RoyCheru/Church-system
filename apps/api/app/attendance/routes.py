"""Services, gate register, offline sync and the leader live view (Phase 4).

- Gate routes need ``attendance.gate`` at church scope (ADR-012): ushers never reach /members.
- Voiding after close needs ``attendance.gate`` + ``members.edit`` at church scope and a reason
  (ADR-022, Q-17 default).
- The live view is scoped by ``attendance.view_live``; early arrivals by
  ``attendance.mark_early_arrival`` for members of the leader's departments.
"""

import datetime as dt
import uuid
from datetime import date, datetime, time, timedelta
from typing import Any

from flask import Blueprint, request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.attendance import absent, backfill, gate, live, sync
from app.attendance import services as svc
from app.audit import service as audit
from app.authz.core import can_church
from app.church.routes import TIME_RE
from app.common.http import current_user, parse_body, parse_uuid, require
from app.common.time import utcnow
from app.errors import ApiError, forbidden, not_found
from app.extensions import db
from app.members.scope import in_scope
from app.models import Member, ServiceAttendance, User

bp = Blueprint("attendance", __name__, url_prefix="/api/v1")


def _gatekeeper() -> User:
    user = current_user()
    if not can_church(user, "attendance.gate"):
        raise forbidden("The gate register needs church-wide gate permission.")
    return user


def _since() -> datetime | None:
    raw = request.args.get("since")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ApiError(422, "validation_error", "since must be an ISO date-time.") from exc


def _day_view(day: date) -> dict[str, Any]:
    services = svc.services_on(day)
    return {
        "date": day.isoformat(),
        "services": [{**svc.serialise(s), "counts": svc.counts([s.id])} for s in services],
        "unique": svc.counts([s.id for s in services]),
    }


# --- services -----------------------------------------------------------------------------


@bp.get("/services/today")
@require("attendance.gate", "attendance.view_live")
def services_today() -> dict[str, Any]:
    today = svc.nairobi_today()
    svc.ensure_services(today)  # the gate works even if the cron hasn't run
    db.session.commit()
    return _day_view(today)


@bp.get("/services")
@require("attendance.gate", "attendance.view_live")
def services_on_date() -> dict[str, Any]:
    try:
        day = date.fromisoformat(request.args.get("date", ""))
    except ValueError as exc:
        raise ApiError(422, "validation_error", "date must be YYYY-MM-DD.") from exc
    return _day_view(day)


class NewService(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    start_time: str
    date: dt.date | None = None  # default: today (Nairobi)

    @field_validator("start_time")
    @classmethod
    def _time(cls, v: str) -> str:
        if not TIME_RE.match(v):
            raise ValueError("Use HH:MM (24-hour).")
        return v


@bp.post("/services")
@require("attendance.gate")
def create_service() -> tuple[dict[str, Any], int]:
    user = _gatekeeper()
    body = parse_body(NewService)
    today = svc.nairobi_today()
    day = body.date or today
    if day < today or day > today + timedelta(days=14):
        raise ApiError(422, "validation_error", "Choose today or a date in the next two weeks.")
    hh, mm = (int(x) for x in body.start_time.split(":"))
    s = svc.create_adhoc(day, time(hh, mm), body.title.strip(), user.id)
    audit.record("service.created", "service", s.id, after=svc.serialise(s))
    db.session.commit()
    return svc.serialise(s), 201


@bp.post("/services/<service_id>/close")
@require("attendance.gate")
def close_service(service_id: str) -> dict[str, Any]:
    user = _gatekeeper()
    s = svc.get_service(parse_uuid(service_id))
    svc.close(s, user.id)
    audit.record("service.closed", "service", s.id, after={"counts": svc.counts([s.id])})
    db.session.commit()
    return svc.summary(s)


@bp.get("/services/<service_id>/summary")
@require("attendance.gate")
def service_summary(service_id: str) -> dict[str, Any]:
    _gatekeeper()
    return svc.summary(svc.get_service(parse_uuid(service_id)))


@bp.get("/services/<service_id>/attendance")
@require("attendance.gate")
def service_attendance(service_id: str) -> dict[str, Any]:
    """Check-ins and voids for one service, for counters and the other ushers' taps."""
    _gatekeeper()
    s = svc.get_service(parse_uuid(service_id))
    since = _since()
    as_of = utcnow()
    stmt = select(ServiceAttendance).where(ServiceAttendance.service_id == s.id)
    if since is not None:
        stmt = stmt.where(ServiceAttendance.synced_at >= since - timedelta(seconds=1))
    rows = db.session.scalars(stmt.order_by(ServiceAttendance.checked_in_at))
    return {
        "as_of": as_of.isoformat(),
        "service": svc.serialise(s),
        "counts": svc.counts([s.id]),
        "records": [
            {
                "id": str(r.id),
                "member_id": str(r.member_id),
                "checked_in_at": r.checked_in_at.isoformat(),
                "method": r.method,
                "voided_at": r.voided_at.isoformat() if r.voided_at else None,
            }
            for r in rows
        ],
    }


class VoidBody(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


@bp.post("/services/<service_id>/attendance/<attendance_id>/void")
@require("attendance.gate")
def void_attendance(service_id: str, attendance_id: str) -> dict[str, Any]:
    user = _gatekeeper()
    body = parse_body(VoidBody)
    s = svc.get_service(parse_uuid(service_id))
    att = db.session.get(ServiceAttendance, parse_uuid(attendance_id), with_for_update=True)
    if att is None or att.service_id != s.id:
        raise not_found("Check-in not found.")
    if att.voided_at is not None:
        return {"id": str(att.id), "voided_at": att.voided_at.isoformat()}
    reason = (body.reason or "").strip() or None
    if s.status == "closed":
        # ADR-022 / Q-17: Secretary or Bishop (members.edit at church scope), with a reason.
        if not can_church(user, "members.edit"):
            raise forbidden("The register is closed; only the Secretary or Bishop can correct it.")
        if not reason:
            raise ApiError(422, "validation_error", "Give a reason for the correction.")
    sync.void(att, user, reason)
    audit.record(
        "attendance.voided",
        "service_attendance",
        att.id,
        after={"service_id": str(s.id), "after_close": s.status == "closed", "reason": reason},
    )
    voided_at = att.voided_at
    db.session.commit()
    return {"id": str(att.id), "voided_at": voided_at.isoformat() if voided_at else None}


# --- gate list ----------------------------------------------------------------------------


@bp.get("/gate/cache")
@require("attendance.gate")
def gate_cache() -> dict[str, Any]:
    _gatekeeper()
    return gate.cache(_since())


@bp.get("/gate/search")
@require("attendance.gate")
def gate_search() -> dict[str, Any]:
    _gatekeeper()
    return {"items": gate.search(request.args.get("q", "")[:60])}


# --- sync ---------------------------------------------------------------------------------


@bp.post("/sync")
@require(
    "attendance.gate",
    "visitors.quick_add",
    "attendance.mark_early_arrival",
    "meetings.take_register",
    "meetings.manage",
)
def sync_items() -> dict[str, Any]:
    body = parse_body(sync.SyncBody)
    return {"results": sync.apply(list(body.items), current_user())}


# --- leaders ------------------------------------------------------------------------------


@bp.get("/services/today/live")
@require("attendance.view_live")
def services_live() -> dict[str, Any]:
    raw = request.args.get("department_id")
    return live.live(current_user(), parse_uuid(raw) if raw else None)


class EarlyBody(BaseModel):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    member_id: uuid.UUID


@bp.post("/services/<service_id>/early-arrivals")
@require("attendance.mark_early_arrival")
def early_arrival(service_id: str) -> tuple[dict[str, Any], int]:
    user = current_user()
    body = parse_body(EarlyBody)
    member = db.session.get(Member, body.member_id)
    if member is None or member.deleted_at is not None or member.anonymised_at is not None:
        raise not_found("Member not found.")
    if not in_scope(user, "attendance.mark_early_arrival", member):
        # Same answer as for someone who doesn't exist: scope isn't revealed (ADR-010).
        raise not_found("Member not found.")
    item = sync.EarlyArrival(
        kind="early_arrival", id=body.id, service_id=parse_uuid(service_id), member_id=member.id
    )
    result = sync.apply([item], user)[0]
    if result["status"] == "rejected":
        raise ApiError(409, "rejected", result["reason"])
    return result, 201 if result["status"] == "ok" else 200


# --- past Sundays (R-50 B, ADR-052) ---------------------------------------------------------


def _backfiller() -> User:
    user = current_user()
    if not can_church(user, "attendance.backfill"):
        raise forbidden("Recording past attendance is for the church office.")
    return user


def _sunday(raw: str) -> date:
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ApiError(422, "validation_error", "date must be YYYY-MM-DD.") from exc


@bp.get("/backfill/sundays")
@require("attendance.backfill")
def backfill_sundays() -> dict[str, Any]:
    _backfiller()
    today = svc.nairobi_today()
    start, end = backfill.window(today)
    return {
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "sundays": backfill.sundays_view(today),
    }


@bp.post("/backfill/sundays/<day>/services")
@require("attendance.backfill")
def backfill_set_up(day: str) -> tuple[dict[str, Any], int]:
    user = _backfiller()
    d = _sunday(day)
    backfill.check_day(d, svc.nairobi_today())
    services = backfill.set_up_sunday(d, user)
    db.session.commit()
    return {"date": d.isoformat(), "services": [svc.serialise(s) for s in services]}, 201


@bp.get("/services/<service_id>/backfill")
@require("attendance.backfill")
def service_backfill(service_id: str) -> dict[str, Any]:
    _backfiller()
    s = svc.get_service(parse_uuid(service_id))
    return backfill.service_view(s, svc.nairobi_today())


class BackfillBody(BaseModel):
    present: list[uuid.UUID] = Field(max_length=5000)


@bp.put("/services/<service_id>/backfill")
@require("attendance.backfill")
def save_service_backfill(service_id: str) -> dict[str, Any]:
    user = _backfiller()
    s = svc.get_service(parse_uuid(service_id))
    body = parse_body(BackfillBody)
    today = svc.nairobi_today()
    saved = backfill.save_service(s, set(body.present), user, today)
    db.session.commit()
    return {**backfill.service_view(s, today), "saved": saved.as_dict()}


@bp.post("/services/<service_id>/backfill/photo")
@require("attendance.backfill")
def backfill_photo(service_id: str) -> dict[str, Any]:
    """Read a paper register page and suggest who to tick. Nothing is saved (ADR-052)."""
    from app.imports import service as imports
    from app.imports.images import PhotoError, prepare
    from app.providers import extraction
    from app.providers.extraction import ExtractionFailed

    _backfiller()
    s = svc.get_service(parse_uuid(service_id))
    today = svc.nairobi_today()
    backfill.check_day(s.date, today)
    file = request.files.get("file")
    if file is None or not file.filename:
        raise ApiError(422, "validation_error", "Choose a photo of the register.")
    limit = imports.limits()["max_pages_per_day"]
    if imports.pages_read_today() >= limit:
        raise ApiError(429, "daily_page_limit", f"Today's limit of {limit} pages has been reached.")
    try:
        photo = prepare(file.read())
    except PhotoError as exc:
        raise ApiError(422, "bad_photo", str(exc)) from exc
    try:
        result = extraction().extract(photo.page, "image/jpeg", photo.sha256)
    except ExtractionFailed as exc:
        raise ApiError(422, "extraction_failed", "The photo could not be read.") from exc
    finally:
        audit.record(backfill.PHOTO_READ, "service", s.id, after={"date": s.date.isoformat()})
        db.session.commit()
    lines = []
    for row in result.page.rows:
        m = backfill.match_line(row.full_name, row.phone)
        lines.append(
            {
                "written": row.full_name,
                "match": {"id": str(m.id), "full_name": m.full_name} if m else None,
            }
        )
    return {"lines": lines}


@bp.get("/members/<member_id>/backfill")
@require("attendance.backfill")
def member_backfill(member_id: str) -> dict[str, Any]:
    _backfiller()
    m = _backfill_member(member_id)
    today = svc.nairobi_today()
    start, end = backfill.window(today)
    return {
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        **backfill.member_view(m, today),
    }


class MemberBackfillBody(BaseModel):
    dates: list[dt.date] = Field(max_length=20)


@bp.put("/members/<member_id>/backfill")
@require("attendance.backfill")
def save_member_backfill(member_id: str) -> dict[str, Any]:
    user = _backfiller()
    m = _backfill_member(member_id)
    body = parse_body(MemberBackfillBody)
    today = svc.nairobi_today()
    saved = backfill.save_member(m, set(body.dates), user, today)
    db.session.commit()
    return {**backfill.member_view(m, today), "saved": saved.as_dict()}


def _backfill_member(member_id: str) -> Member:
    m = db.session.get(Member, parse_uuid(member_id))
    if m is None or m.deleted_at is not None or m.anonymised_at is not None:
        raise not_found("Member not found.")
    return m


# --- absent (R-50 C, ADR-053) ---------------------------------------------------------------


@bp.get("/services/<service_id>/absent")
@require("followups.view")
def service_absent(service_id: str) -> dict[str, Any]:
    user = current_user()
    s = svc.get_service(parse_uuid(service_id))
    raw = request.args.get("department_id")
    pop = absent.population(user, parse_uuid(raw) if raw else None)
    return absent.absent_view(user, s, pop, svc.nairobi_today())


class ReasonBody(BaseModel):
    reason: str = Field(max_length=10)
    note: str | None = Field(default=None, max_length=300)


@bp.put("/services/<service_id>/absence-reasons/<member_id>")
@require("followups.manage")
def set_absence_reason(service_id: str, member_id: str) -> dict[str, Any]:
    user = current_user()
    s = svc.get_service(parse_uuid(service_id))
    m = db.session.get(Member, parse_uuid(member_id))
    if m is None or m.deleted_at is not None or m.anonymised_at is not None:
        raise not_found("Member not found.")
    body = parse_body(ReasonBody)
    row = absent.set_reason(user, s, m, body.reason, body.note)
    db.session.commit()
    return {
        "member_id": str(m.id),
        "service_id": str(s.id),
        "reason": row.reason,
        "label": absent.REASONS[row.reason],
        "note": row.note,
    }
