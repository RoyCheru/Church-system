"""Onboarding imports: sheet or register photos -> review -> members (Phase 3, ADR-033/034)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import Base
from app.models.base import Timestamps, UUIDPk


class ImportBatch(UUIDPk, Timestamps, Base):
    __tablename__ = "import_batches"
    __table_args__ = (
        CheckConstraint("source IN ('sheet','image')", name="source"),
        CheckConstraint(
            "status IN ('reading','review','completed','undone','failed','cancelled')",
            name="status",
        ),
        Index("ix_import_batches_created", "created_at"),
    )

    source: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10), default="review")
    filename: Mapped[str | None] = mapped_column(String(200))
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    # {"status": "member"|"visitor", "department_id": str|None}
    options: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # Sheet only, until commit: the parsed cell grid and the column mapping.
    grid: Mapped[list[list[str]] | None] = mapped_column(JSONB)
    header_row: Mapped[int | None] = mapped_column(Integer)
    mapping: Mapped[dict[str, str] | None] = mapped_column(JSONB)
    notes: Mapped[list[str]] = mapped_column(JSONB, default=list)
    counts: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    committed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    undone_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    pages: Mapped[list["ImportPage"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan", order_by="ImportPage.page_no"
    )


class ImportPage(UUIDPk, Timestamps, Base):
    """One photographed register page. Files live in private storage (ADR-004)."""

    __tablename__ = "import_pages"
    __table_args__ = (
        UniqueConstraint("batch_id", "page_no", name="uq_import_pages_batch_page"),
        CheckConstraint("status IN ('pending','done','failed')", name="status"),
        Index("ix_import_pages_read_at", "read_at"),
    )

    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("import_batches.id", ondelete="CASCADE")
    )
    page_no: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    error: Mapped[str | None] = mapped_column(Text)
    original_key: Mapped[str] = mapped_column(String(300))
    image_key: Mapped[str] = mapped_column(String(300))
    thumb_key: Mapped[str] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64))
    headings: Mapped[list[str]] = mapped_column(JSONB, default=list)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    model: Mapped[str | None] = mapped_column(String(80))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)

    batch: Mapped[ImportBatch] = relationship(back_populates="pages")


class ImportRow(UUIDPk, Timestamps, Base):
    """A person found in a sheet row or on a page. Nothing reaches ``members`` before commit."""

    __tablename__ = "import_rows"
    __table_args__ = (
        CheckConstraint("decision IN ('import','skip','merge')", name="decision"),
        CheckConstraint("gender IS NULL OR gender IN ('male','female')", name="gender"),
        CheckConstraint("age_group IS NULL OR age_group IN ('adult','child')", name="age_group"),
        Index("ix_import_rows_batch", "batch_id", "row_no"),
        Index("ix_import_rows_member", "resulting_member_id"),
    )

    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("import_batches.id", ondelete="CASCADE")
    )
    page_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("import_pages.id", ondelete="CASCADE")
    )
    row_no: Mapped[int] = mapped_column(Integer)
    raw: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    full_name: Mapped[str | None] = mapped_column(String(200))
    phone_raw: Mapped[str | None] = mapped_column(String(60))
    phone: Mapped[str | None] = mapped_column(String(16))
    location: Mapped[str | None] = mapped_column(String(120))
    gender: Mapped[str | None] = mapped_column(String(10))
    gender_raw: Mapped[str | None] = mapped_column(String(60))
    age_group: Mapped[str | None] = mapped_column(String(10))
    birth_year: Mapped[int | None] = mapped_column(Integer)
    section_heading: Mapped[str | None] = mapped_column(String(80))
    notes: Mapped[str | None] = mapped_column(Text)

    # Photo reading: overall and per-field confidence (0-100).
    confidence: Mapped[int | None] = mapped_column(Integer)
    field_confidence: Mapped[dict[str, int] | None] = mapped_column(JSONB)
    # Fields filled by a guess (gender, age_group): shown amber until a person confirms.
    guessed: Mapped[list[str]] = mapped_column(JSONB, default=list)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)

    duplicate_member_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id", ondelete="SET NULL")
    )
    duplicate_row_no: Mapped[int | None] = mapped_column(Integer)
    decision: Mapped[str] = mapped_column(String(10), default="import")

    resulting_member_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id", ondelete="SET NULL")
    )
    # Merge: the fields filled on the existing member, so undo can put them back.
    merged_fields: Mapped[list[str] | None] = mapped_column(JSONB)
