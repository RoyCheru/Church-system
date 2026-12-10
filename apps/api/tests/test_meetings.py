"""Department meetings and registers (Phase 5, PRD 5.7, ADR-038/039)."""

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import time_machine
from flask.testing import FlaskClient
from sqlalchemy import func, select, update

from app.extensions import db
from app.jobs import runner
from app.meetings import service as mtg
from app.models import (
    AuditLog,
    ChurchSettings,
    Department,
    DepartmentMember,
    Meeting,
    MeetingAttendance,
    Role,
    RolePermission,
    User,
)
from tests.conftest import Headers
from tests.factories import leader_of, make_department, make_member, make_user

Auth = Callable[[User], Headers]
Clock = Any  # what time_machine.travel(...) yields: .move_to(dt)

# Friday 11 Dec 2026, 12:00 in Nairobi. Saturdays ahead: 12 and 19 Dec (and 26 Dec at +15 days).
FRIDAY = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
# Saturday 12 Dec 2026, 16:00 Nairobi = 13:00 UTC.
PRACTICE = datetime(2026, 12, 12, 13, 0, tzinfo=UTC)


@pytest.fixture
def friday() -> Iterator[Clock]:
    with time_machine.travel(FRIDAY, tick=False) as t:
        yield t


@pytest.fixture
def worship() -> Department:
    return make_department("Worship Team")


def practice_schedule(
    client: FlaskClient, h: Headers, dept: Department, **kw: Any
) -> dict[str, Any]:
    body = {"title": "Worship practice", "type": "practice", "weekday": 5, "time": "16:00", **kw}
    res = client.post(f"/api/v1/departments/{dept.id}/meeting-schedules", json=body, headers=h)
    assert res.status_code == 201, res.get_json()
    out: dict[str, Any] = res.get_json()
    return out


def meetings_of(dept: Department) -> list[Meeting]:
    return list(
        db.session.scalars(
            select(Meeting)
            .where(Meeting.department_id == dept.id, Meeting.deleted_at.is_(None))
            .order_by(Meeting.starts_at)
        )
    )


def first_meeting(dept: Department) -> Meeting:
    return meetings_of(dept)[0]


def mark(member_id: uuid.UUID, status: str = "present", **kw: Any) -> dict[str, Any]:
    return {"member_id": str(member_id), "status": status, **kw}


def sync_mark(
    meeting: Meeting, member_id: uuid.UUID, status: str, at: datetime, **kw: Any
) -> dict[str, Any]:
    return {
        "kind": "meeting_mark",
        "id": str(kw.pop("id", uuid.uuid4())),
        "meeting_id": str(meeting.id),
        "member_id": str(member_id),
        "status": status,
        "marked_at": at.isoformat(),
        **kw,
    }


