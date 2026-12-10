"""Recording past Sundays (R-50 B, ADR-052).

Holders of ``attendance.backfill`` (church scope) tick who was present at a past Sunday, either per
service or per person. Ticks become check-ins with ``method = backfill``; unticking voids only a
backfilled check-in (never a gate one). Only Sundays in the window, on or before today, are open:
the current month and ``backfill_previous_months`` before it.

A backfilled check-in counts like any other. It closes the person's open Sunday follow-ups that
started before that Sunday, and brings an inactive person back if the Sunday is recent, but it
sends nothing and notifies no one (Q-50b).
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, select

from app.attendance import services as svc
from app.attendance.sync import void
from app.audit import service as audit
from app.common.phone import normalise_phone
from app.common.time import NAIROBI, utcnow
from app.errors import ApiError
from app.extensions import db
from app.followups import config as fconfig
from app.followups import engine
from app.members.scope import live_member
from app.models import AuditLog, Followup, Member, Service, ServiceAttendance, User, normalise_name
from app.reports import metrics as mx

CORRECTION = "backfill correction"
DEFAULT_SUNDAY_TIME = time(9, 0)


def previous_months() -> int:
    return mx.rule("backfill_previous_months", 1)


def window(today: date) -> tuple[date, date]:
    return mx.add_months(mx.month_start(today), -previous_months()), today


def sundays_in_window(today: date) -> list[date]:
    start, end = window(today)
    first = start + timedelta(days=(6 - start.weekday()) % 7)
    out = []
    while first <= end:
        out.append(first)
        first += timedelta(days=7)
    return out


def check_day(day: date, today: date) -> None:
    start, end = window(today)
    if day.weekday() != 6:
        raise ApiError(422, "validation_error", "Choose a Sunday.")
    if not start <= day <= end:
        raise ApiError(
            422,
            "outside_window",
            "Past attendance can only be recorded for Sundays this month"
            + (" and last month." if previous_months() == 1 else " and the months allowed."),
        )


def services_on(day: date) -> list[Service]:
    return list(
        db.session.scalars(select(Service).where(Service.date == day).order_by(Service.start_time))
    )


def set_up_sunday(day: date, user: User) -> list[Service]:
    """A past Sunday's services from the service times in settings (or one, if none apply)."""
    existing = services_on(day)
    if existing:
        return existing
    svc.ensure_services(day)
    db.session.flush()
    made = services_on(day)
    if not made:
        made = [svc.create_adhoc(day, DEFAULT_SUNDAY_TIME, "Sunday service", user.id)]
    for s in made:
        audit.record(
            "service.created", "service", s.id, after={**svc.serialise(s), "backfill": True}
        )
    return made


def sundays_view(today: date) -> list[dict[str, Any]]:
    days = sundays_in_window(today)
    rows = (
        db.session.execute(
            select(Service.date, Service.id, func.count(ServiceAttendance.id))
            .outerjoin(
                ServiceAttendance,
                (ServiceAttendance.service_id == Service.id)
                & ServiceAttendance.voided_at.is_(None),
            )
            .where(Service.date.in_(days))
            .group_by(Service.date, Service.id)
        ).all()
        if days
        else []
    )
    by_day: dict[date, list[uuid.UUID]] = {}
    present: dict[date, int] = {}
    for day, sid, n in rows:
        by_day.setdefault(day, []).append(sid)
        present[day] = present.get(day, 0) + int(n)
    return [
        {
            "date": d.isoformat(),
            "services": [svc.serialise(s) for s in services_on(d)] if d in by_day else [],
            "checkins": present.get(d, 0),
        }
        for d in reversed(days)
    ]


# --- writing ---------------------------------------------------------------------------------


def _live_rows(service_ids: list[uuid.UUID]) -> list[ServiceAttendance]:
    if not service_ids:
        return []
    return list(
        db.session.scalars(
            select(ServiceAttendance).where(
                ServiceAttendance.service_id.in_(service_ids), ServiceAttendance.voided_at.is_(None)
            )
        )
    )


def _people(ids: set[uuid.UUID]) -> dict[uuid.UUID, Member]:
    if not ids:
        return {}
    rows = db.session.scalars(
        select(Member).where(Member.id.in_(ids), live_member(), Member.is_placeholder.is_(False))
    )
    return {m.id: m for m in rows}


def _came_back(member_id: uuid.UUID, day: date, user: User, today: date) -> None:
    """Close Sunday follow-ups that began before ``day``; reactivate if ``day`` is recent."""
    ids = db.session.scalars(
        select(Followup.id).where(
            Followup.member_id == member_id,
            Followup.status == "open",
            Followup.kind.in_(engine.SUNDAY_KINDS),
            (Followup.anchor_date.is_(None)) | (Followup.anchor_date < day),
        )
    ).all()
    engine.close_for_member_ids(list(ids), "auto_returned", utcnow(), user.id)
    if day >= today - timedelta(weeks=fconfig.rules().inactive_after_weeks):
        engine.reactivate(member_id)


