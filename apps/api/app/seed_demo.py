"""Realistic demo data for development (never production). Deterministic (seeded RNG).

All demo users share the password in DEMO_PASSWORD. Emails use the reserved .test TLD.
"""

import random
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select, update

from app.auth.passwords import hash_password
from app.authz.leadership import assign_leader
from app.authz.seed import sync_permissions
from app.common.time import NAIROBI, utcnow
from app.extensions import db
from app.models import (
    Department,
    DepartmentLeader,
    DepartmentMember,
    Household,
    HouseholdMember,
    Member,
    PastoralNote,
    Role,
    User,
    UserRole,
    normalise_name,
)

DEMO_PASSWORD = "Demo-pass-2026"  # noqa: S105 - dev-only, documented

LOCATIONS = [
    "Banana Hill",
    "Ruaka",
    "Karuri",
    "Gachie",
    "Ndenderu",
    "Muchatha",
    "Kihara",
    "Wangige",
]
MEN = [
    "Peter Kamau",
    "John Mwangi",
    "Brian Otieno",
    "Joseph Njoroge",
    "David Kiprono",
    "Samuel Mutua",
    "Kevin Ochieng",
    "Stephen Kimani",
    "Moses Wekesa",
    "Paul Ndung'u",
    "Francis Gichuru",
    "Dennis Kiplagat",
    "Patrick Macharia",
    "Eric Omondi",
    "George Waweru",
    "Timothy Karanja",
    "Isaac Chege",
    "Simon Mbugua",
]
WOMEN = [
    "Esther Wambui",
    "Faith Akinyi",
    "Mary Wanjiku",
    "Grace Muthoni",
    "Lucy Njoki",
    "Ann Wairimu",
    "Joyce Chebet",
    "Catherine Atieno",
    "Margaret Nyokabi",
    "Purity Kerubo",
    "Janet Moraa",
    "Susan Nduta",
    "Beatrice Wangari",
    "Rose Achieng",
    "Eunice Wanjira",
    "Caroline Jepkosgei",
    "Naomi Mumbi",
    "Agnes Waithera",
]
CHILDREN = [
    ("Brian Kamau Jr", "male"),
    ("Ivy Wambui", "female"),
    ("Tony Otieno", "male"),
    ("Sharon Akinyi", "female"),
    ("Liam Mwangi", "male"),
    ("Zawadi Njoki", "female"),
    ("Neema Wanjiku", "female"),
    ("Baraka Kimani", "male"),
    ("Imani Chebet", "female"),
    ("Jabari Omondi", "male"),
]
DEPARTMENTS: dict[str, list[str]] = {
    "Praise & Worship": ["Choir", "Instrumentalists"],
    "Intercessors": [],
    "Protocol & Ushering": [],
    "Youth": [],
    "Women's Fellowship": [],
    "Men's Fellowship": [],
    "Children's Ministry": [],
    "Technical Team": [],
    "Elders": [],
}


@dataclass(frozen=True)
class DemoUser:
    name: str
    gender: str
    email: str | None
    phone: str
    role: str | None  # church-scoped system role; leaders get scope from department_leaders
    leads: tuple[str, str] | None = None  # (department, kind)


DEMO_USERS = (
    DemoUser("Samuel Kariuki", "male", "bishop@demo.bhma.test", "+254711000001", "bishop"),
    DemoUser("Ruth Nyambura", "female", "secretary@demo.bhma.test", "+254711000002", "secretary"),
    DemoUser(
        "Daniel Gitau",
        "male",
        "leader@demo.bhma.test",
        "+254711000003",
        None,
        ("Praise & Worship", "leader"),
    ),
    DemoUser(
        "Grace Wanjiru",
        "female",
        "assistant@demo.bhma.test",
        "+254711000004",
        None,
        ("Intercessors", "assistant"),
    ),
    DemoUser("James Muriuki", "male", "usher@demo.bhma.test", "+254711000005", "gate_usher"),
    DemoUser("Mercy Njeri", "female", None, "+254711000006", "gate_usher"),
    DemoUser("Peter Otieno", "male", "treasurer@demo.bhma.test", "+254711000007", "treasurer"),
)
SUPERADMIN_EMAIL = "admin@demo.bhma.test"


