"""Forms: public answers matched by phone, reviewed before anything changes (Phase 10, ADR-049)."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime

from app.extensions import Base
from app.models.base import SoftDelete, Timestamps, UUIDPk

FORM_KINDS = ("general", "contact_update")
FIELD_TYPES = ("short_text", "phone", "choice", "date", "number", "rating")
# Member attributes a contact-update field may be linked to, and the field type each needs.
MAPS_TO = {
    "full_name": "short_text",
    "phone": "phone",
    "location": "short_text",
    "gender": "choice",
    "birth_year": "number",
    "date_of_birth": "date",
    "department": "choice",
    "consent": "choice",
}
MATCH_STATUSES = ("matched", "several", "none")
REVIEW_STATUSES = ("pending", "approved", "rejected", "converted", "reviewed")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Form(UUIDPk, Timestamps, SoftDelete, Base):
    __tablename__ = "forms"
    __table_args__ = (CheckConstraint(_in("kind", FORM_KINDS), name="kind"),)

    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(16))
    public_slug: Mapped[str] = mapped_column(String(80), unique=True)
    # The form takes answers until the end of this day (Africa/Nairobi); None = no close date.
    closes_on: Mapped[date | None] = mapped_column(Date)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # "Close now"
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))


class FormField(UUIDPk, Timestamps, Base):
    __tablename__ = "form_fields"
    __table_args__ = (
        CheckConstraint(_in("type", FIELD_TYPES), name="type"),
        CheckConstraint(f"maps_to IS NULL OR {_in('maps_to', tuple(MAPS_TO))}", name="maps_to"),
        Index("ix_form_fields_form_id", "form_id"),
        # Each member attribute is linked at most once per form (removed fields don't count).
        Index(
            "uq_form_fields_maps_to",
            "form_id",
            "maps_to",
            unique=True,
            postgresql_where="maps_to IS NOT NULL AND removed_at IS NULL",
        ),
    )

    form_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("forms.id"))
    label: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(16))
    options: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[int] = mapped_column(Integer)
    maps_to: Mapped[str | None] = mapped_column(String(16))
    system: Mapped[bool] = mapped_column(Boolean, default=False)  # the consent question (R-48)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FormResponse(UUIDPk, Timestamps, Base):
    __tablename__ = "form_responses"
    __table_args__ = (
        CheckConstraint(_in("match_status", MATCH_STATUSES), name="match_status"),
        CheckConstraint(_in("review_status", REVIEW_STATUSES), name="review_status"),
        Index("ix_form_responses_form_id", "form_id", "submitted_at"),
        Index("ix_form_responses_member", "matched_member_id"),
        Index("ix_form_responses_phone", "phone"),
    )

    form_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("forms.id"))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    phone: Mapped[str | None] = mapped_column(String(16))  # E.164, used for matching
    matched_member_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id")
    )
    match_status: Mapped[str] = mapped_column(String(8), default="none")
    review_status: Mapped[str] = mapped_column(String(10), default="pending")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
    applied: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # what approval changed
    ip_hash: Mapped[str | None] = mapped_column(String(64))


class FormAnswer(UUIDPk, Base):
    __tablename__ = "form_answers"
    __table_args__ = (UniqueConstraint("response_id", "field_id", name="uq_form_answers"),)

    response_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("form_responses.id", ondelete="CASCADE")
    )
    field_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("form_fields.id"))
    value: Mapped[str] = mapped_column(Text)
