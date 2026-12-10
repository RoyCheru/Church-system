"""Sunday services and gate check-ins (Phase 4, ADR-007/013/022/037)."""

import uuid
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import Base
from app.models.base import Timestamps, UUIDPk


class Service(UUIDPk, Timestamps, Base):
    """One service on one date. Created by the job runner from settings, or ad hoc."""

    __tablename__ = "services"
    __table_args__ = (
        UniqueConstraint("date", "start_time", name="uq_services_date_start_time"),
        CheckConstraint("status IN ('open','closed')", name="status"),
    )

    date: Mapped[date] = mapped_column(Date)  # Africa/Nairobi local date
    start_time: Mapped[time] = mapped_column(Time)
    title: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(10), default="open")
    is_adhoc: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    closed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ServiceAttendance(Base):
    """A check-in. The id comes from the phone (ADR-007); rows are voided, never deleted."""

    __tablename__ = "service_attendance"
    __table_args__ = (
        CheckConstraint("method IN ('gate','early_arrival_by_leader','backfill')", name="method"),
        # One live check-in per member per service; a voided one may be followed by a new one.
        Index(
            "uq_service_attendance_live",
            "service_id",
            "member_id",
            unique=True,
            postgresql_where=text("voided_at IS NULL"),
        ),
        Index("ix_service_attendance_member_time", "member_id", "checked_in_at"),
        Index("ix_service_attendance_service_synced", "service_id", "synced_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("services.id", ondelete="RESTRICT")
    )
    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id", ondelete="RESTRICT")
    )
    checked_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    checked_in_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    method: Mapped[str] = mapped_column(String(30), default="gate")
    # When the server last changed this row (insert or void): drives `?since=` polling.
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    void_reason: Mapped[str | None] = mapped_column(Text)


class Job(UUIDPk, Timestamps, Base):
    """Work run by the cron tick (ADR-006); ``dedupe_key`` makes enqueueing idempotent."""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("status IN ('pending','running','done','failed')", name="status"),
        Index("ix_jobs_status_run_at", "status", "run_at"),
    )

    kind: Mapped[str] = mapped_column(String(60))
    dedupe_key: Mapped[str] = mapped_column(String(200), unique=True)
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(10), default="pending")
    attempts: Mapped[int] = mapped_column(default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ServiceAbsenceReason(Base):
    """Why someone missed a Sunday service (R-50 C, ADR-053). One per service and person."""

    __tablename__ = "service_absence_reasons"
    __table_args__ = (
        UniqueConstraint("service_id", "member_id", name="uq_service_absence_reasons_member"),
        CheckConstraint(
            "reason IN ('sick','travel','work','family','no_reason','other')", name="reason"
        ),
        CheckConstraint(
            "reason <> 'other' OR length(trim(coalesce(note, ''))) > 0", name="note_for_other"
        ),
        Index("ix_service_absence_reasons_member", "member_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("services.id", ondelete="RESTRICT")
    )
    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id", ondelete="RESTRICT")
    )
    reason: Mapped[str] = mapped_column(String(10))
    note: Mapped[str | None] = mapped_column(Text)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
