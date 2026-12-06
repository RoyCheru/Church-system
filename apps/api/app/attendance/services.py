"""Services: created from settings, opened at the gate, closed with a summary (ADR-013/037)."""

import uuid
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.common.time import NAIROBI, utcnow
from app.errors import ApiError, not_found
from app.extensions import db
from app.models import ChurchSettings, Member, Service, ServiceAttendance

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
DEFAULT_TIMES = [{"weekday": "sunday", "time": "09:00", "title": "Sunday Service"}]


def nairobi_today(now: datetime | None = None) -> date:
    return (now or utcnow()).astimezone(NAIROBI).date()


def service_times() -> list[dict[str, Any]]:
    row = db.session.get(ChurchSettings, 1)
    times = row.service_times if row and row.service_times else DEFAULT_TIMES
    return list(times)


def ensure_services(start: date, days: int = 1) -> int:
    """Create the services settings call for on ``start`` .. ``start + days - 1``. Idempotent.

    A date that already has its scheduled services is left alone, so editing the service times
    only affects dates that haven't been set up yet. Ad-hoc services don't count.
    """
    created = 0
    times = service_times()
    for offset in range(days):
        day = start + timedelta(days=offset)
        weekday = WEEKDAYS[day.weekday()]
        scheduled = db.session.scalar(
            select(Service.id).where(Service.date == day, Service.is_adhoc.is_(False)).limit(1)
        )
        if scheduled is not None:
            continue  # this date is already set up; settings changes apply to new dates only
        for t in times:
            if t.get("weekday", "sunday") != weekday:
                continue
            hh, mm = (int(x) for x in str(t["time"]).split(":"))
            stmt = (
                insert(Service)
                .values(
                    id=uuid.uuid4(),
                    date=day,
                    start_time=time(hh, mm),
                    title=str(t.get("title") or "Service")[:80],
                    status="open",
                    is_adhoc=False,
                )
                .on_conflict_do_nothing(constraint="uq_services_date_start_time")
                .returning(Service.id)
            )
            if db.session.execute(stmt).scalar() is not None:
                created += 1
    return created


def services_on(day: date) -> list[Service]:
    return list(
        db.session.scalars(
            select(Service).where(Service.date == day).order_by(Service.start_time, Service.title)
        )
    )


def get_service(service_id: uuid.UUID) -> Service:
    s = db.session.get(Service, service_id)
    if s is None:
        raise not_found("Service not found.")
    return s


def create_adhoc(day: date, start: time, title: str, user_id: uuid.UUID) -> Service:
    exists = db.session.scalar(
        select(Service).where(Service.date == day, Service.start_time == start)
    )
    if exists is not None:
        raise ApiError(
            409,
            "service_exists",
            "There is already a service at that time.",
            {"id": str(exists.id)},
        )
    s = Service(
        date=day, start_time=start, title=title, status="open", is_adhoc=True, created_by=user_id
    )
    db.session.add(s)
    db.session.flush()
    return s


def serialise(s: Service) -> dict[str, Any]:
    return {
        "id": str(s.id),
        "date": s.date.isoformat(),
        "start_time": s.start_time.strftime("%H:%M"),
        "title": s.title,
        "status": s.status,
        "is_adhoc": s.is_adhoc,
        "closed_at": s.closed_at.isoformat() if s.closed_at else None,
    }


def counts(service_ids: list[uuid.UUID]) -> dict[str, int]:
    """Unique people checked in across ``service_ids`` (ADR-013), split by category."""
    if not service_ids:
        return {"total": 0, "men": 0, "women": 0, "children": 0}
    people = (
        select(ServiceAttendance.member_id)
        .where(ServiceAttendance.service_id.in_(service_ids), ServiceAttendance.voided_at.is_(None))
        .distinct()
        .subquery()
    )
    rows = db.session.execute(
        select(Member.age_group, Member.gender, func.count())
        .join(people, people.c.member_id == Member.id)
        .group_by(Member.age_group, Member.gender)
    ).all()
    out = {"total": 0, "men": 0, "women": 0, "children": 0}
    for age_group, gender, n in rows:
        out["total"] += n
        if age_group == "child":
            out["children"] += n
        elif gender == "male":
            out["men"] += n
        else:
            out["women"] += n
    return out


def summary(s: Service) -> dict[str, Any]:
    """Totals for the service, new visitors, and the whole day when it had several services."""
    day_services = services_on(s.date)
    new_visitors = db.session.execute(
        select(Member.id, Member.full_name)
        .join(ServiceAttendance, ServiceAttendance.member_id == Member.id)
        .where(
            ServiceAttendance.service_id == s.id,
            ServiceAttendance.voided_at.is_(None),
            Member.status == "visitor",
            Member.first_visit_date == s.date,
        )
        .order_by(Member.full_name)
    ).all()
    early = db.session.scalar(
        select(func.count()).where(
            ServiceAttendance.service_id == s.id,
            ServiceAttendance.voided_at.is_(None),
            ServiceAttendance.method == "early_arrival_by_leader",
        )
    )
    return {
        "service": serialise(s),
        "counts": counts([s.id]),
        "early_arrivals": int(early or 0),
        "new_visitors": [{"id": str(i), "full_name": n} for i, n in new_visitors],
        "day": (
            {
                "services": [{**serialise(d), "counts": counts([d.id])} for d in day_services],
                "unique": counts([d.id for d in day_services]),
            }
            if len(day_services) > 1
            else None
        ),
    }


def close(s: Service, user_id: uuid.UUID) -> None:
    if s.status == "closed":
        raise ApiError(409, "service_closed", "This register is already closed.")
    s.status = "closed"
    s.closed_at = utcnow()
    s.closed_by = user_id
