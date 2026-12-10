"""Phase 10b: attendance refinements (R-50, ADR-051/052/053)."""

import io
import uuid
from collections.abc import Callable, Iterator
from datetime import date
from typing import Any

import pytest
import time_machine
from flask.testing import FlaskClient
from PIL import Image
from sqlalchemy import func, select

from app.extensions import db
from app.models import (
    AuditLog,
    ChurchSettings,
    Followup,
    Member,
    Service,
    ServiceAbsenceReason,
    ServiceAttendance,
    User,
)
from tests.conftest import Headers
from tests.factories import leader_of, make_department, make_member, make_user
from tests.phase6 import WEDNESDAY, check_in, old_member, run_rules, service, sunday

Auth = Callable[[User], Headers]

# Wednesday 16 Dec 2026. Backfill window: 1 Nov .. 16 Dec.
NOV15, NOV22, NOV29, DEC6, DEC13 = (
    date(2026, 11, 15),
    date(2026, 11, 22),
    date(2026, 11, 29),
    date(2026, 12, 6),
    date(2026, 12, 13),
)


@pytest.fixture(autouse=True)
def wednesday() -> Iterator[None]:
    with time_machine.travel(WEDNESDAY, tick=False):
        yield


def live_rows(s: Service) -> list[ServiceAttendance]:
    return list(
        db.session.scalars(
            select(ServiceAttendance).where(
                ServiceAttendance.service_id == s.id, ServiceAttendance.voided_at.is_(None)
            )
        )
    )


def newcomer(user: User) -> User:
    """Users' own member records join today (16 Dec), after the Sundays under test."""
    m = db.session.get(Member, user.member_id) if user.member_id else None
    if m is not None:
        m.created_at = WEDNESDAY
        db.session.commit()
    return user


def set_go_live(day: date | None) -> None:
    s = db.session.get(ChurchSettings, 1)
    assert s is not None
    s.go_live_date = day
    db.session.commit()


# --- A. individual % (ADR-051) ----------------------------------------------------------------


def test_individual_percent_counts_from_first_visit(client: FlaskClient, auth: Auth) -> None:
    v = make_member("Faith Visitor", "female", status="visitor", first_visit_date=NOV29)
    db.session.commit()
    sunday(NOV22, [])
    sunday(NOV29, [v])
    sunday(DEC6, [])
    sunday(DEC13, [v])
    h = auth(make_user("secretary"))
    url = f"/api/v1/members/{v.id}/attendance"

    month = client.get(url, headers=h).get_json()["period"]
    assert (month["label"], month["present"], month["sundays"], month["percent"]) == (
        "December 2026",
        1,
        2,
        50,
    )
    assert (month["prev_month"], month["next_month"]) == ("2026-11", None)
    # November: 22 Nov is before her first visit, so only 29 Nov counts.
    nov = client.get(url, query_string={"month": "2026-11"}, headers=h).get_json()["period"]
    assert (nov["present"], nov["sundays"], nov["next_month"]) == (1, 1, "2026-12")
    year = client.get(url, query_string={"period": "year"}, headers=h).get_json()["period"]
    assert (year["present"], year["sundays"], year["percent"]) == (2, 3, 67)
    body = client.get(url, query_string={"period": "3months"}, headers=h).get_json()
    assert body["period"]["sundays"] == 3
    assert [t["month"] for t in body["trend"]][-2:] == ["2026-11", "2026-12"]
    assert len(body["trend"]) == 6
    assert body["trend"][-1]["present"] == 1
    bad = client.get(url, query_string={"period": "decade"}, headers=h)
    assert bad.status_code == 422


# --- B. backfill (ADR-052) --------------------------------------------------------------------


