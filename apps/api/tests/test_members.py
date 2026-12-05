"""Members: scoping (the Phase 2 exit criterion), CRUD, search, consent, notes, export."""

import json
from collections.abc import Callable
from typing import Any

from flask.testing import FlaskClient
from sqlalchemy import select

from app.extensions import db
from app.models import AuditLog, DepartmentMember, Member, PastoralNote, User
from tests.conftest import Headers
from tests.factories import leader_of, make_department, make_member, make_user

Auth = Callable[[User], Headers]


def _names(res_json: dict[str, Any]) -> set[str]:
    return {m["full_name"] for m in res_json["items"]}


# --- Exit criterion: leaders see only their departments ---


def test_leader_lists_and_views_only_their_departments_members(
    client: FlaskClient, auth: Auth
) -> None:
    worship = make_department("Worship")
    choir = make_department("Choir", parent=worship)
    youth = make_department("Youth")
    in_worship = make_member("Alice Worship", departments=[worship])
    in_choir = make_member("Bob Choir", departments=[choir])
    in_youth = make_member("Carol Youth", departments=[youth])
    nowhere = make_member("Dan Nowhere")
    leader = leader_of(worship)
    h = auth(leader)

    res = client.get("/api/v1/members?page_size=100", headers=h)
    assert res.status_code == 200
    names = _names(res.get_json())
    assert {"Alice Worship", "Bob Choir"} <= names  # sub-team included
    assert "Carol Youth" not in names and "Dan Nowhere" not in names
    assert res.get_json()["counts"]["people"] == len(names)

    assert client.get(f"/api/v1/members/{in_worship.id}", headers=h).status_code == 200
    assert client.get(f"/api/v1/members/{in_choir.id}", headers=h).status_code == 200
    for hidden in (in_youth, nowhere):
        assert client.get(f"/api/v1/members/{hidden.id}", headers=h).status_code == 404


def test_sub_team_leader_cannot_see_parent_department(client: FlaskClient, auth: Auth) -> None:
    worship = make_department("Worship")
    choir = make_department("Choir", parent=worship)
    parent_only = make_member("Parent Only", departments=[worship])
    chorister = make_member("Chorister", departments=[choir])
    h = auth(leader_of(choir))
    names = _names(client.get("/api/v1/members", headers=h).get_json())
    assert "Chorister" in names and "Parent Only" not in names
    assert client.get(f"/api/v1/members/{parent_only.id}", headers=h).status_code == 404
    assert client.get(f"/api/v1/members/{chorister.id}", headers=h).status_code == 200


def test_leader_loses_access_when_removed_as_leader(client: FlaskClient, auth: Auth) -> None:
    dept = make_department()
    m = make_member(departments=[dept])
    leader = leader_of(dept)
    secretary = make_user("secretary")
    assert client.get(f"/api/v1/members/{m.id}", headers=auth(leader)).status_code == 200
    leaders = client.get(f"/api/v1/departments/{dept.id}/leaders", headers=auth(secretary))
    leader_id = leaders.get_json()["items"][0]["id"]
    res = client.delete(
        f"/api/v1/departments/{dept.id}/leaders/{leader_id}", headers=auth(secretary)
    )
    assert res.status_code == 200
    assert client.get("/api/v1/members", headers=auth(leader)).status_code == 403


def test_leader_cannot_edit_members(client: FlaskClient, auth: Auth) -> None:
    dept = make_department()
    m = make_member(departments=[dept])
    h = auth(leader_of(dept))
    assert client.patch(f"/api/v1/members/{m.id}", json={}, headers=h).status_code == 403
    assert client.post("/api/v1/members", json={}, headers=h).status_code == 403


def test_secretary_sees_and_edits_everyone(client: FlaskClient, auth: Auth) -> None:
    a = make_member("Anyone At All", phone="+254712000001")
    h = auth(make_user("secretary"))
    body = client.get("/api/v1/members?page_size=100", headers=h).get_json()
    assert "Anyone At All" in _names(body)
    res = client.patch(f"/api/v1/members/{a.id}", json={"location": "Ruaka"}, headers=h)
    assert res.status_code == 200 and res.get_json()["location"] == "Ruaka"


