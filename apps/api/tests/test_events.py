"""Events calendar (PRD 5.9; R-32 reminders; R-33 / ADR-043 who adds events)."""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
import time_machine
from flask.testing import FlaskClient
from sqlalchemy import select

from app.extensions import db
from app.models import AuditLog, Event, User
from tests.conftest import Headers
from tests.factories import leader_of, make_department, make_member, make_user
from tests.phase6 import WEDNESDAY

Auth = Callable[[User], Headers]


@pytest.fixture(autouse=True)
def wednesday() -> Iterator[None]:
    with time_machine.travel(WEDNESDAY, tick=False):
        yield


def add(client: FlaskClient, h: Headers, **kw: Any) -> Any:
    body = {"title": "Carol service", "date": "2026-12-20", "time": "16:00", **kw}
    return client.post("/api/v1/events", json=body, headers=h)


def titles(client: FlaskClient, h: Headers) -> list[str]:
    res = client.get(
        "/api/v1/events", query_string={"from": "2026-12-01", "to": "2027-01-10"}, headers=h
    )
    assert res.status_code == 200
    return [e["title"] for e in res.get_json()["items"]]


def test_office_adds_whole_church_events(client: FlaskClient, auth: Auth) -> None:
    h = auth(make_user("secretary"))
    res = add(client, h, venue="Main sanctuary", description="Bring a friend")
    assert res.status_code == 201
    e = res.get_json()
    assert e["department_id"] is None
    assert e["starts_at"] == "2026-12-20T13:00:00+00:00"  # 4 pm Nairobi
    assert e["audience"]["name"] == "Everyone"
    assert e["can_manage"] is True
    assert e["reminder"]["status"] == "none"

    night = add(
        client, h, title="Crossover Night", date="2026-12-31", time="21:00", end_time="00:30"
    )
    assert night.get_json()["ends_at"] == "2026-12-31T21:30:00+00:00"  # next day, 00:30 Nairobi
    entry = db.session.scalar(select(AuditLog).where(AuditLog.action == "event.created"))
    assert entry is not None


def test_leaders_add_events_for_their_departments_only(client: FlaskClient, auth: Auth) -> None:
    youth = make_department("Youth")
    choir = make_department("Choir", parent=youth)
    elders = make_department("Elders")
    leader = leader_of(youth)
    h = auth(leader)

    assert add(client, h, department_id=str(youth.id)).status_code == 201
    assert add(client, h, department_id=str(choir.id), title="Choir social").status_code == 201
    church = add(client, h, title="Whole church")
    assert church.status_code == 403
    assert add(client, h, department_id=str(elders.id)).status_code == 404

    office = auth(make_user("secretary"))
    add(client, office, title="Elders' Meeting", department_id=str(elders.id))
    add(client, office, title="Christmas Day")
    # Leaders see whole-church events and their own departments' events, not others'.
    assert set(titles(client, h)) == {"Carol service", "Choir social", "Christmas Day"}
    assert "Elders' Meeting" in titles(client, office)

    elders_event = db.session.scalar(select(Event).where(Event.title == "Elders' Meeting"))
    assert elders_event is not None
    assert client.get(f"/api/v1/events/{elders_event.id}", headers=h).status_code == 404
    assert (
        client.patch(
            f"/api/v1/events/{elders_event.id}", json={"title": "Mine now"}, headers=h
        ).status_code
        == 404
    )
    church_event = db.session.scalar(select(Event).where(Event.title == "Christmas Day"))
    assert church_event is not None
    res = client.get(f"/api/v1/events/{church_event.id}", headers=h)
    assert res.status_code == 200
    assert res.get_json()["can_manage"] is False
    assert client.delete(f"/api/v1/events/{church_event.id}", headers=h).status_code == 403


def test_usher_has_no_calendar(client: FlaskClient, auth: Auth) -> None:
    assert client.get("/api/v1/events", headers=auth(make_user("gate_usher"))).status_code == 403


def test_change_and_delete(client: FlaskClient, auth: Auth) -> None:
    h = auth(make_user("bishop"))
    e = add(client, h).get_json()
    res = client.patch(
        f"/api/v1/events/{e['id']}", json={"time": "17:30", "venue": "Church hall"}, headers=h
    )
    assert res.status_code == 200
    assert res.get_json()["starts_at"] == "2026-12-20T14:30:00+00:00"
    assert res.get_json()["venue"] == "Church hall"
    assert client.delete(f"/api/v1/events/{e['id']}", headers=h).status_code == 204
    assert titles(client, h) == []
    row = db.session.get(Event, e["id"])
    assert row is not None and row.deleted_at is not None  # soft delete


def test_reminder_is_scheduled_with_its_audience(client: FlaskClient, auth: Auth) -> None:
    """R-32: recorded now, sent by messaging in Phase 8."""
    women = make_department("Women's Fellowship")
    for i in range(3):
        make_member(f"Woman {i}", "female", departments=[women])
    make_member("Visitor", "female", departments=[women], status="visitor")
    h = auth(make_user("secretary"))
    e = add(client, h, department_id=str(women.id), title="Women's Fellowship").get_json()
    assert e["audience"] == {"name": "Women's Fellowship", "size": 3}  # members only

    res = client.post(f"/api/v1/events/{e['id']}/reminder", json={}, headers=h)
    assert res.status_code == 200
    reminder = res.get_json()["reminder"]
    assert reminder["status"] == "scheduled"
    assert reminder["scheduled_for"] == WEDNESDAY.isoformat()

    later = datetime(2026, 12, 21, 9, 0, tzinfo=UTC).isoformat()
    res = client.post(f"/api/v1/events/{e['id']}/reminder", json={"send_at": later}, headers=h)
    assert res.status_code == 422  # after the event starts

    res = client.delete(f"/api/v1/events/{e['id']}/reminder", headers=h)
    assert res.get_json()["reminder"]["status"] == "none"

    leader = leader_of(make_department("Youth"))
    assert (
        client.post(f"/api/v1/events/{e['id']}/reminder", json={}, headers=auth(leader)).status_code
        == 404
    )


def test_past_events_get_no_reminder(client: FlaskClient, auth: Auth) -> None:
    h = auth(make_user("secretary"))
    e = add(client, h, date="2026-12-13").get_json()
    res = client.post(f"/api/v1/events/{e['id']}/reminder", json={}, headers=h)
    assert res.status_code == 422


def test_dashboard_lists_upcoming_events_in_scope(client: FlaskClient, auth: Auth) -> None:
    youth = make_department("Youth")
    elders = make_department("Elders")
    office = auth(make_user("secretary"))
    add(client, office, title="Youth Fellowship", department_id=str(youth.id), date="2026-12-18")
    add(client, office, title="Elders' Meeting", department_id=str(elders.id), date="2026-12-23")
    add(client, office, title="Carol service")
    add(client, office, title="Last week", date="2026-12-10")

    leader = auth(leader_of(youth))
    body = client.get("/api/v1/dashboard", headers=leader).get_json()
    card = next(w["data"] for w in body["widgets"] if w["key"] == "upcoming_events")
    assert [e["title"] for e in card["items"]] == ["Youth Fellowship", "Carol service"]
