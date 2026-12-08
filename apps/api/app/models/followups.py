"""Follow-ups and their logs (Phase 7, PRD 5.12, ADR-044)."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import Base
from app.models.base import UUIDPk

FOLLOWUP_KINDS = (
    "visitor_not_returned",
    "member_absent_sundays",
    "dept_meetings_missed",
    "membership_suggestion",
)
CLOSED_REASONS = ("auto_returned", "logged", "dismissed", "confirmed")
LOG_METHODS = ("call", "sms", "visit", "whatsapp")
LOG_OUTCOMES = ("reached", "no_answer", "will_come", "moved_away", "other")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Followup(UUIDPk, Base):
    """One absence (an episode) of one person: ``dedupe_key`` = kind:member:department:anchor.

    Unique across open and closed follow-ups, so a rule re-run never duplicates one and a
    follow-up that was logged or dismissed is not reopened for the same absence.
    """

    __tablename__ = "followups"
    __table_args__ = (
        CheckConstraint(_in("kind", FOLLOWUP_KINDS), name="kind"),
        CheckConstraint("status IN ('open','closed')", name="status"),
        CheckConstraint(
            f"closed_reason IS NULL OR {_in('closed_reason', CLOSED_REASONS)}", name="closed_reason"
        ),
        CheckConstraint(
            "(status = 'open') = (closed_at IS NULL AND closed_reason IS NULL)", name="closed_state"
        ),
        Index("ix_followups_status_kind", "status", "kind"),
        Index("ix_followups_member", "member_id"),
        Index("ix_followups_department", "department_id"),
    )

    kind: Mapped[str] = mapped_column(String(30))
    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id", ondelete="RESTRICT")
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("departments.id", ondelete="RESTRICT")
    )
    anchor_date: Mapped[date | None] = mapped_column(Date)
    dedupe_key: Mapped[str] = mapped_column(String(160), unique=True)
    status: Mapped[str] = mapped_column(String(6), default="open", server_default="open")
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_reason: Mapped[str | None] = mapped_column(String(14))
    closed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FollowupLog(UUIDPk, Base):
    """Append-only: what was done for a follow-up."""

    __tablename__ = "followup_logs"
    __table_args__ = (
        CheckConstraint(_in("method", LOG_METHODS), name="method"),
        CheckConstraint(_in("outcome", LOG_OUTCOMES), name="outcome"),
        Index("ix_followup_logs_followup_at", "followup_id", "at"),
    )

    followup_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("followups.id", ondelete="RESTRICT")
    )
    method: Mapped[str] = mapped_column(String(10))
    outcome: Mapped[str] = mapped_column(String(12))
    note: Mapped[str | None] = mapped_column(Text)
    by_user: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