def test_usher_gets_403(client: FlaskClient, auth: Auth) -> None:
    m = make_member()
    h = auth(make_user("gate_usher"))
    assert client.get("/api/v1/members", headers=h).status_code == 403
    assert client.get(f"/api/v1/members/{m.id}", headers=h).status_code == 403


def test_contacts_hidden_without_view_contacts(client: FlaskClient, auth: Auth) -> None:
    make_member("Phone Person", phone="+254712000002")
    admin = make_user("super_admin", with_member=False)  # members.view, no contacts
    item = client.get("/api/v1/members", headers=auth(admin)).get_json()["items"][0]
    assert item["phone"] is None and item["phone_hidden"] is True
    sec = client.get("/api/v1/members", headers=auth(make_user("secretary"))).get_json()
    assert any(i["phone"] == "+254712000002" for i in sec["items"])
    # Phone search is disabled without contacts (it would reveal the number).
    hits = client.get("/api/v1/members?q=0712000002", headers=auth(admin)).get_json()
    assert hits["items"] == []


# --- List, search, filters ---


def test_search_filters_and_counts(client: FlaskClient, auth: Auth) -> None:
    dept = make_department("Choir")
    make_member("Grace Wanjiru", "female", location="Banana", phone="+254712330721")
    make_member("John Mwangi", location="Karuri", departments=[dept])
    make_member("Baraka Kimani", age_group="child", location="Banana")
    make_member("Kevin Visitor", status="visitor")
    make_member("Old Timer", status="inactive")
    h = auth(make_user("secretary"))

    def names(qs: str) -> set[str]:
        return _names(client.get(f"/api/v1/members?{qs}", headers=h).get_json())

    assert names("q=grace") == {"Grace Wanjiru"}
    assert names("q=GRACE  wanjiru") == {"Grace Wanjiru"}
    assert names("q=0712 330") == {"Grace Wanjiru"}
    assert names("q=banana") == {"Grace Wanjiru", "Baraka Kimani"}
    assert names("category=woman") >= {"Grace Wanjiru"}
    assert "Grace Wanjiru" not in names("category=man")
    assert names("category=child") == {"Baraka Kimani"}
    assert names("status=visitor") == {"Kevin Visitor"}
    assert names("status=inactive") == {"Old Timer"}
    assert names(f"department_id={dept.id}") == {"John Mwangi"}
    assert names("location=karuri") == {"John Mwangi"}
    counts = client.get("/api/v1/members", headers=h).get_json()["counts"]
    assert counts["children"] == 1 and counts["visitors"] == 1 and counts["inactive"] == 1


def test_pagination(client: FlaskClient, auth: Auth) -> None:
    for i in range(7):
        make_member(f"Paged {i}")
    h = auth(make_user("secretary"))
    first = client.get("/api/v1/members?q=paged&page_size=5", headers=h).get_json()
    second = client.get("/api/v1/members?q=paged&page_size=5&page=2", headers=h).get_json()
    assert first["total"] == 7 and len(first["items"]) == 5 and len(second["items"]) == 2


# --- Create / update ---


def test_create_member_with_departments_and_category(client: FlaskClient, auth: Auth) -> None:
    dept = make_department()
    h = auth(make_user("secretary"))
    res = client.post(
        "/api/v1/members",
        json={
            "full_name": "  Faith   Akinyi ",
            "phone": "0798 225 672",
            "gender": "female",
            "location": "Gachie",
            "department_ids": [str(dept.id)],
            "consent_status": "given",
            "consent_method": "verbal",
        },
        headers=h,
    )
    assert res.status_code == 201, res.get_json()
    body = res.get_json()
    assert body["full_name"] == "Faith Akinyi"
    assert body["phone"] == "+254798225672"
    assert body["category"] == "woman"
    assert [d["id"] for d in body["departments"]] == [str(dept.id)]
    assert body["consent"]["status"] == "given" and body["consent"]["method"] == "verbal"
    # Category follows age group (never stored, ADR-009).
    res = client.patch(f"/api/v1/members/{body['id']}", json={"age_group": "child"}, headers=h)
    assert res.get_json()["category"] == "child"


