"""Delete-on-request: request, Bishop approval, in-place anonymisation (ADR-014, ADR-032)."""

import json
from collections.abc import Callable

from flask.testing import FlaskClient
from sqlalchemy import select

from app.authz.leadership import assign_leader
from app.extensions import db
from app.models import (
    AuditLog,
    DeletionRequest,
    DepartmentLeader,
    DepartmentMember,
    Household,
    HouseholdMember,
    Member,
    Notification,
    PastoralNote,
    User,
    UserRole,
)
from tests.conftest import Headers
from tests.factories import make_department, make_member, make_user

Auth = Callable[[User], Headers]


def _request(client: FlaskClient, h: Headers, member_id: object) -> str:
    res = client.post(
        f"/api/v1/members/{member_id}/deletion-requests",
        json={"reason": "Asked by phone on 1 Dec"},
        headers=h,
    )
    assert res.status_code == 201, res.get_json()
    return str(res.get_json()["id"])


def test_full_anonymisation(client: FlaskClient, auth: Auth) -> None:
    dept = make_department()
    guardian = make_member("Grace Private", "female", phone="+254712000111", location="Banana")
    guardian.birth_year = 1988
    child = make_member("Kid Private", age_group="child", guardian_member_id=guardian.id)
    invited = make_member("Invited Visitor", status="visitor", invited_by_member_id=guardian.id)
    db.session.add(DepartmentMember(member_id=guardian.id, department_id=dept.id))
    hh = Household(name="Private household")
    db.session.add(hh)
    db.session.flush()
    db.session.add(HouseholdMember(household_id=hh.id, member_id=guardian.id, relation="parent"))
    db.session.add(PastoralNote(member_id=guardian.id, body="Private note"))
    login = User(member_id=guardian.id, email="grace@example.test", password_hash="x")  # noqa: S106
    db.session.add(login)
    db.session.flush()
    assign_leader(dept.id, guardian.id, "leader", actor=None)
    db.session.commit()

    secretary, bishop = make_user("secretary"), make_user("bishop")
    req_id = _request(client, auth(secretary), guardian.id)
    assert db.session.scalar(
        select(Notification).where(
            Notification.user_id == bishop.id, Notification.kind == "deletion_request"
        )
    )
    # The secretary can't approve; a second request is refused.
    assert (
        client.post(
            f"/api/v1/deletion-requests/{req_id}/approve", headers=auth(secretary)
        ).status_code
        == 403
    )
    dup = client.post(
        f"/api/v1/members/{guardian.id}/deletion-requests",
        json={"reason": "again"},
        headers=auth(secretary),
    )
    assert dup.status_code == 409
    profile = client.get(f"/api/v1/members/{guardian.id}", headers=auth(bishop)).get_json()
    assert profile["can"]["approve_deletion"] is True

    res = client.post(f"/api/v1/deletion-requests/{req_id}/approve", json={}, headers=auth(bishop))
    assert res.status_code == 200, res.get_json()
    assert res.get_json()["status"] == "completed" and res.get_json()["reason"] is None

    db.session.expire_all()
    m = db.session.get(Member, guardian.id)
    assert m is not None
    assert m.full_name == "Removed member"
    assert m.phone is None and m.location is None and m.birth_year is None
    assert m.anonymised_at is not None and m.deleted_at is not None
    assert m.consent_status == "withdrawn" and m.sms_opt_out is True
    assert m.gender == "female"  # kept so past category counts don't change
    assert db.session.scalar(select(PastoralNote).where(PastoralNote.member_id == m.id)) is None
    assert (
        db.session.scalar(select(HouseholdMember).where(HouseholdMember.member_id == m.id)) is None
    )
    assert (
        db.session.scalar(select(DepartmentLeader).where(DepartmentLeader.member_id == m.id))
        is None
    )
    rows = db.session.scalars(select(DepartmentMember).where(DepartmentMember.member_id == m.id))
    assert all(r.left_at is not None for r in rows)
    child_row = db.session.get(Member, child.id)
    invited_row = db.session.get(Member, invited.id)
    assert child_row is not None and child_row.guardian_member_id is None
    assert invited_row is not None and invited_row.invited_by_member_id is None

    u = db.session.get(User, login.id)
    assert u is not None and not u.is_active and (u.email or "").endswith("@removed.invalid")
    assert db.session.scalar(select(UserRole).where(UserRole.user_id == u.id)) is None

    blob = json.dumps([[e.before, e.after] for e in db.session.scalars(select(AuditLog))])
    for secret in ("Grace Private", "+254712000111", "grace@example.test", "Private note"):
        assert secret not in blob
    assert client.get(f"/api/v1/members/{guardian.id}", headers=auth(bishop)).status_code == 404


def test_reject_notifies_requester(client: FlaskClient, auth: Auth) -> None:
    m = make_member()
    secretary, bishop = make_user("secretary"), make_user("bishop")
    req_id = _request(client, auth(secretary), m.id)
    res = client.post(
        f"/api/v1/deletion-requests/{req_id}/reject",
        json={"note": "Still an active elder"},
        headers=auth(bishop),
    )
    assert res.status_code == 200 and res.get_json()["status"] == "rejected"
    note = db.session.scalar(select(Notification).where(Notification.user_id == secretary.id))
    assert note is not None and note.body == "Still an active elder"
    m2 = db.session.get(Member, m.id)
    assert m2 is not None and m2.anonymised_at is None
    again = client.post(f"/api/v1/deletion-requests/{req_id}/approve", headers=auth(bishop))
    assert again.status_code == 409


def test_list_requests(client: FlaskClient, auth: Auth) -> None:
    m = make_member("Listed Person")
    secretary, bishop = make_user("secretary"), make_user("bishop")
    _request(client, auth(secretary), m.id)
    body = client.get("/api/v1/deletion-requests", headers=auth(bishop)).get_json()
    assert body["can_approve"] is True
    assert [r["member"]["full_name"] for r in body["items"]] == ["Listed Person"]
    assert (
        client.get("/api/v1/deletion-requests", headers=auth(make_user("gate_usher"))).status_code
        == 403
    )


def test_cannot_anonymise_the_last_bishop(client: FlaskClient, auth: Auth) -> None:
    """ADR-031: removing the only Bishop's data would leave no Bishop."""
    bishop = make_user("bishop")
    req_id = _request(client, auth(make_user("secretary")), bishop.member_id)
    res = client.post(f"/api/v1/deletion-requests/{req_id}/approve", headers=auth(bishop))
    assert res.status_code == 409
    assert db.session.scalar(select(DeletionRequest.status)) == "pending"
