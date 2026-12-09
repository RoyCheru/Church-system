"""Automatic messages (PRD 5.13), each switched on or off in settings.

Each one is a normal message (same pipeline, opt-outs, pacing) with an ``auto_key`` so it is
created once however many ticks run: one welcome per Sunday's first visitors, one birthday
message per day, one reminder per event, one "we missed you" per absence follow-up.
"""

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import extract, select

from app.authz.core import department_subtree
from app.authz.seed import DEFAULT_AUTO_MESSAGES
from app.common.time import NAIROBI
from app.extensions import db
from app.members.scope import members_in_departments
from app.messaging import service as svc
from app.messaging.text import first_name
from app.models import Event, Followup, Member, Message, MessageTemplate, User

DEFAULT_TEXTS = {
    "welcome": (
        "Welcome",
        "Hello {first_name}, thank you for worshipping with us at {church} on Sunday. "
        "We would love to see you again. God bless you!",
    ),
    "birthday": (
        "Birthday wishes",
        "Happy birthday {first_name}! The family at {church} celebrates you today. "
        "May God bless your new year.",
    ),
    "child_birthday": (
        "Child birthday",
        "Hello {first_name}, happy birthday to {child_name} from all of us at {church}! God bless.",
    ),
    "event_reminder": (
        "Event reminder",
        "Hello {first_name}, a reminder: {event} on {date} at {time}. {church}.",
    ),
    "we_missed_you": (
        "We missed you",
        "Hello {first_name}, we missed you at church these past Sundays. We are praying for "
        "you and hope to see you soon. {church}.",
    ),
}
EXTRA_TEMPLATES = (
    (
        "Sunday reminder",
        "Hello {first_name}, join us this Sunday at 9:00am for the Main Service "
        "at {church}. God bless you!",
    ),
    ("Fellowship", "Hello {first_name}, you are invited to fellowship this week at {church}."),
)


def ensure_default_templates() -> int:
    """One template per automatic kind, plus two everyday ones. Idempotent."""
    made = 0
    have = set(
        db.session.scalars(select(MessageTemplate.kind).where(MessageTemplate.deleted_at.is_(None)))
    )
    for kind, (name, body) in DEFAULT_TEXTS.items():
        if kind not in have:
            db.session.add(MessageTemplate(name=name, body=body, kind=kind))
            made += 1
    if "custom" not in have:
        for name, body in EXTRA_TEMPLATES:
            db.session.add(MessageTemplate(name=name, body=body, kind="custom"))
            made += 1
    return made


def _on(key: str) -> bool:
    s = svc.church()
    merged = {**DEFAULT_AUTO_MESSAGES, **dict(s.auto_messages or {})}
    return bool(merged.get(key, False))


def _template(kind: str) -> tuple[str, str, Any]:
    t = db.session.scalar(
        select(MessageTemplate)
        .where(MessageTemplate.kind == kind, MessageTemplate.deleted_at.is_(None))
        .order_by(MessageTemplate.created_at)
        .limit(1)
    )
    if t is not None:
        return t.name, t.body, t.id
    name, body = DEFAULT_TEXTS[kind]
    return name, body, None


def _exists(key: str) -> bool:
    return db.session.scalar(select(Message.id).where(Message.auto_key == key)) is not None


def _send(kind: str, key: str, title: str, planned: list[svc.Planned], **kw: Any) -> bool:
    if not planned or _exists(key):
        return False
    name, body, template_id = _template(kind)
    svc.create(
        title=title,
        body=body,
        audience={"kind": "auto", "label": name},
        planned=planned,
        user=None,
        template_id=template_id,
        source=f"auto:{kind}",
        auto_key=key,
        **kw,
    )
    return True


def _adults() -> Any:
    return select(Member).where(
        Member.deleted_at.is_(None),
        Member.anonymised_at.is_(None),
        Member.is_placeholder.is_(False),
        Member.age_group == "adult",
    )


def _fmt_day(d: date) -> str:
    return f"{d.day} {d:%b}"


def welcome(today: date) -> bool:
    """The Monday after a first visit (PRD 6.2): last Sunday's first-time visitors."""
    if not _on("welcome_visitor_sms") or today.isoweekday() != 1:
        return False
    sunday = today - timedelta(days=1)
    people = db.session.scalars(
        _adults().where(Member.status == "visitor", Member.first_visit_date == sunday)
    ).all()
    return _send(
        "welcome",
        f"welcome:{sunday}",
        f"Welcome · first visits {_fmt_day(sunday)}",
        svc.plan(people),
    )


def _birthday_clause(today: date) -> Any:
    day = today.day
    # 29 Feb birthdays are greeted on 28 Feb in other years.
    leap_extra = today.month == 2 and today.day == 28 and not _leap(today.year)
    days = [day, 29] if leap_extra else [day]
    return (extract("month", Member.date_of_birth) == today.month) & (
        extract("day", Member.date_of_birth).in_(days)
    )