def test_create_validation(client: FlaskClient, auth: Auth) -> None:
    h = auth(make_user("secretary"))
    assert client.post("/api/v1/members", json={"gender": "male"}, headers=h).status_code == 422
    res = client.post(
        "/api/v1/members", json={"full_name": "X Y", "gender": "male", "phone": "123"}, headers=h
    )
    assert res.status_code == 422
    res = client.post(
        "/api/v1/members",
        json={"full_name": "Future Kid", "gender": "male", "birth_year": 2999},
        headers=h,
    )
    assert res.status_code == 422


def test_duplicate_warning_and_override(client: FlaskClient, auth: Auth) -> None:
    make_member("Grace Wanjiru", "female", phone="+254712330721")
    h = auth(make_user("secretary"))
    payload = {"full_name": "grace  WANJIRU", "gender": "female"}
    res = client.post("/api/v1/members", json=payload, headers=h)
    assert res.status_code == 409
    assert res.get_json()["error"]["code"] == "duplicate_member"
    assert res.get_json()["error"]["details"]["matches"][0]["full_name"] == "Grace Wanjiru"
    by_phone = client.post(
        "/api/v1/members",
        json={"full_name": "Other Name", "gender": "female", "phone": "0712330721"},
        headers=h,
    )
    assert by_phone.status_code == 409
    ok = client.post("/api/v1/members", json={**payload, "confirm_duplicate": True}, headers=h)
    assert ok.status_code == 201
    dup = client.get("/api/v1/members/duplicates?name=Grace Wanjiru", headers=h).get_json()
    assert len(dup["items"]) == 2


def test_member_status_needs_approval_permission(client: FlaskClient, auth: Auth) -> None:
    visitor = make_member("New Visitor", status="visitor")
    sec = make_user("secretary")
    res = client.post(f"/api/v1/members/{visitor.id}/confirm-membership", headers=auth(sec))
    assert res.status_code == 200
    body = res.get_json()
    assert body["status"] == "member" and body["became_member_at"]
    assert body["membership_approved_by"] == sec.display_name
    again = client.post(f"/api/v1/members/{visitor.id}/confirm-membership", headers=auth(sec))
    assert again.status_code == 409


def test_guardian_must_be_adult(client: FlaskClient, auth: Auth) -> None:
    parent = make_member("Parent")
    child = make_member("Kid", age_group="child")
    other_child = make_member("Kid Two", age_group="child")
    h = auth(make_user("secretary"))
    ok = client.patch(
        f"/api/v1/members/{child.id}", json={"guardian_member_id": str(parent.id)}, headers=h
    )
    assert ok.status_code == 200 and ok.get_json()["guardian"]["id"] == str(parent.id)
    bad = client.patch(
        f"/api/v1/members/{child.id}", json={"guardian_member_id": str(other_child.id)}, headers=h
    )
    assert bad.status_code == 422
    parent_view = client.get(f"/api/v1/members/{parent.id}", headers=h).get_json()
    assert [c["full_name"] for c in parent_view["children"]] == ["Kid"]


def test_member_audit_has_no_personal_values(client: FlaskClient, auth: Auth) -> None:
    h = auth(make_user("secretary"))
    res = client.post(
        "/api/v1/members",
        json={"full_name": "Private Person", "gender": "male", "phone": "0711222333"},
        headers=h,
    )
    client.patch(f"/api/v1/members/{res.get_json()['id']}", json={"location": "Ruaka"}, headers=h)
    entries = db.session.scalars(select(AuditLog).where(AuditLog.entity == "member")).all()
    blob = json.dumps([[e.before, e.after] for e in entries])
    assert "Private Person" not in blob and "0711222333" not in blob and "Ruaka" not in blob
    assert any(e.after and e.after.get("fields") == ["location"] for e in entries)


def test_soft_delete_rules(client: FlaskClient, auth: Auth) -> None:
    h = auth(make_user("secretary"))
    plain = make_member()
    assert client.delete(f"/api/v1/members/{plain.id}", headers=h).status_code == 204
    assert client.get(f"/api/v1/members/{plain.id}", headers=h).status_code == 404
    assert db.session.get(Member, plain.id) is not None  # soft only
    with_login = make_user()
    res = client.delete(f"/api/v1/members/{with_login.member_id}", headers=h)
    assert res.status_code == 409


