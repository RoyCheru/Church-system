"""Attendance figures shared by the dashboard, reports and the member profile (ADR-041).

Every number the app shows about attendance comes from here, so the rules live in one place:

- A **Sunday** is a Nairobi Sunday on or before today with at least one service.
- **Present** on a date = a live check-in at any service that date (the ``sunday_presence`` view,
  ADR-013). Headcounts count everyone present: members, visitors and inactive people.
- **Members** are people with status ``member`` (not anonymised, not deleted, not placeholders).
  A member counts on a Sunday from the date they joined: ``became_member_at``, else ``created_at``.
- **Attendance rate** = the average over Sundays of members present ÷ members that Sunday.
- A **population** is the whole church (``None``) or a set of department ids that already
  includes sub-teams; it limits people to those departments' current members and leaders.
- Groups of fewer than ``SMALL`` people show counts beside percentages.
"""

import math
import uuid
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import ColumnElement, and_, column, extract, func, select, table

from app.common.time import NAIROBI
from app.extensions import db
from app.members.scope import live_member, members_in_departments
from app.models import ChurchSettings, Followup, Meeting, MeetingAttendance, Member, Service

SMALL = 10


def half_up(x: float) -> int:
    """Round as people expect on a report: 62.5 → 63 (Python's round() gives 62)."""
    return math.floor(x + 0.5)


sunday_presence = table("sunday_presence", column("member_id"), column("date"))

Population = frozenset[uuid.UUID] | None


# --- dates ----------------------------------------------------------------------------------


def month_start(day: date) -> date:
    return day.replace(day=1)


