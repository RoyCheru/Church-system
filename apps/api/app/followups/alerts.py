"""In-app alerts for follow-ups: one per recipient per kind after a run, and the Monday digest.

The SMS digest arrives with messaging in Phase 8 (R-35).
"""

import uuid
from collections import Counter, defaultdict
from datetime import datetime

from sqlalchemy import func, select, update

from app.authz.core import CHURCH, effective_permissions
from app.extensions import db
from app.followups import config
from app.models import Department, Followup, Notification, User, UserRole
from app.notifications.service import notify

TITLES = ("Pastor", "Bishop", "Rev.", "Rev", "Reverend", "Deacon", "Elder", "Evangelist")


def plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def headline(kind: str, n: int, rules: config.Rules, department: str | None = None) -> str:
    if kind == "visitor_not_returned":
        have = "hasn't" if n == 1 else "haven't"
        return (
            f"{plural(n, 'visitor', 'visitors')} {have} come back for "
            f"{rules.visitor_missed_sundays} Sundays"
        )
    if kind == "member_absent_sundays":
        return (
            f"{plural(n, 'member', 'members')} missed "
            f"{rules.member_absent_sundays} Sundays in a row"
        )
    if kind == "membership_suggestion":
        verb = "is" if n == 1 else "are"
        return f"{plural(n, 'visitor', 'visitors')} {verb} ready to become members"
    team = f"{department} " if department else ""
    return (
        f"{n} {team}{'member' if n == 1 else 'members'} missed "
        f"{rules.dept_meetings_missed} meetings in a row"
    )


def link(kind: str, department_id: uuid.UUID | None = None) -> str:
    if kind == "visitor_not_returned":
        return "/visitors?filter=need"
    if department_id is not None:
        return f"/followups?kind={kind}&department={department_id}"
    return f"/followups?kind={kind}"


def department_managers(department_id: uuid.UUID) -> set[uuid.UUID]:
    """Active users holding ``followups.manage`` for a scope containing the department.

    Only department-scoped holders: church-wide holders get the church alerts instead
    (ADR-023: meetings missed goes to that department's leaders).
    """
    users = db.session.scalars(
        select(User)
        .join(UserRole, UserRole.user_id == User.id)
        .where(UserRole.scope == "departments", User.is_active.is_(True))
        .distinct()
    ).all()
    out: set[uuid.UUID] = set()
    for u in users:
        s = effective_permissions(u).scope("followups.manage")
        if s is not None and s != CHURCH and department_id in s:
            out.add(u.id)
    return out


def notify_new(now: datetime) -> int:
    """Announce follow-ups opened since the last announcement; stamps ``notified_at``."""
    rows = db.session.scalars(
        select(Followup).where(Followup.status == "open", Followup.notified_at.is_(None))
    ).all()
    if not rows:
        return 0
    rules = config.rules()
    sent = 0
    church: Counter[str] = Counter()
    by_dept: Counter[uuid.UUID] = Counter()
    for f in rows:
        if f.kind == "dept_meetings_missed" and f.department_id is not None:
            by_dept[f.department_id] += 1
        else:
            church[f.kind] += 1
    for kind, n in church.items():
        users = config.recipients(kind)
        notify(users, f"followups.{kind}", headline(kind, n, rules), link=link(kind))
        sent += len(users)
    names = {
        k: v
        for k, v in db.session.execute(
            select(Department.id, Department.name).where(Department.id.in_(list(by_dept)))
        )
    }
    for did, n in by_dept.items():
        users = department_managers(did)
        title = headline("dept_meetings_missed", n, rules, names.get(did))
        notify(
            users, "followups.dept_meetings_missed", title, link=link("dept_meetings_missed", did)
        )
        sent += len(users)
    db.session.execute(
        update(Followup).where(Followup.id.in_([f.id for f in rows])).values(notified_at=now)
    )
    return sent


def short_name(full_name: str) -> str:
    """'Pastor Ruth Nyambura' -> 'Pastor Ruth'; 'Samuel Kariuki' -> 'Samuel'."""
    words = full_name.split()
    if not words:
        return ""
    if words[0] in TITLES and len(words) > 1:
        return f"{words[0]} {words[1]}"
    return words[0]


def digest(now: datetime) -> int:
    """Monday 08:00: one notification per digest recipient summarising open follow-ups."""
    counts: Counter[str] = Counter()
    for kind, n in db.session.execute(
        select(Followup.kind, func.count())
        .where(Followup.status == "open", Followup.kind != "dept_meetings_missed")
        .group_by(Followup.kind)
    ):
        counts[kind] = n
    if not sum(counts.values()):
        return 0
    rules = config.rules()
    parts = []
    if counts["visitor_not_returned"]:
        parts.append(
            plural(counts["visitor_not_returned"], "visitor not returned", "visitors not returned")
        )
    if counts["member_absent_sundays"]:
        parts.append(plural(counts["member_absent_sundays"], "member absent", "members absent"))
    if counts["membership_suggestion"]:
        parts.append(
            plural(
                counts["membership_suggestion"],
                "ready to become a member",
                "ready to become members",
            )
        )
    body = " · ".join(parts)
    lead_kind = next(
        k
        for k in ("visitor_not_returned", "member_absent_sundays", "membership_suggestion")
        if counts[k]
    )
    lead = headline(lead_kind, counts[lead_kind], rules)
    if lead_kind == "visitor_not_returned":
        n = rules.visitor_missed_sundays
        lead = lead.replace(f"{n} Sundays", f"{n} or more Sundays")
    users = config.recipients("digest")
    names: dict[uuid.UUID, str] = defaultdict(str)
    for u in db.session.scalars(select(User).where(User.id.in_(list(users)))):
        names[u.id] = short_name(u.member.full_name) if u.member else ""
    for uid in users:
        who = names[uid]
        title = f"{who}, {lead[0].lower()}{lead[1:]}." if who else f"{lead}."
        db.session.add(
            Notification(
                user_id=uid,
                kind="followups.digest",
                title=title[:200],
                body=body,
                link=link(lead_kind),
            )
        )
    from app.messaging.auto import digest_sms  # R-35: the SMS version, from Phase 8

    digest_sms(users, f"{lead}. {body}.", now)
    return len(users)
