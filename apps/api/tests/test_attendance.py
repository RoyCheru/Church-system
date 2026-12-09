"""Sunday services, gate register, offline sync, live view and the job runner (Phase 4)."""

import io
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
import time_machine
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import func, select

from app.attendance import services as svc
from app.attendance.gate import visit_counts
from app.config import Settings
from app.extensions import db
from app.jobs import runner
from app.models import AuditLog, ChurchSettings, Job, Member, Service, ServiceAttendance, User
from tests.conftest import Headers
from tests.factories import leader_of, make_department, make_member, make_user

Auth = Callable[[User], Headers]

SUNDAY = date(2026, 12, 13)
# 08:30 in Nairobi (UTC+3) on that Sunday.
SUNDAY_MORNING = datetime(2026, 12, 13, 5, 30, tzinfo=UTC)


@pytest.fixture
def sunday() -> Iterator[None]:
    with time_machine.travel(SUNDAY_MORNING, tick=False):
        yield


@pytest.fixture
def usher() -> User:
    return make_user("gate_usher")


def today_service(client: FlaskClient, h: Headers) -> dict[str, Any]:
    res = client.get("/api/v1/services/today", headers=h)
    assert res.status_code == 200, res.get_json()
    services: list[dict[str, Any]] = res.get_json()["services"]
    assert services, "a Sunday service should exist"
    return services[0]


def checkin(
    service_id: str, member_id: uuid.UUID | str, at: datetime | None = None, **kw: Any
) -> dict[str, Any]:
    return {
        "kind": "checkin",
        "id": str(kw.pop("id", uuid.uuid4())),
        "service_id": service_id,
        "member_id": str(member_id),
        "at": (at or SUNDAY_MORNING).isoformat(),
    }


def visitor(service_id: str, name: str, **kw: Any) -> dict[str, Any]:
    return {
        "kind": "visitor",
        "id": str(uuid.uuid4()),
        "attendance_id": str(uuid.uuid4()),
        "service_id": service_id,
        "at": SUNDAY_MORNING.isoformat(),
        "full_name": name,
        "gender": "female",
        "age_group": "adult",
        **kw,
    }


