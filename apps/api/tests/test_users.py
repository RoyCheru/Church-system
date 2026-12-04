from collections.abc import Callable

from flask.testing import FlaskClient
from sqlalchemy import select

from app.authz.leadership import assign_leader
from app.extensions import db
from app.models import AuthSession, Member, User, UserRole
from tests.conftest import Headers
from tests.factories import make_department, make_member, make_user, role

Auth = Callable[[User], Headers]


def test_invite_creates_member_user_and_role(client: FlaskClient, auth: Auth) -> None:
    admin = make_user("super_admin", with_member=False)
    res = client.post(
        "/api/v1/users",
        json={
            "full_name": "  Ruth   Nyambura ",
            "gender": "female",
            "phone": "0711 000 222",
            "role": {"role_id": str(role("secretary").id)},
        },
        headers=auth(admin),
    )
    assert res.status_code == 201, res.get_json()
    body = res.get_json()
    assert len(body["temporary_password"]) == 12
    user = body["user"]
    assert user["display_name"] == "Ruth Nyambura"
    assert user["phone"] == "+254711000222"
    assert user["must_change_password"] is True
    assert user["roles"][0]["system_key"] == "secretary"
    member = db.session.get(Member, user["member_id"])
    assert member is not None and member.phone == "+254711000222"
    # the temporary password works
    login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "0711000222", "password": body["temporary_password"]},
    )
    assert login.status_code == 200


def test_invite_links_existing_member_and_derives_leadership(
    client: FlaskClient, auth: Auth
) -> None:
    admin = make_user("super_admin", with_member=False)
    d = make_department("Worship")
    member = make_member("Daniel Gitau")
    assign_leader(d.id, member.id, "leader", actor=None)
    db.session.commit()
    res = client.post(
        "/api/v1/users",
        json={"member_id": str(member.id), "email": "daniel@example.test"},
        headers=auth(admin),
    )
    assert res.status_code == 201, res.get_json()
    roles = res.get_json()["user"]["roles"]
    assert roles[0]["system_key"] == "department_leader"
    assert roles[0]["derived"] is True
    assert roles[0]["departments"] == [{"id": str(d.id), "name": "Worship"}]


def test_invite_validation(client: FlaskClient, auth: Auth) -> None:
    h = auth(make_user("super_admin", with_member=False))
    no_login = client.post("/api/v1/users", json={"full_name": "X Y", "gender": "male"}, headers=h)
    assert no_login.status_code == 422
    bad_phone = client.post(
        "/api/v1/users", json={"full_name": "X Y", "gender": "male", "phone": "12345"}, headers=h
    )
    assert "phone" in bad_phone.get_json()["error"]["details"]["fields"]
    no_member = client.post("/api/v1/users", json={"email": "a@b.test"}, headers=h)
    assert no_member.status_code == 422


def test_invite_conflicts(client: FlaskClient, auth: Auth) -> None:
    h = auth(make_user("super_admin", with_member=False))
    existing = make_user(email="taken@example.test")
    dup_email = client.post(
        "/api/v1/users",
        json={"full_name": "X Y", "gender": "male", "email": "TAKEN@example.test"},
        headers=h,
    )
    assert dup_email.status_code == 409
    dup_member = client.post(
        "/api/v1/users",
        json={"member_id": str(existing.member_id), "email": "new@example.test"},
        headers=h,
    )
    assert dup_member.status_code == 409


def test_roles_need_a_member_link_except_super_admin(client: FlaskClient, auth: Auth) -> None:
    admin = make_user("super_admin", with_member=False)
    orphan = make_user(with_member=False)
    res = client.post(
        f"/api/v1/users/{orphan.id}/roles",
        json={"role_id": str(role("gate_usher").id)},
        headers=auth(admin),
    )
    assert res.status_code == 422
    assert res.get_json()["error"]["code"] == "member_required"
    ok = client.post(
        f"/api/v1/users/{orphan.id}/roles",
        json={"role_id": str(role("super_admin").id)},
        headers=auth(admin),
    )
    assert ok.status_code == 201


