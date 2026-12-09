"""SMS messages, recipients, templates and the gateway phone's state (Phase 8, ADR-046/047)."""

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
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import Base
from app.models.base import SoftDelete, Timestamps, UUIDPk

MESSAGE_STATUSES = ("scheduled", "sending", "done", "cancelled")
RECIPIENT_STATUSES = ("queued", "submitted", "sent", "delivered", "failed", "skipped", "cancelled")
# Forward-only order (ADR-047). ``failed``, ``skipped`` and ``cancelled`` are terminal.
RECIPIENT_RANK = {"queued": 0, "submitted": 1, "sent": 2, "delivered": 3}
TEMPLATE_KINDS = (
    "custom",
    "welcome",
    "birthday",
    "child_birthday",
    "event_reminder",
    "we_missed_you",
)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class MessageTemplate(UUIDPk, Timestamps, SoftDelete, Base):
    __tablename__ = "message_templates"
    __table_args__ = (CheckConstraint(_in("kind", TEMPLATE_KINDS), name="kind"),)

    name: Mapped[str] = mapped_column(String(80))
    body: Mapped[str] = mapped_column(Text)
    # A kind other than custom is the text an automatic message uses (one live per kind).
    kind: Mapped[str] = mapped_column(String(16), default="custom", server_default="custom")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class Message(UUIDPk, Timestamps, Base):
    """One SMS to an audience. ``auto_key`` makes each automatic message happen once."""

    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint(_in("status", MESSAGE_STATUSES), name="status"),
        Index("ix_messages_status_scheduled", "status", "scheduled_for"),
        Index("ix_messages_created_at", "created_at"),
    )

    channel: Mapped[str] = mapped_column(String(10), default="sms", server_default="sms")
    title: Mapped[str] = mapped_column(String(120))
    audience: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    body: Mapped[str] = mapped_column(Text)
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("message_templates.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(10))
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(30), default="manual", server_default="manual")
    auto_key: Mapped[str | None] = mapped_column(String(120), unique=True)
    event_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("events.id", ondelete="SET NULL")
    )
    resend_of: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messages.id", ondelete="SET NULL")
    )
    rate_cents: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class MessageRecipient(Base):
    """One person's SMS. ``id`` is also the gateway message id (idempotency, ADR-047)."""

    __tablename__ = "message_recipients"
    __table_args__ = (
        UniqueConstraint("message_id", "member_id", name="uq_message_recipients_member"),
        CheckConstraint(_in("status", RECIPIENT_STATUSES), name="status"),
        Index("ix_message_recipients_message_status", "message_id", "status"),
        Index("ix_message_recipients_status_updated", "status", "updated_at"),
        Index("ix_message_recipients_member", "member_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    message_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messages.id", ondelete="RESTRICT")
    )
    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id", ondelete="RESTRICT")
    )
    phone: Mapped[str | None] = mapped_column(String(16))
    text: Mapped[str | None] = mapped_column(Text)
    units: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cost_cents: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(10))
    skip_reason: Mapped[str | None] = mapped_column(String(20))
    failure_reason: Mapped[str | None] = mapped_column(String(300))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SmsGatewayState(Base):
    """Singleton (id = 1): what the server last heard from the church phone."""

    __tablename__ = "sms_gateway_state"
    __table_args__ = (CheckConstraint("id = 1", name="singleton"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    provider: Mapped[str] = mapped_column(String(20))
    device_id: Mapped[str | None] = mapped_column(String(40))
    device_name: Mapped[str | None] = mapped_column(String(120))
    phone_number: Mapped[str | None] = mapped_column(String(20))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(300))
    # Set when the "phone is quiet" alert went out; cleared when it checks in again.
    alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stale: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