def _member(name: str, gender: str, age_group: str, phone: str | None, location: str) -> Member:
    return Member(
        full_name=name,
        name_normalised=normalise_name(name),
        phone=phone,
        location=location,
        gender=gender,
        age_group=age_group,
        status="member",
        consent_status="given",
        consent_method="paper",
        source="seed",
    )


# Phase 2: other departments get leaders without logins (no derived role is created).
EXTRA_LEADERS = {
    "Children's Ministry": "Esther Wambui",
    "Youth": "Lucy Njoki",
    "Elders": "John Mwangi",
    "Protocol & Ushering": "George Waweru",
    "Women's Fellowship": "Faith Akinyi",
    "Men's Fellowship": "Peter Kamau",
    "Technical Team": "Brian Otieno",
    "Choir": "Mary Wanjiku",
    "Instrumentalists": "Kevin Ochieng",
}


def _by_name() -> dict[str, Member]:
    return {m.full_name: m for m in db.session.scalars(select(Member))}


def seed_people_extras() -> str:
    """Phase 2 demo data. Runs once (skips if any department membership exists)."""
    if db.session.scalar(select(DepartmentMember.id).limit(1)) is not None:
        return "Phase 2 demo data already present."
    rng = random.Random(7)  # noqa: S311 - deterministic demo data
    depts = {
        d.name: d
        for d in db.session.scalars(select(Department).where(Department.deleted_at.is_(None)))
    }
    people = _by_name()
    adults = [m for m in people.values() if m.age_group == "adult" and m.status == "member"]
    adult_depts = [n for n in depts if n not in {"Children's Ministry", "Praise & Worship"}]

    def join(member: Member, dept_name: str, role: str | None = None) -> None:
        if dept_name in depts:
            db.session.add(
                DepartmentMember(
                    member_id=member.id,
                    department_id=depts[dept_name].id,
                    role_in_department=role,
                    joined_at=date(2024, rng.randint(1, 12), rng.randint(1, 28)),
                )
            )

    for m in adults:
        fellowship = "Men's Fellowship" if m.gender == "male" else "Women's Fellowship"
        join(m, fellowship)
        extra = rng.choice([d for d in adult_depts if "Fellowship" not in d])
        join(m, extra)
    for m in people.values():
        if m.age_group == "child":
            join(m, "Children's Ministry")
    for name in ("Daniel Gitau", "Grace Wanjiru", "Mary Wanjiku", "Lucy Njoki"):
        if name in people:
            join(people[name], "Choir", "Lead vocals" if name == "Grace Wanjiru" else None)
    for name in ("Kevin Ochieng", "Eric Omondi", "Dennis Kiplagat"):
        if name in people:
            join(people[name], "Instrumentalists", "Keyboard" if name == "Eric Omondi" else None)
    db.session.flush()

    for dept_name, person in EXTRA_LEADERS.items():
        if dept_name in depts and person in people:
            exists = db.session.scalar(
                select(DepartmentLeader.id).where(
                    DepartmentLeader.department_id == depts[dept_name].id,
                    DepartmentLeader.member_id == people[person].id,
                )
            )
            if exists is None:
                assign_leader(depts[dept_name].id, people[person].id, "leader", actor=None)

    # Households from guardian links.
    for guardian_name, family in (
        ("Peter Kamau", "Kamau family"),
        ("Esther Wambui", "Wambui family"),
    ):
        guardian = people.get(guardian_name)
        if guardian is None:
            continue
        hh = Household(name=family)
        db.session.add(hh)
        db.session.flush()
        db.session.add(
            HouseholdMember(household_id=hh.id, member_id=guardian.id, relation="parent")
        )
        child_name = "Brian Kamau Jr" if guardian_name == "Peter Kamau" else "Ivy Wambui"
        child = people.get(child_name)
        if child is not None:
            child.guardian_member_id = guardian.id
            db.session.add(
                HouseholdMember(household_id=hh.id, member_id=child.id, relation="child")
            )

    grace = people.get("Grace Wanjiru")
    visitor = people.get("Diana Jeptoo")
    if grace is not None and visitor is not None:
        visitor.invited_by_member_id = grace.id
        visitor.first_visit_date = date(2026, 11, 22)
    for name in ("Kelvin Mutiso", "Collins Barasa", "Winnie Nekesa"):
        if name in people:
            people[name].first_visit_date = date(2026, 11, rng.randint(1, 29))
    bishop = db.session.scalar(select(User).where(User.email == "bishop@demo.bhma.test"))
    if grace is not None:
        db.session.add(
            PastoralNote(
                member_id=grace.id,
                body="Leads the Tuesday prayer meeting. Happy to mentor new visitors in the "
                "women's fellowship.",
                author_id=bishop.id if bishop else None,
            )
        )
    db.session.commit()
    return "Seeded Phase 2 demo data (department members, leaders, households, a pastoral note)."


