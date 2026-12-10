"""Church settings, audit log and in-app notifications."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import Base
from app.models.base import Timestamps, UUIDPk


class ChurchSettings(Timestamps, Base):
    """Singleton row (id = 1)."""

    __tablename__ = "church_settings"
    __table_args__ = (CheckConstraint("id = 1", name="singleton"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    name: Mapped[str] = mapped_column(String(120))
    branch: Mapped[str | None] = mapped_column(String(80))
    location: Mapped[str | None] = mapped_column(String(160))
    logo_url: Mapped[str | None] = mapped_column(String(500))
    timezone: Mapped[str] = mapped_column(String(40), default="Africa/Nairobi")
    sms_sender_id: Mapped[str | None] = mapped_column(String(11))
    # Per-SMS cost for estimates (bundle rate, R-40); 0 = not set.
    sms_rate_cents: Mapped[int] = mapped_column(Integer, default=0)
    # The church phone that sends SMS (ADR-046), shown as "Sending via church phone".
    sms_phone_number: Mapped[str | None] = mapped_column(String(16))
    service_times: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    rules: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    auto_messages: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    alert_recipients: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    retention: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    import_limits: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # Absence rules count Sundays from here, or earlier Sundays with backfilled data (ADR-052).
    go_live_date: Mapped[date | None] = mapped_column(Date)


class AuditLog(UUIDPk, Base):
    """Append-only."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_entity", "entity", "entity_id"),
        Index("ix_audit_actor_at", "actor_id", "at"),
    )

    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(String(80))
    entity: Mapped[str] = mapped_column(String(60))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    ip: Mapped[str | None] = mapped_column(String(64))
    request_id: Mapped[str | None] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Notification(UUIDPk, Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_read", "user_id", "read_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(300))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
