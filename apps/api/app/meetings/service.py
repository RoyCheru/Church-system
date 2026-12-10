"""Department meetings: schedules, registers and the lock (PRD 5.7, ADR-038/039).

- A schedule ("every Saturday 16:00") becomes one meeting per week, created ahead of time by the
  job runner and on demand when the list is opened.
- The register lists the department and its sub-teams (Q-21) plus anyone already marked.
- A mark is one row per person per meeting. Marks change, so they are upserts: the later
  ``marked_at`` wins (ADR-039). Times come from the phone, clamped to now.
- The lock is computed: ``starts_at + register_lock_hours`` (ADR-038). Marks taken before it are
  accepted even when they sync later. After it, only ``meetings.manage`` with a note, audited.
"""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import and_, func, select, update
from sqlalchemy.dialects.postgresql import insert

from app.audit import service as audit
from app.authz.core import CHURCH, can, department_subtree, scope_for
from app.common.time import NAIROBI, utcnow
from app.errors import ApiError, forbidden, not_found
from app.extensions import db
from app.members.scope import live_member, members_in_departments
from app.models import (
    ChurchSettings,
    Department,
    DepartmentLeader,
    DepartmentMember,
    Meeting,
    MeetingAttendance,
    MeetingGuest,
    MeetingSchedule,
    Member,
    User,
)

DEFAULT_LOCK_HOURS = 48
AHEAD_DAYS = 14


