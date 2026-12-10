"""Phase 7: the follow-up engine and the visitor lifecycle (PRD 5.12, ADR-044, ADR-045).

Frozen at Wednesday 16 Dec 2026. Completed Sundays with services: 22, 29 Nov; 6, 13 Dec.
Choir meetings on Thursdays 26 Nov, 3 Dec, 10 Dec.
"""

import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest
import time_machine
from flask.testing import FlaskClient
from sqlalchemy import func, select

from app.common.time import NAIROBI
from app.extensions import db
from app.followups import engine
from app.jobs import runner
from app.models import (
    AuditLog,
    ChurchSettings,
    Department,
    Followup,
    Meeting,
    MeetingAttendance,
    Member,
    Message,
    MessageRecipient,
    Notification,
    User,
)
from tests.conftest import Headers
from tests.factories import leader_of, make_department, make_member, make_user
from tests.phase6 import WEDNESDAY, old_member, run_rules, service, sunday

Auth = Callable[[User], Headers]
SUNDAYS = [date(2026, 11, 22), date(2026, 11, 29), date(2026, 12, 6), date(2026, 12, 13)]
MEETINGS = [date(2026, 11, 26), date(2026, 12, 3), date(2026, 12, 10)]


@pytest.fixture(autouse=True)
def wednesday() -> Iterator[None]:
    with time_machine.travel(WEDNESDAY, tick=False):
        yield


def at_local(day: date, hhmm: time = time(9, 0)) -> datetime:
    return datetime.combine(day, hhmm, NAIROBI).astimezone(UTC)


def meeting(dept: Department, day: date) -> Meeting:
    m = Meeting(
        department_id=dept.id,
        title="Practice",
        type="practice",
        starts_at=at_local(day, time(17, 0)),
    )
    db.session.add(m)
    db.session.commit()
    return m


def marks(m: Meeting, entries: dict[Member, str], guest: bool = False) -> None:
    for person, status in entries.items():
        db.session.add(
            MeetingAttendance(
                id=uuid.uuid4(),
                meeting_id=m.id,
                member_id=person.id,
                status=status,
                absence_reason="travel" if status == "absent" else None,
                is_guest=guest,
                marked_at=m.starts_at,
                synced_at=m.starts_at,
            )
        )
    db.session.commit()


def set_rules(**rules: Any) -> None:
    s = db.session.get(ChurchSettings, 1)
    assert s is not None
    s.rules = {**(s.rules or {}), **rules}
    db.session.commit()


def opened() -> set[tuple[str, str]]:
    rows = db.session.execute(
        select(Followup.kind, Member.full_name)
        .join(Member, Member.id == Followup.member_id)
        .where(Followup.status == "open")
    )
    return {(k, n) for k, n in rows}


def followup(name: str, kind: str) -> Followup:
    f = db.session.scalar(
        select(Followup)
        .join(Member, Member.id == Followup.member_id)
        .where(Member.full_name == name, Followup.kind == kind)
        .order_by(Followup.opened_at.desc())
    )
    assert f is not None, (name, kind)
    return f


@dataclass
class World:
    choir: Department
    people: dict[str, Member]