def test_backfill_a_past_sunday_by_service(client: FlaskClient, auth: Auth) -> None:
    secretary = make_user("secretary")
    a, b, c = old_member("Amos"), old_member("Beth", "female"), old_member("Caro", "female")
    h = auth(secretary)

    # A Sunday the app never saw: set it up from the service times.
    sundays = client.get("/api/v1/backfill/sundays", headers=h).get_json()
    assert sundays["window"] == {"start": "2026-11-01", "end": "2026-12-16"}
    assert sundays["sundays"][0]["date"] == "2026-12-13"
    res = client.post(f"/api/v1/backfill/sundays/{NOV15}/services", headers=h)
    assert res.status_code == 201, res.get_json()
    sid = res.get_json()["services"][0]["id"]

    res = client.put(
        f"/api/v1/services/{sid}/backfill", json={"present": [str(a.id), str(b.id)]}, headers=h
    )
    assert res.status_code == 200, res.get_json()
    assert res.get_json()["saved"] == {"added": 2, "removed": 0}
    s = db.session.get(Service, uuid.UUID(sid))
    assert s is not None
    assert {r.member_id for r in live_rows(s)} == {a.id, b.id}
    assert {r.method for r in live_rows(s)} == {"backfill"}
    # The same again changes nothing; unticking Beth voids her row (never deleted).
    again = client.put(
        f"/api/v1/services/{sid}/backfill", json={"present": [str(a.id), str(b.id)]}, headers=h
    )
    assert again.get_json()["saved"] == {"added": 0, "removed": 0}
    res = client.put(f"/api/v1/services/{sid}/backfill", json={"present": [str(a.id)]}, headers=h)
    assert res.get_json()["saved"] == {"added": 0, "removed": 1}
    assert (
        db.session.scalar(
            select(func.count())
            .select_from(ServiceAttendance)
            .where(
                ServiceAttendance.member_id == b.id,
                ServiceAttendance.void_reason == "backfill correction",
            )
        )
        == 1
    )

    # A gate check-in is shown but never removed by backfill.
    gate = sunday(DEC6, [c])
    res = client.put(f"/api/v1/services/{gate.id}/backfill", json={"present": []}, headers=h)
    assert res.get_json()["saved"] == {"added": 0, "removed": 0}
    view = res.get_json()["people"]
    assert next(p for p in view if p["id"] == str(c.id))["method"] == "gate"
    assert db.session.scalar(select(AuditLog.id).where(AuditLog.action == "attendance.backfilled"))


def test_backfill_window_and_permission(client: FlaskClient, auth: Auth) -> None:
    worship = make_department("Worship")
    leader = leader_of(worship)
    member = old_member("Dan", departments=[worship])
    old = service(date(2026, 10, 25))  # before the window
    h = auth(make_user("secretary"))
    res = client.put(f"/api/v1/services/{old.id}/backfill", json={"present": []}, headers=h)
    assert res.status_code == 422 and res.get_json()["error"]["code"] == "outside_window"
    res = client.put(
        f"/api/v1/members/{member.id}/backfill", json={"dates": ["2026-10-25"]}, headers=h
    )
    assert res.status_code == 422
    res = client.put(
        f"/api/v1/members/{member.id}/backfill", json={"dates": ["2026-12-14"]}, headers=h
    )
    assert res.status_code == 422  # a Monday
    lh = auth(leader)
    assert client.get("/api/v1/backfill/sundays", headers=lh).status_code == 403
    assert (
        client.put(
            f"/api/v1/members/{member.id}/backfill", json={"dates": [str(DEC6)]}, headers=lh
        ).status_code
        == 403
    )


def test_backfill_per_member_from_the_form(client: FlaskClient, auth: Auth) -> None:
    m = old_member("Esther", "female")
    sunday(DEC6, [])
    h = auth(make_user("secretary"))
    url = f"/api/v1/members/{m.id}/backfill"
    body = client.get(url, headers=h).get_json()
    assert [s["date"] for s in body["sundays"]][-2:] == ["2026-12-06", "2026-12-13"]
    assert next(s for s in body["sundays"] if s["date"] == "2026-12-13")["has_service"] is False
    res = client.put(url, json={"dates": [str(DEC6), str(DEC13)]}, headers=h)
    assert res.status_code == 200, res.get_json()
    assert res.get_json()["saved"] == {"added": 2, "removed": 0}
    marked = {s["date"]: s for s in res.get_json()["sundays"]}
    assert marked["2026-12-13"]["present"] and marked["2026-12-13"]["has_service"]
    res = client.put(url, json={"dates": [str(DEC13)]}, headers=h)
    assert res.get_json()["saved"] == {"added": 0, "removed": 1}


