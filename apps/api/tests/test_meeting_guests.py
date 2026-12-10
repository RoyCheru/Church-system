"""Phase 10a: outside guests at meetings (R-49, ADR-050).

Exit: an outside guest is saved with the register and shown, not counted.
"""

import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
import time_machine
from flask.testing import FlaskClient
from sqlalchemy import func, select

from app.extensions import db
from app.models import AuditLog, Department, Meeting, MeetingAttendance, MeetingGuest, Member
from tests.factories import leader_of, make_department, make_member, make_user
from tests.test_meetings import (
    FRIDAY,
    PRACTICE,
    Auth,
    Clock,
    first_meeting,
    practice_schedule,
    register_taker,
    send,
    sync_mark,
)


@pytest.fixture
def friday() -> Iterator[Clock]:
    with time_machine.travel(FRIDAY, tick=False) as t:
        yield t


@pytest.fixture
def worship() -> Department:
    return make_department("Worship Team")


def guest_item(m: Meeting, name: str, at: datetime, **kw: Any) -> dict[str, Any]:
    return {
        "kind": "meeting_guest",
        "id": str(kw.pop("id", uuid.uuid4())),
        "meeting_id": str(m.id),
        "full_name": name,
        "added_at": at.isoformat(),
        **kw,
    }


def remove_item(guest_id: str, at: datetime) -> dict[str, Any]:
    return {
        "kind": "meeting_guest_remove",
        "id": str(uuid.uuid4()),
        "guest_id": guest_id,
        "removed_at": at.isoformat(),
    }


def setup(client: FlaskClient, auth: Auth, dept: Department) -> tuple[Any, Meeting, Member]:
    leader = leader_of(dept)
    practice_schedule(client, auth(leader), dept)
    singer = make_member(departments=[dept])
    return leader, first_meeting(dept), singer


def test_outside_guest_saved_shown_not_counted(
    client: FlaskClient, auth: Auth, worship: Department, friday: Clock
) -> None:
    leader, m, singer = setup(client, auth, worship)
    friday.move_to(PRACTICE + timedelta(hours=1))
    h = auth(leader)
    gid = str(uuid.uuid4())
    item = guest_item(m, "  Bishop  Joyce Anene ", PRACTICE, id=gid, note="Guest speaker, Nakuru")
    results = send(client, h, [sync_mark(m, singer.id, "present", PRACTICE), item])
    assert [r["status"] for r in results] == ["ok", "ok"]
    # The same item again (a retry from the phone) changes nothing.
    assert send(client, h, [item])[0]["status"] == "duplicate"

    reg = client.get(f"/api/v1/meetings/{m.id}/register", headers=h).get_json()
    assert [(g["full_name"], g["note"]) for g in reg["outside_guests"]] == [
        ("Bishop Joyce Anene", "Guest speaker, Nakuru")
    ]
    # Shown beside the counts, never in them.
    assert reg["counts"] == {
        "present": 1,
        "late": 0,
        "absent": 0,
        "marked": 1,
        "total": 2,  # the singer and the leader
        "outside_guests": 1,
    }
    assert all(p["full_name"] != "Bishop Joyce Anene" for p in reg["people"])
    listed = client.get("/api/v1/meetings", headers=h).get_json()["items"]
    assert next(x for x in listed if x["id"] == str(m.id))["counts"]["outside_guests"] == 1
    pack = client.get("/api/v1/meetings/offline-pack", headers=h).get_json()
    assert (
        next(x for x in pack["meetings"] if x["id"] == str(m.id))["outside_guests"][0]["id"] == gid
    )

    # Never a member: not in the records, member search or follow-ups.
    assert (
        db.session.scalar(
            select(func.count()).select_from(Member).where(Member.name_normalised.contains("joyce"))
        )
        == 0
    )
    secretary = make_user("secretary")
    found = client.get("/api/v1/members?q=Joyce", headers=auth(secretary)).get_json()["items"]
    assert found == []
    # The audit keeps the note and ids, not the name (ADR-020).
    log = db.session.scalar(select(AuditLog).where(AuditLog.action == "meeting_guest.added"))
    assert log is not None and log.after is not None and "full_name" not in log.after


def test_remove_is_soft_and_audited(
    client: FlaskClient, auth: Auth, worship: Department, friday: Clock
) -> None:
    leader, m, _ = setup(client, auth, worship)
    friday.move_to(PRACTICE + timedelta(hours=1))
    h = auth(leader)
    gid = str(uuid.uuid4())
    send(client, h, [guest_item(m, "Pastor Wekesa", PRACTICE, id=gid)])
    out = send(client, h, [remove_item(gid, PRACTICE + timedelta(minutes=30))])
    assert out[0]["status"] == "ok"
    assert send(client, h, [remove_item(gid, PRACTICE + timedelta(minutes=31))])[0]["status"] == (
        "duplicate"
    )
    reg = client.get(f"/api/v1/meetings/{m.id}/register", headers=h).get_json()
    assert reg["outside_guests"] == [] and reg["counts"]["outside_guests"] == 0
    row = db.session.get(MeetingGuest, uuid.UUID(gid))
    assert row is not None and row.removed_at is not None  # kept, never deleted
    assert db.session.scalar(select(AuditLog.id).where(AuditLog.action == "meeting_guest.removed"))