def scenario() -> World:
    """The fixed history every rule test starts from."""
    choir = make_department("Choir")
    p: dict[str, Member] = {}
    # Members (since January).
    p["regular"] = old_member("Regular Rose", "female")
    p["absent3"] = old_member("Peter Absent")  # last seen 22 Nov: 3 Sundays missed
    p["absent2"] = old_member("Mary Twice", "female")  # last seen 29 Nov: 2 missed
    p["newcomer"] = make_member(
        "New Neema", "female", created_at=datetime(2026, 12, 10, tzinfo=UTC)
    )  # joined after 6 Dec: only 13 Dec counts
    p["placeholder"] = old_member("Removed member", is_placeholder=True)
    p["removed"] = old_member("Gone Gabriel", deleted_at=datetime(2026, 12, 1, tzinfo=UTC))
    # Visitors.
    p["v_gone"] = make_member("Collins Omondi", status="visitor", first_visit_date=SUNDAYS[0])
    p["v_two"] = make_member("Dennis Maina", status="visitor", first_visit_date=SUNDAYS[0])
    p["v_recent"] = make_member(
        "Lilian Chebet", "female", status="visitor", first_visit_date=SUNDAYS[2]
    )
    p["v_regular"] = make_member(
        "Sharon Atieno",
        "female",
        status="visitor",
        first_visit_date=SUNDAYS[0],
        invited_by_member_id=None,
    )
    # Choir: all at church every Sunday; c1 missed the last 3 practices, c2 came to the last,
    # c3 missed 2; a guest's absences don't count.
    p["c1"] = old_member("Choir One", departments=[choir])
    p["c2"] = old_member("Choir Two", "female", departments=[choir])
    p["c3"] = old_member("Choir Three", departments=[choir])
    p["guest"] = old_member("Guest Singer")

    everyone = [p["regular"], p["c1"], p["c2"], p["c3"], p["guest"], p["v_regular"]]
    sunday(SUNDAYS[0], [*everyone, p["absent3"], p["absent2"], p["v_gone"], p["v_two"]])
    sunday(SUNDAYS[1], [*everyone, p["absent2"], p["v_two"]])
    sunday(SUNDAYS[2], [*everyone, p["v_recent"], p["newcomer"]])
    sunday(SUNDAYS[3], everyone)
    m1, m2, m3 = (meeting(choir, d) for d in MEETINGS)
    marks(m1, {p["c1"]: "absent", p["c2"]: "absent", p["c3"]: "present"})
    marks(m2, {p["c1"]: "absent", p["c2"]: "absent", p["c3"]: "absent"})
    marks(m3, {p["c1"]: "absent", p["c2"]: "present", p["c3"]: "absent"})
    for m in (m1, m2, m3):
        marks(m, {p["guest"]: "absent"}, guest=True)
    return World(choir, p)


EXPECTED = {
    ("member_absent_sundays", "Peter Absent"),
    ("visitor_not_returned", "Collins Omondi"),
    ("visitor_not_returned", "Dennis Maina"),
    ("membership_suggestion", "Sharon Atieno"),
    ("dept_meetings_missed", "Choir One"),
}


# --- AC1: exactly the expected follow-ups ----------------------------------------------------


def test_ac1_seeded_history_gives_exactly_the_expected_followups() -> None:
    scenario()
    result = run_rules()
    assert opened() == EXPECTED
    assert result["opened"] == {
        "member_absent_sundays": 1,
        "visitor_not_returned": 2,
        "membership_suggestion": 1,
        "dept_meetings_missed": 1,
    }
    assert result["inactive"] == 0
    peter = followup("Peter Absent", "member_absent_sundays")
    assert peter.anchor_date == SUNDAYS[0]
    assert peter.detail == {"missed": 3, "last_seen": "2026-11-22"}
    collins = followup("Collins Omondi", "visitor_not_returned")
    assert collins.detail == {"missed": 3, "last_seen": "2026-11-22", "visits": 1}
    choir = followup("Choir One", "dept_meetings_missed")
    assert choir.department_id is not None
    assert choir.detail["missed"] == 3 and choir.detail["reasons"] == ["travel"] * 3
    assert followup("Sharon Atieno", "membership_suggestion").detail == {"visits": 4}


def test_a_sunday_in_progress_is_never_counted_as_missed() -> None:
    v = make_member("Visitor", status="visitor", first_visit_date=SUNDAYS[2])
    sunday(SUNDAYS[2], [v])
    sunday(SUNDAYS[3], [])
    service(date(2026, 12, 20), status="open")
    with time_machine.travel(at_local(date(2026, 12, 20), time(8, 0)), tick=False):
        run_rules()
    assert opened() == set()  # only 13 Dec is completed: 1 missed
    with time_machine.travel(at_local(date(2026, 12, 21), time(8, 0)), tick=False):
        run_rules()
    assert opened() == {("visitor_not_returned", "Visitor")}


