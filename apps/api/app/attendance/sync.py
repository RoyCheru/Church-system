"""Offline sync (ADR-007, ADR-022, ADR-037).

The phone sends what it recorded, each item with its own client UUID. Applying an item twice
changes nothing; two ushers checking in the same person end up with one record. Every item is
applied in its own savepoint and reports its own result:

- ``ok``: applied now.
- ``duplicate``: already applied, or the person was already checked in (``attendance_id`` is the
  record that exists).
- ``rejected``: not allowed or not possible; ``reason`` is written for the usher.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from app.audit import service as audit
from app.authz.core import can, can_church
from app.common.phone import normalise_phone
from app.common.time import NAIROBI, utcnow
from app.extensions import db
from app.members.scope import in_scope
from app.models import Meeting, Member, Service, ServiceAttendance, User, normalise_name

MAX_ITEMS = 200


class CheckIn(BaseModel):
    kind: Literal["checkin"]
    id: uuid.UUID
    service_id: uuid.UUID
    member_id: uuid.UUID
    at: datetime


class Void(BaseModel):
    kind: Literal["void"]
    id: uuid.UUID  # the queue item's own id
    attendance_id: uuid.UUID


class Visitor(BaseModel):
    kind: Literal["visitor"]
    id: uuid.UUID  # the new member's id
    attendance_id: uuid.UUID
    service_id: uuid.UUID
    at: datetime
    full_name: str = Field(min_length=2, max_length=200)
    phone: str | None = Field(default=None, max_length=30)
    gender: Literal["male", "female"]
    age_group: Literal["adult", "child"] = "adult"
    invited_by_member_id: uuid.UUID | None = None


class EarlyArrival(BaseModel):
    kind: Literal["early_arrival"]
    id: uuid.UUID
    service_id: uuid.UUID
    member_id: uuid.UUID


class MeetingMark(BaseModel):
    """A department register mark (Phase 5, ADR-039): upserted, the later ``marked_at`` wins."""

    kind: Literal["meeting_mark"]
    id: uuid.UUID
    meeting_id: uuid.UUID
    member_id: uuid.UUID
    status: Literal["present", "late", "absent"]
    absence_reason: Literal["sick", "travel", "work", "family", "no_reason", "other"] | None = None
    note: str | None = Field(default=None, max_length=300)
    marked_at: datetime


class MeetingGuestAdd(BaseModel):
    """An outside guest added on the phone (R-49, ADR-050). ``id`` is the guest's own id."""

    kind: Literal["meeting_guest"]
    id: uuid.UUID
    meeting_id: uuid.UUID
    full_name: str = Field(min_length=2, max_length=120)
    note: str | None = Field(default=None, max_length=200)
    added_at: datetime


class MeetingGuestRemove(BaseModel):
    kind: Literal["meeting_guest_remove"]
    id: uuid.UUID  # the queue item's own id
    guest_id: uuid.UUID
    meeting_id: uuid.UUID | None = None  # the phone's bookkeeping; the guest's own meeting is used
    removed_at: datetime


Item = Annotated[
    CheckIn | Void | Visitor | EarlyArrival | MeetingMark | MeetingGuestAdd | MeetingGuestRemove,
    Field(discriminator="kind"),
]


class SyncBody(BaseModel):
    items: list[Item] = Field(max_length=MAX_ITEMS)