def send(client: FlaskClient, h: Headers, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    res = client.post("/api/v1/sync", json={"items": items}, headers=h)
    assert res.status_code == 200, res.get_json()
    results: list[dict[str, Any]] = res.get_json()["results"]
    return results


def live_rows(service_id: str) -> int:
    return int(
        db.session.scalar(
            select(func.count()).where(
                ServiceAttendance.service_id == uuid.UUID(service_id),
                ServiceAttendance.voided_at.is_(None),
            )
        )
        or 0
    )


# --- services -----------------------------------------------------------------------------


def test_services_come_from_settings_once(sunday: None) -> None:
    row = db.session.get(ChurchSettings, 1)
    assert row is not None
    row.service_times = [
        {"weekday": "sunday", "time": "07:30", "title": "First Service"},
        {"weekday": "sunday", "time": "10:00", "title": "Second Service"},
        {"weekday": "wednesday", "time": "18:00", "title": "Midweek"},
    ]
    db.session.commit()
    assert svc.ensure_services(SUNDAY, 7) == 3  # two Sunday services + Wednesday
    assert svc.ensure_services(SUNDAY, 7) == 0  # idempotent
    db.session.commit()
    titles = [s.title for s in svc.services_on(SUNDAY)]
    assert titles == ["First Service", "Second Service"]

    # Settings changes affect new dates only; existing services stay as they were.
    row.service_times = [{"weekday": "sunday", "time": "08:00", "title": "Only Service"}]
    db.session.commit()
    svc.ensure_services(SUNDAY, 1)
    assert [s.title for s in svc.services_on(SUNDAY)] == ["First Service", "Second Service"]


def test_sunday_is_counted_in_nairobi_time() -> None:
    # 21:30 UTC on Saturday is 00:30 on Sunday in Nairobi.
    assert svc.nairobi_today(datetime(2026, 12, 12, 21, 30, tzinfo=UTC)) == SUNDAY
    assert svc.nairobi_today(datetime(2026, 12, 12, 20, 59, tzinfo=UTC)) == date(2026, 12, 12)


def test_today_creates_the_service_without_the_cron(
    client: FlaskClient, auth: Auth, usher: User, sunday: None
) -> None:
    s = today_service(client, auth(usher))
    assert s["date"] == "2026-12-13" and s["status"] == "open"
    assert today_service(client, auth(usher))["id"] == s["id"]


def test_adhoc_service(client: FlaskClient, auth: Auth, usher: User, sunday: None) -> None:
    h = auth(usher)
    res = client.post(
        "/api/v1/services", json={"title": "Youth Service", "start_time": "14:00"}, headers=h
    )
    assert res.status_code == 201 and res.get_json()["is_adhoc"] is True
    again = client.post(
        "/api/v1/services", json={"title": "Again", "start_time": "14:00"}, headers=h
    )
    assert again.status_code == 409
    past = client.post(
        "/api/v1/services",
        json={"title": "Old", "start_time": "09:00", "date": "2026-12-01"},
        headers=h,
    )
    assert past.status_code == 422


# --- job runner ---------------------------------------------------------------------------


@pytest.fixture
def cron_secret(app: Flask) -> Iterator[str]:
    settings: Settings = app.extensions["settings"]
    settings.cron_secret = "test-cron-secret"  # noqa: S105 - test value
    yield "test-cron-secret"
    settings.cron_secret = None


def test_cron_tick_needs_the_secret(client: FlaskClient, app: Flask) -> None:
    assert client.post("/internal/cron/tick").status_code == 404  # no secret configured
    settings: Settings = app.extensions["settings"]
    settings.cron_secret = "right"  # noqa: S105 - test value
    try:
        assert (
            client.post("/internal/cron/tick", headers={"X-Cron-Secret": "wrong"}).status_code
            == 404
        )
        assert (
            client.post("/internal/cron/tick", headers={"X-Cron-Secret": "right"}).status_code
            == 200
        )
    finally:
        settings.cron_secret = None


def test_tick_creates_a_week_of_services_once(
    client: FlaskClient, cron_secret: str, sunday: None
) -> None:
    h = {"X-Cron-Secret": cron_secret}
    first = client.post("/internal/cron/tick", headers=h).get_json()
    # services.ensure, meetings.ensure, meetings.lock, followups.run, the weekly digest (due: a
    # Sunday morning is after Monday 08:00 of the same ISO week), messages.auto (daily, after
    # 08:00 Nairobi) and messages.dispatch (every tick).
    periodic = len(runner.PERIODIC)
    assert first == {"enqueued": periodic, "ran": periodic, "not_done": 0}
    second = client.post("/internal/cron/tick", headers=h).get_json()
    assert second == {"enqueued": 0, "ran": 0, "not_done": 0}  # same hour: same job key
    n = db.session.scalar(select(func.count()).select_from(Service))
    assert n == 1  # 7 days from this Sunday: only this Sunday (default service times)
    with time_machine.travel(SUNDAY_MORNING + timedelta(hours=1), tick=False):
        hourly = periodic - 2  # the digest ran this week and messages.auto today
        assert client.post("/internal/cron/tick", headers=h).get_json()["ran"] == hourly
    assert db.session.scalar(select(func.count()).select_from(Service)) == 1


def test_failing_job_is_retried_then_marked_failed(
    sunday: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(payload: dict[str, Any]) -> None:
        raise RuntimeError("boom")

    monkeypatch.setitem(runner.HANDLERS, "test.boom", boom)
    runner.enqueue("test.boom", "test.boom:1", {}, SUNDAY_MORNING)
    db.session.commit()
    for attempt in range(1, 4):
        with time_machine.travel(SUNDAY_MORNING + timedelta(hours=attempt), tick=False):
            runner.tick(5)
    job = db.session.scalar(select(Job).where(Job.kind == "test.boom"))
    assert job is not None and job.status == "failed" and job.attempts == 3
    assert job.last_error and "boom" in job.last_error


# --- sync ---------------------------------------------------------------------------------


def test_offline_batch_of_30_and_2_visitors_syncs_once(
    client: FlaskClient, auth: Auth, usher: User, sunday: None
) -> None:
    """PRD 5.6 AC1, at the API: the same batch sent twice gives 32 records, 2 new visitors."""
    h = auth(usher)
    s = today_service(client, h)
    people = [make_member(f"Gate Person {i}") for i in range(30)]
    items = [checkin(s["id"], p.id) for p in people]
    items += [
        visitor(s["id"], "Wanjiku Visitor", phone="0722 555 001"),
        visitor(s["id"], "Otieno Visitor", gender="male"),
    ]
    before = db.session.scalar(select(func.count()).select_from(Member))

    first = send(client, h, items)
    assert [r["status"] for r in first] == ["ok"] * 32
    again = send(client, h, items)  # the phone didn't hear back and retries
    assert [r["status"] for r in again] == ["duplicate"] * 32

    assert live_rows(s["id"]) == 32
    assert db.session.scalar(select(func.count()).select_from(Member)) == (before or 0) + 2
    new = db.session.scalar(select(Member).where(Member.full_name == "Wanjiku Visitor"))
    assert new is not None
    assert (new.status, new.source, new.consent_status, new.first_visit_date) == (
        "visitor",
        "gate",
        "pending",
        SUNDAY,
    )
    assert new.phone == "+254722555001"


def test_two_ushers_same_person_one_record(
    client: FlaskClient, auth: Auth, usher: User, sunday: None
) -> None:
    """PRD 5.6 AC2."""
    other_usher = make_user("gate_usher")
    s = today_service(client, auth(usher))
    person = make_member("Grace Wanjiru")
    a = send(client, auth(usher), [checkin(s["id"], person.id)])[0]
    b = send(client, auth(other_usher), [checkin(s["id"], person.id)])[0]
    assert a["status"] == "ok" and b["status"] == "duplicate"
    assert b["attendance_id"] == a["attendance_id"]
    assert live_rows(s["id"]) == 1


def test_void_then_check_in_again(
    client: FlaskClient, auth: Auth, usher: User, sunday: None
) -> None:
    h = auth(usher)
    s = today_service(client, h)
    person = make_member()
    first = send(client, h, [checkin(s["id"], person.id)])[0]
    void = {"kind": "void", "id": str(uuid.uuid4()), "attendance_id": first["attendance_id"]}
    assert send(client, h, [void])[0]["status"] == "ok"
    assert send(client, h, [void])[0]["status"] == "duplicate"
    assert live_rows(s["id"]) == 0
    assert send(client, h, [checkin(s["id"], person.id)])[0]["status"] == "ok"
    total = db.session.scalar(select(func.count()).select_from(ServiceAttendance))
    assert total == 2 and live_rows(s["id"]) == 1  # voided rows are kept, never deleted


def test_closed_register_takes_late_offline_items_only(
    client: FlaskClient, auth: Auth, usher: User, sunday: None
) -> None:
    s = today_service(client, auth(usher))
    early, late = make_member(), make_member()
    closed_at = SUNDAY_MORNING + timedelta(hours=3)
    with time_machine.travel(closed_at, tick=False):
        res = client.post(f"/api/v1/services/{s['id']}/close", headers=auth(usher))
        assert res.status_code == 200
    with time_machine.travel(closed_at + timedelta(minutes=30), tick=False):
        h = auth(usher)  # access tokens last 15 minutes
        # Recorded offline at 08:30, before the close at 11:30: accepted.
        ok = send(client, h, [checkin(s["id"], early.id, at=SUNDAY_MORNING)])[0]
        assert ok["status"] == "ok"
        # Recorded after the close: refused.
        after = closed_at + timedelta(minutes=5)
        refused = send(client, h, [checkin(s["id"], late.id, at=after)])[0]
        assert (refused["status"], refused["reason"]) == ("rejected", "This register is closed.")


def test_checkin_time_is_kept_to_the_service_day(
    client: FlaskClient, auth: Auth, usher: User, sunday: None
) -> None:
    h = auth(usher)
    s = today_service(client, h)
    a, b = make_member(), make_member()
    send(
        client,
        h,
        [
            checkin(s["id"], a.id, at=SUNDAY_MORNING + timedelta(days=2)),  # phone clock ahead
            checkin(s["id"], b.id, at=SUNDAY_MORNING - timedelta(days=3)),  # phone clock behind
        ],
    )
    times = dict(
        db.session.execute(
            select(ServiceAttendance.member_id, ServiceAttendance.checked_in_at)
        ).all()
    )
    assert times[a.id] == SUNDAY_MORNING  # "now"
    assert times[b.id] == datetime(2026, 12, 12, 21, 0, tzinfo=UTC)  # 00:00 Sunday in Nairobi


def test_mixed_batch_reports_each_item(
    client: FlaskClient, auth: Auth, usher: User, sunday: None
) -> None:
    dept = make_department("Worship Team")
    leader = leader_of(dept)
    singer = make_member("Singer", departments=[dept])
    stranger = make_member("Stranger")
    s = today_service(client, auth(usher))
    items = [
        checkin(s["id"], stranger.id),  # leaders can't use the gate
        {
            "kind": "early_arrival",
            "id": str(uuid.uuid4()),
            "service_id": s["id"],
            "member_id": str(singer.id),
        },
        {
            "kind": "early_arrival",
            "id": str(uuid.uuid4()),
            "service_id": s["id"],
            "member_id": str(stranger.id),
        },
        visitor(s["id"], "Not Allowed"),
    ]
    results = send(client, auth(leader), items)
    assert [r["status"] for r in results] == ["rejected", "ok", "rejected", "rejected"]
    assert results[2]["reason"] == "This person isn't in your team."
    row = db.session.scalar(
        select(ServiceAttendance).where(ServiceAttendance.member_id == singer.id)
    )
    assert row is not None and row.method == "early_arrival_by_leader"
    assert db.session.scalar(select(AuditLog).where(AuditLog.action == "attendance.early_arrival"))


def test_visitor_with_a_bad_phone_is_refused(
    client: FlaskClient, auth: Auth, usher: User, sunday: None
) -> None:
    h = auth(usher)
    s = today_service(client, h)
    result = send(client, h, [visitor(s["id"], "Bad Phone", phone="12345")])[0]
    assert result["status"] == "rejected"
    assert db.session.scalar(select(Member).where(Member.full_name == "Bad Phone")) is None


def test_visitor_that_may_already_exist_is_flagged(
    client: FlaskClient, auth: Auth, usher: User, sunday: None
) -> None:
    known = make_member("Grace Wanjiru", phone="+254711000004")
    h = auth(usher)
    s = today_service(client, h)
    result = send(client, h, [visitor(s["id"], "Grace W", phone="0711 000 004")])[0]
    assert result["status"] == "ok" and result["possible_duplicate_of"] == str(known.id)


def test_sync_batch_limit(client: FlaskClient, auth: Auth, usher: User, sunday: None) -> None:
    s = today_service(client, auth(usher))
    items = [checkin(s["id"], uuid.uuid4()) for _ in range(201)]
    res = client.post("/api/v1/sync", json={"items": items}, headers=auth(usher))
    assert res.status_code == 422


# --- voiding (ADR-022, Q-17) --------------------------------------------------------------


def test_void_after_close_needs_secretary_and_reason(
    client: FlaskClient, auth: Auth, usher: User, sunday: None
) -> None:
    secretary = make_user("secretary")
    s = today_service(client, auth(usher))
    att = send(client, auth(usher), [checkin(s["id"], make_member().id)])[0]["attendance_id"]
    url = f"/api/v1/services/{s['id']}/attendance/{att}/void"
    client.post(f"/api/v1/services/{s['id']}/close", headers=auth(usher))

    assert client.post(url, json={}, headers=auth(usher)).status_code == 403
    assert client.post(url, json={}, headers=auth(secretary)).status_code == 422
    res = client.post(url, json={"reason": "Checked in by mistake"}, headers=auth(secretary))
    assert res.status_code == 200
    entry = db.session.scalar(select(AuditLog).where(AuditLog.action == "attendance.voided"))
    assert entry is not None and entry.after is not None and entry.after["after_close"] is True
    # And the offline route refuses closed-register voids.
    other = send(
        client, auth(usher), [{"kind": "void", "id": str(uuid.uuid4()), "attendance_id": att}]
    )[0]
    assert other["status"] == "duplicate"  # already voided


def test_usher_voids_while_open(client: FlaskClient, auth: Auth, usher: User, sunday: None) -> None:
    s = today_service(client, auth(usher))
    att = send(client, auth(usher), [checkin(s["id"], make_member().id)])[0]["attendance_id"]
    res = client.post(
        f"/api/v1/services/{s['id']}/attendance/{att}/void", json={}, headers=auth(usher)
    )
    assert res.status_code == 200 and live_rows(s["id"]) == 0


# --- presence, counts and summary (ADR-013) -----------------------------------------------


def test_two_services_one_sunday_count_once(
    client: FlaskClient, auth: Auth, usher: User, sunday: None
) -> None:
    h = auth(usher)
    today_service(client, h)
    second = client.post(
        "/api/v1/services", json={"title": "Second", "start_time": "11:00"}, headers=h
    ).get_json()
    first_id = svc.services_on(SUNDAY)[0].id
    man = make_member("Both Services", gender="male")
    child = make_member("A Child", gender="female", age_group="child")
    send(
        client,
        h,
        [
            checkin(str(first_id), man.id),
            checkin(second["id"], man.id),
            checkin(second["id"], child.id),
        ],
    )

    assert visit_counts([man.id]) == {man.id: 1}  # one Sunday, however many services
    day = client.get("/api/v1/services/today", headers=h).get_json()
    assert day["unique"] == {"total": 2, "men": 1, "women": 0, "children": 1}
    assert [s["counts"]["total"] for s in day["services"]] == [1, 2]
    summary = client.get(f"/api/v1/services/{second['id']}/summary", headers=h).get_json()
    assert summary["day"]["unique"]["total"] == 2


def test_summary_lists_new_visitors(
    client: FlaskClient, auth: Auth, usher: User, sunday: None
) -> None:
    h = auth(usher)
    s = today_service(client, h)
    send(client, h, [visitor(s["id"], "First Timer")])
    res = client.post(f"/api/v1/services/{s['id']}/close", headers=h)
    assert [v["full_name"] for v in res.get_json()["new_visitors"]] == ["First Timer"]
    assert client.post(f"/api/v1/services/{s['id']}/close", headers=h).status_code == 409


def test_attendance_feed_since(client: FlaskClient, auth: Auth, usher: User, sunday: None) -> None:
    h = auth(usher)
    s = today_service(client, h)
    send(client, h, [checkin(s["id"], make_member().id)])
    feed = client.get(f"/api/v1/services/{s['id']}/attendance", headers=h).get_json()
    assert len(feed["records"]) == 1 and feed["counts"]["total"] == 1
    later = (SUNDAY_MORNING + timedelta(minutes=5)).isoformat()
    assert (
        client.get(
            f"/api/v1/services/{s['id']}/attendance", query_string={"since": later}, headers=h
        ).get_json()["records"]
        == []
    )


# --- gate list (ADR-012) ------------------------------------------------------------------

GATE_FIELDS = {"id", "full_name", "category", "location", "phone_last3", "status", "visit_count"}


def test_gate_cache_has_only_gate_fields(client: FlaskClient, auth: Auth, usher: User) -> None:
    make_member("Grace Wanjiru", gender="female", phone="+254711000004", location="Banana")
    gone = make_member("Gone Person")
    body = client.get("/api/v1/gate/cache", headers=auth(usher)).get_json()
    grace = next(p for p in body["people"] if p["full_name"] == "Grace Wanjiru")
    assert set(grace) == GATE_FIELDS
    assert grace["phone_last3"] == "004" and grace["category"] == "woman"
    assert "+254711000004" not in str(body)

    gone.deleted_at = datetime.now(UTC)
    db.session.commit()
    changes = client.get(
        "/api/v1/gate/cache", query_string={"since": body["as_of"]}, headers=auth(usher)
    ).get_json()
    assert str(gone.id) in changes["removed"]
    assert all(p["id"] != str(gone.id) for p in changes["people"])


def test_gate_search_by_phone_or_name(client: FlaskClient, auth: Auth, usher: User) -> None:
    grace = make_member("Grace Wanjiru", phone="+254711000004")
    h = auth(usher)
    for q in ("0711 000 004", "711000004", "Wanjiru", "grace"):
        items = client.get("/api/v1/gate/search", query_string={"q": q}, headers=h).get_json()[
            "items"
        ]
        assert [i["id"] for i in items] == [str(grace.id)], q
        assert set(items[0]) == GATE_FIELDS


def test_usher_cannot_open_members(client: FlaskClient, auth: Auth, usher: User) -> None:
    assert client.get("/api/v1/members", headers=auth(usher)).status_code == 403


# --- leader live view ---------------------------------------------------------------------


def test_leader_sees_only_their_team(
    client: FlaskClient, auth: Auth, usher: User, sunday: None
) -> None:
    worship = make_department("Worship Team")
    sub = make_department("Choir", parent=worship)
    ushers = make_department("Ushering")
    leader = leader_of(worship)
    a = make_member("Arrived Singer", departments=[sub], phone="+254722000001")
    b = make_member("Late Singer", departments=[worship])
    make_member("Other Team", departments=[ushers])
    s = today_service(client, auth(usher))
    send(client, auth(usher), [checkin(s["id"], a.id)])

    body = client.get("/api/v1/services/today/live", headers=auth(leader)).get_json()
    assert [t["name"] for t in body["teams"]] == ["Worship Team"]
    detail = body["detail"]
    # The leader is a member of the team too (department_leaders), so 3 people.
    assert (detail["arrived"], detail["total"]) == (1, 3)
    people = {p["full_name"]: p for p in detail["people"]}
    assert people["Arrived Singer"]["arrived_at"] is not None
    assert people["Arrived Singer"]["phone"] == "+254722000001"
    assert people[b.full_name]["arrived_at"] is None
    other = client.get(
        "/api/v1/services/today/live",
        query_string={"department_id": str(ushers.id)},
        headers=auth(leader),
    )
    assert other.status_code == 404

    res = client.post(
        f"/api/v1/services/{s['id']}/early-arrivals",
        json={"member_id": str(b.id)},
        headers=auth(leader),
    )
    assert res.status_code == 201
    outsider = make_member("Not Mine", departments=[ushers])
    res = client.post(
        f"/api/v1/services/{s['id']}/early-arrivals",
        json={"member_id": str(outsider.id)},
        headers=auth(leader),
    )
    assert res.status_code == 404


# --- imports (ADR-033) --------------------------------------------------------------------


def test_import_undo_keeps_people_already_checked_in(
    client: FlaskClient, auth: Auth, usher: User, sunday: None
) -> None:
    secretary = make_user("secretary")
    h = auth(secretary)
    data = {"file": (io.BytesIO(b"Name,Gender\nAmos Kibet,M\nBeth Moraa,F\n"), "m.csv")}
    view = client.post("/api/v1/imports/sheet", data=data, headers=h).get_json()
    batch_id = view["batch"]["id"]
    assert client.post(f"/api/v1/imports/{batch_id}/commit", headers=h).status_code == 200
    beth = db.session.scalar(select(Member).where(Member.full_name == "Beth Moraa"))
    assert beth is not None
    s = today_service(client, auth(usher))
    send(client, auth(usher), [checkin(s["id"], beth.id)])

    undo = client.post(f"/api/v1/imports/{batch_id}/undo", headers=h).get_json()["undo"]
    assert undo["removed"] == 1
    assert [k["full_name"] for k in undo["kept"]] == ["Beth Moraa"]