@dataclass
class Saved:
    added: int = 0
    removed: int = 0

    def as_dict(self) -> dict[str, int]:
        return {"added": self.added, "removed": self.removed}


def _add(service: Service, member_id: uuid.UUID, user: User, today: date) -> None:
    at = datetime.combine(service.date, service.start_time, NAIROBI)
    db.session.add(
        ServiceAttendance(
            id=uuid.uuid4(),
            service_id=service.id,
            member_id=member_id,
            checked_in_at=at,
            checked_in_by=user.id,
            method="backfill",
        )
    )
    db.session.flush()
    _came_back(member_id, service.date, user, today)


def save_service(service: Service, present: set[uuid.UUID], user: User, today: date) -> Saved:
    """Make the service's backfilled check-ins match ``present``; gate check-ins stay."""
    check_day(service.date, today)
    rows = _live_rows([service.id])
    have = {r.member_id: r for r in rows}
    people = _people(present - have.keys())
    missing = present - have.keys() - people.keys()
    if missing:
        raise ApiError(422, "validation_error", "Some of the people ticked were not found.")
    out = Saved()
    for mid in sorted(people):
        _add(service, mid, user, today)
        out.added += 1
    for mid, row in have.items():
        if mid not in present and row.method == "backfill":
            void(row, user, CORRECTION)
            out.removed += 1
    if out.added or out.removed:
        audit.record(
            "attendance.backfilled",
            "service",
            service.id,
            after={"date": service.date.isoformat(), **out.as_dict()},
        )
    return out


def save_member(member: Member, days: set[date], user: User, today: date) -> Saved:
    """Make one person's backfilled Sundays in the window match ``days``."""
    for d in days:
        check_day(d, today)
    window_days = sundays_in_window(today)
    services = {d: services_on(d) for d in window_days}
    rows = _live_rows([s.id for ss in services.values() for s in ss])
    mine = [r for r in rows if r.member_id == member.id]
    by_service = {s.id: d for d, ss in services.items() for s in ss}
    have_days = {by_service[r.service_id] for r in mine}
    out = Saved()
    for d in sorted(days - have_days):
        ss = services[d] or set_up_sunday(d, user)
        _add(ss[0], member.id, user, today)
        out.added += 1
    for r in mine:
        d = by_service[r.service_id]
        if d not in days and r.method == "backfill":
            void(r, user, CORRECTION)
            out.removed += 1
    if out.added or out.removed:
        audit.record("attendance.backfilled", "member", member.id, after=out.as_dict())
    return out


# --- reading ---------------------------------------------------------------------------------


def service_view(service: Service, today: date) -> dict[str, Any]:
    rows = {r.member_id: r for r in _live_rows([service.id])}
    people = db.session.scalars(
        select(Member)
        .where(live_member(), Member.is_placeholder.is_(False))
        .order_by(Member.name_normalised)
    )
    start, end = window(today)
    return {
        "service": svc.serialise(service),
        "editable": start <= service.date <= end and service.date.weekday() == 6,
        "people": [
            {
                "id": str(m.id),
                "full_name": m.full_name,
                "category": m.category,
                "status": m.status,
                "location": m.location,
                "present": m.id in rows,
                "method": rows[m.id].method if m.id in rows else None,
            }
            for m in people
        ],
    }


def member_view(member: Member, today: date) -> dict[str, Any]:
    days = sundays_in_window(today)
    services = {d: services_on(d) for d in days}
    rows = [
        r
        for r in _live_rows([s.id for ss in services.values() for s in ss])
        if r.member_id == member.id
    ]
    by_service = {s.id: d for d, ss in services.items() for s in ss}
    how = {by_service[r.service_id]: r.method for r in rows}
    return {
        "sundays": [
            {
                "date": d.isoformat(),
                "present": d in how,
                "method": how.get(d),
                "has_service": bool(services[d]),
            }
            for d in days
        ]
    }


# --- paper register photo -------------------------------------------------------------------

PHOTO_READ = "attendance.photo_read"


def photo_reads_today(today: date) -> int:
    start = datetime.combine(today, time(0, 0), NAIROBI)
    return int(
        db.session.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.action == PHOTO_READ, AuditLog.at >= start)
        )
        or 0
    )


def match_line(name: str | None, phone: str | None) -> Member | None:
    """Phone first, then the exact name, then the closest name (trigram) if close enough."""
    base = select(Member).where(live_member(), Member.is_placeholder.is_(False))
    tel = normalise_phone(phone) if phone else None
    if tel:
        found = db.session.scalar(base.where(Member.phone == tel).limit(1))
        if found:
            return found
    if not name or len(name.strip()) < 2:
        return None
    key = normalise_name(name)
    found = db.session.scalar(base.where(Member.name_normalised == key).limit(1))
    if found:
        return found
    sim = func.similarity(Member.name_normalised, key)
    return db.session.scalar(base.where(sim >= 0.45).order_by(sim.desc()).limit(1))
