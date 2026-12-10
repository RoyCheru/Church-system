"""The sending pipeline (ADR-047) and the church phone's health (ADR-046).

A message's people become ``message_recipients`` (one per person, unique). ``dispatch`` hands
queued recipients to the gateway in batches, claiming each with ``FOR UPDATE SKIP LOCKED``; the
recipient id is the gateway message id, so a retried hand-over is never sent twice. The phone
paces the actual sending (R-41). Statuses only move forward.
"""

import logging
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from flask import current_app
from sqlalchemy import func, select

from app.audit import service as audit
from app.common.time import NAIROBI, utcnow
from app.config import Settings
from app.extensions import db
from app.messaging import text as tx
from app.models import (
    ChurchSettings,
    Member,
    Message,
    MessageRecipient,
    SmsGatewayState,
    User,
)
from app.models.messaging import RECIPIENT_RANK
from app.notifications.service import church_holders, notify
from app.providers import sms_gateway
from app.providers.sms import SendResult, SmsError, SmsProvider, SmsTemporaryError

log = logging.getLogger(__name__)

TERMINAL = ("delivered", "failed", "skipped", "cancelled")


def settings() -> Settings:
    s: Settings = current_app.extensions["settings"]
    return s


def church() -> ChurchSettings:
    row = db.session.get(ChurchSettings, 1)
    if row is None:
        raise RuntimeError("Church settings missing; run `flask sync-permissions`.")
    return row


# --- creating ----------------------------------------------------------------------------------


@dataclass
class Planned:
    member: Member
    values: dict[str, str]


def plan(people: Iterable[Member], extra: dict[str, str] | None = None) -> list[Planned]:
    name = church().name
    return [
        Planned(p, {"first_name": tx.first_name(p.full_name), "church": name, **(extra or {})})
        for p in people
    ]


def preview(
    body: str, planned: list[Planned], left_out: frozenset[uuid.UUID] = frozenset()
) -> dict[str, Any]:
    from app.messaging.audience import reason_for

    reasons: dict[str, int] = {}
    reachable = 0
    for p in planned:
        r = reason_for(p.member, left_out)
        if r:
            reasons[r] = reasons.get(r, 0) + 1
        else:
            reachable += 1
    sample_values = (
        planned[0].values if planned else {"first_name": "Grace", "church": church().name}
    )
    sample = tx.render(body, sample_values)
    u = tx.units(sample)
    rate = church().sms_rate_cents or 0
    return {
        "people": len(planned),
        "recipients": reachable,
        "skipped": reasons,
        "chars": u.chars,
        "units": u.units,
        "unicode": u.unicode,
        "sample": sample,
        "rate_cents": rate,
        "cost_cents": reachable * u.units * rate,
    }


def create(
    *,
    title: str,
    body: str,
    audience: dict[str, Any],
    planned: list[Planned],
    user: User | None,
    schedule_at: datetime | None = None,
    template_id: uuid.UUID | None = None,
    source: str = "manual",
    auto_key: str | None = None,
    event_id: uuid.UUID | None = None,
    resend_of: uuid.UUID | None = None,
    left_out: frozenset[uuid.UUID] = frozenset(),
) -> Message:
    """Create the message and its recipients. The caller commits (and may hand over at once).

    ``left_out``: people the sender unticked; they get a skipped row and no SMS (ADR-054).
    """
    from app.messaging.audience import reason_for

    now = utcnow()
    rate = church().sms_rate_cents or 0
    msg = Message(
        title=title[:120],
        audience=audience,
        body=body,
        template_id=template_id,
        status="scheduled" if schedule_at else "sending",
        scheduled_for=schedule_at,
        started_at=None if schedule_at else now,
        source=source,
        auto_key=auto_key,
        event_id=event_id,
        resend_of=resend_of,
        rate_cents=rate,
        created_by=user.id if user else None,
    )
    db.session.add(msg)
    db.session.flush()
    seen: set[uuid.UUID] = set()
    for p in planned:
        if p.member.id in seen:
            continue
        seen.add(p.member.id)
        reason = reason_for(p.member, left_out)
        text = None if reason else tx.render(body, p.values)
        u = tx.units(text).units if text else 0
        db.session.add(
            MessageRecipient(
                id=uuid.uuid4(),
                message_id=msg.id,
                member_id=p.member.id,
                phone=None if reason else p.member.phone,
                text=text,
                units=u,
                cost_cents=u * rate,
                status="skipped" if reason else "queued",
                skip_reason=reason,
                updated_at=now,
            )
        )
    db.session.flush()
    if not schedule_at:
        _finish_if_done(msg, now)
    return msg