def test_department_scoped_assignment(client: FlaskClient, auth: Auth) -> None:
    admin = make_user("super_admin", with_member=False)
    d = make_department("Youth")
    target = make_user()
    url = f"/api/v1/users/{target.id}/roles"
    missing = client.post(
        url,
        json={"role_id": str(role("department_leader").id), "scope": "departments"},
        headers=auth(admin),
    )
    assert missing.status_code == 422
    ok = client.post(
        url,
        json={
            "role_id": str(role("department_leader").id),
            "scope": "departments",
            "department_ids": [str(d.id)],
        },
        headers=auth(admin),
    )
    assert ok.status_code == 201
    assert ok.get_json()["roles"][0]["departments"][0]["name"] == "Youth"


def test_duplicate_church_role_conflicts(client: FlaskClient, auth: Auth) -> None:
    admin = make_user("super_admin", with_member=False)
    target = make_user("secretary")
    res = client.post(
        f"/api/v1/users/{target.id}/roles",
        json={"role_id": str(role("secretary").id)},
        headers=auth(admin),
    )
    assert res.status_code == 409


def test_derived_roles_cannot_be_removed_here(client: FlaskClient, auth: Auth) -> None:
    admin = make_user("super_admin", with_member=False)
    d = make_department()
    leader = make_user()
    assert leader.member_id is not None
    assign_leader(d.id, leader.member_id, "leader", actor=None)
    db.session.commit()
    ur = db.session.scalar(select(UserRole).where(UserRole.user_id == leader.id))
    assert ur is not None
    res = client.delete(f"/api/v1/users/{leader.id}/roles/{ur.id}", headers=auth(admin))
    assert res.status_code == 409


def test_reset_password_revokes_sessions_and_forces_change(client: FlaskClient, auth: Auth) -> None:
    admin = make_user("super_admin", with_member=False)
    target = make_user("secretary", email="t@example.test")
    client.post(
        "/api/v1/auth/login", json={"identifier": "t@example.test", "password": "Correct-horse-1"}
    )
    res = client.post(f"/api/v1/users/{target.id}/reset-password", headers=auth(admin))
    assert res.status_code == 200
    assert res.get_json()["user"]["must_change_password"] is True
    assert (
        db.session.scalar(
            select(AuthSession.id).where(
                AuthSession.user_id == target.id, AuthSession.revoked_at.is_(None)
            )
        )
        is None
    )
    assert (
        client.post(f"/api/v1/users/{admin.id}/reset-password", headers=auth(admin)).status_code
        == 403
    )


def test_deactivate_and_activate(client: FlaskClient, auth: Auth) -> None:
    admin = make_user("super_admin", with_member=False)
    target = make_user("gate_usher")
    h = auth(admin)
    assert (
        client.post(f"/api/v1/users/{target.id}/deactivate", headers=h).get_json()["is_active"]
        is False
    )
    assert client.post(f"/api/v1/users/{admin.id}/deactivate", headers=h).status_code == 403
    assert (
        client.post(f"/api/v1/users/{target.id}/activate", headers=h).get_json()["is_active"]
        is True
    )


def test_update_identifiers(client: FlaskClient, auth: Auth) -> None:
    admin = make_user("super_admin", with_member=False)
    target = make_user(email="old@example.test")
    h = auth(admin)
    res = client.patch(
        f"/api/v1/users/{target.id}", json={"phone": "0722111222", "email": None}, headers=h
    )
    assert res.status_code == 200
    assert res.get_json()["phone"] == "+254722111222"
    assert res.get_json()["email"] is None
    both_empty = client.patch(f"/api/v1/users/{target.id}", json={"phone": None}, headers=h)
    assert both_empty.status_code == 422


def test_list_users_paginates(client: FlaskClient, auth: Auth) -> None:
    admin = make_user("super_admin", with_member=False)
    for _ in range(3):
        make_user()
    res = client.get("/api/v1/users?page=1&page_size=2", headers=auth(admin))
    body = res.get_json()
    assert body["total"] == 4
    assert len(body["items"]) == 2
    assert client.get(f"/api/v1/users/{admin.id}", headers=auth(admin)).status_code == 200
    assert client.get("/api/v1/users/not-a-uuid", headers=auth(admin)).status_code == 404