class MarkRejected(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# --- time and the lock ----------------------------------------------------------------------


def local_start(day: date, at: time) -> datetime:
    """A Nairobi wall-clock time as an aware UTC datetime."""
    return datetime.combine(day, at, tzinfo=NAIROBI).astimezone(UTC)


def lock_hours() -> int:
    s = db.session.get(ChurchSettings, 1)
    value = (s.rules or {}).get("register_lock_hours") if s else None
    return int(value) if isinstance(value, int) and value > 0 else DEFAULT_LOCK_HOURS


def lock_time(m: Meeting, hours: int | None = None) -> datetime:
    return m.starts_at + timedelta(hours=hours if hours is not None else lock_hours())


def is_locked(m: Meeting, now: datetime | None = None, hours: int | None = None) -> bool:
    return (now or utcnow()) >= lock_time(m, hours)


# --- scope ----------------------------------------------------------------------------------


def can_take(user: User, department_id: uuid.UUID) -> bool:
    return can(user, "meetings.take_register", department_id) or can(
        user, "meetings.manage", department_id
    )


def can_manage(user: User, department_id: uuid.UUID) -> bool:
    return can(user, "meetings.manage", department_id)


def register_departments(user: User) -> set[uuid.UUID] | None:
    """Departments whose registers the user may take; None = all of them."""
    out: set[uuid.UUID] = set()
    for perm in ("meetings.take_register", "meetings.manage"):
        s = scope_for(user, perm)
        if s == CHURCH:
            return None
        if s:
            out |= set(s)
    return out


def get_meeting(user: User, meeting_id: uuid.UUID) -> Meeting:
    """A live meeting the user may see; 404 otherwise (no hint that it exists)."""
    m = db.session.get(Meeting, meeting_id)
    if m is None or m.deleted_at is not None or not can_take(user, m.department_id):
        raise not_found("Meeting not found.")
    return m


def get_department(department_id: uuid.UUID) -> Department:
    d = db.session.get(Department, department_id)
    if d is None or d.deleted_at is not None:
        raise not_found("Department not found.")
    return d


# --- schedules → meetings -------------------------------------------------------------------


def ensure_meetings(
    start: date, days: int = AHEAD_DAYS, schedule_id: uuid.UUID | None = None
) -> int:
    """Create the meetings of active schedules for ``start`` .. ``start + days``. Idempotent."""
    stmt = select(MeetingSchedule).where(
        MeetingSchedule.active.is_(True), MeetingSchedule.deleted_at.is_(None)
    )
    if schedule_id is not None:
        stmt = stmt.where(MeetingSchedule.id == schedule_id)
    schedules = list(db.session.scalars(stmt))
    created = 0
    first = local_start(start, time(0, 0))
    last = local_start(start + timedelta(days=days + 1), time(0, 0))
    for s in schedules:
        dept = db.session.get(Department, s.department_id)
        if dept is None or dept.deleted_at is not None:
            continue
        # One meeting per schedule per date: a marked meeting left at the old time counts.
        taken = {
            at.astimezone(NAIROBI).date()
            for at in db.session.scalars(
                select(Meeting.starts_at).where(
                    Meeting.schedule_id == s.id,
                    Meeting.deleted_at.is_(None),
                    Meeting.starts_at >= first,
                    Meeting.starts_at < last,
                )
            )
        }
        for offset in range(days + 1):
            day = start + timedelta(days=offset)
            if day.weekday() != s.weekday or day in taken:
                continue
            new_id = db.session.execute(
                insert(Meeting)
                .values(
                    id=uuid.uuid4(),
                    department_id=s.department_id,
                    schedule_id=s.id,
                    title=s.title,
                    type=s.type,
                    starts_at=local_start(day, s.time),
                    venue=s.venue,
                    status="open",
                    created_by=s.created_by,
                )
                .on_conflict_do_nothing(constraint="uq_meetings_schedule_starts_at")
                .returning(Meeting.id)
            ).scalar()
            created += new_id is not None
    return created


def _marked_ids() -> Any:
    return select(MeetingAttendance.meeting_id).distinct()


def retire_future(schedule: MeetingSchedule, now: datetime | None = None) -> int:
    """Remove the schedule's future meetings that nobody has marked yet.

    They are soft-deleted and detached from the schedule, so a meeting at the same time can be
    created again if the schedule moves back.
    """
    res = db.session.execute(
        update(Meeting)
        .where(
            Meeting.schedule_id == schedule.id,
            Meeting.deleted_at.is_(None),
            Meeting.starts_at > (now or utcnow()),
            Meeting.id.not_in(_marked_ids()),
        )
        .values(deleted_at=func.now(), schedule_id=None)
        .returning(Meeting.id)
    )
    return len(res.all())


def stamp_locks(now: datetime | None = None) -> int:
    """Set ``status = locked`` on registers past their lock time (lists only; ADR-038)."""
    now = now or utcnow()
    cutoff = now - timedelta(hours=lock_hours())
    res = db.session.execute(
        update(Meeting)
        .where(Meeting.status == "open", Meeting.starts_at <= cutoff)
        .values(status="locked", locked_at=now)
        .returning(Meeting.id)
    )
    return len(res.all())


def serialise_schedule(s: MeetingSchedule) -> dict[str, Any]:
    return {
        "id": str(s.id),
        "department_id": str(s.department_id),
        "title": s.title,
        "type": s.type,
        "weekday": s.weekday,
        "time": s.time.strftime("%H:%M"),
        "venue": s.venue,
        "active": s.active,
    }


# --- roster and marks -----------------------------------------------------------------------


def _roles(member_ids: set[uuid.UUID], tree: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    """ "Leader", "Assistant leader", or the role in the department ("Lead vocals")."""
    out: dict[uuid.UUID, str] = {}
    if not member_ids:
        return out
    for dm in db.session.scalars(
        select(DepartmentMember).where(
            DepartmentMember.member_id.in_(member_ids),
            DepartmentMember.department_id.in_(tree),
            DepartmentMember.left_at.is_(None),
            DepartmentMember.role_in_department.is_not(None),
        )
    ):
        out.setdefault(dm.member_id, dm.role_in_department or "")
    for dl in db.session.scalars(
        select(DepartmentLeader).where(
            DepartmentLeader.member_id.in_(member_ids), DepartmentLeader.department_id.in_(tree)
        )
    ):
        out[dl.member_id] = "Leader" if dl.kind == "leader" else "Assistant leader"
    return out


def marks_of(meeting_ids: list[uuid.UUID]) -> list[MeetingAttendance]:
    if not meeting_ids:
        return []
    return list(
        db.session.scalars(
            select(MeetingAttendance).where(MeetingAttendance.meeting_id.in_(meeting_ids))
        )
    )


def serialise_mark(a: MeetingAttendance) -> dict[str, Any]:
    return {
        "id": str(a.id),
        "meeting_id": str(a.meeting_id),
        "member_id": str(a.member_id),
        "status": a.status,
        "absence_reason": a.absence_reason,
        "note": a.note,
        "is_guest": a.is_guest,
        "marked_at": a.marked_at.isoformat(),
    }


def roster(m: Meeting, marks: list[MeetingAttendance] | None = None) -> list[dict[str, Any]]:
    """The department and its sub-teams, plus guests and anyone who has left but was marked."""
    tree = department_subtree({m.department_id})
    marks = marks if marks is not None else marks_of([m.id])
    marked = {a.member_id for a in marks}
    people = list(
        db.session.scalars(
            select(Member)
            .where(
                (and_(live_member(), members_in_departments(tree)))
                | Member.id.in_(marked or [None])
            )
            .order_by(Member.name_normalised)
        )
    )
    guest = {a.member_id for a in marks if a.is_guest}
    roles = _roles({p.id for p in people}, tree)
    return [
        {
            "id": str(p.id),
            "full_name": p.full_name,
            "category": p.category,
            "role": roles.get(p.id),
            "is_guest": p.id in guest,
        }
        for p in people
    ]


def counts(marks: list[MeetingAttendance], total: int, outside: int = 0) -> dict[str, int]:
    present = sum(1 for a in marks if a.status == "present")
    late = sum(1 for a in marks if a.status == "late")
    absent = sum(1 for a in marks if a.status == "absent")
    return {
        "present": present + late,  # late people came
        "late": late,
        "absent": absent,
        "marked": len(marks),
        "total": total,
        "outside_guests": outside,  # shown beside the counts, never in them (R-49)
    }


def serialise(m: Meeting, hours: int | None = None, now: datetime | None = None) -> dict[str, Any]:
    hours = hours if hours is not None else lock_hours()
    return {
        "id": str(m.id),
        "department_id": str(m.department_id),
        "schedule_id": str(m.schedule_id) if m.schedule_id else None,
        "title": m.title,
        "type": m.type,
        "starts_at": m.starts_at.isoformat(),
        "venue": m.venue,
        "locked": is_locked(m, now, hours),
        "locks_at": lock_time(m, hours).isoformat(),
    }


def department_path(d: Department) -> list[str]:
    names = [d.name]
    parent = d.parent_id
    while parent is not None and len(names) < 6:
        p = db.session.get(Department, parent)
        if p is None:
            break
        names.insert(0, p.name)
        parent = p.parent_id
    return names


def leaders(department_id: uuid.UUID) -> list[str]:
    rows = db.session.execute(
        select(Member.full_name)
        .join(DepartmentLeader, DepartmentLeader.member_id == Member.id)
        .where(DepartmentLeader.department_id == department_id, DepartmentLeader.kind == "leader")
        .order_by(Member.full_name)
    )
    return [r[0] for r in rows]


def register(m: Meeting, user: User) -> dict[str, Any]:
    marks = marks_of([m.id])
    people = roster(m, marks)
    outside = outside_guests_of([m.id])
    dept = get_department(m.department_id)
    return {
        "meeting": serialise(m),
        "department": {
            "id": str(dept.id),
            "name": dept.name,
            "path": department_path(dept),
            "leaders": leaders(dept.id),
        },
        "people": people,
        "marks": [serialise_mark(a) for a in marks],
        "outside_guests": [serialise_guest(g) for g in outside],
        "counts": counts(marks, len(people), len(outside)),
        "can_manage": can_manage(user, m.department_id),
        "can_convert_guests": can_convert_guests(user),
    }


def _member_in_tree(member_id: uuid.UUID, tree: set[uuid.UUID]) -> bool:
    return (
        db.session.scalar(
            select(func.count())
            .select_from(Member)
            .where(Member.id == member_id, members_in_departments(tree))
        )
        or 0
    ) > 0


def apply_mark(
    m: Meeting,
    *,
    mark_id: uuid.UUID,
    member_id: uuid.UUID,
    status: str,
    absence_reason: str | None,
    note: str | None,
    marked_at: datetime,
    user: User,
    locked_edit: bool = False,
    edit_note: str | None = None,
) -> tuple[str, MeetingAttendance]:
    """Upsert one mark (ADR-039). Returns ("ok" | "duplicate", the row as it now stands).

    ``locked_edit``: the caller has checked ``meetings.manage`` and ``edit_note``; the change is
    audited with the note.
    """
    note = (note or "").strip() or None
    if status != "absent":
        absence_reason = None
    elif absence_reason is None:
        raise MarkRejected("Choose a reason for the absence.")
    if absence_reason == "other" and not note:
        raise MarkRejected("Add a short note for 'Other'.")
    member = db.session.get(Member, member_id)
    if member is None or member.deleted_at is not None or member.anonymised_at is not None:
        raise MarkRejected("This person is no longer on the list.")

    now = utcnow()
    at = min(marked_at, now)
    if not locked_edit and is_locked(m, now) and at >= lock_time(m):
        raise MarkRejected("This register is locked.")
    if locked_edit:
        at = now

    before = db.session.scalar(
        select(MeetingAttendance).where(
            MeetingAttendance.meeting_id == m.id, MeetingAttendance.member_id == member_id
        )
    )
    snapshot = serialise_mark(before) if before is not None else None
    is_guest = not _member_in_tree(member_id, department_subtree({m.department_id}))
    values = {
        "status": status,
        "absence_reason": absence_reason,
        "note": note,
        "marked_by": user.id,
        "marked_at": at,
        "synced_at": now,
    }
    new = insert(MeetingAttendance).values(
        id=mark_id, meeting_id=m.id, member_id=member_id, is_guest=is_guest, **values
    )
    upsert = new.on_conflict_do_update(
        constraint="uq_meeting_attendance_member",
        set_=values,
        where=MeetingAttendance.marked_at < new.excluded.marked_at,
    ).returning(MeetingAttendance.id)
    changed = db.session.execute(upsert).scalar() is not None
    db.session.expire_all()
    row = db.session.scalar(
        select(MeetingAttendance).where(
            MeetingAttendance.meeting_id == m.id, MeetingAttendance.member_id == member_id
        )
    )
    if row is None:  # pragma: no cover - the upsert above always leaves a row
        raise MarkRejected("The mark could not be saved.")
    if changed and row.status in ("present", "late"):
        from app.followups import engine

        engine.on_meeting_present(member_id, m.department_id, now)  # ADR-044, R-38
    if changed and locked_edit:
        audit.record(
            "meeting_attendance.locked_edit",
            "meeting_attendance",
            row.id,
            before=_audit_view(snapshot),
            after={**(_audit_view(serialise_mark(row)) or {}), "edit_note": edit_note},
            actor=user,
        )
    return ("ok" if changed else "duplicate"), row


def _audit_view(mark: dict[str, Any] | None) -> dict[str, Any] | None:
    """Audit entries keep ids and the mark itself, never names (ADR-020)."""
    if mark is None:
        return None
    keys = ("meeting_id", "member_id", "status", "absence_reason", "note", "marked_at")
    return {k: mark[k] for k in keys}


def offline_pack(user: User, now: datetime | None = None) -> dict[str, Any]:
    """The user's meetings from yesterday to +7 days with rosters and marks (ADR-040)."""
    now = now or utcnow()
    today = now.astimezone(NAIROBI).date()
    ensure_meetings(today)
    depts = register_departments(user)
    stmt = select(Meeting).where(
        Meeting.deleted_at.is_(None),
        Meeting.starts_at >= local_start(today - timedelta(days=1), time(0, 0)),
        Meeting.starts_at < local_start(today + timedelta(days=8), time(0, 0)),
    )
    if depts is not None:
        stmt = stmt.where(Meeting.department_id.in_(depts or [None]))
    meetings = list(db.session.scalars(stmt.order_by(Meeting.starts_at)))
    all_marks = marks_of([m.id for m in meetings])
    all_guests = outside_guests_of([m.id for m in meetings])
    hours = lock_hours()
    out = []
    for m in meetings:
        mine = [a for a in all_marks if a.meeting_id == m.id]
        dept = db.session.get(Department, m.department_id)
        out.append(
            {
                **serialise(m, hours, now),
                "department": {
                    "id": str(m.department_id),
                    "name": dept.name if dept else "",
                    "path": department_path(dept) if dept else [],
                    "leaders": leaders(m.department_id),
                },
                "people": roster(m, mine),
                "marks": [serialise_mark(a) for a in mine],
                "outside_guests": [serialise_guest(g) for g in all_guests if g.meeting_id == m.id],
            }
        )
    db.session.commit()
    return {"as_of": now.isoformat(), "meetings": out}


def guest_search(q: str) -> list[dict[str, Any]]:
    """Name only, minimal fields, church-wide (Q-22): enough to add a guest, no contact data."""
    from app.models import normalise_name  # local: avoids a cycle at import time

    name = normalise_name(q)
    if len(name) < 2:
        return []
    rows = db.session.scalars(
        select(Member)
        .where(
            live_member(),
            Member.name_normalised.contains(name)
            | (func.similarity(Member.name_normalised, name) > 0.4),
        )
        .order_by(Member.name_normalised)
        .limit(20)
    )
    return [
        {
            "id": str(p.id),
            "full_name": p.full_name,
            "category": p.category,
            "location": p.location,
            "status": p.status,
        }
        for p in rows
    ]


def require_manage(user: User, department_id: uuid.UUID) -> None:
    if not can_manage(user, department_id):
        raise forbidden("Managing meetings for this department needs meetings.manage.")


def validation(message: str) -> ApiError:
    return ApiError(422, "validation_error", message)


# --- outside guests (R-49, ADR-050) ---------------------------------------------------------


def outside_guests_of(meeting_ids: list[uuid.UUID]) -> list[MeetingGuest]:
    """Outside guests still on these registers: not removed, not turned into a visitor."""
    if not meeting_ids:
        return []
    return list(
        db.session.scalars(
            select(MeetingGuest)
            .where(
                MeetingGuest.meeting_id.in_(meeting_ids),
                MeetingGuest.removed_at.is_(None),
                MeetingGuest.converted_member_id.is_(None),
            )
            .order_by(MeetingGuest.added_at, MeetingGuest.id)
        )
    )


def serialise_guest(g: MeetingGuest) -> dict[str, Any]:
    return {
        "id": str(g.id),
        "meeting_id": str(g.meeting_id),
        "full_name": g.full_name,
        "note": g.note,
        "added_at": g.added_at.isoformat(),
    }


def can_convert_guests(user: User) -> bool:
    """Turning an outside guest into a visitor creates a member: church-wide permission only."""
    from app.authz.core import can_church

    return can_church(user, "members.edit") or can_church(user, "visitors.manage")


def _guest_view(g: MeetingGuest) -> dict[str, Any]:
    """Audit view: ids and the note, never the name (ADR-020)."""
    return {"meeting_id": str(g.meeting_id), "note": g.note, "removed": g.removed_at is not None}


def add_guest(
    m: Meeting,
    *,
    guest_id: uuid.UUID,
    full_name: str,
    note: str | None,
    added_at: datetime,
    user: User,
    locked_edit: bool = False,
    edit_note: str | None = None,
) -> tuple[str, MeetingGuest]:
    """Add an outside guest. Idempotent by the phone's id; the lock rule is that of marks."""
    name = " ".join(full_name.split())
    if len(name) < 2:
        raise MarkRejected("Write the guest's name.")
    existing = db.session.get(MeetingGuest, guest_id)
    if existing is not None:
        if existing.meeting_id != m.id:
            raise MarkRejected("This guest belongs to another meeting.")
        return "duplicate", existing
    now = utcnow()
    if added_at.tzinfo is None:
        added_at = added_at.replace(tzinfo=UTC)
    at = now if locked_edit else min(added_at, now)
    if not locked_edit and is_locked(m, now) and at >= lock_time(m):
        raise MarkRejected("This register is locked.")
    g = MeetingGuest(
        id=guest_id,
        meeting_id=m.id,
        full_name=name,
        note=(note or "").strip() or None,
        added_by=user.id,
        added_at=at,
    )
    db.session.add(g)
    db.session.flush()
    audit.record(
        "meeting_guest.added",
        "meeting_guest",
        g.id,
        after={**_guest_view(g), **({"edit_note": edit_note} if locked_edit else {})},
        actor=user,
    )
    return "ok", g


def remove_guest(
    g: MeetingGuest,
    m: Meeting,
    *,
    at: datetime,
    user: User,
    locked_edit: bool = False,
    edit_note: str | None = None,
) -> str:
    if g.removed_at is not None:
        return "duplicate"
    if g.converted_member_id is not None:
        raise MarkRejected("This guest is now a visitor; change their mark instead.")
    now = utcnow()
    if at.tzinfo is None:
        at = at.replace(tzinfo=UTC)
    when = now if locked_edit else min(at, now)
    if not locked_edit and is_locked(m, now) and when >= lock_time(m):
        raise MarkRejected("This register is locked.")
    g.removed_at = when
    g.removed_by = user.id
    audit.record(
        "meeting_guest.removed",
        "meeting_guest",
        g.id,
        after={**_guest_view(g), **({"edit_note": edit_note} if locked_edit else {})},
        actor=user,
    )
    return "ok"
