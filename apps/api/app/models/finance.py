"""Collections: two named people, locked once verified, never deleted (Phase 9, ADR-048)."""

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime

from app.extensions import Base
from app.models.base import Timestamps, UUIDPk

COLLECTION_TYPES = ("tithe", "offering", "thanksgiving", "building_fund", "special_seed")
METHODS = ("cash", "mpesa")
STATUSES = ("pending_verification", "verified", "rejected")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Collection(UUIDPk, Timestamps, Base):
    __tablename__ = "collections"
    __table_args__ = (
        CheckConstraint(_in("type", COLLECTION_TYPES), name="type"),
        CheckConstraint(_in("method", METHODS), name="method"),
        CheckConstraint(_in("status", STATUSES), name="status"),
        CheckConstraint("amount_cents > 0", name="amount_positive"),
        # AC1: the counter can never be the verifier.
        CheckConstraint("counted_by <> verified_by", name="two_people"),
        CheckConstraint("method = 'cash' OR mpesa_ref IS NOT NULL", name="mpesa_ref_required"),
        CheckConstraint("method = 'mpesa' OR mpesa_ref IS NULL", name="cash_no_ref"),
        CheckConstraint("(status = 'verified') = (verified_at IS NOT NULL)", name="verified_at"),
        CheckConstraint(
            "(status = 'rejected') = (rejected_at IS NOT NULL AND reject_reason IS NOT NULL)",
            name="rejected_fields",
        ),
        Index("ix_collections_date", "date"),
        Index("ix_collections_member_id", "member_id"),
        Index("ix_collections_status", "status"),
        Index(
            "uq_collections_mpesa_ref",
            "mpesa_ref",
            unique=True,
            postgresql_where="mpesa_ref IS NOT NULL",
        ),
    )

    date: Mapped[date] = mapped_column(Date)
    service_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("services.id", ondelete="RESTRICT")
    )
    type: Mapped[str] = mapped_column(String(16))
    amount_cents: Mapped[int] = mapped_column(Integer)
    method: Mapped[str] = mapped_column(String(8))
    mpesa_ref: Mapped[str | None] = mapped_column(String(20))
    member_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id", ondelete="RESTRICT")
    )
    note: Mapped[str | None] = mapped_column(String(300))
    counted_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    verified_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(24), default="pending_verification")
    reject_reason: Mapped[str | None] = mapped_column(Text)
    rejected_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
