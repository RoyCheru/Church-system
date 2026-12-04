"""Realistic demo data for development (never production). Deterministic (seeded RNG).

All demo users share the password in DEMO_PASSWORD. Emails use the reserved .test TLD.
"""

import random
from dataclasses import dataclass

from sqlalchemy import select

from app.auth.passwords import hash_password
from app.authz.leadership import assign_leader
from app.authz.seed import sync_permissions
from app.extensions import db
from app.models import Department, Member, Role, User, UserRole, normalise_name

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


def seed_demo() -> str:
    sync_permissions()
    if db.session.scalar(select(User.id).where(User.email == SUPERADMIN_EMAIL)) is not None:
        return "Demo data already present — nothing to do."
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
    return f"Seeded {len(depts)} departments, {total} members, {len(DEMO_USERS) + 1} users."