def add_months(day: date, months: int) -> date:
    """First day of the month ``months`` away from ``day``'s month."""
    index = day.year * 12 + (day.month - 1) + months
    return date(index // 12, index % 12 + 1, 1)


def month_end(day: date) -> date:
    return add_months(day, 1) - timedelta(days=1)


def local_date(at: datetime) -> date:
    return at.astimezone(NAIROBI).date()


def local_midnight(day: date) -> datetime:
    return datetime.combine(day, time(0, 0), tzinfo=NAIROBI).astimezone(UTC)


def sundays(start: date, end: date, today: date) -> list[date]:
    """Sundays in [start, end], up to today, that had at least one service."""
    last = min(end, today)
    if last < start:
        return []
    rows = db.session.scalars(
        select(Service.date)
        .where(Service.date >= start, Service.date <= last, extract("isodow", Service.date) == 7)
        .distinct()
        .order_by(Service.date)
    )
    return list(rows)


def last_sundays(n: int, today: date) -> list[date]:
    """The most recent ``n`` Sundays with services, oldest first."""
    rows = db.session.scalars(
        select(Service.date)
        .where(Service.date <= today, extract("isodow", Service.date) == 7)
        .distinct()
        .order_by(Service.date.desc())
        .limit(n)
    )
    return sorted(rows)


# --- people ---------------------------------------------------------------------------------


def people_clause(pop: Population) -> ColumnElement[bool]:
    base = and_(live_member(), Member.is_placeholder.is_(False))
    if pop is None:
        return base
    return and_(base, members_in_departments(pop))


def category_of(gender: str, age_group: str) -> str:
    """ADR-009, the same rule as ``Member.category``."""
    if age_group == "child":
        return "child"
    return "man" if gender == "male" else "woman"


@dataclass(frozen=True)
class Person:
    id: uuid.UUID
    full_name: str
    category: str
    joined: date  # counts as a member from this date
    location: str | None
    phone: str | None


def members_of(pop: Population) -> dict[uuid.UUID, Person]:
    """Current members in the population, with the date each one starts counting."""
    rows = db.session.execute(
        select(
            Member.id,
            Member.full_name,
            Member.gender,
            Member.age_group,
            Member.became_member_at,
            Member.created_at,
            Member.location,
            Member.phone,
        ).where(people_clause(pop), Member.status == "member")
    )
    out: dict[uuid.UUID, Person] = {}
    for mid, name, gender, age, became, created, location, phone in rows:
        joined = local_date(became or created)
        out[mid] = Person(mid, name, category_of(gender, age), joined, location, phone)
    return out


def member_counts(people: Iterable[Person], on: date | None = None) -> dict[str, int]:
    c: Counter[str] = Counter()
    for p in people:
        if on is None or p.joined <= on:
            c[p.category] += 1
    return {"total": sum(c.values()), "man": c["man"], "woman": c["woman"], "child": c["child"]}


# --- presence -------------------------------------------------------------------------------


@dataclass
class Presence:
    """Who was present on each date: member id → category, for everyone (any status)."""

    by_date: dict[date, dict[uuid.UUID, str]]

    def headcount(self, day: date) -> dict[str, int]:
        c = Counter(self.by_date.get(day, {}).values())
        return {"total": sum(c.values()), "man": c["man"], "woman": c["woman"], "child": c["child"]}

    def present(self, day: date) -> Mapping[uuid.UUID, str]:
        """Who was there (a mapping: ``in`` and ``.keys()`` set operations are cheap)."""
        return self.by_date.get(day, {})


def presence(days: Iterable[date], pop: Population) -> Presence:
    wanted = sorted(set(days))
    out: dict[date, dict[uuid.UUID, str]] = {d: {} for d in wanted}
    if not wanted:
        return Presence(out)
    sp = sunday_presence
    rows = db.session.execute(
        select(sp.c.date, Member.id, Member.gender, Member.age_group)
        .select_from(sp)
        .join(Member, Member.id == sp.c.member_id)
        .where(sp.c.date.in_(wanted), people_clause(pop))
    )
    for day, mid, gender, age in rows:
        out[day][mid] = category_of(gender, age)
    return Presence(out)


def member_presence(
    member_ids: Iterable[uuid.UUID], start: date, end: date
) -> set[tuple[uuid.UUID, date]]:
    ids = list(member_ids)
    if not ids:
        return set()
    sp = sunday_presence
    rows = db.session.execute(
        select(sp.c.member_id, sp.c.date).where(
            sp.c.member_id.in_(ids), sp.c.date >= start, sp.c.date <= end
        )
    )
    return {(mid, day) for mid, day in rows}


# --- one person (ADR-051) --------------------------------------------------------------------


def person_start(m: Member) -> date:
    """When a person starts counting: first visit, else joining; earlier if they were present
    before that (backfilled attendance)."""
    base = m.first_visit_date or local_date(m.became_member_at or m.created_at)
    sp = sunday_presence
    first = db.session.scalar(select(func.min(sp.c.date)).where(sp.c.member_id == m.id))
    return min(base, first) if first else base


def person_sundays(m: Member, start: date, end: date, today: date) -> dict[str, Any]:
    """ "X of Y Sundays (Z%)": Sundays with a service in [start, end] from the person's start."""
    begin = max(start, person_start(m))
    days = sundays(begin, end, today) if begin <= end else []
    here = {d for _mid, d in member_presence([m.id], begin, min(end, today))} & set(days)
    return {
        "present": len(here),
        "sundays": len(days),
        "percent": half_up(100 * len(here) / len(days)) if days else None,
    }


# --- rates ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Rate:
    """Average of members present ÷ members, over Sundays. ``None`` when nothing to count."""

    percent: int | None
    present: int  # members present, summed over the Sundays
    possible: int  # members, summed over the Sundays
    sundays: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "percent": self.percent,
            "present": self.present,
            "possible": self.possible,
            "sundays": self.sundays,
        }


def rate(days: list[date], members: dict[uuid.UUID, Person], pres: Presence) -> Rate:
    ratios: list[float] = []
    present_sum = possible_sum = 0
    for day in days:
        eligible = {m for m, p in members.items() if p.joined <= day}
        if not eligible:
            continue
        here = len(eligible & pres.present(day).keys())
        ratios.append(here / len(eligible))
        present_sum += here
        possible_sum += len(eligible)
    if not ratios:
        return Rate(None, 0, 0, 0)
    return Rate(half_up(100 * sum(ratios) / len(ratios)), present_sum, possible_sum, len(ratios))


