"""Role-based dashboard (brief §6.7, PRD 5.8, ADR-041/042)."""

import time as clock
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest
import time_machine
from flask.testing import FlaskClient
from sqlalchemy import insert, text, update

from app.extensions import db
from app.models import (
    ChurchSettings,
    Department,
    DepartmentMember,
    Member,
    Service,
    ServiceAttendance,
    User,
)
from tests.conftest import Headers
from tests.factories import leader_of, make_department, make_member, make_user
from tests.phase6 import WEDNESDAY, check_in, old_member, run_rules, service, sunday

Auth = Callable[[User], Headers]

BISHOP = [
    "start_gate",
    "total_members",
    "last_sunday",
    "attendance_rate",
    "new_visitors",
    "absent_last_sunday",  # Phase 10b (R-50 C)
    "monthly_attendance",
    "last_sunday_breakdown",
    "needs_followup",
    "consent_pending",
    "upcoming_events",
    "finance_month",
]
SECRETARY = [k for k in BISHOP if k != "finance_month"]
LEADER = [
    "total_members",
    "last_sunday",
    "attendance_rate",
    "new_visitors",
    "absent_last_sunday",
    "church_benchmark",
    "meeting_attendance",
    "monthly_attendance",
    "last_sunday_breakdown",
    "team_followups",
    "joined_recently",
    "my_attendance",
    "upcoming_events",
]


@pytest.fixture(autouse=True)
def wednesday() -> Iterator[None]:
    with time_machine.travel(WEDNESDAY, tick=False):
        yield


def get(client: FlaskClient, h: Headers, **params: str) -> Any:
    res = client.get("/api/v1/dashboard", query_string=params, headers=h)
    return res


def keys(body: dict[str, Any]) -> list[str]:
    return [w["key"] for w in body["widgets"]]


def widget(body: dict[str, Any], key: str) -> dict[str, Any]:
    found: dict[str, Any] = next(w["data"] for w in body["widgets"] if w["key"] == key)
    return found


# --- exact widget set per role (exit criterion) ---------------------------------------------


def test_exact_widgets_per_role(client: FlaskClient, auth: Auth) -> None:
    worship = make_department("Worship")
    bishop, secretary = make_user("bishop"), make_user("secretary")
    leader = leader_of(worship)
    assistant = leader_of(worship, "assistant")

    for user, expected in ((bishop, BISHOP), (secretary, SECRETARY)):
        res = get(client, auth(user))
        assert res.status_code == 200
        assert res.get_json()["scope"] == "church"
        assert keys(res.get_json()) == expected

    for user in (leader, assistant):
        body = get(client, auth(user)).get_json()
        assert body["scope"] == "department"
        assert body["viewing"]["name"] == "Worship"
        assert keys(body) == LEADER
        assert body["switcher"] == []  # one department: no switcher

    # The Bishop can look at one department too (the gate card stays: church-wide gate access).
    body = get(client, auth(bishop), department_id=str(worship.id)).get_json()
    assert body["scope"] == "department"
    assert keys(body) == ["start_gate", *LEADER]


@pytest.mark.parametrize("role_key", ["gate_usher", "super_admin", "treasurer"])
def test_no_dashboard(role_key: str, client: FlaskClient, auth: Auth) -> None:
    res = get(client, auth(make_user(role_key)))
    assert res.status_code == 403


def test_finance_card_follows_the_permission(client: FlaskClient, auth: Auth) -> None:
    secretary = make_user("secretary", "treasurer")  # finance.record / verify, not view_totals
    assert "finance_month" not in keys(get(client, auth(secretary)).get_json())
    body = get(client, auth(make_user("bishop"))).get_json()
    card = widget(body, "finance_month")
    assert card["month"] == "2026-12-01" and card["available"] is True
    assert card["total_cents"] == 0 and card["change_percent"] is None  # no collections yet


def test_switcher_and_scope(client: FlaskClient, auth: Auth) -> None:
    intercessors = make_department("Intercessors")
    youth = make_department("Youth")
    choir = make_department("Choir", parent=youth)
    other = make_department("Elders")
    leader = leader_of(intercessors)
    assert leader.member_id is not None
    from app.authz.leadership import assign_leader

    assign_leader(youth.id, leader.member_id, "leader", actor=None)
    db.session.commit()
    h = auth(leader)
    body = get(client, h).get_json()
    assert [s["name"] for s in body["switcher"]] == ["Intercessors", "Youth"]
    assert body["viewing"]["name"] == "Intercessors"
    assert get(client, h, department_id=str(youth.id)).get_json()["viewing"]["name"] == "Youth"
    # A sub-team is in scope; another department is not (404: no hint it exists).
    assert get(client, h, department_id=str(choir.id)).status_code == 200
    assert get(client, h, department_id=str(other.id)).status_code == 404

    bishop = get(client, auth(make_user("bishop"))).get_json()
    assert bishop["switcher"][0] == {"id": None, "name": "Whole church"}
    assert "Choir" not in [s["name"] for s in bishop["switcher"]]  # top-level only


