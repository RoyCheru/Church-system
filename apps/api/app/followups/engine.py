"""The follow-up rules (PRD 5.12, ADR-044, ADR-045).

``run(now)`` recomputes every rule from attendance. It is idempotent: each follow-up is one
absence of one person, keyed ``kind:member:department:anchor`` (unique across open and closed),
so a second run adds nothing and a logged follow-up is not reopened for the same absence.
Rules only count *completed* Sundays: Nairobi Sundays with services, before today.

The caller commits.
"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import extract, func, select, update

from app.audit import service as audit
from app.authz.core import department_subtree
from app.common.time import NAIROBI
from app.extensions import db
from app.followups import config
from app.models import (
    ChurchSettings,
    Department,
    DepartmentMember,
    Followup,
    Meeting,
    MeetingAttendance,
    Member,
    Service,
    ServiceAttendance,
)
from app.reports.metrics import local_date, sunday_presence

SUNDAY_KINDS = ("visitor_not_returned", "member_absent_sundays")


def dedupe_key(
    kind: str, member_id: uuid.UUID, department_id: uuid.UUID | None, anchor: date | None
) -> str:
    dept = department_id or "-"
    return f"{kind}:{member_id}:{dept}:{anchor.isoformat() if anchor else '-'}"


@dataclass
class Candidate:
    kind: str
    member_id: uuid.UUID
    department_id: uuid.UUID | None
    anchor: date | None
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return dedupe_key(self.kind, self.member_id, self.department_id, self.anchor)


# --- inputs ---------------------------------------------------------------------------------


def completed_sundays(today: date) -> list[date]:
    """Every Sunday with services before today, oldest first."""
    rows = db.session.scalars(
        select(Service.date)
        .where(Service.date < today, extract("isodow", Service.date) == 7)
        .distinct()
        .order_by(Service.date)
    )
    return list(rows)


def go_live_date() -> date | None:
    s = db.session.get(ChurchSettings, 1)
    return s.go_live_date if s else None


def counted_sundays(done: list[date], go_live: date | None) -> list[date]:
    """ADR-052: absence rules count Sundays from go-live, or earlier ones with backfilled data."""
    if go_live is None:
        return done
    backfilled = set(
        db.session.scalars(
            select(Service.date)
            .join(ServiceAttendance, ServiceAttendance.service_id == Service.id)
            .where(
                Service.date < go_live,
                ServiceAttendance.method == "backfill",
                ServiceAttendance.voided_at.is_(None),
            )
            .distinct()
        )
    )
    return [d for d in done if d >= go_live or d in backfilled]


@dataclass(frozen=True)
class Person:
    id: uuid.UUID
    status: str
    joined: date  # member from (became_member_at, else created_at)
    first_visit: date  # first_visit_date, else created_at


def people() -> dict[uuid.UUID, Person]:
    """Live, real people (not removed, anonymised or placeholders)."""
    rows = db.session.execute(
        select(
            Member.id,
            Member.status,
            Member.became_member_at,
            Member.first_visit_date,
            Member.created_at,
        ).where(
            Member.deleted_at.is_(None),
            Member.anonymised_at.is_(None),
            Member.is_placeholder.is_(False),
        )
    )
    out: dict[uuid.UUID, Person] = {}
    for mid, status, became, first, created in rows:
        created_day = local_date(created)
        out[mid] = Person(
            mid,
            status,
            local_date(became) if became else created_day,
            first or created_day,
        )
    return out


def sunday_dates(today: date) -> dict[uuid.UUID, list[date]]:
    """Dates each person was present (live check-in), up to today, oldest first."""
    sp = sunday_presence
    out: dict[uuid.UUID, list[date]] = defaultdict(list)
    for mid, day in db.session.execute(
        select(sp.c.member_id, sp.c.date).where(sp.c.date <= today).order_by(sp.c.date)
    ):
        out[mid].append(day)
    return out


def last_meeting_present(now: datetime) -> dict[uuid.UUID, date]:
    """Each person's last Present/Late mark at any meeting (R-38)."""
    rows = db.session.execute(
        select(MeetingAttendance.member_id, func.max(Meeting.starts_at))
        .join(Meeting, Meeting.id == MeetingAttendance.meeting_id)
        .where(
            Meeting.deleted_at.is_(None),
            Meeting.starts_at <= now,
            MeetingAttendance.status.in_(("present", "late")),
        )
        .group_by(MeetingAttendance.member_id)
    )
    return {mid: local_date(at) for mid, at in rows}