# --- AC2: thresholds and switches in settings ------------------------------------------------


def test_ac2_thresholds_change_the_outcome() -> None:
    scenario()
    set_rules(
        visitor_missed_sundays=3,  # Dennis (2 missed) no longer; Collins (3) still
        member_absent_sundays=2,  # Mary (2 missed) now too
        membership_after_visits=2,  # Dennis has 2 visits
        dept_meetings_missed=2,  # Choir Three (2 in a row) now too
    )
    run_rules()
    assert opened() == {
        ("member_absent_sundays", "Peter Absent"),
        ("member_absent_sundays", "Mary Twice"),
        ("visitor_not_returned", "Collins Omondi"),
        ("membership_suggestion", "Sharon Atieno"),
        ("membership_suggestion", "Dennis Maina"),
        ("dept_meetings_missed", "Choir One"),
        ("dept_meetings_missed", "Choir Three"),
    }


@pytest.mark.parametrize(
    ("switch", "kind"),
    [
        ("visitor_followup_on", "visitor_not_returned"),
        ("member_absence_on", "member_absent_sundays"),
        ("membership_suggestion_on", "membership_suggestion"),
        ("dept_meetings_on", "dept_meetings_missed"),
    ],
)
def test_ac2_a_rule_switched_off_opens_nothing(switch: str, kind: str) -> None:
    scenario()
    set_rules(**{switch: False})
    run_rules()
    assert opened() == {e for e in EXPECTED if e[0] != kind}


def test_ac2_settings_edited_through_the_api_change_the_outcome(
    client: FlaskClient, auth: Auth
) -> None:
    scenario()
    admin = auth(make_user("super_admin", with_member=False))
    res = client.patch(
        "/api/v1/settings", json={"rules": {"member_absent_sundays": 2}}, headers=admin
    )
    assert res.status_code == 200
    rules = res.get_json()["rules"]
    assert rules["member_absent_sundays"] == 2
    assert rules["visitor_missed_sundays"] == 2  # other keys kept
    run_rules()
    assert ("member_absent_sundays", "Mary Twice") in opened()


# --- AC3: idempotent ---------------------------------------------------------------------------


def test_ac3_rerunning_never_duplicates() -> None:
    scenario()
    run_rules()
    first = db.session.scalar(select(func.count()).select_from(Followup))
    again = run_rules()
    assert again["opened"] == {} and again["notified"] == 0
    with time_machine.travel(WEDNESDAY + timedelta(days=1), tick=False):
        assert run_rules()["opened"] == {}
    assert db.session.scalar(select(func.count()).select_from(Followup)) == first == 5


def test_ac3_cron_ticks_in_the_same_hour_run_the_rules_once() -> None:
    scenario()
    runner.tick()
    runner.tick()
    db.session.expire_all()
    assert opened() == EXPECTED
    assert db.session.scalar(select(func.count()).select_from(Followup)) == 5


def test_logged_followup_is_not_reopened_but_a_new_absence_is(
    client: FlaskClient, auth: Auth
) -> None:
    w = scenario()
    run_rules()
    h = auth(make_user("secretary", with_member=False))
    f = followup("Peter Absent", "member_absent_sundays")
    res = client.post(
        f"/api/v1/followups/{f.id}/logs",
        json={"method": "call", "outcome": "will_come", "note": "Was travelling"},
        headers=h,
    )
    assert res.status_code == 201
    assert res.get_json()["status"] == "closed" and res.get_json()["closed_reason"] == "logged"
    run_rules()
    assert ("member_absent_sundays", "Peter Absent") not in opened()  # same absence

    # He comes back on 20 Dec, then misses 27 Dec, 3 and 10 Jan: a new absence.
    sunday(date(2026, 12, 20), [w.people["absent3"]])
    for d in (date(2026, 12, 27), date(2027, 1, 3), date(2027, 1, 10)):
        sunday(d, [])
    with time_machine.travel(at_local(date(2027, 1, 12)), tick=False):
        run_rules()
    new = followup("Peter Absent", "member_absent_sundays")
    assert new.id != f.id and new.status == "open" and new.anchor_date == date(2026, 12, 20)