# --- figures (ADR-041) ----------------------------------------------------------------------


def test_church_figures(client: FlaskClient, auth: Auth) -> None:
    a = old_member("Alice", "female")
    b = old_member("Brian")
    c = old_member("Cate Child", "female", age_group="child")
    late_joiner = make_member(
        "Dan", created_at=datetime(2026, 12, 10, tzinfo=UTC)
    )  # counts from 10 Dec
    visitor = make_member("Vera", "female", status="visitor", first_visit_date=date(2026, 11, 29))
    new_visitor = make_member(
        "Wanja", "female", status="visitor", first_visit_date=date(2026, 12, 6)
    )

    sunday(date(2026, 11, 22), [a])  # 1 of 3 members
    sunday(date(2026, 11, 29), [a, b, visitor])  # 2 of 3
    first = sunday(date(2026, 12, 6), [a, visitor, new_visitor])
    second = service(date(2026, 12, 6), time(11, 0), title="Second service")
    check_in(second, [a])  # two services, one Sunday: Alice counts once (ADR-013)
    check_in(second, [b], voided=True)  # voided: not present
    sunday(date(2026, 12, 13), [a, b, c, late_joiner])  # 4 of 4
    del first

    bishop = make_user("bishop", with_member=False)
    body = get(client, auth(bishop)).get_json()

    assert widget(body, "total_members") == {
        "total": 4,
        "man": 2,
        "woman": 1,
        "child": 1,
        "small": True,
    }
    assert widget(body, "last_sunday") == {
        "date": "2026-12-13",
        "present": 4,
        "members_present": 4,
        "members": 4,
        "small": True,
    }
    rate = widget(body, "attendance_rate")
    # December: (1/3 + 4/4) / 2 = 67%. November: (1/3 + 2/3) / 2 = 50%.
    assert (rate["month"], rate["percent"], rate["trend"]) == ("2026-12-01", 67, 17)
    assert (rate["present"], rate["possible"], rate["sundays"]) == (5, 7, 2)

    breakdown = widget(body, "last_sunday_breakdown")
    assert (breakdown["total"], breakdown["man"], breakdown["woman"], breakdown["child"]) == (
        4,
        2,
        1,
        1,
    )
    months = widget(body, "monthly_attendance")["months"]
    assert [m["label"] for m in months] == ["Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    # Headcounts include visitors: Nov (1 + 3) / 2 = 2; Dec (3 + 4) / 2 = 4 (3.5 rounds up).
    assert (months[4]["average"], months[5]["average"]) == (2, 4)
    assert months[0]["average"] is None

    visitors = widget(body, "new_visitors")
    assert visitors == {"month": "2026-12-01", "count": 1, "need_followup": 0}


def test_month_before_its_first_sunday_reports_last_month(client: FlaskClient, auth: Auth) -> None:
    a = old_member("Alice", "female")
    sunday(date(2026, 11, 29), [a])
    with time_machine.travel(datetime(2026, 12, 2, 9, 0, tzinfo=UTC), tick=False):
        body = get(client, auth(make_user("bishop", with_member=False))).get_json()
    assert body["month"] == "2026-11-01"
    assert widget(body, "attendance_rate")["percent"] == 100


def test_needs_followup_from_followups(client: FlaskClient, auth: Auth) -> None:
    """Phase 7: the card lists open follow-ups (the rule runs in the cron job)."""
    regular = old_member("Regular")
    gone4 = old_member("Peter Kamau", location="Ruaka", phone="+254712000001")
    gone3 = old_member("Esther Wambui", "female", location="Karuri")
    sunday(date(2026, 11, 22), [regular])
    sunday(date(2026, 11, 29), [regular, gone3])
    sunday(date(2026, 12, 6), [regular])
    sunday(date(2026, 12, 13), [regular])
    del gone4

    body = get(client, auth(make_user("secretary", with_member=False))).get_json()
    assert widget(body, "needs_followup")["count"] == 0  # nothing until the rules run
    run_rules()
    body = get(client, auth(make_user("secretary", with_member=False))).get_json()
    card = widget(body, "needs_followup")
    assert card["count"] == 1
    assert card["by_kind"] == {"member_absent_sundays": 1}
    item = card["items"][0]
    assert item["full_name"] == "Peter Kamau"
    assert item["kind"] == "member_absent_sundays"
    assert item["missed"] == 4
    assert item["phone"] == "+254712000001"  # the Secretary sees contacts

    s = db.session.get(ChurchSettings, 1)
    assert s is not None
    s.rules = {**(s.rules or {}), "member_absent_sundays": 2}
    db.session.commit()
    run_rules()
    card = widget(get(client, auth(make_user("secretary"))).get_json(), "needs_followup")
    assert sorted(i["full_name"] for i in card["items"]) == ["Esther Wambui", "Peter Kamau"]


def test_visitor_needs_followup_after_missed_sundays(client: FlaskClient, auth: Auth) -> None:
    v = make_member("Sharon", "female", status="visitor", first_visit_date=date(2026, 12, 6))
    other = old_member("Regular")
    sunday(date(2026, 12, 6), [v, other])
    sunday(date(2026, 12, 13), [other])
    run_rules()
    h = auth(make_user("bishop", with_member=False))
    assert widget(get(client, h).get_json(), "new_visitors")["need_followup"] == 0
    sunday(date(2026, 12, 20), [other])
    with time_machine.travel(datetime(2026, 12, 21, 9, 0, tzinfo=UTC), tick=False):
        run_rules()
        h = auth(make_user("bishop", with_member=False))  # a token made after the jump
        assert widget(get(client, h).get_json(), "new_visitors")["need_followup"] == 1


def test_department_figures(client: FlaskClient, auth: Auth) -> None:
    worship = make_department("Worship")
    choir = make_department("Choir", parent=worship)
    singer = old_member("Grace", "female", departments=[choir])  # sub-team counts (Q-21)
    player = old_member("Otieno", departments=[worship])
    outsider = old_member("Outsider")
    leader = leader_of(worship)
    db.session.execute(
        update(Member)
        .where(Member.id == leader.member_id)
        .values(created_at=datetime(2026, 1, 1, tzinfo=UTC))
    )
    db.session.commit()
    leader_member = db.session.get(Member, leader.member_id)
    assert leader_member is not None
    for member, joined in ((singer, date(2026, 12, 10)), (player, date(2026, 3, 1))):
        db.session.execute(
            update(DepartmentMember)
            .where(DepartmentMember.member_id == member.id)
            .values(joined_at=joined)
        )
    db.session.commit()
    sunday(date(2026, 12, 6), [singer, outsider, leader_member])
    sunday(date(2026, 12, 13), [singer, player, leader_member])

    body = get(client, auth(leader)).get_json()
    assert widget(body, "total_members")["total"] == 3  # Grace, Otieno and the leader
    assert widget(body, "last_sunday")["present"] == 3
    rate = widget(body, "attendance_rate")
    assert rate["percent"] == 83  # (2/3 + 3/3) / 2
    assert widget(body, "church_benchmark")["percent"] == 75  # (3/4 + 3/4) / 2
    assert widget(body, "my_attendance")["present"] == 2
    recent = widget(body, "joined_recently")
    assert recent["count"] == 1  # Grace joined on 10 Dec; Otieno in March
    assert recent["items"][0]["full_name"] == "Grace"
    assert widget(body, "team_followups")["count"] == 0


def test_dashboard_speed_on_a_larger_church(client: FlaskClient, auth: Auth) -> None:
    """PRD §7: dashboard p95 < 800 ms warm. ~600 people, 26 Sundays, ~60% present."""
    import random

    rng = random.Random(6)  # noqa: S311 - test data
    rows = [
        {
            "id": uuid.uuid4(),
            "full_name": f"Person {i}",
            "name_normalised": f"person {i}",
            "gender": rng.choice(["male", "female"]),
            "age_group": rng.choice(["adult", "adult", "child"]),
            "status": "member" if i < 540 else "visitor",
            "source": "manual",
            "consent_status": "pending",
            "is_placeholder": False,
            "sms_opt_out": False,
            "created_at": datetime(2026, 1, 1, tzinfo=UTC),
            "updated_at": datetime(2026, 1, 1, tzinfo=UTC),
        }
        for i in range(600)
    ]
    db.session.execute(insert(Member), rows)
    first = date(2026, 12, 13) - timedelta(weeks=25)
    services = []
    for week in range(26):
        s = Service(
            date=first + timedelta(weeks=week), start_time=time(9, 0), title="Main", status="closed"
        )
        db.session.add(s)
        services.append(s)
    db.session.flush()
    attendance = [
        {
            "id": uuid.uuid4(),
            "service_id": s.id,
            "member_id": r["id"],
            "checked_in_at": datetime.combine(s.date, datetime.min.time(), UTC),
            "method": "gate",
        }
        for s in services
        for r in rows
        if rng.random() < 0.6
    ]
    db.session.execute(insert(ServiceAttendance), attendance)
    db.session.commit()
    # A live database keeps planner statistics (autovacuum); bulk-loaded test tables need them.
    for t in ("members", "services", "service_attendance"):
        db.session.execute(text(f"ANALYZE {t}"))
    db.session.commit()

    h = auth(make_user("bishop", with_member=False))
    assert get(client, h).status_code == 200  # warm
    started = clock.perf_counter()
    res = get(client, h)
    elapsed = clock.perf_counter() - started
    assert res.status_code == 200
    assert widget(res.get_json(), "total_members")["total"] == 540
    assert elapsed < 0.8, f"dashboard took {elapsed:.2f}s"


def test_leader_without_department_gets_404(client: FlaskClient, auth: Auth) -> None:
    dept = make_department("Temporary")
    user = make_user("department_leader", departments=[dept])
    dept_row = db.session.get(Department, dept.id)
    assert dept_row is not None
    dept_row.deleted_at = datetime(2026, 12, 1, tzinfo=UTC)
    db.session.commit()
    assert get(client, auth(user)).status_code in (403, 404)
