"""Users, sessions, roles and permissions (ADR-005, ADR-010, ADR-011)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.extensions import Base
from app.models.base import Timestamps, UUIDPk
from app.models.people import Department, Member


class User(UUIDPk, Timestamps, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("email IS NOT NULL OR phone IS NOT NULL", name="has_identifier"),
    )

    member_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id"), unique=True
    )
    email: Mapped[str | None] = mapped_column(String(254), unique=True)
    phone: Mapped[str | None] = mapped_column(String(16), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    member: Mapped[Member | None] = relationship(foreign_keys=[member_id])
    roles: Mapped[list["UserRole"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", foreign_keys="UserRole.user_id"
    )

    @validates("email")
    def _lower_email(self, _key: str, value: str | None) -> str | None:
        return value.strip().lower() if value else None

    @property
    def display_name(self) -> str:
        if self.member is not None:
            return self.member.full_name
        return self.email or self.phone or "User"


class AuthSession(UUIDPk, Timestamps, Base):
    """One row per refresh token. Rotation links tokens in a family; reuse revokes the family."""

    __tablename__ = "auth_sessions"
    __table_args__ = (Index("ix_auth_sessions_family", "family_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    family_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    ip: Mapped[str | None] = mapped_column(String(64))


class Permission(Base):
    __tablename__ = "permissions"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    description: Mapped[str] = mapped_column(String(200))
    group: Mapped[str] = mapped_column(String(40))
    is_sensitive: Mapped[bool] = mapped_column(Boolean, default=False)


class Role(UUIDPk, Timestamps, Base):
    __tablename__ = "roles"

    name: Mapped[str] = mapped_column(String(80), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)
    system_key: Mapped[str | None] = mapped_column(String(40), unique=True)

    permissions: Mapped[list["RolePermission"]] = relationship(
        cascade="all, delete-orphan", back_populates="role"
    )

    @property
    def permission_keys(self) -> set[str]:
        return {rp.permission_key for rp in self.permissions}


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True
    )
    permission_key: Mapped[str] = mapped_column(
        String(64), ForeignKey("permissions.key", ondelete="CASCADE"), primary_key=True
    )

    role: Mapped[Role] = relationship(back_populates="permissions")


class UserRole(UUIDPk, Timestamps, Base):
    __tablename__ = "user_roles"
    __table_args__ = (CheckConstraint("scope IN ('church','departments')", name="scope"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id", ondelete="RESTRICT"), index=True
    )
    scope: Mapped[str] = mapped_column(String(12))
    granted_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    derived_from_leadership: Mapped[bool] = mapped_column(Boolean, default=False)
    department_leader_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("department_leaders.id", ondelete="CASCADE"), unique=True
    )

    user: Mapped[User] = relationship(back_populates="roles", foreign_keys=[user_id])
    role: Mapped[Role] = relationship()
    departments: Mapped[list["UserRoleDepartment"]] = relationship(
        cascade="all, delete-orphan", back_populates="user_role"
    )

    @property
    def department_ids(self) -> set[uuid.UUID]:
        return {d.department_id for d in self.departments}


class UserRoleDepartment(Base):
    __tablename__ = "user_role_departments"

    user_role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("user_roles.id", ondelete="CASCADE"), primary_key=True
    )
    department_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("departments.id", ondelete="CASCADE"), primary_key=True
    )

    user_role: Mapped[UserRole] = relationship(back_populates="departments")
    department: Mapped[Department] = relationship()


class BishopHandover(UUIDPk, Timestamps, Base):
    """Two-person Bishop handover (ADR-031)."""

    __tablename__ = "bishop_handovers"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','confirmed','completed','rejected','cancelled')", name="status"
        ),
        Index(
            "uq_bishop_handovers_open",
            text("(true)"),
            unique=True,
            postgresql_where="status IN ('pending','confirmed')",
        ),
    )

    from_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    to_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(10), default="pending")
    note: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    previous_role_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id", ondelete="SET NULL")
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    from_user: Mapped[User] = relationship(foreign_keys=[from_user_id])
    to_user: Mapped[User] = relationship(foreign_keys=[to_user_id])
