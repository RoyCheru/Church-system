"""People and departments.

Phase 1 creates these tables (schema only) because user→member links (ADR-020) and
department-scoped roles (ADR-010) depend on them. CRUD endpoints arrive in Phase 2.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import Base
from app.models.base import SoftDelete, Timestamps, UUIDPk


class Member(UUIDPk, Timestamps, SoftDelete, Base):
    __tablename__ = "members"
    __table_args__ = (
        CheckConstraint("gender IN ('male','female')", name="gender"),
        CheckConstraint("age_group IN ('adult','child')", name="age_group"),
        CheckConstraint("status IN ('visitor','member','inactive')", name="status"),
        CheckConstraint("consent_status IN ('pending','given','withdrawn')", name="consent_status"),
        CheckConstraint(
            "consent_method IS NULL OR consent_method IN ('form','verbal','paper','app')",
            name="consent_method",
        ),
        CheckConstraint("source IN ('manual','sheet','image','form','gate','seed')", name="source"),
        Index("ix_members_name_normalised", "name_normalised"),
        Index("ix_members_phone", "phone"),
        Index("ix_members_status", "status"),
    )

    full_name: Mapped[str] = mapped_column(String(200))
    name_normalised: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(16))
    location: Mapped[str | None] = mapped_column(String(120))
    gender: Mapped[str] = mapped_column(String(10))
    age_group: Mapped[str] = mapped_column(String(10), default="adult")
    birth_year: Mapped[int | None] = mapped_column(Integer)
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="member")
    first_visit_date: Mapped[date | None] = mapped_column(Date)
    invited_by_member_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id")
    )
    became_member_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    membership_approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", use_alter=True)
    )
    guardian_member_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id")
    )
    consent_status: Mapped[str] = mapped_column(String(10), default="pending")
    consent_given_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consent_method: Mapped[str | None] = mapped_column(String(10))
    consent_recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", use_alter=True)
    )
    sms_opt_out: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(10), default="manual")
    is_placeholder: Mapped[bool] = mapped_column(Boolean, default=False)
    anonymised_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", use_alter=True)
    )

    @property
    def category(self) -> str:
        """Computed, never stored (ADR-009)."""
        if self.age_group == "child":
            return "child"
        return "man" if self.gender == "male" else "woman"


def normalise_name(name: str) -> str:
    return " ".join(name.lower().split())


class Department(UUIDPk, Timestamps, SoftDelete, Base):
    __tablename__ = "departments"
    __table_args__ = (
        UniqueConstraint(
            "parent_id",
            "name",
            name="uq_departments_parent_name",
            postgresql_nulls_not_distinct=True,
        ),
    )

    name: Mapped[str] = mapped_column(String(120))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("departments.id")
    )
    description: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class DepartmentLeader(UUIDPk, Timestamps, Base):
    """Source of truth for department leadership (ADR-010)."""

    __tablename__ = "department_leaders"
    __table_args__ = (
        UniqueConstraint("department_id", "member_id", name="uq_department_leaders"),
        CheckConstraint("kind IN ('leader','assistant')", name="kind"),
    )

    department_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("departments.id", ondelete="CASCADE")
    )
    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(String(10))

    department: Mapped[Department] = relationship()
    member: Mapped[Member] = relationship()