def test_lock_rule_matches_marks(
    client: FlaskClient, auth: Auth, worship: Department, friday: Clock
) -> None:
    leader, m, _ = setup(client, auth, worship)
    taker = register_taker(worship)
    friday.move_to(PRACTICE + timedelta(hours=60))  # 12 h after the lock
    h = auth(leader)
    # Added on the phone before the lock, synced after: accepted.
    early = guest_item(m, "Evangelist Muthoni", PRACTICE + timedelta(minutes=10))
    assert send(client, h, [early])[0]["status"] == "ok"
    late = guest_item(m, "Late Visitor", PRACTICE + timedelta(hours=59))
    assert send(client, h, [late])[0]["reason"] == "This register is locked."
    # Online after the lock: managers only, with a note.
    url = f"/api/v1/meetings/{m.id}/outside-guests"
    assert (
        client.post(url, json={"full_name": "Rev. Otieno"}, headers=auth(taker)).status_code == 403
    )
    res = client.post(url, json={"full_name": "Rev. Otieno"}, headers=h)
    assert res.status_code == 400 and res.get_json()["error"]["code"] == "note_required"
    res = client.post(
        url, json={"full_name": "Rev. Otieno", "edit_note": "Forgot him on the day"}, headers=h
    )
    assert res.status_code == 201, res.get_json()
    assert {g["full_name"] for g in res.get_json()["outside_guests"]} == {
        "Evangelist Muthoni",
        "Rev. Otieno",
    }
    gid = res.get_json()["guest"]["id"]
    assert client.delete(f"/api/v1/meeting-guests/{gid}", json={}, headers=h).status_code == 400
    res = client.delete(
        f"/api/v1/meeting-guests/{gid}", json={"edit_note": "Added by mistake"}, headers=h
    )
    assert res.status_code == 200 and len(res.get_json()["outside_guests"]) == 1


def test_other_departments_are_refused(
    client: FlaskClient, auth: Auth, worship: Department, friday: Clock
) -> None:
    _, m, _ = setup(client, auth, worship)
    other = leader_of(make_department("Youth"))
    friday.move_to(PRACTICE + timedelta(hours=1))
    out = send(client, auth(other), [guest_item(m, "Someone Else", PRACTICE)])
    assert out[0]["status"] == "rejected"
    res = client.post(
        f"/api/v1/meetings/{m.id}/outside-guests", json={"full_name": "X Y"}, headers=auth(other)
    )
    assert res.status_code == 404
    assert db.session.scalar(select(func.count()).select_from(MeetingGuest)) == 0


def test_make_visitor_needs_church_office(
    client: FlaskClient, auth: Auth, worship: Department, friday: Clock
) -> None:
    leader, m, _ = setup(client, auth, worship)
    friday.move_to(PRACTICE + timedelta(hours=1))
    gid = str(uuid.uuid4())
    send(client, auth(leader), [guest_item(m, "Brenda Atieno", PRACTICE, id=gid)])
    url = f"/api/v1/meeting-guests/{gid}/convert"
    assert client.post(url, json={"gender": "female"}, headers=auth(leader)).status_code == 403
    secretary = make_user("secretary")
    res = client.post(url, json={"gender": "female"}, headers=auth(secretary))
    assert res.status_code == 201, res.get_json()
    body = res.get_json()
    member = db.session.get(Member, uuid.UUID(body["member"]["id"]))
    assert member is not None
    assert (member.full_name, member.status, member.source, member.consent_status) == (
        "Brenda Atieno",
        "visitor",
        "meeting",
        "pending",
    )
    # She is now on the register as a marked guest, and no longer listed separately.
    assert body["outside_guests"] == []
    mark = db.session.scalar(
        select(MeetingAttendance).where(
            MeetingAttendance.meeting_id == m.id, MeetingAttendance.member_id == member.id
        )
    )
    assert mark is not None and mark.is_guest and mark.status == "present"
    assert client.post(url, json={"gender": "female"}, headers=auth(secretary)).status_code == 409


def test_report_shows_outside_guests_beside_the_rate(
    client: FlaskClient, auth: Auth, worship: Department, friday: Clock
) -> None:
    leader, m, singer = setup(client, auth, worship)
    friday.move_to(PRACTICE + timedelta(hours=1))
    h = auth(leader)
    send(
        client,
        h,
        [sync_mark(m, singer.id, "present", PRACTICE), guest_item(m, "Visiting Choir", PRACTICE)],
    )
    res = client.get(
        f"/api/v1/reports/monthly?month=2026-12&department_id={worship.id}", headers=h
    ).get_json()
    assert res["meetings"] == {"percent": 100, "present": 1, "marked": 1, "outside_guests": 1}