def test_department_changes_through_member_form(client: FlaskClient, auth: Auth) -> None:
    a, b = make_department(), make_department()
    m = make_member(departments=[a])
    h = auth(make_user("secretary"))
    res = client.patch(f"/api/v1/members/{m.id}", json={"department_ids": [str(b.id)]}, headers=h)
    assert [d["id"] for d in res.get_json()["departments"]] == [str(b.id)]
    history = db.session.scalars(
        select(DepartmentMember).where(DepartmentMember.member_id == m.id)
    ).all()
    assert len(history) == 2 and sum(1 for r in history if r.left_at is None) == 1


# --- Consent ---


def test_record_and_withdraw_consent(client: FlaskClient, auth: Auth) -> None:
    m = make_member()
    sec = make_user("secretary")
    h = auth(sec)
    res = client.post(f"/api/v1/members/{m.id}/consent", json={"status": "given"}, headers=h)
    assert res.status_code == 422  # method required
    res = client.post(
        f"/api/v1/members/{m.id}/consent", json={"status": "given", "method": "verbal"}, headers=h
    )
    consent = res.get_json()["consent"]
    assert consent["status"] == "given" and consent["recorded_by"] == sec.display_name
    res = client.post(f"/api/v1/members/{m.id}/consent", json={"status": "withdrawn"}, headers=h)
    assert res.get_json()["consent"]["status"] == "withdrawn"


# --- Pastoral notes ---


def test_pastoral_notes_gated_audited_and_author_only(client: FlaskClient, auth: Auth) -> None:
    m = make_member()
    bishop = make_user("bishop")
    secretary = make_user("secretary")  # no pastoral_notes.* by default (ADR-019)
    hb, hs = auth(bishop), auth(secretary)

    assert client.get(f"/api/v1/members/{m.id}/pastoral-notes", headers=hs).status_code == 403
    res = client.post(
        f"/api/v1/members/{m.id}/pastoral-notes", json={"body": "  Leads prayer  "}, headers=hb
    )
    assert res.status_code == 201 and res.get_json()["body"] == "Leads prayer"
    note_id = res.get_json()["id"]

    listed = client.get(f"/api/v1/members/{m.id}/pastoral-notes", headers=hb).get_json()
    assert [n["body"] for n in listed["items"]] == ["Leads prayer"]
    reads = db.session.scalars(
        select(AuditLog).where(AuditLog.action == "pastoral_notes.read")
    ).all()
    assert len(reads) == 1 and reads[0].actor_id == bishop.id

    other_bishop = make_user("bishop")
    res = client.patch(
        f"/api/v1/members/{m.id}/pastoral-notes/{note_id}",
        json={"body": "Changed"},
        headers=auth(other_bishop),
    )
    assert res.status_code == 403
    detail = client.get(f"/api/v1/members/{m.id}", headers=hs).get_json()
    assert detail["can"]["view_notes"] is False
    assert "Leads prayer" not in json.dumps(detail)


def test_pastoral_note_body_never_in_audit(client: FlaskClient, auth: Auth) -> None:
    m = make_member()
    h = auth(make_user("bishop"))
    client.post(f"/api/v1/members/{m.id}/pastoral-notes", json={"body": "Secret"}, headers=h)
    blob = json.dumps([[e.before, e.after] for e in db.session.scalars(select(AuditLog))])
    assert "Secret" not in blob


# --- Export ---


def test_export_is_audited_and_notes_only_for_readers(client: FlaskClient, auth: Auth) -> None:
    m = make_member("Export Me", phone="+254712000009")
    db.session.add(PastoralNote(member_id=m.id, body="Pastoral detail"))
    db.session.commit()

    sec = client.get(f"/api/v1/members/{m.id}/export", headers=auth(make_user("secretary")))
    assert sec.status_code == 200
    assert "attachment" in sec.headers["Content-Disposition"]
    data = json.loads(sec.data)
    assert data["full_name"] == "Export Me" and data["phone"] == "+254712000009"
    assert "pastoral_notes" not in data

    bishop = client.get(f"/api/v1/members/{m.id}/export", headers=auth(make_user("bishop")))
    assert json.loads(bishop.data)["pastoral_notes"][0]["body"] == "Pastoral detail"
    exports = db.session.scalars(select(AuditLog).where(AuditLog.action == "member.exported"))
    assert len(exports.all()) == 2

    leader = leader_of(make_department())
    assert client.get(f"/api/v1/members/{m.id}/export", headers=auth(leader)).status_code == 403