# --- closing on return ---------------------------------------------------------------------------


def test_check_in_through_sync_closes_sunday_followups(client: FlaskClient, auth: Auth) -> None:
    w = scenario()
    run_rules()
    s = service(date(2026, 12, 20), status="open")
    with time_machine.travel(at_local(date(2026, 12, 20), time(8, 45)), tick=False):
        h = auth(make_user("gate_usher", with_member=False))
        items = [
            {
                "kind": "checkin",
                "id": str(uuid.uuid4()),
                "service_id": str(s.id),
                "member_id": str(w.people[name].id),
                "at": at_local(date(2026, 12, 20), time(8, 40)).isoformat(),
            }
            for name in ("v_gone", "absent3")
        ]
        res = client.post("/api/v1/sync", json={"items": items}, headers=h)
        assert res.status_code == 200
        assert [r["status"] for r in res.get_json()["results"]] == ["ok", "ok"]
    db.session.expire_all()
    for name, kind in (
        ("Collins Omondi", "visitor_not_returned"),
        ("Peter Absent", "member_absent_sundays"),
    ):
        f = followup(name, kind)
        assert (f.status, f.closed_reason) == ("closed", "auto_returned")
    assert ("visitor_not_returned", "Dennis Maina") in opened()  # untouched


def test_run_closes_followups_when_attendance_was_added_later() -> None:
    """Self-healing: a check-in recorded another way (e.g. a correction) still closes it."""
    w = scenario()
    run_rules()
    sunday(date(2026, 12, 20), [w.people["v_two"]])
    with time_machine.travel(at_local(date(2026, 12, 21)), tick=False):
        run_rules()
    assert followup("Dennis Maina", "visitor_not_returned").closed_reason == "auto_returned"


def test_present_at_practice_closes_the_meetings_followup(client: FlaskClient, auth: Auth) -> None:
    w = scenario()
    run_rules()
    m = meeting(w.choir, date(2026, 12, 16))  # today 17:00; marked a little after
    with time_machine.travel(at_local(date(2026, 12, 16), time(17, 30)), tick=False):
        h = auth(leader_of(w.choir))
        res = client.put(
            f"/api/v1/meetings/{m.id}/register",
            json={"marks": [{"member_id": str(w.people["c1"].id), "status": "present"}]},
            headers=h,
        )
        assert res.status_code == 200, res.get_json()
    db.session.expire_all()
    f = followup("Choir One", "dept_meetings_missed")
    assert (f.status, f.closed_reason) == ("closed", "auto_returned")


def test_confirming_membership_closes_the_suggestion(client: FlaskClient, auth: Auth) -> None:
    w = scenario()
    run_rules()
    sec = make_user("secretary", with_member=False)
    res = client.post(
        f"/api/v1/members/{w.people['v_regular'].id}/confirm-membership", headers=auth(sec)
    )
    assert res.status_code == 200
    f = followup("Sharon Atieno", "membership_suggestion")
    assert (f.status, f.closed_reason, f.closed_by) == ("closed", "confirmed", sec.id)
    run_rules()
    assert ("membership_suggestion", "Sharon Atieno") not in opened()


def test_never_auto_promoted() -> None:
    w = scenario()
    run_rules()
    run_rules()
    db.session.refresh(w.people["v_regular"])
    assert w.people["v_regular"].status == "visitor"


# --- inactive (ADR-045, R-38) ----------------------------------------------------------------