# --- handing over -----------------------------------------------------------------------------


def _claim(limit: int, message_id: uuid.UUID | None = None) -> list[MessageRecipient]:
    stmt = (
        select(MessageRecipient)
        .join(Message, Message.id == MessageRecipient.message_id)
        .where(MessageRecipient.status == "queued", Message.status == "sending")
        .order_by(Message.started_at, MessageRecipient.id)
        .limit(limit)
        .with_for_update(of=MessageRecipient, skip_locked=True)
    )
    if message_id is not None:
        stmt = stmt.where(MessageRecipient.message_id == message_id)
    return list(db.session.scalars(stmt))


def apply_state(r: MessageRecipient, state: str, at: datetime, reason: str | None = None) -> bool:
    """Move a recipient forward only (ADR-047). Returns True if it changed."""
    if r.status in TERMINAL:
        return False
    if state == "failed":
        r.status, r.failed_at, r.failure_reason = "failed", at, (reason or "Failed")[:300]
    elif RECIPIENT_RANK.get(state, -1) > RECIPIENT_RANK.get(r.status, -1):
        r.status = state
        if state == "submitted":
            r.submitted_at = r.submitted_at or at
        elif state == "sent":
            r.sent_at = r.sent_at or at
        elif state == "delivered":
            r.sent_at = r.sent_at or at
            r.delivered_at = at
    else:
        return False
    r.updated_at = at
    return True


def hand_over(limit: int, message_id: uuid.UUID | None = None) -> dict[str, int]:
    """Hand up to ``limit`` queued recipients to the gateway. Commits after each one.

    A temporary error (gateway busy or unreachable) stops this batch; the rest stay queued for
    the next tick. Nothing is lost if the process dies: the gateway refuses a repeated id.
    """
    provider = sms_provider_now()
    done = failed = 0
    for _ in range(limit):
        batch = _claim(1, message_id)
        if not batch:
            break
        r = batch[0]
        now = utcnow()
        r.attempts += 1
        if not r.phone or not r.text:
            apply_state(r, "failed", now, "No phone number")
            failed += 1
            db.session.commit()
            continue
        try:
            result: SendResult = provider.send(str(r.id), r.phone, r.text)
        except SmsTemporaryError as exc:
            r.updated_at = now
            db.session.commit()
            log.warning("sms hand-over paused", extra={"reason": str(exc)})
            break
        except SmsError as exc:
            apply_state(r, "failed", now, str(exc))
            failed += 1
        else:
            apply_state(r, "submitted", now)
            if result.state != "submitted":
                apply_state(r, result.state, now, result.reason)
            done += 1
            failed += r.status == "failed"
        db.session.commit()
    return {"handed_over": done, "failed": failed}


def sms_provider_now() -> SmsProvider:
    return sms_gateway()


def _finish_if_done(msg: Message, now: datetime) -> None:
    left = db.session.scalar(
        select(func.count())
        .select_from(MessageRecipient)
        .where(
            MessageRecipient.message_id == msg.id,
            MessageRecipient.status.in_(("queued", "submitted")),
        )
    )
    if not left and msg.status == "sending":
        msg.status = "done"
        msg.finished_at = now


def start_due(now: datetime) -> int:
    rows = db.session.scalars(
        select(Message)
        .where(Message.status == "scheduled", Message.scheduled_for <= now)
        .with_for_update(skip_locked=True)
    ).all()
    for m in rows:
        m.status, m.started_at = "sending", now
    db.session.commit()
    return len(rows)