def seed_attendance_history() -> str:
    """Phase 4 demo data: the last four Sundays, closed, with check-ins. Runs once."""
    from app.attendance import services as svc
    from app.models import Service, ServiceAttendance

    if db.session.scalar(select(Service.id).limit(1)) is not None:
        return "Attendance history already present."
    rng = random.Random(4)  # noqa: S311 - deterministic demo data
    today = svc.nairobi_today()
    last_sunday = today - timedelta(days=(today.weekday() + 1) % 7 or 7)
    people = list(
        db.session.scalars(
            select(Member).where(Member.deleted_at.is_(None), Member.status != "visitor")
        )
    )
    # Visitors: Diana came twice, Kelvin once, the others not yet.
    visits = {"Diana Jeptoo": {2, 3}, "Kelvin Mutiso": {3}}
    by_name = _by_name()
    rows = 0
    for week in range(4):  # 3 = most recent
        day = last_sunday - timedelta(weeks=3 - week)
        svc.ensure_services(day)
        db.session.flush()
        for service in svc.services_on(day):
            start = datetime.combine(day, service.start_time, NAIROBI).astimezone(UTC)
            present = [p for p in people if rng.random() < 0.72]
            present += [by_name[n] for n, weeks in visits.items() if week in weeks and n in by_name]
            for p in present:
                at = start - timedelta(minutes=rng.randint(0, 25))
                db.session.add(
                    ServiceAttendance(
                        id=uuid.uuid4(),
                        service_id=service.id,
                        member_id=p.id,
                        checked_in_at=at,
                        method="gate",
                        synced_at=at,
                    )
                )
                rows += 1
            service.status = "closed"
            service.closed_at = start + timedelta(hours=3)
            break  # one service per demo Sunday is enough
    for name, weeks in visits.items():
        if name in by_name:
            by_name[name].first_visit_date = last_sunday - timedelta(weeks=3 - min(weeks))
    db.session.commit()
    return f"Seeded 4 past Sundays ({rows} check-ins)."