# --- rules ----------------------------------------------------------------------------------


def visitor_candidates(
    ppl: dict[uuid.UUID, Person],
    present: dict[uuid.UUID, list[date]],
    done: list[date],
    rules: config.Rules,
) -> list[Candidate]:
    out: list[Candidate] = []
    for p in ppl.values():
        if p.status != "visitor":
            continue
        days = present.get(p.id, [])
        if rules.enabled("visitor_not_returned"):
            last = days[-1] if days else p.first_visit
            missed = [d for d in done if d > last]
            if len(missed) >= rules.visitor_missed_sundays:
                out.append(
                    Candidate(
                        "visitor_not_returned",
                        p.id,
                        None,
                        last,
                        {"missed": len(missed), "last_seen": last.isoformat(), "visits": len(days)},
                    )
                )
        if rules.enabled("membership_suggestion") and len(days) >= rules.membership_after_visits:
            out.append(Candidate("membership_suggestion", p.id, None, None, {"visits": len(days)}))
    return out


def member_candidates(
    ppl: dict[uuid.UUID, Person],
    present: dict[uuid.UUID, list[date]],
    done: list[date],
    rules: config.Rules,
) -> list[Candidate]:
    if not rules.enabled("member_absent_sundays"):
        return []
    out: list[Candidate] = []
    for p in ppl.values():
        if p.status != "member":
            continue
        days = present.get(p.id, [])
        last = days[-1] if days else None
        anchor = last if last is not None and last >= p.joined else p.joined
        missed = [d for d in done if d >= p.joined and (last is None or d > last)]
        if len(missed) >= rules.member_absent_sundays:
            out.append(
                Candidate(
                    "member_absent_sundays",
                    p.id,
                    None,
                    anchor,
                    {"missed": len(missed), "last_seen": last.isoformat() if last else None},
                )
            )
    return out


def department_candidates(
    ppl: dict[uuid.UUID, Person], now: datetime, rules: config.Rules
) -> list[Candidate]:
    """Absent at the last N taken registers of a department in a row (R-36: any reason)."""
    if not rules.enabled("dept_meetings_missed"):
        return []
    depts = {
        k: v
        for k, v in db.session.execute(
            select(Department.id, Department.name).where(Department.deleted_at.is_(None))
        )
    }
    belongs: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)  # member -> departments
    for mid, did in db.session.execute(
        select(DepartmentMember.member_id, DepartmentMember.department_id).where(
            DepartmentMember.left_at.is_(None)
        )
    ):
        belongs[mid].add(did)
    trees = {did: department_subtree({did}) for did in depts}

    marks: dict[tuple[uuid.UUID, uuid.UUID], list[tuple[datetime, str, str | None]]] = defaultdict(
        list
    )
    for did, mid, status, reason, at in db.session.execute(
        select(
            Meeting.department_id,
            MeetingAttendance.member_id,
            MeetingAttendance.status,
            MeetingAttendance.absence_reason,
            Meeting.starts_at,
        )
        .join(Meeting, Meeting.id == MeetingAttendance.meeting_id)
        .where(
            Meeting.deleted_at.is_(None),
            Meeting.starts_at <= now,
            MeetingAttendance.is_guest.is_(False),
        )
        .order_by(Meeting.starts_at.desc())
    ):
        marks[(did, mid)].append((at, status, reason))

    out: list[Candidate] = []
    for (did, mid), rows in marks.items():
        if did not in depts or mid not in ppl or not (belongs.get(mid, set()) & trees[did]):
            continue
        streak: list[str | None] = []
        last_present: date | None = None
        for at, status, reason in rows:
            if status != "absent":
                last_present = local_date(at)
                break
            streak.append(reason)
        if len(streak) >= rules.dept_meetings_missed:
            out.append(
                Candidate(
                    "dept_meetings_missed",
                    mid,
                    did,
                    last_present,
                    {
                        "missed": len(streak),
                        "reasons": streak[: rules.dept_meetings_missed],
                        "last_seen": last_present.isoformat() if last_present else None,
                    },
                )
            )
    return out


# --- applying -------------------------------------------------------------------------------