def test_backfill_closes_older_absence_followups(client: FlaskClient, auth: Auth) -> None:
    m = old_member("Felix")
    for d in (NOV15, NOV22, NOV29, DEC6):
        sunday(d, [])
    run_rules()
    f = db.session.scalar(select(Followup).where(Followup.member_id == m.id))
    assert f is not None and f.status == "open"
    h = auth(make_user("secretary"))
    client.put(f"/api/v1/members/{m.id}/backfill", json={"dates": [str(DEC6)]}, headers=h)
    db.session.refresh(f)
    assert f.status == "closed" and f.closed_reason == "auto_returned"


def _photo() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (1200, 900), "white").save(buf, "JPEG")
    return buf.getvalue()


def test_photo_prefill_matches_people_and_saves_nothing(client: FlaskClient, auth: Auth) -> None:
    baraka = old_member("Baraka Mutua")
    s = sunday(DEC6, [])
    h = auth(make_user("secretary"))
    res = client.post(
        f"/api/v1/services/{s.id}/backfill/photo",
        data={"file": (io.BytesIO(_photo()), "register.jpg")},
        headers=h,
        content_type="multipart/form-data",
    )
    assert res.status_code == 200, res.get_json()
    lines = res.get_json()["lines"]
    matched = [ln for ln in lines if ln["match"]]
    assert matched[0]["match"]["id"] == str(baraka.id)
    assert any(ln["match"] is None for ln in lines)
    assert live_rows(s) == []  # nothing saved until reviewed
    assert db.session.scalar(select(AuditLog.id).where(AuditLog.action == "attendance.photo_read"))


# --- go-live (ADR-052) ------------------------------------------------------------------------


def test_go_live_stops_false_absence_alerts(client: FlaskClient, auth: Auth) -> None:
    quiet = old_member("Grace", "female")
    for d in (NOV15, NOV22, NOV29, DEC6, DEC13):
        sunday(d, [])
    set_go_live(DEC6)
    run_rules()
    assert db.session.scalar(select(Followup).where(Followup.member_id == quiet.id)) is None
    m = db.session.get(Member, quiet.id)
    assert m is not None and m.status == "member"  # not marked inactive either

    # Backfilled data for 29 Nov makes that Sunday count: three missed now.
    other = old_member("Hope", "female")
    nov29 = db.session.scalar(select(Service).where(Service.date == NOV29))
    assert nov29 is not None
    h = auth(make_user("secretary"))
    client.put(
        f"/api/v1/services/{nov29.id}/backfill", json={"present": [str(other.id)]}, headers=h
    )
    run_rules()
    f = db.session.scalar(
        select(Followup).where(
            Followup.member_id == quiet.id, Followup.kind == "member_absent_sundays"
        )
    )
    assert f is not None and f.detail["missed"] == 3


def test_go_live_editable_in_settings(client: FlaskClient, auth: Auth) -> None:
    h = auth(make_user("bishop"))
    res = client.patch("/api/v1/settings", json={"go_live_date": "2026-12-06"}, headers=h)
    assert res.status_code == 200, res.get_json()
    assert res.get_json()["go_live_date"] == "2026-12-06"
    res = client.patch("/api/v1/settings", json={"go_live_date": None}, headers=h)
    assert res.get_json()["go_live_date"] is None


# --- C. absent last Sunday (ADR-053) ----------------------------------------------------------


def _absent_setup() -> dict[str, Any]:
    worship = make_department("Worship")
    came = old_member("Ian", departments=[worship])
    gone = old_member("Jane", "female", departments=[worship])
    other = old_member("Ken")
    recent = make_member("Lucy Visitor", "female", status="visitor", first_visit_date=NOV29)
    stale = make_member("Mike Visitor", status="visitor", first_visit_date=date(2026, 8, 2))
    make_member("Nora Inactive", "female", status="inactive")
    db.session.commit()
    sunday(date(2026, 8, 2), [stale])
    sunday(NOV22, [came, gone])
    sunday(NOV29, [came, recent, other])
    sunday(DEC6, [came])
    last = sunday(DEC13, [came])
    return {"worship": worship, "gone": gone, "other": other, "recent": recent, "last": last}