class Rejected(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _day_bounds(service: Service) -> tuple[datetime, datetime]:
    start = datetime.combine(service.date, time(0, 0), NAIROBI).astimezone(UTC)
    return start, start + timedelta(days=1) - timedelta(microseconds=1)


def checkin_time(service: Service, at: datetime) -> datetime:
    """The phone's time, kept within the service date and never in the future (ADR-037)."""
    now = utcnow()
    start, end = _day_bounds(service)
    if start > now:
        raise Rejected("This service hasn't started yet.")
    if at.tzinfo is None:
        at = at.replace(tzinfo=UTC)
    return max(start, min(at, end, now))


def _service(service_id: uuid.UUID) -> Service:
    s = db.session.get(Service, service_id)
    if s is None:
        raise Rejected("That service no longer exists.")
    return s


def _live_member(member_id: uuid.UUID) -> Member:
    m = db.session.get(Member, member_id)
    if m is None or m.deleted_at is not None or m.anonymised_at is not None:
        raise Rejected("This person is no longer on the list.")
    return m


def _accepts(service: Service, at: datetime) -> None:
    """A closed register still takes check-ins recorded before it was closed (offline phones)."""
    if service.status == "closed" and service.closed_at is not None and at > service.closed_at:
        raise Rejected("This register is closed.")


def _insert_checkin(
    attendance_id: uuid.UUID,
    service: Service,
    member_id: uuid.UUID,
    at: datetime,
    user: User,
    method: str = "gate",
) -> tuple[str, uuid.UUID]:
    """Insert unless this id exists or the person is already in. Returns (status, record id)."""
    existing = db.session.get(ServiceAttendance, attendance_id)
    if existing is not None:
        if existing.service_id != service.id or existing.member_id != member_id:
            raise Rejected("This check-in id was already used for someone else.")
        return "duplicate", existing.id
    stmt = (
        insert(ServiceAttendance)
        .values(
            id=attendance_id,
            service_id=service.id,
            member_id=member_id,
            checked_in_at=at,
            checked_in_by=user.id,
            method=method,
            synced_at=utcnow(),
        )
        .on_conflict_do_nothing(
            index_elements=["service_id", "member_id"], index_where=text("voided_at IS NULL")
        )
        .returning(ServiceAttendance.id)
    )
    if db.session.execute(stmt).scalar() is not None:
        from app.followups import engine  # local: follow-ups import attendance helpers

        engine.on_sunday_checkin(member_id, utcnow(), user.id)  # ADR-044/045
        return "ok", attendance_id
    # Someone else (another usher) checked this person in first: keep theirs.
    other = db.session.scalar(
        select(ServiceAttendance.id).where(
            ServiceAttendance.service_id == service.id,
            ServiceAttendance.member_id == member_id,
            ServiceAttendance.voided_at.is_(None),
        )
    )
    if other is None:  # voided between the insert and this read: let the phone retry
        raise Rejected("Please try again.")
    return "duplicate", other


def apply_checkin(item: CheckIn, user: User) -> dict[str, Any]:
    if not can_church(user, "attendance.gate"):
        raise Rejected("You can't check people in.")
    service = _service(item.service_id)
    _live_member(item.member_id)
    at = checkin_time(service, item.at)
    _accepts(service, at)
    status, att_id = _insert_checkin(item.id, service, item.member_id, at, user)
    return {"status": status, "attendance_id": str(att_id)}


def apply_void(item: Void, user: User) -> dict[str, Any]:
    if not can_church(user, "attendance.gate"):
        raise Rejected("You can't change the register.")
    att = db.session.get(ServiceAttendance, item.attendance_id, with_for_update=True)
    if att is None:
        raise Rejected("That check-in was not found.")
    if att.voided_at is not None:
        return {"status": "duplicate", "attendance_id": str(att.id)}
    service = _service(att.service_id)
    if service.status == "closed":
        raise Rejected("The register is closed; ask the Secretary to correct it.")
    void(att, user, reason=None)
    return {"status": "ok", "attendance_id": str(att.id)}


def void(att: ServiceAttendance, user: User, reason: str | None) -> None:
    now = utcnow()
    att.voided_at = now
    att.voided_by = user.id
    att.void_reason = reason
    att.synced_at = now


def apply_visitor(item: Visitor, user: User) -> dict[str, Any]:
    if not (can_church(user, "visitors.quick_add") and can_church(user, "attendance.gate")):
        raise Rejected("You can't add visitors.")
    service = _service(item.service_id)
    at = checkin_time(service, item.at)
    _accepts(service, at)
    member = db.session.get(Member, item.id)
    created = False
    if member is None:
        phone = normalise_phone(item.phone) if item.phone else None
        if item.phone and phone is None:
            raise Rejected("The phone number isn't a valid Kenyan number.")
        inviter = item.invited_by_member_id
        if inviter is not None:
            inv = db.session.get(Member, inviter)
            if inv is None or inv.deleted_at is not None or inv.anonymised_at is not None:
                inviter = None
        name = " ".join(item.full_name.split())
        member = Member(
            id=item.id,
            full_name=name,
            name_normalised=normalise_name(name),
            phone=phone,
            gender=item.gender,
            age_group=item.age_group,
            status="visitor",
            first_visit_date=service.date,
            invited_by_member_id=inviter,
            consent_status="pending",
            source="gate",
            created_by=user.id,
        )
        db.session.add(member)
        db.session.flush()
        created = True
    elif member.source != "gate" or member.deleted_at is not None:
        raise Rejected("This visitor id was already used.")
    status, att_id = _insert_checkin(item.attendance_id, service, member.id, at, user)
    possible_duplicate = None
    if created and member.phone:
        possible_duplicate = db.session.scalar(
            select(Member.id).where(
                Member.phone == member.phone,
                Member.id != member.id,
                Member.deleted_at.is_(None),
                Member.anonymised_at.is_(None),
            )
        )
    return {
        "status": "ok" if created else "duplicate",
        "member_id": str(member.id),
        "attendance_id": str(att_id),
        "checkin": status,
        "possible_duplicate_of": str(possible_duplicate) if possible_duplicate else None,
    }


def apply_early_arrival(item: EarlyArrival, user: User) -> dict[str, Any]:
    if not can(user, "attendance.mark_early_arrival"):
        raise Rejected("You can't mark early arrivals.")
    service = _service(item.service_id)
    member = _live_member(item.member_id)
    if not in_scope(user, "attendance.mark_early_arrival", member):
        raise Rejected("This person isn't in your team.")
    if service.status == "closed":
        raise Rejected("This register is closed.")
    at = checkin_time(service, utcnow())
    status, att_id = _insert_checkin(
        item.id, service, member.id, at, user, method="early_arrival_by_leader"
    )
    if status == "ok":
        audit.record(
            "attendance.early_arrival",
            "service_attendance",
            att_id,
            after={"service_id": str(service.id), "member_id": str(member.id)},
            actor=user,
        )
    return {"status": status, "attendance_id": str(att_id)}


def apply_meeting_mark(item: MeetingMark, user: User) -> dict[str, Any]:
    from app.meetings import service as mtg  # local: meetings imports attendance helpers

    meeting = db.session.get(Meeting, item.meeting_id)
    if meeting is None or meeting.deleted_at is not None:
        raise Rejected("This meeting was removed.")
    if not mtg.can_take(user, meeting.department_id):
        raise Rejected("This meeting isn't one of yours.")
    try:
        status, row = mtg.apply_mark(
            meeting,
            mark_id=item.id,
            member_id=item.member_id,
            status=item.status,
            absence_reason=item.absence_reason,
            note=item.note,
            marked_at=item.marked_at,
            user=user,
        )
    except mtg.MarkRejected as exc:
        raise Rejected(exc.reason) from exc
    return {"status": status, "mark": mtg.serialise_mark(row)}


def _register_meeting(meeting_id: uuid.UUID, user: User) -> Meeting:
    from app.meetings import service as mtg

    meeting = db.session.get(Meeting, meeting_id)
    if meeting is None or meeting.deleted_at is not None:
        raise Rejected("This meeting was removed.")
    if not mtg.can_take(user, meeting.department_id):
        raise Rejected("This meeting isn't one of yours.")
    return meeting


def apply_meeting_guest(item: MeetingGuestAdd, user: User) -> dict[str, Any]:
    from app.meetings import service as mtg

    meeting = _register_meeting(item.meeting_id, user)
    try:
        status, g = mtg.add_guest(
            meeting,
            guest_id=item.id,
            full_name=item.full_name,
            note=item.note,
            added_at=item.added_at,
            user=user,
        )
    except mtg.MarkRejected as exc:
        raise Rejected(exc.reason) from exc
    return {"status": status, "guest": mtg.serialise_guest(g)}


def apply_meeting_guest_remove(item: MeetingGuestRemove, user: User) -> dict[str, Any]:
    from app.meetings import service as mtg
    from app.models import MeetingGuest

    g = db.session.get(MeetingGuest, item.guest_id)
    if g is None:
        raise Rejected("This guest was not found.")
    meeting = _register_meeting(g.meeting_id, user)
    try:
        status = mtg.remove_guest(g, meeting, at=item.removed_at, user=user)
    except mtg.MarkRejected as exc:
        raise Rejected(exc.reason) from exc
    return {"status": status, "guest_id": str(g.id)}


HANDLERS: dict[str, Callable[[Any, User], dict[str, Any]]] = {
    "checkin": apply_checkin,
    "void": apply_void,
    "visitor": apply_visitor,
    "early_arrival": apply_early_arrival,
    "meeting_mark": apply_meeting_mark,
    "meeting_guest": apply_meeting_guest,
    "meeting_guest_remove": apply_meeting_guest_remove,
}


def apply(items: list[Any], user: User) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for item in items:
        base = {"id": str(item.id), "kind": item.kind}
        try:
            with db.session.begin_nested():
                out = HANDLERS[item.kind](item, user)
            results.append({**base, **out})
        except Rejected as exc:
            results.append({**base, "status": "rejected", "reason": exc.reason})
        except IntegrityError:
            # A parallel request won the race for this id; the item is already applied.
            results.append({**base, "status": "duplicate"})
    db.session.commit()
    return results