def seed_meetings() -> str:
    """Phase 5 demo data: weekly schedules for the two demo leaders and two past registers."""
    from app.meetings import service as mtg
    from app.models import DepartmentLeader, Meeting, MeetingAttendance, MeetingSchedule

    if db.session.scalar(select(MeetingSchedule.id).limit(1)) is not None:
        return "Meeting schedules already present."
    led = {
        email: db.session.scalar(
            select(DepartmentLeader.department_id)
            .join(User, User.member_id == DepartmentLeader.member_id)
            .where(User.email == email)
        )
        for email in ("leader@demo.bhma.test", "assistant@demo.bhma.test")
    }
    plans = [
        ("leader@demo.bhma.test", "Worship practice", "practice", 5, time(16, 0), "Main sanctuary"),
        ("assistant@demo.bhma.test", "Prayer meeting", "prayer", 2, time(18, 0), "Prayer room"),
    ]
    rng = random.Random(5)  # noqa: S311 - deterministic demo data
    today = datetime.now(NAIROBI).date()
    marks = 0
    for email, title, kind, weekday, at, venue in plans:
        dept_id = led.get(email)
        if dept_id is None:
            continue
        schedule = MeetingSchedule(
            department_id=dept_id, title=title, type=kind, weekday=weekday, time=at, venue=venue
        )
        db.session.add(schedule)
        db.session.flush()
        # Two past meetings with registers taken (now locked), then the schedule runs ahead.
        last = today - timedelta(days=(today.weekday() - weekday) % 7 or 7)
        for weeks_ago in (1, 0):
            starts = mtg.local_start(last - timedelta(weeks=weeks_ago), at)
            meeting = Meeting(
                department_id=dept_id,
                schedule_id=schedule.id,
                title=title,
                type=kind,
                starts_at=starts,
                venue=venue,
                status="open",
            )
            db.session.add(meeting)
            db.session.flush()
            for person in mtg.roster(meeting, []):
                roll = rng.random()
                status = "present" if roll < 0.7 else "late" if roll < 0.8 else "absent"
                reason = (
                    rng.choice(["sick", "travel", "work", "family"]) if status == "absent" else None
                )
                db.session.add(
                    MeetingAttendance(
                        id=uuid.uuid4(),
                        meeting_id=meeting.id,
                        member_id=uuid.UUID(person["id"]),
                        status=status,
                        absence_reason=reason,
                        marked_at=starts + timedelta(minutes=rng.randint(0, 20)),
                    )
                )
                marks += 1
    db.session.flush()
    mtg.ensure_meetings(today)
    mtg.stamp_locks()
    db.session.commit()
    return f"Seeded meeting schedules and past registers ({marks} marks)."


def seed_member_history() -> str:
    """Phase 6: demo members were members before the app; date them from 1 January (ADR-041).

    Otherwise the attendance rate would count them only from the day the seed ran, after the
    seeded Sundays. Runs any number of times; touches seeded members only.
    """
    start = datetime(2026, 1, 1, tzinfo=NAIROBI).astimezone(UTC)
    rows = db.session.execute(
        update(Member)
        .where(Member.source == "seed", Member.status == "member", Member.created_at > start)
        .values(created_at=start)
        .returning(Member.id)
    ).all()
    db.session.commit()
    return f"Dated {len(rows)} demo members from 1 January." if rows else ""


def seed_events() -> str:
    """Phase 6 demo data: upcoming events for the whole church and two departments."""
    from app.attendance.services import nairobi_today
    from app.models import Event

    if db.session.scalar(select(Event.id).limit(1)) is not None:
        return "Events already present."
    today = nairobi_today()
    by_name = {d.name: d for d in db.session.scalars(select(Department))}

    def at(days: int, hh: int, mm: int = 0) -> datetime:
        day = today + timedelta(days=days)
        return datetime.combine(day, time(hh, mm), NAIROBI).astimezone(UTC)

    youth = by_name.get("Youth")
    elders = by_name.get("Elders")
    events = [
        ("Youth Fellowship", youth, at(3, 17), None, "Church hall"),
        ("Elders' Meeting", elders, at(8, 18), None, "Vestry"),
        ("Christmas Carol Service", None, at(19, 16), None, "Main sanctuary"),
        ("Crossover Night", None, at(30, 21), at(31, 0, 30), "Main sanctuary"),
    ]
    for title, dept, starts, ends, venue in events:
        db.session.add(
            Event(
                title=title,
                department_id=dept.id if dept else None,
                starts_at=starts,
                ends_at=ends,
                venue=venue,
                reminder_status="none",
            )
        )
    db.session.commit()
    return f"Seeded {len(events)} events."


def seed_followups() -> str:
    """Phase 7: run the follow-up rules once over the demo history (as the cron would)."""
    from app.followups import alerts, engine
    from app.models import Followup

    if db.session.scalar(select(Followup.id).limit(1)) is not None:
        return "Follow-ups already present."
    now = utcnow()
    result = engine.run(now)
    alerts.notify_new(now)
    db.session.commit()
    return f"Opened {sum(result.opened.values())} follow-ups."