def test_inactive_after_weeks_and_reactivated_by_check_in(client: FlaskClient, auth: Auth) -> None:
    for d in SUNDAYS:
        service(d)
    quiet = old_member("Quiet Kamau")  # nothing since January
    singer = old_member("Practice Only")  # no Sundays, but at practice on 10 Dec
    recent = make_member("Joined Nov", created_at=datetime(2026, 11, 1, tzinfo=UTC))
    choir = make_department("Choir")
    marks(meeting(choir, MEETINGS[2]), {singer: "late"})
    result = run_rules()
    assert result["inactive"] == 1
    for m in (quiet, singer, recent):
        db.session.refresh(m)
    assert (quiet.status, singer.status, recent.status) == ("inactive", "member", "member")
    assert ("member_absent_sundays", "Quiet Kamau") in opened()  # stays open
    entry = db.session.scalar(select(AuditLog).where(AuditLog.action == "member.marked_inactive"))
    assert entry is not None and entry.entity_id == str(quiet.id) and entry.actor_id is None

    s = service(date(2026, 12, 20), status="open")
    with time_machine.travel(at_local(date(2026, 12, 20), time(8, 45)), tick=False):
        h = auth(make_user("gate_usher", with_member=False))
        item = {
            "kind": "checkin",
            "id": str(uuid.uuid4()),
            "service_id": str(s.id),
            "member_id": str(quiet.id),
            "at": at_local(date(2026, 12, 20), time(8, 40)).isoformat(),
        }
        assert client.post("/api/v1/sync", json={"items": [item]}, headers=h).status_code == 200
    db.session.refresh(quiet)
    assert quiet.status == "member"
    assert db.session.scalar(select(AuditLog).where(AuditLog.action == "member.reactivated"))


def test_inactive_switch_and_weeks_setting() -> None:
    for d in SUNDAYS:
        service(d)
    quiet = old_member("Quiet Kamau")
    set_rules(inactive_on=False)
    run_rules()
    db.session.refresh(quiet)
    assert quiet.status == "member"
    set_rules(inactive_on=True, inactive_after_weeks=60)  # since January is < 60 weeks
    run_rules()
    db.session.refresh(quiet)
    assert quiet.status == "member"


def test_never_confirmed_visitor_reactivates_as_visitor() -> None:
    v = make_member("Was Visitor", status="inactive", first_visit_date=SUNDAYS[0])
    engine.reactivate(v.id)
    db.session.commit()
    db.session.refresh(v)
    assert v.status == "visitor"


# --- notifications ------------------------------------------------------------------------


def notes(user: User) -> list[Notification]:
    return list(
        db.session.scalars(
            select(Notification).where(Notification.user_id == user.id).order_by(Notification.kind)
        )
    )


def test_one_notification_per_recipient_per_kind_and_leaders_get_their_team() -> None:
    bishop = make_user("bishop", with_member=False)
    sec = make_user("secretary", with_member=False)
    w = scenario()
    leader = leader_of(w.choir)
    run_rules()
    kinds = [n.kind for n in notes(sec)]
    assert kinds == [
        "followups.member_absent_sundays",
        "followups.membership_suggestion",
        "followups.visitor_not_returned",
    ]
    assert [n.kind for n in notes(bishop)] == kinds  # the meetings alert isn't the pastor's
    visitors = next(n for n in notes(sec) if n.kind == "followups.visitor_not_returned")
    assert visitors.title == "2 visitors haven't come back for 2 Sundays"
    assert visitors.link == "/visitors?filter=need"
    team = notes(leader)
    assert [n.title for n in team] == ["1 Choir member missed 3 meetings in a row"]
    run_rules()
    assert len(notes(sec)) == 3  # nothing new, nothing announced again


def test_alert_recipients_from_settings() -> None:
    bishop = make_user("bishop", with_member=False)
    sec = make_user("secretary", with_member=False)
    usher = make_user("gate_usher", with_member=False)  # not eligible: ignored
    s = db.session.get(ChurchSettings, 1)
    assert s is not None
    s.alert_recipients = {"visitor_not_returned": [str(sec.id), str(usher.id)]}
    db.session.commit()
    scenario()
    run_rules()
    assert "followups.visitor_not_returned" in [n.kind for n in notes(sec)]
    assert "followups.visitor_not_returned" not in [n.kind for n in notes(bishop)]
    assert notes(usher) == []
    assert "followups.member_absent_sundays" in [n.kind for n in notes(bishop)]  # default