def poll_stuck(now: datetime, limit: int = 50) -> int:
    """Ask the gateway about recipients whose report never came (webhook missed)."""
    cutoff = now - timedelta(minutes=settings().sms_poll_after_minutes)
    rows = db.session.scalars(
        select(MessageRecipient)
        .where(
            MessageRecipient.status.in_(("submitted", "sent")),
            MessageRecipient.updated_at < cutoff,
        )
        .order_by(MessageRecipient.updated_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    provider = sms_provider_now()
    changed = 0
    for r in rows:
        try:
            result = provider.status(str(r.id))
        except SmsTemporaryError:
            break
        if result is None:
            r.updated_at = now  # not known to the gateway yet: look again later
            continue
        changed += apply_state(r, result.state, now, result.reason)
        if r.status in ("submitted", "sent"):
            r.updated_at = now
    db.session.commit()
    return changed


def finish_messages(now: datetime) -> None:
    for m in db.session.scalars(select(Message).where(Message.status == "sending")).all():
        _finish_if_done(m, now)
    db.session.commit()


def dispatch(now: datetime | None = None) -> dict[str, Any]:
    """One tick: phone health, due scheduled messages, hand-over, polling, finishing."""
    now = now or utcnow()
    healthy = refresh_health(now)
    started = start_due(now)
    from app.messaging import auto

    reminders = auto.event_reminders(now)
    out: dict[str, Any] = {"healthy": healthy, "started": started, "reminders": reminders}
    if healthy:
        out.update(hand_over(settings().sms_batch_per_tick))
    out["polled"] = poll_stuck(now)
    finish_messages(now)
    return out


# --- delivery reports (webhook) ----------------------------------------------------------------


def apply_report(event: str, payload: dict[str, Any], now: datetime) -> str:
    """Apply one gateway webhook. Returns what happened, for the log."""
    if event == "system:ping":
        state = gateway_state()
        state.last_seen_at = now
        _healthy_again(state)
        return "ping"
    if event == "sms:received":
        return _maybe_opt_out(str(payload.get("sender") or ""), str(payload.get("message") or ""))
    states = {"sms:sent": "sent", "sms:delivered": "delivered", "sms:failed": "failed"}
    if event not in states:
        return "ignored"
    try:
        rid = uuid.UUID(str(payload.get("messageId")))
    except ValueError:
        return "unknown"
    r = db.session.get(MessageRecipient, rid, with_for_update=True)
    if r is None:
        return "unknown"
    reason = payload.get("reason")
    changed = apply_state(r, states[event], now, reason if isinstance(reason, str) else None)
    return "applied" if changed else "unchanged"


STOP_WORDS = {"STOP", "STOP.", "STOPALL", "UNSUBSCRIBE", "SIMAMA"}


def _maybe_opt_out(sender: str, message: str) -> str:
    """A reply STOP from a member's phone opts them out (ADR-021)."""
    from app.common.phone import normalise_phone

    if message.strip().upper() not in STOP_WORDS:
        return "ignored"
    phone = normalise_phone(sender)
    if not phone:
        return "ignored"
    people = db.session.scalars(
        select(Member).where(Member.phone == phone, Member.deleted_at.is_(None))
    ).all()
    for m in people:
        if not m.sms_opt_out:
            m.sms_opt_out = True
            audit.record("member.sms_opt_out", "member", m.id, after={"via": "sms_reply"})
    return "opted_out" if people else "ignored"


# --- the church phone's health ----------------------------------------------------------------


def gateway_state() -> SmsGatewayState:
    state = db.session.get(SmsGatewayState, 1)
    if state is None:
        state = SmsGatewayState(id=1, provider=settings().sms_provider)
        db.session.add(state)
        db.session.flush()
    return state


def is_healthy(state: SmsGatewayState, now: datetime) -> bool:
    limit = timedelta(minutes=settings().sms_health_minutes)
    return state.last_seen_at is not None and now - state.last_seen_at <= limit


def refresh_health(now: datetime) -> bool:
    """Ask the gateway when the phone last checked in; alert once when it goes quiet."""
    state = gateway_state()
    state.provider = settings().sms_provider
    try:
        device = sms_provider_now().device()
    except SmsTemporaryError as exc:
        state.last_error = str(exc)[:300]
        device = None
    else:
        state.last_error = None if device else "No phone is linked to the gateway account."
    state.checked_at = now
    if device is not None:
        state.device_id, state.device_name = device.id, device.name
        state.phone_number = device.phone_number or state.phone_number
        if device.last_seen and (
            state.last_seen_at is None or device.last_seen > state.last_seen_at
        ):
            state.last_seen_at = device.last_seen
    healthy = is_healthy(state, now)
    if healthy:
        _healthy_again(state)
    elif not state.stale:
        state.stale = True
        state.alerted_at = now
        _alert_quiet(state)
    db.session.commit()
    return healthy


def _healthy_again(state: SmsGatewayState) -> None:
    state.stale = False
    state.alerted_at = None


def quiet_text(state: SmsGatewayState) -> str:
    if state.last_seen_at is None:
        return "The church phone hasn't checked in yet."
    when = state.last_seen_at.astimezone(NAIROBI)
    return f"The church phone hasn't checked in since {when:%-d %b, %H:%M}."


def _alert_quiet(state: SmsGatewayState) -> None:
    users = church_holders("settings.manage") | church_holders("messages.send")
    notify(
        users,
        "messaging.phone_quiet",
        quiet_text(state),
        "Check it is on, charging and online, with the gateway app running.",
        link="/messages",
    )


def phone_number() -> str | None:
    return church().sms_phone_number or gateway_state().phone_number


def status(now: datetime) -> dict[str, Any]:
    state = gateway_state()
    healthy = is_healthy(state, now)
    return {
        "provider": settings().sms_provider,
        "phone_number": phone_number(),
        "device_name": state.device_name,
        "last_seen_at": state.last_seen_at.isoformat() if state.last_seen_at else None,
        "checked_at": state.checked_at.isoformat() if state.checked_at else None,
        "healthy": healthy,
        "message": None if healthy else quiet_text(state),
        "last_error": state.last_error,
        "rate_cents": church().sms_rate_cents or 0,
    }


# --- reading ----------------------------------------------------------------------------------


def totals(message_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, int]]:
    out: dict[uuid.UUID, dict[str, int]] = {mid: {} for mid in message_ids}
    if not message_ids:
        return out
    for mid, st, n, units, cost in db.session.execute(
        select(
            MessageRecipient.message_id,
            MessageRecipient.status,
            func.count(),
            func.coalesce(func.sum(MessageRecipient.units), 0),
            func.coalesce(func.sum(MessageRecipient.cost_cents), 0),
        )
        .where(MessageRecipient.message_id.in_(message_ids))
        .group_by(MessageRecipient.message_id, MessageRecipient.status)
    ):
        t = out[mid]
        t[st] = n
        if st not in ("skipped", "cancelled"):
            t["units"] = t.get("units", 0) + int(units)
            t["cost_cents"] = t.get("cost_cents", 0) + int(cost)
    return out


def serialise(messages: list[Message]) -> list[dict[str, Any]]:
    t = totals([m.id for m in messages])
    names: dict[uuid.UUID, str] = {}
    creators = {m.created_by for m in messages if m.created_by}
    if creators:
        for uid, name, email in db.session.execute(
            select(User.id, Member.full_name, User.email)
            .join(Member, Member.id == User.member_id, isouter=True)
            .where(User.id.in_(list(creators)))
        ):
            names[uid] = name or email or "Someone"
    out = []
    for m in messages:
        c = t.get(m.id, {})
        to_send = sum(c.get(k, 0) for k in ("queued", "submitted", "sent", "delivered", "failed"))
        out.append(
            {
                "id": str(m.id),
                "title": m.title,
                "body": m.body,
                "audience": m.audience,
                "status": m.status,
                "source": m.source,
                "scheduled_for": m.scheduled_for.isoformat() if m.scheduled_for else None,
                "started_at": m.started_at.isoformat() if m.started_at else None,
                "finished_at": m.finished_at.isoformat() if m.finished_at else None,
                "created_at": m.created_at.isoformat(),
                "created_by": names.get(m.created_by) if m.created_by else None,
                "event_id": str(m.event_id) if m.event_id else None,
                "resend_of": str(m.resend_of) if m.resend_of else None,
                "counts": {
                    "total": to_send,
                    "queued": c.get("queued", 0),
                    "submitted": c.get("submitted", 0),
                    "sent": c.get("sent", 0) + c.get("delivered", 0),
                    "delivered": c.get("delivered", 0),
                    "failed": c.get("failed", 0),
                    "skipped": c.get("skipped", 0),
                    "cancelled": c.get("cancelled", 0),
                },
                "units": c.get("units", 0),
                "cost_cents": c.get("cost_cents", 0),
            }
        )
    return out


def cancel(msg: Message, now: datetime) -> int:
    """Stop what hasn't been handed over yet. Already handed over SMS can't be recalled."""
    rows = db.session.scalars(
        select(MessageRecipient)
        .where(MessageRecipient.message_id == msg.id, MessageRecipient.status == "queued")
        .with_for_update(skip_locked=True)
    ).all()
    for r in rows:
        r.status, r.updated_at = "cancelled", now
    msg.status = "cancelled" if msg.status == "scheduled" else msg.status
    if msg.status == "sending":
        _finish_if_done(msg, now)
        if msg.status == "sending":  # some still being handed over right now
            msg.status = "done"
            msg.finished_at = now
    return len(rows)


def failed_members(msg: Message) -> list[Member]:
    ids = select(MessageRecipient.member_id).where(
        MessageRecipient.message_id == msg.id, MessageRecipient.status == "failed"
    )
    return list(
        db.session.scalars(
            select(Member).where(
                Member.id.in_(ids), Member.deleted_at.is_(None), Member.anonymised_at.is_(None)
            )
        )
    )