def seed_messages() -> str:
    """Phase 8: default templates and one past message with delivery results."""
    from datetime import timedelta

    from app.messaging import audience as aud
    from app.messaging import service as msvc
    from app.messaging.auto import ensure_default_templates
    from app.models import Message, MessageRecipient

    ensure_default_templates()
    if db.session.scalar(select(Message.id).limit(1)) is not None:
        db.session.commit()
        return "Messages already present."
    when = utcnow() - timedelta(days=2)
    a = aud.Audience(kind="women")
    msg = msvc.create(
        title="Women",
        body="Hello {first_name}, women's fellowship is this Saturday at 2pm. Bring a friend!",
        audience=a.model_dump(mode="json"),
        planned=msvc.plan(aud.people(a)),
        user=None,
    )
    msg.created_at = msg.started_at = when
    for i, r in enumerate(
        db.session.scalars(select(MessageRecipient).where(MessageRecipient.message_id == msg.id))
    ):
        if r.status != "queued":
            continue
        msvc.apply_state(r, "submitted", when)
        if i % 9 == 4:
            msvc.apply_state(r, "failed", when, "RESULT_ERROR_GENERIC_FAILURE")
        else:
            msvc.apply_state(r, "delivered", when + timedelta(minutes=i))
    msvc.finish_messages(when + timedelta(hours=1))
    db.session.commit()
    return "Seeded message templates and one past message."


def seed_collections() -> str:
    """Phase 9: past Sundays' collections counted by the Treasurer and verified by the Bishop,
    some named tithes, and last Sunday's building fund still awaiting the second counter."""
    from app.models import Collection, Service

    if db.session.scalar(select(Collection.id).limit(1)) is not None:
        return "Collections already present."
    bishop = db.session.scalar(select(User).where(User.email == "bishop@demo.bhma.test"))
    treasurer = db.session.scalar(select(User).where(User.email == "treasurer@demo.bhma.test"))
    if bishop is None or treasurer is None:
        return "No demo counters."
    rng = random.Random(9)  # noqa: S311 - deterministic demo data
    today = utcnow().astimezone(NAIROBI).date()
    last_sunday = today - timedelta(days=(today.isoweekday() % 7) or 7)
    adults = list(
        db.session.scalars(
            select(Member).where(
                Member.age_group == "adult",
                Member.status == "member",
                Member.deleted_at.is_(None),
                Member.is_placeholder.is_(False),
            )
        )
    )
    now = utcnow()
    made = 0
    for week in range(10, -1, -1):
        day = last_sunday - timedelta(weeks=week)
        service = db.session.scalar(select(Service.id).where(Service.date == day).limit(1))
        entries: list[tuple[str, int, str, uuid.UUID | None]] = [
            ("offering", rng.randint(250, 380) * 10_000, "cash", None),
            ("tithe", rng.randint(150, 260) * 10_000, "cash", None),
        ]
        for m in rng.sample(adults, k=min(4, len(adults))):
            entries.append(("tithe", rng.randint(10, 60) * 10_000, "mpesa", m.id))
        if week % 3 == 0:
            entries.append(("thanksgiving", rng.randint(20, 80) * 10_000, "cash", None))
        if week % 2 == 0:
            entries.append(("building_fund", rng.randint(30, 90) * 10_000, "cash", None))
        for i, (kind, cents, method, member_id) in enumerate(entries):
            pending = week == 0 and kind == "building_fund"
            db.session.add(
                Collection(
                    date=day,
                    service_id=service,
                    type=kind,
                    amount_cents=cents,
                    method=method,
                    mpesa_ref=f"SL{day:%m%d}{i:02d}DM{week:02d}" if method == "mpesa" else None,
                    member_id=member_id,
                    counted_by=treasurer.id,
                    verified_by=bishop.id,
                    status="pending_verification" if pending else "verified",
                    verified_at=None if pending else now,
                )
            )
            made += 1
    db.session.commit()
    return f"Seeded {made} collections."