def test_monday_digest_once_a_week_from_8am() -> None:
    sec = make_user("secretary", with_member=False)
    sec.member = make_member("Pastor Ruth Nyambura", "female", phone="+254711999001")
    db.session.commit()
    scenario()
    run_rules()

    def digests() -> list[Notification]:
        db.session.expire_all()
        return [n for n in notes(sec) if n.kind == "followups.digest"]

    # The digest for this week (Monday 14 Dec 08:00 had passed by Wednesday) runs first.
    runner.tick()
    assert len(digests()) == 1
    with time_machine.travel(at_local(date(2026, 12, 21), time(7, 30)), tick=False):
        runner.tick()
    assert len(digests()) == 1  # Monday before 08:00: not yet
    with time_machine.travel(at_local(date(2026, 12, 21), time(8, 15)), tick=False):
        runner.tick()
        runner.tick()
    found = digests()
    assert len(found) == 2  # once for the new week
    # The ticks also created the 20 Dec service, so by Monday it is a completed Sunday:
    # Lilian (last seen 6 Dec) and Mary (last seen 29 Nov) are now overdue too.
    assert found[-1].title == "Pastor Ruth, 3 visitors haven't come back for 2 or more Sundays."
    assert found[-1].body == (
        "3 visitors not returned · 2 members absent · 1 ready to become a member"
    )
    # R-35: the SMS version, once a week, through messaging (Phase 8).
    sms = db.session.scalars(
        select(MessageRecipient)
        .join(Message, Message.id == MessageRecipient.message_id)
        .where(Message.source == "auto:digest")
        .order_by(Message.created_at)
    ).all()
    assert len(sms) == 2 and {r.phone for r in sms} == {"+254711999001"}
    assert (sms[-1].text or "").startswith(
        "Hello Ruth, 3 visitors haven't come back for 2 or more Sundays. 3 visitors not returned"
    )


# --- the API ------------------------------------------------------------------------------------


def test_visitors_filters_counts_and_status(client: FlaskClient, auth: Auth) -> None:
    w = scenario()
    run_rules()
    h = auth(make_user("secretary", with_member=False))
    body = client.get("/api/v1/visitors", headers=h).get_json()
    assert body["counts"] == {"need": 2, "attending": 2, "followed": 0, "all": 4}
    assert body["window"] == [d.isoformat() for d in SUNDAYS]
    first = body["items"][0]
    assert first["full_name"] == "Collins Omondi" and first["group"] == "need"
    assert first["missed"] == 3 and first["visits"] == 1
    assert [s["present"] for s in first["sundays"]] == [True, False, False, False]
    sharon = next(v for v in body["items"] if v["full_name"] == "Sharon Atieno")
    assert sharon["membership_suggestion_id"] and sharon["visits"] == 4

    fid = first["followup_id"]
    res = client.post(
        f"/api/v1/followups/{fid}/logs",
        json={"method": "sms", "outcome": "no_answer"},
        headers=h,
    )
    assert res.status_code == 201
    body = client.get("/api/v1/visitors?filter=followed", headers=h).get_json()
    assert [v["full_name"] for v in body["items"]] == ["Collins Omondi"]
    assert body["items"][0]["last_log"]["method"] == "sms"
    assert body["counts"]["need"] == 1
    del w


