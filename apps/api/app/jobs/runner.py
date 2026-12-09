"""Job runner: a ``jobs`` table driven by an external cron tick (ADR-006).

Each tick (1) enqueues the periodic jobs that are due, keyed so a second tick in the same
period adds nothing, then (2) runs pending jobs one at a time with ``FOR UPDATE SKIP LOCKED``
until the time budget is spent. Every job must be idempotent: it may run more than once.
"""

import logging
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert

from app.attendance import services as svc
from app.common.time import NAIROBI, utcnow
from app.extensions import db
from app.models import Job

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
STALE_AFTER = timedelta(minutes=10)  # a "running" job older than this crashed mid-way


def _ensure_meetings(payload: dict[str, Any]) -> dict[str, Any]:
    from app.meetings import service as mtg  # local: keeps the runner light at import

    start = utcnow().astimezone(NAIROBI).date()
    return {"created": mtg.ensure_meetings(start, int(payload.get("days", mtg.AHEAD_DAYS)))}


def _lock_registers(payload: dict[str, Any]) -> dict[str, Any]:
    from app.meetings import service as mtg

    return {"locked": mtg.stamp_locks()}


def _ensure_services(payload: dict[str, Any]) -> dict[str, Any]:
    start = svc.nairobi_today()
    created = svc.ensure_services(start, int(payload.get("days", 7)))
    return {"created": created}


def _run_followups(payload: dict[str, Any]) -> dict[str, Any]:
    from app.followups import alerts, engine

    now = utcnow()
    result = engine.run(now)
    sent = alerts.notify_new(now)
    return {**result.as_dict(), "notified": sent}


def _followup_digest(payload: dict[str, Any]) -> dict[str, Any]:
    from app.followups import alerts

    return {"notified": alerts.digest(utcnow())}


def _messages_dispatch(payload: dict[str, Any]) -> dict[str, Any]:
    from app.messaging import service as msg

    return msg.dispatch(utcnow())


def _messages_auto(payload: dict[str, Any]) -> dict[str, Any]:
    from app.messaging import auto

    return auto.daily(utcnow())


HANDLERS: dict[str, Callable[[dict[str, Any]], dict[str, Any] | None]] = {
    "services.ensure": _ensure_services,
    "meetings.ensure": _ensure_meetings,
    "meetings.lock": _lock_registers,
    "followups.run": _run_followups,
    "followups.digest": _followup_digest,
    "messages.auto": _messages_auto,
    "messages.dispatch": _messages_dispatch,
}


@dataclass(frozen=True)
class Periodic:
    kind: str
    # The period this run belongs to; one job per key, however many ticks arrive.
    key: Callable[[datetime], str]
    payload: dict[str, Any]
    # Whether this period's run is due yet (most are due as soon as the period starts).
    due: Callable[[datetime], bool] = lambda now: True


def _hour(now: datetime) -> str:
    return now.astimezone(NAIROBI).strftime("%Y-%m-%dT%H")


def _iso_week(now: datetime) -> str:
    year, week, _ = now.astimezone(NAIROBI).isocalendar()
    return f"{year}-W{week:02d}"


def _minute(now: datetime) -> str:
    return now.astimezone(NAIROBI).strftime("%Y-%m-%dT%H:%M")


def _day(now: datetime) -> str:
    return now.astimezone(NAIROBI).strftime("%Y-%m-%d")


def _after_8am(now: datetime) -> bool:
    return now.astimezone(NAIROBI).hour >= 8


def _after_monday_8am(now: datetime) -> bool:
    """The Monday digest (PRD 5.12) is due from Monday 08:00 Nairobi for the rest of the week."""
    local = now.astimezone(NAIROBI)
    return local.isoweekday() > 1 or local.hour >= 8


PERIODIC: tuple[Periodic, ...] = (
    Periodic(
        "services.ensure",
        lambda now: now.astimezone(NAIROBI).strftime("%Y-%m-%dT%H"),  # hourly
        {"days": 7},
    ),
    Periodic(
        "meetings.ensure",
        lambda now: now.astimezone(NAIROBI).strftime("%Y-%m-%dT%H"),  # hourly
        {"days": 14},
    ),
    Periodic(
        "meetings.lock",
        lambda now: now.astimezone(NAIROBI).strftime("%Y-%m-%dT%H"),  # hourly
        {},
    ),
    Periodic("followups.run", _hour, {}),  # hourly; idempotent (ADR-044)
    Periodic("followups.digest", _iso_week, {}, _after_monday_8am),  # weekly
    Periodic("messages.auto", _day, {}, _after_8am),  # daily from 08:00 Nairobi
    # Every tick: phone health, scheduled messages, hand-over, polling (ADR-047).
    Periodic("messages.dispatch", _minute, {}),
)


def enqueue(kind: str, dedupe_key: str, payload: dict[str, Any], run_at: datetime) -> bool:
    stmt = (
        insert(Job)
        .values(kind=kind, dedupe_key=dedupe_key, payload=payload, run_at=run_at, status="pending")
        .on_conflict_do_nothing(index_elements=["dedupe_key"])
        .returning(Job.id)
    )
    return db.session.execute(stmt).scalar() is not None


def enqueue_due(now: datetime) -> int:
    n = sum(
        enqueue(p.kind, f"{p.kind}:{p.key(now)}", p.payload, now) for p in PERIODIC if p.due(now)
    )
    db.session.commit()
    return n


def _claim(now: datetime) -> Job | None:
    job = db.session.scalar(
        select(Job)
        .where(
            or_(
                (Job.status == "pending") & (Job.run_at <= now),
                (Job.status == "running") & (Job.locked_at < now - STALE_AFTER),
            )
        )
        .order_by(Job.run_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    job.status = "running"
    job.locked_at = now
    job.attempts += 1
    db.session.commit()
    return job


def run_one(job: Job) -> None:
    handler = HANDLERS.get(job.kind)
    try:
        if handler is None:
            raise RuntimeError(f"No handler for job kind {job.kind!r}")
        handler(dict(job.payload or {}))
        job.status = "done"
        job.finished_at = utcnow()
        job.last_error = None
        db.session.commit()
    except Exception:
        db.session.rollback()
        job = db.session.get(Job, job.id) or job
        job.last_error = traceback.format_exc(limit=5)[-2000:]
        if job.attempts >= MAX_ATTEMPTS:
            job.status = "failed"
            job.finished_at = utcnow()
            log.error("job failed", extra={"kind": job.kind, "job_id": str(job.id)})
        else:
            job.status = "pending"
            job.run_at = utcnow() + timedelta(minutes=5 * job.attempts)
        job.locked_at = None
        db.session.commit()


def tick(budget_seconds: float = 20.0) -> dict[str, int]:
    """One cron tick. Returns counts for the log and the caller."""
    started = time.monotonic()
    enqueued = enqueue_due(utcnow())
    ran = failed = 0
    while time.monotonic() - started < budget_seconds:
        job = _claim(utcnow())
        if job is None:
            break
        run_one(job)
        ran += 1
        failed += job.status != "done"
    return {"enqueued": enqueued, "ran": ran, "not_done": failed}
