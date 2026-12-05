"""Departments: tree scoping, CRUD rules, membership, leaders with derived scope."""

from collections.abc import Callable
from typing import Any

from flask.testing import FlaskClient
from sqlalchemy import select

from app.authz.core import scope_for
from app.extensions import db
from app.models import Department, DepartmentLeader, User, UserRole
from tests.conftest import Headers
from tests.factories import leader_of, make_department, make_member, make_user

Auth = Callable[[User], Headers]


def _flatten(nodes: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for n in nodes:
        out[n["name"]] = n
        out.update(_flatten(n["sub_teams"]))
    return out


def test_tree_rollup_and_counts(client: FlaskClient, auth: Auth) -> None:
    worship = make_department("Worship")
    choir = make_department("Choir", parent=worship)
    keys = make_department("Keys", parent=worship)
    make_department("Elders")
    both = make_member(departments=[choir, keys])
    make_member(departments=[choir])
    make_member(departments=[worship])
    gone = make_member(departments=[choir])
    gone.deleted_at = gone.created_at
    db.session.commit()
    _ = both

    body = client.get("/api/v1/departments", headers=auth(make_user("secretary"))).get_json()
    assert body["counts"] == {"departments": 2, "sub_teams": 2}
    assert body["can_create"] is True
    nodes = _flatten(body["items"])
    assert [n["name"] for n in body["items"]] == ["Elders", "Worship"]
    assert nodes["Choir"]["member_count"] == 2  # deleted member excluded
    assert nodes["Keys"]["member_count"] == 1
    assert nodes["Worship"]["member_count"] == 3  # distinct across sub-teams
    assert nodes["Worship"]["direct_member_count"] == 1


def test_parent_leader_sees_rollup_sub_leader_only_sub_team(
    client: FlaskClient, auth: Auth
) -> None:
    worship = make_department("Worship")
    choir = make_department("Choir", parent=worship)
    make_department("Youth")
    parent_view = client.get("/api/v1/departments", headers=auth(leader_of(worship))).get_json()
    assert [n["name"] for n in parent_view["items"]] == ["Worship"]
    assert [n["name"] for n in parent_view["items"][0]["sub_teams"]] == ["Choir"]
    assert parent_view["can_create"] is False

    sub = leader_of(choir)
    sub_view = client.get("/api/v1/departments", headers=auth(sub)).get_json()
    assert [n["name"] for n in sub_view["items"]] == ["Choir"]
    assert client.get(f"/api/v1/departments/{worship.id}", headers=auth(sub)).status_code == 404


def test_usher_cannot_see_departments(client: FlaskClient, auth: Auth) -> None:
    assert (
        client.get("/api/v1/departments", headers=auth(make_user("gate_usher"))).status_code == 403
    )


def test_create_rename_move_and_cycle(client: FlaskClient, auth: Auth) -> None:
    h = auth(make_user("secretary"))
    res = client.post("/api/v1/departments", json={"name": "Worship"}, headers=h)
    assert res.status_code == 201
    worship = res.get_json()["id"]
    res = client.post(
        "/api/v1/departments", json={"name": "Choir", "parent_id": worship}, headers=h
    )
    choir = res.get_json()["id"]
    assert (
        client.post("/api/v1/departments", json={"name": "worship"}, headers=h).status_code == 409
    )
    # Same name under a different parent is fine.
    assert (
        client.post(
            "/api/v1/departments", json={"name": "Worship", "parent_id": choir}, headers=h
        ).status_code
        == 201
    )
    cycle = client.patch(f"/api/v1/departments/{worship}", json={"parent_id": choir}, headers=h)
    assert cycle.status_code == 422
    moved = client.patch(f"/api/v1/departments/{choir}", json={"parent_id": None}, headers=h)
    assert moved.status_code == 200 and moved.get_json()["parent"] is None
    renamed = client.patch(f"/api/v1/departments/{choir}", json={"name": "Choir A"}, headers=h)
    assert renamed.get_json()["name"] == "Choir A"


def test_leader_cannot_manage_departments(client: FlaskClient, auth: Auth) -> None:
    dept = make_department()
    h = auth(leader_of(dept))
    assert client.post("/api/v1/departments", json={"name": "New"}, headers=h).status_code == 403
    assert client.patch(f"/api/v1/departments/{dept.id}", json={}, headers=h).status_code == 403
    assert (
        client.post(
            f"/api/v1/departments/{dept.id}/members",
            json={"member_id": str(make_member().id)},
            headers=h,
        ).status_code
        == 403
    )


def test_delete_rules(client: FlaskClient, auth: Auth) -> None:
    worship = make_department("Worship")
    choir = make_department("Choir", parent=worship)
    member = make_member(departments=[choir])
    leader = leader_of(choir)
    h = auth(make_user("secretary"))
    assert client.delete(f"/api/v1/departments/{worship.id}", headers=h).status_code == 409
    assert client.delete(f"/api/v1/departments/{choir.id}", headers=h).status_code == 204
    # Leader's derived scope is gone; membership ended; name free again.
    assert scope_for(leader, "members.view") is None
    detail = client.get(f"/api/v1/members/{member.id}", headers=h).get_json()
    assert detail["departments"] == []
    again = client.post(
        "/api/v1/departments", json={"name": "Choir", "parent_id": str(worship.id)}, headers=h
    )
    assert again.status_code == 201
    assert db.session.get(Department, choir.id) is not None  # soft delete


def test_add_and_remove_members(client: FlaskClient, auth: Auth) -> None:
    dept = make_department()
    m = make_member("Joiner")
    h = auth(make_user("secretary"))
    url = f"/api/v1/departments/{dept.id}/members"
    res = client.post(url, json={"member_id": str(m.id), "role_in_department": "Tenor"}, headers=h)
    assert res.status_code == 201
    assert res.get_json()["items"][0]["role_in_department"] == "Tenor"
    assert client.post(url, json={"member_id": str(m.id)}, headers=h).status_code == 409
    assert (
        client.get(url, headers=auth(leader_of(dept))).get_json()["items"][0]["full_name"]
        == "Joiner"
    )
    res = client.delete(f"{url}/{m.id}", headers=h)
    assert res.get_json()["items"] == []


def test_leaders_update_derived_scope_in_same_transaction(client: FlaskClient, auth: Auth) -> None:
    dept = make_department()
    person = make_user()
    h = auth(make_user("secretary"))
    url = f"/api/v1/departments/{dept.id}/leaders"
    res = client.post(
        url, json={"member_id": str(person.member_id), "kind": "assistant"}, headers=h
    )
    assert res.status_code == 201
    assert res.get_json()["items"][0]["kind"] == "assistant"
    assert res.get_json()["items"][0]["has_login"] is True
    derived = db.session.scalar(select(UserRole).where(UserRole.user_id == person.id))
    assert derived is not None and derived.derived_from_leadership
    assert scope_for(person, "members.view") == frozenset({dept.id})

    assert client.post(url, json={"member_id": str(person.member_id)}, headers=h).status_code == 409
    child = make_member(age_group="child")
    assert client.post(url, json={"member_id": str(child.id)}, headers=h).status_code == 422

    leader_id = db.session.scalar(select(DepartmentLeader.id))
    assert client.delete(f"{url}/{leader_id}", headers=h).status_code == 200
    db.session.expire_all()
    assert db.session.scalar(select(UserRole).where(UserRole.user_id == person.id)) is None