def test_keep_open_dismiss_and_closed_conflict(client: FlaskClient, auth: Auth) -> None:
    scenario()
    run_rules()
    h = auth(make_user("secretary", with_member=False))
    f = followup("Dennis Maina", "visitor_not_returned")
    url = f"/api/v1/followups/{f.id}"
    res = client.post(
        f"{url}/logs", json={"method": "call", "outcome": "no_answer", "keep_open": True}, headers=h
    )
    assert res.get_json()["status"] == "open" and res.get_json()["log_count"] == 1
    res = client.post(f"{url}/dismiss", json={"note": "Moved to Nakuru"}, headers=h)
    assert res.get_json()["closed_reason"] == "dismissed"
    assert client.post(f"{url}/dismiss", json={}, headers=h).status_code == 409
    res = client.post(f"{url}/logs", json={"method": "call", "outcome": "other"}, headers=h)
    assert res.status_code == 409
    bad = client.post(
        f"/api/v1/followups/{followup('Peter Absent', 'member_absent_sundays').id}/logs",
        json={"method": "pigeon", "outcome": "reached"},
        headers=h,
    )
    assert bad.status_code == 422
    detail = client.get(url, headers=h).get_json()
    assert [lg["outcome"] for lg in detail["logs"]] == ["no_answer"]


def test_leader_sees_and_acts_only_on_their_team(client: FlaskClient, auth: Auth) -> None:
    w = scenario()
    inviter = w.people["c2"]
    invited = make_member(
        "Choir Guest",
        status="visitor",
        first_visit_date=SUNDAYS[0],
        invited_by_member_id=inviter.id,
    )
    sunday(date(2026, 11, 15), [invited])  # an extra earlier Sunday
    run_rules()
    leader = leader_of(w.choir)
    h = auth(leader)

    body = client.get("/api/v1/followups", headers=h).get_json()
    assert {(i["kind"], i["member"]["full_name"]) for i in body["items"]} == {
        ("dept_meetings_missed", "Choir One"),
        ("visitor_not_returned", "Choir Guest"),  # invited by a choir member
    }
    assert client.get("/api/v1/followups/summary", headers=h).get_json()["total"] == 2
    visitors = client.get("/api/v1/visitors", headers=h).get_json()
    assert [v["full_name"] for v in visitors["items"]] == ["Choir Guest"]

    other = followup("Peter Absent", "member_absent_sundays")
    assert client.get(f"/api/v1/followups/{other.id}", headers=h).status_code == 404
    res = client.post(
        f"/api/v1/followups/{other.id}/logs",
        json={"method": "call", "outcome": "reached"},
        headers=h,
    )
    assert res.status_code == 404
    mine = followup("Choir One", "dept_meetings_missed")
    res = client.post(
        f"/api/v1/followups/{mine.id}/logs",
        json={"method": "visit", "outcome": "reached"},
        headers=h,
    )
    assert res.status_code == 201


def test_usher_cannot_see_visitors_or_followups(client: FlaskClient, auth: Auth) -> None:
    scenario()
    run_rules()
    h = auth(make_user("gate_usher", with_member=False))
    assert client.get("/api/v1/visitors", headers=h).status_code == 403
    assert client.get("/api/v1/followups", headers=h).status_code == 403


def test_phone_numbers_only_with_contacts_permission(client: FlaskClient, auth: Auth) -> None:
    v = make_member(
        "Phone Visitor", status="visitor", first_visit_date=SUNDAYS[0], phone="+254712345678"
    )
    sunday(SUNDAYS[0], [v])
    for d in SUNDAYS[1:]:
        sunday(d, [])
    run_rules()
    sec = client.get("/api/v1/visitors", headers=auth(make_user("secretary"))).get_json()
    assert sec["items"][0]["phone"] == "+254712345678"
    item = client.get("/api/v1/followups", headers=auth(make_user("secretary"))).get_json()
    assert item["items"][0]["member"]["phone"] == "+254712345678"


def test_member_followups_on_the_profile(client: FlaskClient, auth: Auth) -> None:
    w = scenario()
    run_rules()
    h = auth(make_user("secretary", with_member=False))
    res = client.get(f"/api/v1/members/{w.people['absent3'].id}/followups", headers=h)
    assert [i["kind"] for i in res.get_json()["items"]] == ["member_absent_sundays"]


