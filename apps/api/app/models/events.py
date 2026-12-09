"""Church and department events (Phase 6, PRD 5.9)."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import Base
from app.models.base import SoftDelete, Timestamps, UUIDPk

REMINDER_STATUSES = ("none", "scheduled", "sent")


class Event(UUIDPk, Timestamps, SoftDelete, Base):
    """An event on the calendar. ``department_id`` NULL = the whole church.

    A reminder is recorded as *scheduled* in Phase 6 and sent by messaging in Phase 8 (R-32).
    """

    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint("reminder_status IN ('none','scheduled','sent')", name="reminder_status"),
        CheckConstraint("ends_at IS NULL OR ends_at > starts_at", name="ends_after_start"),
        CheckConstraint(
            "reminder_status = 'none' OR reminder_scheduled_for IS NOT NULL",
            name="reminder_time",
        ),
        Index("ix_events_starts_at", "starts_at"),
        Index("ix_events_department_id", "department_id"),
    )

    title: Mapped[str] = mapped_column(String(120))
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("departments.id", ondelete="RESTRICT")
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    venue: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    reminder_status: Mapped[str] = mapped_column(String(10), default="none", server_default="none")
    reminder_scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reminder_requested_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    reminder_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reminder_message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messages.id", ondelete="SET NULL", use_alter=True)
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
