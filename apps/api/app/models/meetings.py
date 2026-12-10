"""Department meetings and their registers (Phase 5, ADR-038/039)."""

import uuid
from datetime import datetime, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import Base
from app.models.base import SoftDelete, Timestamps, UUIDPk

MEETING_TYPES = ("practice", "fellowship", "meeting", "prayer", "other")
MARK_STATUSES = ("present", "late", "absent")
ABSENCE_REASONS = ("sick", "travel", "work", "family", "no_reason", "other")

_TYPES_SQL = ",".join(f"'{t}'" for t in MEETING_TYPES)


class MeetingSchedule(UUIDPk, Timestamps, SoftDelete, Base):
    """ "Worship practice, every Saturday 16:00". The job runner turns it into meetings."""

    __tablename__ = "meeting_schedules"
    __table_args__ = (
        CheckConstraint(f"type IN ({_TYPES_SQL})", name="type"),
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday"),  # 0 = Monday
    )

    department_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("departments.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(80))
    type: Mapped[str] = mapped_column(String(12))
    weekday: Mapped[int] = mapped_column(SmallInteger)
    time: Mapped[time] = mapped_column(Time)  # Africa/Nairobi local time
    venue: Mapped[str | None] = mapped_column(String(120))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class Meeting(UUIDPk, Timestamps, SoftDelete, Base):
    """One meeting. ``status`` is stamped by a job; the lock itself is computed (ADR-038)."""

    __tablename__ = "meetings"
    __table_args__ = (
        CheckConstraint(f"type IN ({_TYPES_SQL})", name="type"),
        CheckConstraint("status IN ('open','locked')", name="status"),
        UniqueConstraint("schedule_id", "starts_at", name="uq_meetings_schedule_starts_at"),
        Index("ix_meetings_department_starts_at", "department_id", "starts_at"),
    )

    department_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("departments.id", ondelete="CASCADE")
    )
    schedule_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("meeting_schedules.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(String(80))
    type: Mapped[str] = mapped_column(String(12))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    venue: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(10), default="open")
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class MeetingAttendance(Base):
    """One mark per person per meeting (ADR-039: upserted, latest ``marked_at`` wins).

    Never deleted (ADR-022). The id is the phone's UUID for the first mark.
    """

    __tablename__ = "meeting_attendance"
    __table_args__ = (
        UniqueConstraint("meeting_id", "member_id", name="uq_meeting_attendance_member"),
        CheckConstraint("status IN ('present','late','absent')", name="status"),
        CheckConstraint(
            "absence_reason IS NULL OR absence_reason IN "
            "('sick','travel','work','family','no_reason','other')",
            name="absence_reason_value",
        ),
        CheckConstraint(
            "(status = 'absent') = (absence_reason IS NOT NULL)", name="absence_reason_when_absent"
        ),
        CheckConstraint(
            "absence_reason IS DISTINCT FROM 'other' OR length(trim(coalesce(note, ''))) > 0",
            name="note_for_other",
        ),
        Index("ix_meeting_attendance_member", "member_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("meetings.id", ondelete="RESTRICT")
    )
    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id", ondelete="RESTRICT")
    )
    status: Mapped[str] = mapped_column(String(8))
    absence_reason: Mapped[str | None] = mapped_column(String(10))
    note: Mapped[str | None] = mapped_column(Text)
    is_guest: Mapped[bool] = mapped_column(Boolean, default=False)
    marked_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    marked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class MeetingGuest(Timestamps, Base):
    """Someone at a meeting who is not in the church records (R-49, ADR-050).

    Name and an optional note only. Never deleted: removal sets ``removed_at``. The id is the
    phone's UUID, so a repeated sync changes nothing.
    """

    __tablename__ = "meeting_guests"
    __table_args__ = (
        CheckConstraint("length(trim(full_name)) >= 2", name="full_name"),
        CheckConstraint("(removed_at IS NULL) = (removed_by IS NULL)", name="removed_fields"),
        Index("ix_meeting_guests_meeting_id", "meeting_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("meetings.id", ondelete="RESTRICT")
    )
    full_name: Mapped[str] = mapped_column(String(120))
    note: Mapped[str | None] = mapped_column(String(200))
    added_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    converted_member_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id", ondelete="RESTRICT")
    )