def test_settings_rules_validation_and_recipient_options(client: FlaskClient, auth: Auth) -> None:
    sec = make_user("secretary")
    admin = auth(make_user("super_admin", with_member=False))
    bad = client.patch(
        "/api/v1/settings", json={"rules": {"visitor_missed_sundays": 0}}, headers=admin
    )
    assert bad.status_code == 422
    res = client.patch(
        "/api/v1/settings",
        json={
            "rules": {"inactive_on": False},
            "auto_messages": {"welcome_visitor_sms": False},
            "alert_recipients": {"digest": [str(sec.id)]},
        },
        headers=admin,
    )
    assert res.status_code == 200
    body = res.get_json()
    assert body["rules"]["inactive_on"] is False and body["rules"]["member_absent_sundays"] == 3
    assert body["auto_messages"]["welcome_visitor_sms"] is False
    assert body["auto_messages"]["birthday_sms"] is True
    assert body["alert_recipients"] == {"digest": [str(sec.id)]}
    options = client.get("/api/v1/settings/alert-recipients/options", headers=admin).get_json()
    assert str(sec.id) in [o["id"] for o in options["items"]]


def test_anonymising_closes_followups_and_clears_notes(client: FlaskClient, auth: Auth) -> None:
    from app.members.deletion import anonymise
    from app.models import FollowupLog

    w = scenario()
    run_rules()
    sec = make_user("secretary", with_member=False)
    f = followup("Peter Absent", "member_absent_sundays")
    client.post(
        f"/api/v1/followups/{f.id}/logs",
        json={"method": "call", "outcome": "reached", "note": "Private detail", "keep_open": True},
        headers=auth(sec),
    )
    anonymise(w.people["absent3"], sec, uuid.uuid4())
    db.session.commit()
    db.session.refresh(f)
    assert (f.status, f.closed_reason, f.detail) == ("closed", "dismissed", {})
    log = db.session.scalar(select(FollowupLog).where(FollowupLog.followup_id == f.id))
    assert log is not None and log.note is None


def test_member_detail_counts_visits(client: FlaskClient, auth: Auth) -> None:
    w = scenario()
    h = auth(make_user("secretary", with_member=False))
    body = client.get(f"/api/v1/members/{w.people['v_two'].id}", headers=h).get_json()
    assert body["visits"] == 2


def test_bishop_changes_rules_but_not_other_settings(client: FlaskClient, auth: Auth) -> None:
    """R-39: ``settings.rules`` covers the automatic rules only."""
    bishop = auth(make_user("bishop", with_member=False))
    res = client.patch(
        "/api/v1/settings",
        json={"rules": {"visitor_missed_sundays": 3}, "auto_messages": {"birthday_sms": False}},
        headers=bishop,
    )
    assert res.status_code == 200
    assert res.get_json()["rules"]["visitor_missed_sundays"] == 3
    assert (
        client.get("/api/v1/settings/alert-recipients/options", headers=bishop).status_code == 200
    )
    for body in ({"name": "Another name"}, {"rules": {"inactive_on": False}, "sms_sender_id": "X"}):
        assert client.patch("/api/v1/settings", json=body, headers=bishop).status_code == 403
    sec = auth(make_user("secretary", with_member=False))
    res = client.patch("/api/v1/settings", json={"rules": {"inactive_on": False}}, headers=sec)
    assert res.status_code == 403


def test_profile_says_ready_only_when_the_visits_rule_suggests_it(
    client: FlaskClient, auth: Auth
) -> None:
    """A visitor's profile flags "Ready to become a member" only with an open suggestion."""
    world = scenario()
    run_rules()
    bishop = auth(make_user("bishop"))
    ready = client.get(f"/api/v1/members/{world.people['v_regular'].id}", headers=bishop).get_json()
    assert ready["membership_suggested"] is True and ready["visits"] == 4
    assert ready["can"]["confirm_membership"] is True
    two = client.get(f"/api/v1/members/{world.people['v_two'].id}", headers=bishop).get_json()
    assert two["membership_suggested"] is False and two["visits"] == 2
    assert two["can"]["confirm_membership"] is True  # confirming early stays possible
