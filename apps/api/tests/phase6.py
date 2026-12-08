"""Fixed attendance data for the Phase 6 tests (dashboard, reports, member attendance)."""

import uuid
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta

from app.common.time import NAIROBI
from app.extensions import db
from app.models import Department, Member, Service, ServiceAttendance
from tests.factories import make_member

# Wednesday 16 Dec 2026, 12:00 in Nairobi. Sundays with services: 22, 29 Nov; 6, 13 Dec.
WEDNESDAY = datetime(2026, 12, 16, 9, 0, tzinfo=UTC)
JANUARY = datetime(2026, 1, 1, tzinfo=UTC)


def old_member(
    name: str, gender: str = "male", departments: list[Department] | None = None, **kw: object
) -> Member:
    """A member since January (counts on every Sunday, ADR-041)."""
    kw.setdefault("created_at", JANUARY)
    return make_member(name, gender, departments, **kw)


def service(
    day: date, at: time = time(9, 0), title: str = "Main service", status: str = "closed"
) -> Service:
    s = Service(date=day, start_time=at, title=title, status=status)
    db.session.add(s)
    db.session.commit()
    return s


def check_in(s: Service, people: Iterable[Member], voided: bool = False) -> None:
    start = datetime.combine(s.date, s.start_time, NAIROBI).astimezone(UTC)
    for p in people:
        db.session.add(
            ServiceAttendance(
                id=uuid.uuid4(),
                service_id=s.id,
                member_id=p.id,
                checked_in_at=start - timedelta(minutes=5),
                method="gate",
                synced_at=start,
                voided_at=start if voided else None,
                void_reason="Wrong person" if voided else None,
            )
        )
    db.session.commit()


def sunday(day: date, people: Iterable[Member], status: str = "closed") -> Service:
    s = service(day, status=status)
    check_in(s, people)
    return s


def run_rules(at: datetime | None = None) -> dict[str, object]:
    """Run the Phase 7 follow-up rules (what the hourly cron job does) and commit."""
    from app.common.time import utcnow
    from app.followups import alerts, engine

    now = at or utcnow()
    result = engine.run(now).as_dict()
    result["notified"] = alerts.notify_new(now)
    db.session.commit()
    return result