def seed_forms() -> str:
    """Phase 10: the contact-update form (some answers waiting for review), the youth camp
    registration and a closed feedback form, all built by the Secretary."""
    from app.forms.service import CONSENT_LABEL, CONSENT_OPTIONS, match
    from app.models import Form, FormAnswer, FormField, FormResponse

    if db.session.scalar(select(Form.id).limit(1)) is not None:
        return "Forms already present."
    secretary = db.session.scalar(select(User).where(User.email == "secretary@demo.bhma.test"))
    if secretary is None:
        return "No demo secretary."
    today = utcnow().astimezone(NAIROBI).date()
    now = utcnow()
    rng = random.Random(10)  # noqa: S311 - deterministic demo data

    def form(
        title: str,
        kind: str,
        closes_on: date | None,
        fields: list[tuple[str, str, bool, str | None, list[str]]],
        closed: bool = False,
    ) -> tuple[Form, list[FormField]]:
        slug = title.lower().replace(" ", "-")[:40] + "-demo"
        f = Form(
            title=title,
            kind=kind,
            public_slug=slug,
            closes_on=closes_on,
            closed_at=now if closed else None,
            created_by=secretary.id,
        )
        db.session.add(f)
        db.session.flush()
        made = []
        for i, (label, type_, required, maps_to, options) in enumerate(fields):
            ff = FormField(
                form_id=f.id,
                label=label,
                type=type_,
                required=required,
                maps_to=maps_to,
                options=options,
                position=i,
                system=maps_to == "consent",
            )
            db.session.add(ff)
            made.append(ff)
        db.session.flush()
        return f, made

    def answer(f: Form, fields: list[FormField], values: list[str | None], days_ago: int) -> None:
        phone = next(
            (v for ff, v in zip(fields, values, strict=True) if ff.type == "phone" and v), None
        )
        status, member_id = match(phone)
        r = FormResponse(
            form_id=f.id,
            submitted_at=now - timedelta(days=days_ago, hours=rng.randint(0, 8)),
            phone=phone,
            matched_member_id=member_id,
            match_status=status,
            review_status="pending",
        )
        db.session.add(r)
        db.session.flush()
        for ff, v in zip(fields, values, strict=True):
            if v is not None:
                db.session.add(FormAnswer(response_id=r.id, field_id=ff.id, value=v))

    contact, cf = form(
        "Update your contact details",
        "contact_update",
        date(today.year, 12, 31),
        [
            ("Full name", "short_text", True, "full_name", []),
            ("Phone number", "phone", True, "phone", []),
            ("Location", "short_text", True, "location", []),
            ("Year of birth", "number", False, "birth_year", []),
            ("Which department would you like to join?", "choice", False, "department", []),
            (CONSENT_LABEL, "choice", True, "consent", CONSENT_OPTIONS),
        ],
    )
    known = list(
        db.session.scalars(
            select(Member)
            .where(Member.phone.like("+25472200%"), Member.deleted_at.is_(None))
            .order_by(Member.phone)
            .limit(4)
        )
    )
    places = ["Lower Kabete", "Kitsuru", "Gachie", "Ruaka"]
    for i, m in enumerate(known):
        answer(
            contact,
            cf,
            [
                m.full_name,
                m.phone,
                places[i],
                str(m.birth_year) if i % 2 else str((m.birth_year or 1980) + 1),
                "Praise & Worship" if i == 0 else None,
                "Yes" if i != 3 else "No",
            ],
            i,
        )
    answer(
        contact,
        cf,
        ["Grace Wambui", "+254722888111", "Banana Hill", "1994", "Youth", "Yes"],
        1,
    )
    camp, yf = form(
        "Youth camp registration",
        "general",
        date(today.year, 12, 15) if today.day < 15 else today + timedelta(days=6),
        [
            ("Full name", "short_text", True, "full_name", []),
            ("Phone number", "phone", False, "phone", []),
            ("Age", "number", True, None, []),
            ("T-shirt size", "choice", True, None, ["S", "M", "L", "XL"]),
        ],
    )
    for i, (name, phone, age, size) in enumerate(
        [
            ("Kevin Ochieng", "+254733000101", "16", "M"),
            ("Faith Njeri", "+254733000102", "15", "S"),
            ("Brian Kiprop", None, "17", "L"),
        ]
    ):
        answer(camp, yf, [name, phone, age, size], i + 1)
    feedback, ff = form(
        "Sunday service feedback",
        "general",
        today.replace(day=1) - timedelta(days=1),
        [
            ("How was the service?", "rating", True, None, []),
            ("What blessed you most?", "short_text", False, None, []),
        ],
        closed=True,
    )
    for i, (stars, note) in enumerate(
        [("5", "The worship"), ("4", "The sermon on patience"), ("5", None), ("3", "Too long")]
    ):
        answer(feedback, ff, [stars, note], 10 + i)
    db.session.commit()
    return "Seeded 3 forms."


