"""Messages, templates, the phone's status and the gateway webhook (Phase 8, PRD 5.13).

Sending is church-wide: every route needs ``messages.send`` at church scope (templates:
``messages.templates.manage``). The webhook has no login; it is checked by signature.
"""

import json
import uuid
from datetime import datetime, timedelta
from typing import Any

from flask import Blueprint, g, request
from flask.typing import ResponseReturnValue
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select

from app.audit import service as audit
from app.authz.core import can_church
from app.common.http import current_user, load_current_user, paginate, parse_body, parse_uuid
from app.common.time import utcnow
from app.errors import ApiError, conflict, forbidden, not_found
from app.extensions import db, limiter
from app.messaging import audience as aud
from app.messaging import service as svc
from app.messaging.auto import ensure_default_templates
from app.models import Member, Message, MessageRecipient, MessageTemplate
from app.models.messaging import RECIPIENT_STATUSES, TEMPLATE_KINDS
from app.providers.sms import verify_signature

bp = Blueprint("messaging", __name__, url_prefix="/api/v1")


def _need(perm: str) -> None:
    user = load_current_user()
    if not can_church(user, perm):
        raise forbidden()


def _sender() -> None:
    _need("messages.send")


class TemplateBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    body: str = Field(min_length=1, max_length=1000)
    kind: str = "custom"

    @field_validator("kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        if v not in TEMPLATE_KINDS:
            raise ValueError("Unknown template kind.")
        return v


class TemplatePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    body: str | None = Field(default=None, min_length=1, max_length=1000)


class PreviewBody(BaseModel):
    audience: aud.Audience
    body: str = Field(default="", max_length=1000)


class SendBody(BaseModel):
    audience: aud.Audience
    body: str = Field(min_length=1, max_length=1000)
    title: str | None = Field(default=None, max_length=120)
    template_id: uuid.UUID | None = None
    schedule_at: datetime | None = None

    @field_validator("schedule_at")
    @classmethod
    def _aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("schedule_at needs a time zone.")
        return v


def _template_json(t: MessageTemplate) -> dict[str, Any]:
    return {"id": str(t.id), "name": t.name, "body": t.body, "kind": t.kind}


# --- templates --------------------------------------------------------------------------------


@bp.get("/message-templates")
def list_templates() -> dict[str, Any]:
    user = load_current_user()
    if not (can_church(user, "messages.send") or can_church(user, "messages.templates.manage")):
        raise forbidden()
    if ensure_default_templates():
        db.session.commit()
    rows = db.session.scalars(
        select(MessageTemplate)
        .where(MessageTemplate.deleted_at.is_(None))
        .order_by(MessageTemplate.kind != "custom", MessageTemplate.name)
    )
    return {"items": [_template_json(t) for t in rows]}


@bp.post("/message-templates")
def create_template() -> tuple[dict[str, Any], int]:
    _need("messages.templates.manage")
    body = parse_body(TemplateBody)
    t = MessageTemplate(
        name=body.name, body=body.body, kind=body.kind, created_by=current_user().id
    )
    db.session.add(t)
    db.session.flush()
    audit.record("message_template.created", "message_template", t.id, after=_template_json(t))
    db.session.commit()
    return _template_json(t), 201


def _template(template_id: str) -> MessageTemplate:
    t = db.session.get(MessageTemplate, parse_uuid(template_id))
    if t is None or t.deleted_at is not None:
        raise not_found("Template not found.")
    return t


@bp.patch("/message-templates/<template_id>")
def update_template(template_id: str) -> dict[str, Any]:
    _need("messages.templates.manage")
    t = _template(template_id)
    before = _template_json(t)
    patch = parse_body(TemplatePatch)
    if patch.name is not None:
        t.name = patch.name
    if patch.body is not None:
        t.body = patch.body
    audit.record(
        "message_template.updated", "message_template", t.id, before=before, after=_template_json(t)
    )
    db.session.commit()
    return _template_json(t)


@bp.delete("/message-templates/<template_id>")
def delete_template(template_id: str) -> tuple[str, int]:
    _need("messages.templates.manage")
    t = _template(template_id)
    t.deleted_at = utcnow()
    audit.record("message_template.deleted", "message_template", t.id, before=_template_json(t))
    db.session.commit()
    return "", 204


# --- composing --------------------------------------------------------------------------------


@bp.get("/messages/audiences")
def audiences() -> dict[str, Any]:
    _sender()
    return aud.chips()


@bp.post("/messages/preview")
def preview() -> dict[str, Any]:
    _sender()
    body = parse_body(PreviewBody)
    a = body.audience
    return svc.preview(body.body, svc.plan(aud.people(a)), frozenset(a.excluded_ids))


class AudiencePeopleBody(BaseModel):
    audience: aud.Audience


@bp.post("/messages/audience-people")
def audience_people() -> dict[str, Any]:
    """Everyone in the audience, to review before sending and untick (R-51, ADR-054)."""
    _sender()
    a = parse_body(AudiencePeopleBody).audience
    return {
        "items": [
            {
                "id": str(m.id),
                "full_name": m.full_name,
                "phone": m.phone,
                "skip_reason": aud.skip_reason(m),
            }
            for m in aud.people(a)
        ]
    }


@bp.get("/messaging/status")
def messaging_status() -> dict[str, Any]:
    user = load_current_user()
    if not (can_church(user, "messages.send") or can_church(user, "settings.manage")):
        raise forbidden()
    now = utcnow()
    checked = svc.gateway_state().checked_at
    if checked is None or now - checked > timedelta(minutes=2):
        svc.refresh_health(now)  # don't wait for the next tick to show the phone's state
    return svc.status(now)


@bp.post("/messages")
def send() -> tuple[dict[str, Any], int]:
    _sender()
    user = current_user()
    body = parse_body(SendBody)
    now = utcnow()
    if body.schedule_at is not None:
        if body.schedule_at < now - timedelta(minutes=1):
            raise ApiError(422, "validation_error", "Choose a time in the future.")
        if body.schedule_at > now + timedelta(days=180):
            raise ApiError(422, "validation_error", "Schedule within the next six months.")
    else:
        # Ask the gateway once more before refusing (the tick may be a while away).
        if not svc.is_healthy(svc.gateway_state(), now) and not svc.refresh_health(now):
            raise conflict(
                f"{svc.quiet_text(svc.gateway_state())} Check it is on, charging and online, "
                "or schedule the message.",
                reason="phone_offline",
            )
    if body.template_id is not None:
        _template(str(body.template_id))
    planned = svc.plan(aud.people(body.audience))
    left_out = frozenset(body.audience.excluded_ids)
    if not any(aud.reason_for(p.member, left_out) is None for p in planned):
        raise ApiError(422, "no_recipients", "Nobody in this audience can receive SMS.")
    left = sum(1 for p in planned if aud.reason_for(p.member, left_out) == "left_out")
    msg = svc.create(
        title=body.title or aud.label(body.audience),
        body=body.body,
        audience=body.audience.model_dump(mode="json"),
        planned=planned,
        user=user,
        schedule_at=body.schedule_at,
        template_id=body.template_id,
        left_out=left_out,
    )
    audit.record(
        "message.scheduled" if body.schedule_at else "message.sent",
        "message",
        msg.id,
        after={
            "audience": msg.audience,
            "people": len(planned),
            "left_out": left,
            "scheduled_for": msg.scheduled_for.isoformat() if msg.scheduled_for else None,
        },
    )
    db.session.commit()
    if body.schedule_at is None:
        # The first batch goes now; the cron tick hands over the rest (ADR-047).
        svc.hand_over(svc.settings().sms_batch_per_tick, msg.id)
        db.session.refresh(msg)
        svc.finish_messages(now)
    return svc.serialise([msg])[0], 201


# --- history ----------------------------------------------------------------------------------


def _message(message_id: str) -> Message:
    m = db.session.get(Message, parse_uuid(message_id))
    if m is None:
        raise not_found("Message not found.")
    return m


@bp.get("/messages")
def list_messages() -> dict[str, Any]:
    _sender()
    stmt = select(Message)
    status = request.args.get("status")
    if status:
        stmt = stmt.where(Message.status == status)
    rows, page = paginate(stmt.order_by(Message.created_at.desc()))
    return {"items": svc.serialise(rows), **page}


@bp.get("/messages/<message_id>")
def get_message(message_id: str) -> dict[str, Any]:
    _sender()
    return svc.serialise([_message(message_id)])[0]


@bp.get("/messages/<message_id>/recipients")
def recipients(message_id: str) -> dict[str, Any]:
    _sender()
    m = _message(message_id)
    stmt = (
        select(MessageRecipient)
        .join(Member, Member.id == MessageRecipient.member_id)
        .where(MessageRecipient.message_id == m.id)
    )
    status = request.args.get("status")
    if status:
        wanted = ["sent", "delivered"] if status == "sent" else [status]
        if any(s not in RECIPIENT_STATUSES for s in wanted):
            raise ApiError(422, "validation_error", "Unknown status.")
        stmt = stmt.where(MessageRecipient.status.in_(wanted))
    rows, page = paginate(stmt.order_by(Member.full_name))
    ids = [r.member_id for r in rows]
    names = {
        mid: name
        for mid, name in db.session.execute(
            select(Member.id, Member.full_name).where(Member.id.in_(ids))
        )
    }
    items = [
        {
            "id": str(r.id),
            "member_id": str(r.member_id),
            "name": names.get(r.member_id),
            "phone": r.phone,
            "status": r.status,
            "skip_reason": r.skip_reason,
            "failure_reason": r.failure_reason,
            "units": r.units,
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]
    return {"items": items, **page}


@bp.post("/messages/<message_id>/cancel")
def cancel(message_id: str) -> dict[str, Any]:
    _sender()
    m = _message(message_id)
    if m.status not in ("scheduled", "sending"):
        raise conflict("This message has finished; it can't be cancelled.")
    n = svc.cancel(m, utcnow())
    audit.record("message.cancelled", "message", m.id, after={"cancelled": n})
    db.session.commit()
    return svc.serialise([m])[0]


@bp.post("/messages/<message_id>/resend-failed")
def resend_failed(message_id: str) -> tuple[dict[str, Any], int]:
    _sender()
    m = _message(message_id)
    people = svc.failed_members(m)
    if not people:
        raise conflict("No failed numbers to resend.")
    now = utcnow()
    if not svc.is_healthy(svc.gateway_state(), now) and not svc.refresh_health(now):
        raise conflict(
            f"{svc.quiet_text(svc.gateway_state())} Resend when it is back online.",
            reason="phone_offline",
        )
    new = svc.create(
        title=f"Resend: {m.title}"[:120],
        body=m.body,
        audience={"kind": "resend", "message_id": str(m.id)},
        planned=svc.plan(people),
        user=current_user(),
        template_id=m.template_id,
        resend_of=m.id,
    )
    audit.record(
        "message.resent", "message", new.id, after={"of": str(m.id), "people": len(people)}
    )
    db.session.commit()
    svc.hand_over(svc.settings().sms_batch_per_tick, new.id)
    svc.finish_messages(now)
    db.session.refresh(new)
    return svc.serialise([new])[0], 201


# --- gateway webhook (no login: signed) ----------------------------------------------------------


@bp.post("/webhooks/sms/android")
@limiter.exempt
def android_webhook() -> ResponseReturnValue:
    g.pop("current_user", None)  # no login here: audit entries have no actor
    key = svc.settings().android_sms_signing_key
    raw = request.get_data(cache=True)
    now = utcnow()
    if not key or not verify_signature(
        raw, request.headers.get("X-Signature"), request.headers.get("X-Timestamp"), key, now
    ):
        raise ApiError(401, "bad_signature", "Signature missing or wrong.")
    try:
        envelope = json.loads(raw)
        event = str(envelope["event"])
        payload = envelope.get("payload") or {}
        if not isinstance(payload, dict):
            raise TypeError
    except (ValueError, KeyError, TypeError) as exc:
        raise ApiError(400, "bad_request", "Not a gateway event.") from exc
    try:
        outcome = svc.apply_report(event, payload, now)
    except ValidationError as exc:  # pragma: no cover - defensive
        raise ApiError(400, "bad_request", "Not a gateway event.") from exc
    db.session.commit()
    return {"ok": True, "outcome": outcome}, 200