def _leap(y: int) -> bool:
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def birthdays(today: date) -> bool:
    if not _on("birthday_sms"):
        return False
    people = db.session.scalars(
        _adults().where(Member.date_of_birth.is_not(None), _birthday_clause(today))
    ).all()
    return _send(
        "birthday", f"birthday:{today}", f"Birthday wishes · {_fmt_day(today)}", svc.plan(people)
    )


def child_birthdays(today: date) -> bool:
    """ADR-025: to the guardian's phone, addressed to the parent; off by default."""
    if not _on("child_birthday_sms"):
        return False
    kids = db.session.scalars(
        select(Member).where(
            Member.deleted_at.is_(None),
            Member.anonymised_at.is_(None),
            Member.age_group == "child",
            Member.guardian_member_id.is_not(None),
            Member.date_of_birth.is_not(None),
            _birthday_clause(today),
        )
    ).all()
    planned: list[svc.Planned] = []
    for kid in kids:
        guardian = db.session.get(Member, kid.guardian_member_id)
        if guardian is None or guardian.deleted_at is not None or guardian.anonymised_at:
            continue
        planned += svc.plan([guardian], {"child_name": first_name(kid.full_name)})
    return _send(
        "child_birthday", f"child_birthday:{today}", f"Child birthdays · {_fmt_day(today)}", planned
    )


def we_missed_you(now: datetime) -> int:
    """Once per absence follow-up opened in the last week (off by default)."""
    if not _on("we_missed_you_sms"):
        return 0
    made = 0
    for f in db.session.scalars(
        select(Followup).where(
            Followup.kind == "member_absent_sundays",
            Followup.status == "open",
            Followup.opened_at >= now - timedelta(days=7),
        )
    ):
        m = db.session.get(Member, f.member_id)
        if m is None:
            continue
        made += _send(
            "we_missed_you", f"missed:{f.id}", f"We missed you · {m.full_name}", svc.plan([m])
        )
    return made


def event_reminders(now: datetime) -> int:
    """Reminders whose time has come (R-32): the event's audience, then marked sent."""
    if not _on("event_reminders"):
        return 0
    events = db.session.scalars(
        select(Event)
        .where(
            Event.deleted_at.is_(None),
            Event.reminder_status == "scheduled",
            Event.reminder_scheduled_for <= now,
        )
        .with_for_update(skip_locked=True)
    ).all()
    made = 0
    for e in events:
        stmt = _adults().where(Member.status.in_(("member", "visitor")))
        if e.department_id is not None:
            stmt = _adults().where(members_in_departments(department_subtree({e.department_id})))
        else:
            stmt = stmt.where(Member.status == "member")
        local = e.starts_at.astimezone(NAIROBI)
        extra = {
            "event": e.title,
            "date": f"{local:%a} {local.day} {local:%b}",
            "time": local.strftime("%-I:%M%p").lower(),
        }
        key = f"event:{e.id}"
        if _send(
            "event_reminder",
            key,
            f"Reminder: {e.title}",
            svc.plan(db.session.scalars(stmt).all(), extra),
            event_id=e.id,
        ):
            made += 1
        msg = db.session.scalar(select(Message).where(Message.auto_key == key))
        e.reminder_status = "sent"
        e.reminder_sent_at = now
        e.reminder_message_id = msg.id if msg else None
    db.session.commit()
    return made


def digest_sms(user_ids: set[uuid.UUID], summary: str, now: datetime) -> bool:
    """R-35: the Monday follow-up summary by SMS to the digest recipients (once a week)."""
    if not _on("digest_sms") or not user_ids:
        return False
    year, week, _ = now.astimezone(NAIROBI).isocalendar()
    key = f"digest:{year}-W{week:02d}"
    if _exists(key):
        return False
    people = db.session.scalars(
        select(Member).join(User, User.member_id == Member.id).where(User.id.in_(list(user_ids)))
    ).all()
    if not people:
        return False
    svc.create(
        title="Monday follow-up summary",
        body=f"Hello {{first_name}}, {summary} Open the app to follow up.",
        audience={"kind": "auto", "label": "Follow-up alerts"},
        planned=svc.plan(people),
        user=None,
        source="auto:digest",
        auto_key=key,
    )
    return True


def daily(now: datetime) -> dict[str, Any]:
    today = now.astimezone(NAIROBI).date()
    out = {
        "welcome": welcome(today),
        "birthday": birthdays(today),
        "child_birthday": child_birthdays(today),
        "we_missed_you": we_missed_you(now),
    }
    db.session.commit()
    return out