def seed_demo() -> str:
    sync_permissions()
    if db.session.scalar(select(User.id).where(User.email == SUPERADMIN_EMAIL)) is not None:
        return " ".join(
            [
                "Demo users already present.",
                seed_people_extras(),
                seed_attendance_history(),
                seed_meetings(),
                seed_member_history(),
                seed_events(),
                seed_followups(),
                seed_messages(),
                seed_collections(),
                seed_forms(),
            ]
        )
    rng = random.Random(42)  # noqa: S311 - deterministic demo data
    pw = hash_password(DEMO_PASSWORD)
    roles = {r.system_key: r for r in db.session.scalars(select(Role)) if r.system_key}

    depts: dict[str, Department] = {}
    for name, subs in DEPARTMENTS.items():
        parent = Department(name=name)
        db.session.add(parent)
        db.session.flush()
        depts[name] = parent
        for sub in subs:
            sub_dept = Department(name=sub, parent_id=parent.id)
            db.session.add(sub_dept)
            depts[sub] = sub_dept
    db.session.flush()

    adults: list[Member] = []
    for i, name in enumerate(MEN + WOMEN):
        gender = "male" if name in MEN else "female"
        m = _member(name, gender, "adult", f"+2547{22000000 + i:08d}", rng.choice(LOCATIONS))
        m.birth_year = rng.randint(1955, 2004)
        db.session.add(m)
        adults.append(m)
    db.session.flush()
    for name, gender in CHILDREN:
        guardian = rng.choice(adults)
        child = _member(name, gender, "child", None, guardian.location or LOCATIONS[0])
        child.guardian_member_id = guardian.id
        child.birth_year = rng.randint(2012, 2021)
        db.session.add(child)
    for i in range(4):
        v = _member(
            ["Kelvin Mutiso", "Diana Jeptoo", "Collins Barasa", "Winnie Nekesa"][i],
            "male" if i % 2 == 0 else "female",
            "adult",
            f"+2547{33000000 + i:08d}",
            rng.choice(LOCATIONS),
        )
        v.status, v.consent_status, v.source = "visitor", "pending", "gate"
        v.consent_method = None
        db.session.add(v)

    admin = User(email=SUPERADMIN_EMAIL, password_hash=pw)
    db.session.add(admin)
    db.session.flush()
    db.session.add(UserRole(user_id=admin.id, role_id=roles["super_admin"].id, scope="church"))

    for du in DEMO_USERS:
        member = _member(du.name, du.gender, "adult", du.phone, "Banana Hill")
        db.session.add(member)
        db.session.flush()
        user = User(member_id=member.id, email=du.email, phone=du.phone, password_hash=pw)
        db.session.add(user)
        db.session.flush()
        if du.role:
            db.session.add(UserRole(user_id=user.id, role_id=roles[du.role].id, scope="church"))
        if du.leads:
            dept_name, kind = du.leads
            assign_leader(depts[dept_name].id, member.id, kind, actor=None)
    db.session.commit()
    total = len(adults) + len(CHILDREN) + 4 + len(DEMO_USERS)
    extras = " ".join(
        [
            seed_people_extras(),
            seed_attendance_history(),
            seed_meetings(),
            seed_member_history(),
            seed_events(),
            seed_followups(),
            seed_messages(),
            seed_collections(),
            seed_forms(),
        ]
    )
    return (
        f"Seeded {len(depts)} departments, {total} members, {len(DEMO_USERS) + 1} users. {extras}"
    )