def month_rate(month: date, today: date, pop: Population) -> Rate:
    days = sundays(month_start(month), month_end(month), today)
    return rate(days, members_of(pop), presence(days, pop))


def average(values: list[int]) -> int | None:
    return half_up(sum(values) / len(values)) if values else None


def current_month(today: date) -> date:
    """The month the dashboard reports on: last month until this month has a Sunday."""
    this = month_start(today)
    if sundays(this, today, today):
        return this
    return add_months(this, -1)


# --- follow-up before Phase 7 (R-30) --------------------------------------------------------


def rules() -> dict[str, Any]:
    s = db.session.get(ChurchSettings, 1)
    return dict(s.rules or {}) if s else {}


def rule(key: str, default: int) -> int:
    value = rules().get(key)
    return value if isinstance(value, int) and value > 0 else default


def visitors_needing_followup(
    first_from: date, first_to: date, pop_ids: Population, today: date
) -> tuple[int, int]:
    """Of visitors first seen in [first_from, first_to]: (how many, how many need follow-up).

    "Need follow-up" = an open ``visitor_not_returned`` follow-up (Phase 7, replaces R-30). For a
    department, visitors invited by its members. ``today`` is kept for the callers' symmetry.
    """
    stmt = select(Member.id).where(
        live_member(),
        Member.first_visit_date >= first_from,
        Member.first_visit_date <= first_to,
    )
    if pop_ids is not None:
        inviters = select(Member.id).where(members_in_departments(pop_ids))
        stmt = stmt.where(Member.invited_by_member_id.in_(inviters))
    ids = list(db.session.scalars(stmt))
    if not ids:
        return 0, 0
    need = db.session.scalar(
        select(func.count(func.distinct(Followup.member_id))).where(
            Followup.member_id.in_(ids),
            Followup.kind == "visitor_not_returned",
            Followup.status == "open",
        )
    )
    return len(ids), int(need or 0)


# --- meetings -------------------------------------------------------------------------------


def meeting_marks(
    dept_ids: Population,
    start: datetime,
    end: datetime,
    member_ids: Iterable[uuid.UUID] | None = None,
) -> list[tuple[uuid.UUID, uuid.UUID, str, str | None, datetime, str]]:
    """(meeting department, member, status, reason, starts_at, title) for meetings in range."""
    stmt = (
        select(
            Meeting.department_id,
            MeetingAttendance.member_id,
            MeetingAttendance.status,
            MeetingAttendance.absence_reason,
            Meeting.starts_at,
            Meeting.title,
        )
        .join(Meeting, Meeting.id == MeetingAttendance.meeting_id)
        .where(Meeting.deleted_at.is_(None), Meeting.starts_at >= start, Meeting.starts_at < end)
    )
    if dept_ids is not None:
        stmt = stmt.where(Meeting.department_id.in_(list(dept_ids)))
    if member_ids is not None:
        stmt = stmt.where(MeetingAttendance.member_id.in_(list(member_ids)))
    return [tuple(r) for r in db.session.execute(stmt)]  # type: ignore[misc]


def outside_guests(dept_ids: Population, start: datetime, end: datetime) -> int:
    """Outside guests at meetings in range (R-49): shown beside the rate, never in it."""
    from app.models import MeetingGuest

    stmt = (
        select(func.count())
        .select_from(MeetingGuest)
        .join(Meeting, Meeting.id == MeetingGuest.meeting_id)
        .where(
            Meeting.deleted_at.is_(None),
            Meeting.starts_at >= start,
            Meeting.starts_at < end,
            MeetingGuest.removed_at.is_(None),
            MeetingGuest.converted_member_id.is_(None),
        )
    )
    if dept_ids is not None:
        stmt = stmt.where(Meeting.department_id.in_(list(dept_ids)))
    return int(db.session.scalar(stmt) or 0)


def meeting_rate(marks: Iterable[tuple[Any, ...]]) -> dict[str, Any]:
    total = present = 0
    for _dept, _member, status, *_ in marks:
        total += 1
        present += status in ("present", "late")
    return {
        "percent": half_up(100 * present / total) if total else None,
        "present": present,
        "marked": total,
    }