def _apply(candidates: list[Candidate], now: datetime) -> Counter[str]:
    """Open new follow-ups; refresh the detail of open ones. Returns new counts by kind."""
    if not candidates:
        return Counter()
    keys = [c.key for c in candidates]
    existing = {
        f.dedupe_key: f
        for f in db.session.scalars(select(Followup).where(Followup.dedupe_key.in_(keys)))
    }
    opened: Counter[str] = Counter()
    for c in candidates:
        f = existing.get(c.key)
        if f is None:
            db.session.add(
                Followup(
                    kind=c.kind,
                    member_id=c.member_id,
                    department_id=c.department_id,
                    anchor_date=c.anchor,
                    dedupe_key=c.key,
                    status="open",
                    detail=c.detail,
                    opened_at=now,
                )
            )
            opened[c.kind] += 1
        elif f.status == "open" and f.detail != c.detail:
            f.detail = c.detail
    return opened


def _close(
    ids: Iterable[uuid.UUID], reason: str, now: datetime, by: uuid.UUID | None = None
) -> int:
    ids = list(ids)
    if not ids:
        return 0
    db.session.execute(
        update(Followup)
        .where(Followup.id.in_(ids), Followup.status == "open")
        .values(status="closed", closed_reason=reason, closed_at=now, closed_by=by)
    )
    return len(ids)


def _tidy(
    ppl: dict[uuid.UUID, Person],
    present: dict[uuid.UUID, list[date]],
    now: datetime,
) -> int:
    """Close open follow-ups that no longer apply (self-heals after corrections).

    Removed people: dismissed. A visitor who became a member: confirmed. Someone seen after the
    anchor (Sundays), or marked present at that department since (meetings): auto_returned.
    A member who left the department: dismissed.
    """
    open_rows = db.session.scalars(select(Followup).where(Followup.status == "open")).all()
    if not open_rows:
        return 0
    dept_back = _department_returns([f for f in open_rows if f.kind == "dept_meetings_missed"])
    in_dept = _department_membership([f for f in open_rows if f.kind == "dept_meetings_missed"])
    closing: dict[str, list[uuid.UUID]] = defaultdict(list)
    for f in open_rows:
        p = ppl.get(f.member_id)
        if p is None:
            closing["dismissed"].append(f.id)
        elif f.kind in ("visitor_not_returned", "membership_suggestion") and p.status != "visitor":
            closing["confirmed" if p.status == "member" else "dismissed"].append(f.id)
        elif f.kind in SUNDAY_KINDS and any(
            d > (f.anchor_date or date.min) for d in present.get(f.member_id, [])
        ):
            closing["auto_returned"].append(f.id)
        elif f.kind == "dept_meetings_missed":
            if f.id in dept_back:
                closing["auto_returned"].append(f.id)
            elif f.id not in in_dept:
                closing["dismissed"].append(f.id)
    return sum(_close(ids, reason, now) for reason, ids in closing.items())


def _department_returns(rows: list[Followup]) -> set[uuid.UUID]:
    """Department follow-ups whose person has been Present/Late there since opening."""
    out: set[uuid.UUID] = set()
    for f in rows:
        back = db.session.scalar(
            select(func.count())
            .select_from(MeetingAttendance)
            .join(Meeting, Meeting.id == MeetingAttendance.meeting_id)
            .where(
                Meeting.department_id == f.department_id,
                Meeting.deleted_at.is_(None),
                MeetingAttendance.member_id == f.member_id,
                MeetingAttendance.status.in_(("present", "late")),
                Meeting.starts_at > _after(f.anchor_date),
            )
        )
        if back:
            out.add(f.id)
    return out


def _after(anchor: date | None) -> datetime:
    """The end of the anchor day in Nairobi (or the beginning of time)."""
    if anchor is None:
        return datetime(1970, 1, 1, tzinfo=NAIROBI)
    return datetime.combine(anchor + timedelta(days=1), datetime.min.time(), tzinfo=NAIROBI)


def _department_membership(rows: list[Followup]) -> set[uuid.UUID]:
    """Department follow-ups whose person still belongs to that department or a sub-team."""
    out: set[uuid.UUID] = set()
    for f in rows:
        if f.department_id is None:
            continue
        tree = department_subtree({f.department_id})
        if not tree:
            continue
        member_of = db.session.scalar(
            select(func.count())
            .select_from(DepartmentMember)
            .where(
                DepartmentMember.member_id == f.member_id,
                DepartmentMember.department_id.in_(list(tree)),
                DepartmentMember.left_at.is_(None),
            )
        )
        if member_of:
            out.add(f.id)
    return out