def test_absent_list_church_scope(client: FlaskClient, auth: Auth) -> None:
    d = _absent_setup()
    h = auth(newcomer(make_user("secretary")))
    body = client.get(f"/api/v1/services/{d['last'].id}/absent", headers=h).get_json()
    rows = {r["full_name"]: r for r in body["people"]}
    # Members who didn't come and the recent visitor; not the stale visitor or the inactive.
    assert set(rows) == {"Jane", "Ken", "Lucy Visitor"}
    assert rows["Jane"]["consecutive_missed"] == 3  # 29 Nov, 6 and 13 Dec
    assert rows["Jane"]["last_seen"] == "2026-11-22"
    assert rows["Lucy Visitor"]["visits"] == 1 and rows["Lucy Visitor"]["status"] == "visitor"
    assert rows["Jane"]["departments"][0]["name"] == "Worship"
    assert body["people"][0]["full_name"] == "Jane"  # most missed first


def test_reasons_and_department_scope(client: FlaskClient, auth: Auth) -> None:
    d = _absent_setup()
    leader = newcomer(leader_of(d["worship"]))
    lh = auth(leader)
    sid = d["last"].id
    body = client.get(f"/api/v1/services/{sid}/absent", headers=lh).get_json()
    assert {r["full_name"] for r in body["people"]} == {"Jane"}
    # The leader adds a reason for their own person, not for someone outside the department.
    url = f"/api/v1/services/{sid}/absence-reasons"
    res = client.put(f"{url}/{d['gone'].id}", json={"reason": "travel"}, headers=lh)
    assert res.status_code == 200, res.get_json()
    assert (
        client.put(f"{url}/{d['other'].id}", json={"reason": "sick"}, headers=lh).status_code == 404
    )
    other_need_note = client.put(f"{url}/{d['gone'].id}", json={"reason": "other"}, headers=lh)
    assert other_need_note.status_code == 422
    # Visible on the list; a later reason replaces it.
    sh = auth(make_user("secretary"))
    client.put(f"{url}/{d['gone'].id}", json={"reason": "sick"}, headers=sh)
    rows = client.get(f"/api/v1/services/{sid}/absent", headers=sh).get_json()["people"]
    jane = next(r for r in rows if r["full_name"] == "Jane")
    assert jane["reason"]["label"] == "Sick"
    assert db.session.scalar(select(func.count()).select_from(ServiceAbsenceReason)) == 1
    # Another department's leader can't see this department.
    outsider = auth(leader_of(make_department("Youth")))
    res = client.get(
        f"/api/v1/services/{sid}/absent",
        query_string={"department_id": str(d["worship"].id)},
        headers=outsider,
    )
    assert res.status_code == 404


def test_followup_log_sets_the_reason(client: FlaskClient, auth: Auth) -> None:
    d = _absent_setup()
    run_rules()
    f = db.session.scalar(
        select(Followup).where(
            Followup.member_id == d["gone"].id, Followup.kind == "member_absent_sundays"
        )
    )
    assert f is not None
    h = auth(make_user("secretary"))
    res = client.post(
        f"/api/v1/followups/{f.id}/logs",
        json={"method": "call", "outcome": "reached", "absence_reason": "family"},
        headers=h,
    )
    assert res.status_code == 201, res.get_json()
    r = db.session.scalar(
        select(ServiceAbsenceReason).where(ServiceAbsenceReason.member_id == d["gone"].id)
    )
    assert r is not None and r.reason == "family" and r.service_id == d["last"].id


def test_dashboard_card_counts_absent(client: FlaskClient, auth: Auth) -> None:
    d = _absent_setup()
    body = client.get(
        "/api/v1/dashboard", headers=auth(newcomer(make_user("secretary")))
    ).get_json()
    card = next(w["data"] for w in body["widgets"] if w["key"] == "absent_last_sunday")
    assert card == {
        "date": "2026-12-13",
        "count": 3,
        "service_id": str(d["last"].id),
        "department_id": None,
    }
    lead = client.get(
        "/api/v1/dashboard", headers=auth(newcomer(leader_of(d["worship"])))
    ).get_json()
    card = next(w["data"] for w in lead["widgets"] if w["key"] == "absent_last_sunday")
    assert card["count"] == 1


def test_check_in_helper_is_unchanged() -> None:
    """The gate's own method values are still accepted next to backfill."""
    s = service(DEC6)
    check_in(s, [old_member("Olive", "female")])
    assert live_rows(s)[0].method == "gate"
