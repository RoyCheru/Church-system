from collections.abc import Callable

from flask.testing import FlaskClient

from app.models import User
from tests.conftest import Headers
from tests.factories import make_user, role

Auth = Callable[[User], Headers]


def test_role_crud(client: FlaskClient, auth: Auth) -> None:
    h = auth(make_user("super_admin", with_member=False))
    created = client.post(
        "/api/v1/roles",
        json={"name": "Assistant Pastor", "permissions": ["members.view", "followups.view"]},
        headers=h,
    )
    assert created.status_code == 201
    rid = created.get_json()["id"]
    assert (
        client.post("/api/v1/roles", json={"name": "assistant pastor"}, headers=h).status_code
        == 409
    )
    upd = client.patch(
        f"/api/v1/roles/{rid}",
        json={"description": "Helps the Bishop", "permissions": ["members.view"]},
        headers=h,
    )
    assert upd.get_json()["permissions"] == ["members.view"]
    assert client.delete(f"/api/v1/roles/{rid}", headers=h).status_code == 204


def test_unknown_permission_is_rejected(client: FlaskClient, auth: Auth) -> None:
    h = auth(make_user("super_admin", with_member=False))
    res = client.post("/api/v1/roles", json={"name": "X role", "permissions": ["nope"]}, headers=h)
    assert res.status_code == 422


def test_system_and_in_use_roles_cannot_be_deleted(client: FlaskClient, auth: Auth) -> None:
    h = auth(make_user("super_admin", with_member=False))
    assert client.delete(f"/api/v1/roles/{role('secretary').id}", headers=h).status_code == 409
    rid = client.post("/api/v1/roles", json={"name": "Temp"}, headers=h).get_json()["id"]
    target = make_user()
    client.post(f"/api/v1/users/{target.id}/roles", json={"role_id": rid}, headers=h)
    assert client.delete(f"/api/v1/roles/{rid}", headers=h).status_code == 409


def test_permissions_catalogue(client: FlaskClient, auth: Auth) -> None:
    res = client.get(
        "/api/v1/permissions", headers=auth(make_user("super_admin", with_member=False))
    )
    items = {p["key"]: p for p in res.get_json()["items"]}
    assert items["finance.verify"]["is_sensitive"] is True
    assert items["members.view"]["is_sensitive"] is False
    assert "visitors.quick_add" in items


def test_roles_list_counts_users(client: FlaskClient, auth: Auth) -> None:
    make_user("gate_usher")
    make_user("gate_usher")
    res = client.get("/api/v1/roles", headers=auth(make_user("super_admin", with_member=False)))
    usher = next(r for r in res.get_json()["items"] if r["system_key"] == "gate_usher")
    assert usher["user_count"] == 2


def test_settings_read_and_update(client: FlaskClient, auth: Auth) -> None:
    usher = make_user("gate_usher")
    got = client.get("/api/v1/settings", headers=auth(usher)).get_json()
    assert got["name"] == "Banana Hills"
    assert got["rules"]["visitor_missed_sundays"] == 2
    assert got["auto_messages"]["child_birthday_sms"] is False

    admin = make_user("super_admin", with_member=False)
    res = client.patch(
        "/api/v1/settings",
        json={
            "location": "Banana Hill, Kiambu County",
            "service_times": [
                {"weekday": "sunday", "time": "08:00", "title": "First service"},
                {"weekday": "sunday", "time": "10:30", "title": "Second service"},
            ],
        },
        headers=auth(admin),
    )
    assert res.status_code == 200
    assert len(res.get_json()["service_times"]) == 2
    bad = client.patch(
        "/api/v1/settings",
        json={"sms_sender_id": "TOO-LONG-SENDER", "service_times": [{"time": "9am", "title": "x"}]},
        headers=auth(admin),
    )
    assert bad.status_code == 422
    fields = bad.get_json()["error"]["details"]["fields"]
    assert "sms_sender_id" in fields and "service_times.0.time" in fields


def test_notifications_flow(client: FlaskClient, auth: Auth) -> None:
    from app.extensions import db
    from app.notifications.service import notify

    user = make_user("secretary")
    other = make_user("secretary")
    notify([user.id], "test", "Hello")
    notify([other.id], "test", "Not yours")
    db.session.commit()
    h = auth(user)
    listed = client.get("/api/v1/notifications", headers=h).get_json()
    assert listed["unread_count"] == 1 and len(listed["items"]) == 1
    nid = listed["items"][0]["id"]
    assert client.post(f"/api/v1/notifications/{nid}/read", headers=h).get_json()["read_at"]
    their = client.get("/api/v1/notifications", headers=auth(other)).get_json()["items"][0]["id"]
    assert client.post(f"/api/v1/notifications/{their}/read", headers=h).status_code == 404
    assert client.post("/api/v1/notifications/read-all", headers=auth(other)).get_json() == {
        "updated": 1
    }


def test_audit_log_lists_writes(client: FlaskClient, auth: Auth) -> None:
    admin = make_user("super_admin", with_member=False)
    client.patch("/api/v1/settings", json={"branch": "Main Altar"}, headers=auth(admin))
    res = client.get("/api/v1/audit-logs?entity=church_settings", headers=auth(admin))
    assert res.get_json()["items"][0]["action"] == "settings.updated"