def mark_inactive(
    ppl: dict[uuid.UUID, Person],
    present: dict[uuid.UUID, list[date]],
    meetings: dict[uuid.UUID, date],
    today: date,
    rules: config.Rules,
    floor: date | None = None,
) -> list[uuid.UUID]:
    """ADR-045: members with no attendance for N weeks who joined at least N weeks ago."""
    if not rules.enabled("inactive"):
        return []
    cutoff = today - timedelta(weeks=rules.inactive_after_weeks)
    out: list[uuid.UUID] = []
    for p in ppl.values():
        if p.status != "member" or p.joined > cutoff:
            continue
        days = present.get(p.id, [])
        seen = max([d for d in (days[-1] if days else None, meetings.get(p.id)) if d], default=None)
        if floor is not None and (seen is None or seen < floor):
            seen = floor  # nothing before go-live counts as missed (ADR-052)
        if seen is None or seen <= cutoff:
            out.append(p.id)
    if out:
        db.session.execute(
            update(Member)
            .where(Member.id.in_(out), Member.status == "member")
            .values(status="inactive")
        )
        for mid in out:
            audit.record(
                "member.marked_inactive",
                "member",
                mid,
                before={"status": "member"},
                after={"status": "inactive", "weeks": rules.inactive_after_weeks},
            )
    return out


@dataclass
class RunResult:
    opened: Counter[str]
    closed: int
    inactive: int

    def as_dict(self) -> dict[str, Any]:
        return {"opened": dict(self.opened), "closed": self.closed, "inactive": self.inactive}


def run(now: datetime) -> RunResult:
    """Run every rule for ``now``. Idempotent; the caller commits."""
    today = now.astimezone(NAIROBI).date()
    rules = config.rules()
    ppl = people()
    present = sunday_dates(today)
    go_live = go_live_date()
    done = counted_sundays(completed_sundays(today), go_live)
    floor = (done[0] if done else go_live) if go_live else None

    closed = _tidy(ppl, present, now)
    candidates = [
        *visitor_candidates(ppl, present, done, rules),
        *member_candidates(ppl, present, done, rules),
        *department_candidates(ppl, now, rules),
    ]
    opened = _apply(candidates, now)
    # After the follow-ups: someone who stopped coming gets an absence follow-up before (or
    # as) they are marked inactive; that follow-up stays open.
    inactive = mark_inactive(ppl, present, last_meeting_present(now), today, rules, floor)
    db.session.flush()
    return RunResult(opened, closed, len(inactive))


# --- hooks: the person came back -------------------------------------------------------------


def close_for_member_ids(
    ids: list[uuid.UUID], reason: str, now: datetime, by: uuid.UUID | None
) -> int:
    """Close these open follow-ups (used by backfill, ADR-052)."""
    return _close(ids, reason, now, by)


def on_sunday_checkin(member_id: uuid.UUID, now: datetime, actor_id: uuid.UUID | None) -> None:
    """A new live check-in: close their Sunday follow-ups and reactivate them (ADR-044/045)."""
    ids = db.session.scalars(
        select(Followup.id).where(
            Followup.member_id == member_id,
            Followup.status == "open",
            Followup.kind.in_(SUNDAY_KINDS),
        )
    ).all()
    _close(ids, "auto_returned", now)
    reactivate(member_id)


def on_meeting_present(member_id: uuid.UUID, department_id: uuid.UUID, now: datetime) -> None:
    """Present/Late at a meeting: close that department's follow-up and reactivate (R-38)."""
    ids = db.session.scalars(
        select(Followup.id).where(
            Followup.member_id == member_id,
            Followup.department_id == department_id,
            Followup.status == "open",
            Followup.kind == "dept_meetings_missed",
        )
    ).all()
    _close(ids, "auto_returned", now)
    reactivate(member_id)


def reactivate(member_id: uuid.UUID) -> None:
    m = db.session.get(Member, member_id)
    if m is None or m.status != "inactive":
        return
    # Someone who came in as a visitor and was never confirmed goes back to being a visitor.
    never_member = m.became_member_at is None and m.first_visit_date is not None
    m.status = "visitor" if never_member else "member"
    audit.record(
        "member.reactivated",
        "member",
        m.id,
        before={"status": "inactive"},
        after={"status": m.status},
    )


def close_for_member(
    member_id: uuid.UUID, kinds: Iterable[str], reason: str, now: datetime, by: uuid.UUID | None
) -> None:
    ids = db.session.scalars(
        select(Followup.id).where(
            Followup.member_id == member_id,
            Followup.status == "open",
            Followup.kind.in_(list(kinds)),
        )
    ).all()
    _close(ids, reason, now, by)