def send(client: FlaskClient, h: Headers, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    res = client.post("/api/v1/sync", json={"items": items}, headers=h)
    assert res.status_code == 200, res.get_json()
    results: list[dict[str, Any]] = res.get_json()["results"]
    return results


def register_taker(dept: Department) -> User:
    """A custom role that may take registers but not manage meetings (none of the defaults)."""
    r = Role(name="Register taker", system_key="register_taker", is_system=False)
    r.permissions = [RolePermission(permission_key="meetings.take_register")]
    db.session.add(r)
    db.session.commit()
    return make_user("register_taker", departments=[dept])


# --- schedules → meetings -------------------------------------------------------------------


def test_schedule_creates_weekly_meetings_in_nairobi_time(
    client: FlaskClient, auth: Auth, worship: Department, friday: None
) -> None:
    leader = leader_of(worship)
    practice_schedule(client, auth(leader), worship)
    starts = [m.starts_at for m in meetings_of(worship)]
    # 14 days from Friday 11 Dec: Saturdays 12 and 19 Dec, at 16:00 Nairobi (13:00 UTC).
    assert starts == [PRACTICE, PRACTICE + timedelta(days=7)]
    # Running it again (job, list) adds nothing.
    assert mtg.ensure_meetings(FRIDAY.date()) == 0
    client.get("/api/v1/meetings", headers=auth(leader))
    assert len(meetings_of(worship)) == 2


def test_job_runner_creates_meetings_and_stamps_locks(
    client: FlaskClient, auth: Auth, worship: Department, friday: Clock
) -> None:
    leader = leader_of(worship)
    practice_schedule(client, auth(leader), worship)
    first = first_meeting(worship)
    friday.move_to(PRACTICE + timedelta(hours=47))  # one hour before the lock
    runner.tick(5)
    db.session.refresh(first)
    assert first.status == "open"
    friday.move_to(PRACTICE + timedelta(hours=49))
    runner.tick(5)
    db.session.refresh(first)
    assert (first.status, first.locked_at is not None) == ("locked", True)
    # The hourly meetings.ensure job has looked 14 days ahead from 14 Dec: 26 Dec exists too.
    assert [m.starts_at.date().isoformat() for m in meetings_of(worship)] == [
        "2026-12-12",
        "2026-12-19",
        "2026-12-26",
    ]


def test_schedule_change_moves_unmarked_meetings_only(
    client: FlaskClient, auth: Auth, worship: Department, friday: None
) -> None:
    leader = leader_of(worship)
    h = auth(leader)
    s = practice_schedule(client, h, worship)
    singer = make_member("Grace Wanjiru", departments=[worship])
    marked = first_meeting(worship)
    res = client.put(
        f"/api/v1/meetings/{marked.id}/register",
        json={"marks": [mark(singer.id, "absent", absence_reason="travel")]},
        headers=h,
    )
    assert res.status_code == 200, res.get_json()

    res = client.patch(f"/api/v1/meeting-schedules/{s['id']}", json={"time": "17:30"}, headers=h)
    assert res.status_code == 200, res.get_json()
    starts = [m.starts_at for m in meetings_of(worship)]
    # 12 Dec has a mark, so it stays at 16:00; 19 Dec moves to 17:30 (14:30 UTC).
    assert starts == [PRACTICE, PRACTICE + timedelta(days=7, minutes=90)]

    # Moving back recreates 16:00 on 19 Dec (the retired row no longer blocks it).
    client.patch(f"/api/v1/meeting-schedules/{s['id']}", json={"time": "16:00"}, headers=h)
    assert [m.starts_at for m in meetings_of(worship)] == [PRACTICE, PRACTICE + timedelta(days=7)]

    # Pausing removes future unmarked meetings; the marked one and its mark stay.
    client.patch(f"/api/v1/meeting-schedules/{s['id']}", json={"active": False}, headers=h)
    assert [m.id for m in meetings_of(worship)] == [marked.id]
    assert db.session.scalar(select(func.count()).select_from(MeetingAttendance)) == 1


def test_one_off_meeting_and_soft_delete_keeps_marks(
    client: FlaskClient, auth: Auth, worship: Department, friday: None
) -> None:
    leader = leader_of(worship)
    h = auth(leader)
    body = {
        "department_id": str(worship.id),
        "title": "Planning meeting",
        "type": "meeting",
        "date": "2026-12-11",
        "time": "18:00",
        "venue": "Vestry",
    }
    res = client.post("/api/v1/meetings", json=body, headers=h)
    assert res.status_code == 201, res.get_json()
    m = res.get_json()
    assert m["starts_at"].startswith("2026-12-11T15:00")
    singer = make_member(departments=[worship])
    client.put(f"/api/v1/meetings/{m['id']}/register", json={"marks": [mark(singer.id)]}, headers=h)
    assert client.delete(f"/api/v1/meetings/{m['id']}", headers=h).status_code == 204
    assert client.get(f"/api/v1/meetings/{m['id']}", headers=h).status_code == 404
    assert db.session.scalar(select(func.count()).select_from(MeetingAttendance)) == 1
    too_far = {**body, "date": "2027-06-01"}
    assert client.post("/api/v1/meetings", json=too_far, headers=h).status_code == 422


# --- the register ---------------------------------------------------------------------------


def test_register_lists_department_sub_teams_and_roles(
    client: FlaskClient, auth: Auth, worship: Department, friday: None
) -> None:
    choir = make_department("Choir", parent=worship)
    leader = leader_of(worship)
    lead = make_member("Grace Wanjiru", gender="female", departments=[choir])
    db.session.execute(
        update(DepartmentMember)
        .where(DepartmentMember.member_id == lead.id)
        .values(role_in_department="Lead vocals")
    )
    db.session.commit()
    make_member("Peter Kamau", departments=[worship])
    make_member("Outsider", departments=[make_department("Ushering")])
    practice_schedule(client, auth(leader), worship)
    m = first_meeting(worship)

    body = client.get(f"/api/v1/meetings/{m.id}/register", headers=auth(leader)).get_json()
    people = {p["full_name"]: p for p in body["people"]}
    assert set(people) == {"Grace Wanjiru", "Peter Kamau", leader.member.full_name}  # type: ignore[union-attr]
    assert people["Grace Wanjiru"]["role"] == "Lead vocals"
    assert people[leader.member.full_name]["role"] == "Leader"  # type: ignore[union-attr]
    assert body["department"]["path"] == ["Worship Team"]
    assert body["meeting"]["locked"] is False
    assert body["counts"] == {
        "present": 0,
        "late": 0,
        "absent": 0,
        "marked": 0,
        "total": 3,
        "outside_guests": 0,
    }
    assert "phone" not in people["Grace Wanjiru"]


def test_register_rules_reason_note_late_and_guests(
    client: FlaskClient, auth: Auth, worship: Department, friday: None
) -> None:
    leader = leader_of(worship)
    h = auth(leader)
    practice_schedule(client, h, worship)
    m = first_meeting(worship)
    a, b, c = (make_member(departments=[worship]) for _ in range(3))
    guest = make_member("Visiting Singer", departments=[make_department("Youth")])
    url = f"/api/v1/meetings/{m.id}/register"

    res = client.put(url, json={"marks": [mark(a.id, "absent")]}, headers=h)
    assert res.status_code == 422
    assert res.get_json()["error"]["message"] == "Choose a reason for the absence."
    res = client.put(url, json={"marks": [mark(a.id, "absent", absence_reason="other")]}, headers=h)
    assert res.status_code == 422
    assert (
        db.session.scalar(select(func.count()).select_from(MeetingAttendance)) == 0
    )  # all or nothing

    marks = [
        mark(a.id, "absent", absence_reason="other", note="Exams"),
        mark(b.id, "late"),
        mark(c.id, "present", absence_reason="sick"),  # a reason on a present mark is dropped
        mark(guest.id),
    ]
    body = client.put(url, json={"marks": marks}, headers=h).get_json()
    assert body["counts"] == {
        "present": 3,
        "late": 1,
        "absent": 1,
        "marked": 4,
        "total": 5,
        "outside_guests": 0,
    }
    by_member = {x["member_id"]: x for x in body["marks"]}
    assert by_member[str(c.id)]["absence_reason"] is None
    assert by_member[str(guest.id)]["is_guest"] is True
    assert {p["full_name"]: p["is_guest"] for p in body["people"]}["Visiting Singer"] is True
    # The guest did not join the department.
    assert (
        db.session.scalar(
            select(func.count())
            .select_from(DepartmentMember)
            .where(DepartmentMember.member_id == guest.id)
        )
        == 1
    )


def test_guest_search_is_minimal_and_church_wide(
    client: FlaskClient, auth: Auth, worship: Department, friday: None
) -> None:
    leader = leader_of(worship)
    practice_schedule(client, auth(leader), worship)
    m = first_meeting(worship)
    make_member("Wanjiku Visitor", phone="+254722000777", departments=[make_department("Youth")])
    res = client.get(
        f"/api/v1/meetings/{m.id}/guest-search", query_string={"q": "wanjiku"}, headers=auth(leader)
    )
    items = res.get_json()["items"]
    assert [i["full_name"] for i in items] == ["Wanjiku Visitor"]
    assert set(items[0]) == {"id", "full_name", "category", "location", "status"}


def test_leader_cannot_reach_another_departments_meeting(
    client: FlaskClient, auth: Auth, worship: Department, friday: None
) -> None:
    other = make_department("Ushering")
    practice_schedule(client, auth(leader_of(other)), other)
    m = first_meeting(other)
    outsider = leader_of(worship)
    h = auth(outsider)
    member = make_member(departments=[other])
    assert client.get(f"/api/v1/meetings/{m.id}/register", headers=h).status_code == 404
    assert (
        client.put(
            f"/api/v1/meetings/{m.id}/register", json={"marks": [mark(member.id)]}, headers=h
        ).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/departments/{other.id}/meeting-schedules", headers=h).status_code
        == 404
    )
    listed = client.get("/api/v1/meetings", headers=h).get_json()["items"]
    assert listed == []
    res = send(client, h, [sync_mark(m, member.id, "present", FRIDAY)])
    assert res[0]["status"] == "rejected"
    assert res[0]["reason"] == "This meeting isn't one of yours."


def test_bishop_sees_all_meetings(
    client: FlaskClient, auth: Auth, worship: Department, friday: None
) -> None:
    practice_schedule(client, auth(leader_of(worship)), worship)
    bishop = make_user("bishop")
    items = client.get("/api/v1/meetings", headers=auth(bishop)).get_json()["items"]
    assert [i["department_name"] for i in items] == ["Worship Team", "Worship Team"]


# --- offline sync (ADR-039) -----------------------------------------------------------------


def test_sync_marks_are_idempotent_and_latest_wins(
    client: FlaskClient, auth: Auth, worship: Department, friday: Clock
) -> None:
    leader = leader_of(worship)
    h = auth(leader)
    practice_schedule(client, h, worship)
    m = first_meeting(worship)
    singer = make_member(departments=[worship])
    friday.move_to(PRACTICE + timedelta(minutes=30))
    h = auth(leader)  # tokens last 15 minutes: sign in again after the clock jumps

    first = sync_mark(m, singer.id, "present", PRACTICE + timedelta(minutes=5))
    assert send(client, h, [first])[0]["status"] == "ok"
    assert send(client, h, [first])[0]["status"] == "duplicate"  # resent batch: no change

    later = sync_mark(m, singer.id, "late", PRACTICE + timedelta(minutes=20))
    older = sync_mark(
        m, singer.id, "absent", PRACTICE + timedelta(minutes=10), absence_reason="sick"
    )
    results = send(client, h, [later, older])
    assert [r["status"] for r in results] == ["ok", "duplicate"]
    assert results[1]["mark"]["status"] == "late"  # the phone learns the winning mark
    row = db.session.scalar(select(MeetingAttendance))
    assert row is not None and row.status == "late"
    assert row.id == uuid.UUID(first["id"])  # one row per person per meeting

    # A phone clock in the future cannot win every later conflict: clamped to now.
    future = sync_mark(m, singer.id, "present", PRACTICE + timedelta(days=3))
    assert send(client, h, [future])[0]["status"] == "ok"
    db.session.refresh(row)
    assert row.marked_at == PRACTICE + timedelta(minutes=30)

    bad = sync_mark(m, singer.id, "absent", PRACTICE + timedelta(minutes=31))
    assert send(client, h, [bad])[0] == {
        "id": bad["id"],
        "kind": "meeting_mark",
        "status": "rejected",
        "reason": "Choose a reason for the absence.",
    }


def test_offline_pack_has_my_meetings_with_rosters(
    client: FlaskClient, auth: Auth, worship: Department, friday: None
) -> None:
    leader = leader_of(worship)
    practice_schedule(client, auth(leader), worship)
    make_member("Grace Wanjiru", departments=[worship], phone="+254722000001")
    other = make_department("Ushering")
    practice_schedule(client, auth(leader_of(other)), other)

    pack = client.get("/api/v1/meetings/offline-pack", headers=auth(leader)).get_json()
    # Yesterday to +7 days: only 12 Dec (19 Dec is 8 days out), and only the leader's department.
    assert [x["starts_at"][:10] for x in pack["meetings"]] == ["2026-12-12"]
    one = pack["meetings"][0]
    assert one["department"]["name"] == "Worship Team"
    assert {p["full_name"] for p in one["people"]} >= {"Grace Wanjiru"}
    assert all("phone" not in p for p in one["people"])


# --- the lock (ADR-038) ---------------------------------------------------------------------


def test_lock_late_sync_before_lock_is_accepted(
    client: FlaskClient, auth: Auth, worship: Department, friday: Clock
) -> None:
    leader = leader_of(worship)
    h = auth(leader)
    practice_schedule(client, h, worship)
    m = first_meeting(worship)
    singer = make_member(departments=[worship])
    friday.move_to(PRACTICE + timedelta(hours=60))  # 12 h after the lock
    h = auth(leader)
    taken = sync_mark(m, singer.id, "present", PRACTICE + timedelta(minutes=5))
    assert send(client, h, [taken])[0]["status"] == "ok"
    after = sync_mark(m, singer.id, "late", PRACTICE + timedelta(hours=59))
    assert send(client, h, [after])[0]["reason"] == "This register is locked."


def test_locked_register_needs_manage_and_a_note(
    client: FlaskClient, auth: Auth, worship: Department, friday: Clock
) -> None:
    leader = leader_of(worship)
    taker = register_taker(worship)
    practice_schedule(client, auth(leader), worship)
    m = first_meeting(worship)
    singer = make_member(departments=[worship])
    url = f"/api/v1/meetings/{m.id}/register"
    # Before the lock the register taker can mark.
    friday.move_to(PRACTICE + timedelta(hours=1))
    assert (
        client.put(url, json={"marks": [mark(singer.id)]}, headers=auth(taker)).status_code == 200
    )

    friday.move_to(PRACTICE + timedelta(hours=48))  # exactly at the lock
    change = {"marks": [mark(singer.id, "absent", absence_reason="sick")]}
    res = client.put(url, json=change, headers=auth(taker))
    assert res.status_code == 403
    assert res.get_json()["error"]["code"] == "forbidden"
    res = client.put(url, json=change, headers=auth(leader))
    assert res.status_code == 400
    assert res.get_json()["error"]["code"] == "note_required"

    res = client.put(url, json={**change, "note": "She sent a message"}, headers=auth(leader))
    assert res.status_code == 200, res.get_json()
    assert res.get_json()["meeting"]["locked"] is True
    entry = db.session.scalar(
        select(AuditLog).where(AuditLog.action == "meeting_attendance.locked_edit")
    )
    assert entry is not None
    assert entry.before is not None and entry.before["status"] == "present"
    assert entry.after is not None
    assert (entry.after["status"], entry.after["edit_note"]) == ("absent", "She sent a message")
    assert "full_name" not in entry.after


def test_lock_hours_come_from_settings(
    client: FlaskClient, auth: Auth, worship: Department, friday: Clock
) -> None:
    s = db.session.get(ChurchSettings, 1)
    assert s is not None
    s.rules = {**(s.rules or {}), "register_lock_hours": 2}
    db.session.commit()
    leader = leader_of(worship)
    practice_schedule(client, auth(leader), worship)
    m = first_meeting(worship)
    friday.move_to(PRACTICE + timedelta(hours=3))
    body = client.get(f"/api/v1/meetings/{m.id}/register", headers=auth(leader)).get_json()
    assert body["meeting"]["locked"] is True
    assert body["meeting"]["locks_at"].startswith("2026-12-12T15:00")


def test_meeting_mark_keeps_an_import_from_being_undone(
    client: FlaskClient, auth: Auth, worship: Department, friday: None
) -> None:
    from app.imports.service import _touched
    from app.models import ImportBatch

    leader = leader_of(worship)
    practice_schedule(client, auth(leader), worship)
    m = first_meeting(worship)
    singer = make_member(departments=[worship])
    client.put(
        f"/api/v1/meetings/{m.id}/register", json={"marks": [mark(singer.id)]}, headers=auth(leader)
    )
    batch = ImportBatch(
        source="sheet", status="committed", options={"department_id": str(worship.id)}
    )
    assert _touched(singer, batch) is True
