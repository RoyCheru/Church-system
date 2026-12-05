"""Q-18 grant keys and Q-19 Bishop handover (ADR-030, ADR-031)."""

from collections.abc import Callable

from click.testing import Result
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import select

from app.authz.catalogue import RESERVED_GRANT_KEYS
from app.authz.seed import sync_permissions
from app.extensions import db
from app.models import AuditLog, BishopHandover, Notification, RolePermission, User
from app.notifications.service import bishop_user_ids
from tests.conftest import Headers
from tests.factories import PASSWORD, make_user, role

Auth = Callable[[User], Headers]


# --- ADR-030: grant keys ---


def test_grant_keys_live_on_bishop_only(client: FlaskClient, auth: Auth) -> None:
    assert role("bishop").permission_keys >= RESERVED_GRANT_KEYS
    secretary = role("secretary")
    db.session.add(RolePermission(role_id=secretary.id, permission_key="finance.grant"))
    db.session.commit()
    sync_permissions()  # strips stray grant keys
    db.session.expire_all()
    assert not RESERVED_GRANT_KEYS & role("secretary").permission_keys


def test_grant_keys_cannot_be_toggled(client: FlaskClient, auth: Auth) -> None:
    bishop = make_user("bishop")
    treasurer = role("treasurer")
    res = client.patch(
        f"/api/v1/roles/{treasurer.id}",
        json={"permissions": [*sorted(treasurer.permission_keys), "finance.grant"]},
        headers=auth(bishop),
    )
    assert res.status_code == 409
    assert res.get_json()["error"]["code"] == "reserved_permission"


def test_bishop_grants_pastoral_notes_but_secretary_cannot(client: FlaskClient, auth: Auth) -> None:
    secretary_role = role("secretary")
    wanted = [*sorted(secretary_role.permission_keys), "pastoral_notes.view"]
    bishop = make_user("bishop")
    ok = client.patch(
        f"/api/v1/roles/{secretary_role.id}", json={"permissions": wanted}, headers=auth(bishop)
    )
    assert ok.status_code == 200
    # A holder of pastoral_notes.view (without the grant key) can't pass on more.
    reader = make_user("secretary")
    custom = client.post(
        "/api/v1/roles",
        json={"name": "Note readers", "permissions": []},
        headers=auth(make_user("super_admin", with_member=False)),
    ).get_json()
    res = client.patch(
        f"/api/v1/roles/{custom['id']}",
        json={"permissions": ["pastoral_notes.view"]},
        headers=auth(reader),
    )
    assert res.status_code == 403
    assert res.get_json()["error"]["details"]["permissions"] == ["pastoral_notes.grant"]


# --- ADR-031: handover ---


def _start(client: FlaskClient, auth: Auth, bishop: User, to: User) -> str:
    res = client.post(
        "/api/v1/bishop-handovers", json={"to_member_id": str(to.member_id)}, headers=auth(bishop)
    )
    assert res.status_code == 201, res.get_json()
    return str(res.get_json()["id"])


def test_full_handover(client: FlaskClient, auth: Auth) -> None:
    old, new = make_user("bishop"), make_user()
    admin = make_user("super_admin", with_member=False)
    hid = _start(client, auth, old, new)
    assert db.session.scalar(
        select(Notification).where(
            Notification.user_id == admin.id, Notification.kind == "bishop_handover"
        )
    )
    # Only one open handover at a time.
    again = client.post(
        "/api/v1/bishop-handovers",
        json={"to_member_id": str(make_user().member_id)},
        headers=auth(old),
    )
    assert again.status_code == 409

    res = client.post(f"/api/v1/bishop-handovers/{hid}/confirm", json={}, headers=auth(admin))
    assert res.status_code == 200 and res.get_json()["status"] == "confirmed"
    assert bishop_user_ids() == {new.id}

    listing = client.get("/api/v1/bishop-handovers", headers=auth(new)).get_json()
    assert listing["current"]["id"] == hid
    names = {r["name"] for r in listing["placement_roles"]}
    assert "Secretary" in names and "Bishop" not in names and "Super Admin" not in names

    # Only the new Bishop places the old one.
    secretary = role("secretary")
    denied = client.post(
        f"/api/v1/bishop-handovers/{hid}/place-previous",
        json={"role_id": str(secretary.id)},
        headers=auth(old),
    )
    assert denied.status_code == 403
    bad = client.post(
        f"/api/v1/bishop-handovers/{hid}/place-previous",
        json={"role_id": str(role("bishop").id)},
        headers=auth(new),
    )
    assert bad.status_code == 422
    done = client.post(
        f"/api/v1/bishop-handovers/{hid}/place-previous",
        json={"role_id": str(secretary.id)},
        headers=auth(new),
    )
    assert done.status_code == 200 and done.get_json()["status"] == "completed"
    me = client.get("/api/v1/auth/me", headers=auth(old)).get_json()
    assert [r["system_key"] for r in me["user"]["roles"]] == ["secretary"]
    actions = set(db.session.scalars(select(AuditLog.action)))
    assert {
        "bishop_handover.started",
        "bishop_handover.confirmed",
        "bishop_handover.completed",
    } <= actions


def test_two_person_rule_and_permissions(client: FlaskClient, auth: Auth) -> None:
    old = make_user("bishop")
    # A Super Admin who is also the incoming person cannot confirm.
    admin_and_target = make_user("super_admin")
    hid = _start(client, auth, old, admin_and_target)
    res = client.post(f"/api/v1/bishop-handovers/{hid}/confirm", headers=auth(admin_and_target))
    assert res.status_code == 403
    # Secretary can neither see nor confirm.
    sec = make_user("secretary")
    assert client.get("/api/v1/bishop-handovers", headers=auth(sec)).status_code == 403
    assert (
        client.post(f"/api/v1/bishop-handovers/{hid}/confirm", headers=auth(sec)).status_code == 403
    )
    # Only a Bishop starts one.
    res = client.post(
        "/api/v1/bishop-handovers", json={"to_member_id": str(sec.member_id)}, headers=auth(sec)
    )
    assert res.status_code == 403


def test_reject_and_cancel(client: FlaskClient, auth: Auth) -> None:
    old = make_user("bishop")
    admin = make_user("super_admin", with_member=False)
    hid = _start(client, auth, old, make_user())
    res = client.post(f"/api/v1/bishop-handovers/{hid}/reject", json={}, headers=auth(admin))
    assert res.get_json()["status"] == "rejected"
    assert bishop_user_ids() == {old.id}
    hid2 = _start(client, auth, old, make_user())
    assert (
        client.post(f"/api/v1/bishop-handovers/{hid2}/cancel", headers=auth(admin)).status_code
        == 403
    )
    res = client.post(f"/api/v1/bishop-handovers/{hid2}/cancel", headers=auth(old))
    assert res.get_json()["status"] == "cancelled"
    assert (
        client.post(f"/api/v1/bishop-handovers/{hid2}/confirm", headers=auth(admin)).status_code
        == 409
    )


def test_target_needs_active_login(client: FlaskClient, auth: Auth) -> None:
    old = make_user("bishop")
    inactive = make_user(is_active=False)
    res = client.post(
        "/api/v1/bishop-handovers",
        json={"to_member_id": str(inactive.member_id)},
        headers=auth(old),
    )
    assert res.status_code == 422 and res.get_json()["error"]["code"] == "login_required"


# --- Invariant ---


def test_last_bishop_is_protected(client: FlaskClient, auth: Auth) -> None:
    bishop = make_user("bishop")
    admin = make_user("super_admin", with_member=False)
    res = client.post(f"/api/v1/users/{bishop.id}/deactivate", headers=auth(admin))
    assert res.status_code == 409
    ur = next(r for r in bishop.roles if r.role.system_key == "bishop")
    res = client.delete(f"/api/v1/users/{bishop.id}/roles/{ur.id}", headers=auth(bishop))
    assert res.status_code in {403, 409}
    assert bishop_user_ids() == {bishop.id}
    # With a second Bishop, one may be deactivated.
    second = make_user("bishop")
    assert (
        client.post(f"/api/v1/users/{second.id}/deactivate", headers=auth(admin)).status_code == 200
    )


# --- CLI ---


def test_emergency_cli(app: Flask) -> None:
    old = make_user("bishop")
    new = make_user(email="new.bishop@example.test")
    admin = make_user("super_admin", with_member=False, email="admin@example.test")
    church_user = make_user("secretary")
    open_handover = BishopHandover(from_user_id=old.id, to_user_id=make_user().id)
    db.session.add(open_handover)
    db.session.commit()
    runner = app.test_cli_runner()

    def run(*args: str) -> Result:
        return runner.invoke(args=["emergency-bishop", *args])

    bad_pw = run(
        "--to", "new.bishop@example.test", "--reference", "LTR-2026-01",
        "--by", "admin@example.test", "--password", "wrong",
    )  # fmt: skip
    assert bad_pw.exit_code != 0 and "Wrong password" in bad_pw.output
    not_admin = run(
        "--to", "new.bishop@example.test", "--reference", "LTR-2026-01",
        "--by", church_user.email or "", "--password", PASSWORD,
    )  # fmt: skip
    assert not_admin.exit_code != 0
    ok = run(
        "--to", "new.bishop@example.test", "--reference", "LTR-2026-01",
        "--by", "admin@example.test", "--password", PASSWORD,
    )  # fmt: skip
    assert ok.exit_code == 0, ok.output
    db.session.expire_all()
    assert bishop_user_ids() == {new.id}
    entry = db.session.scalar(
        select(AuditLog).where(AuditLog.action == "bishop.emergency_transfer")
    )
    assert entry is not None and entry.after is not None
    assert entry.after["reference"] == "LTR-2026-01" and entry.actor_id == admin.id
    notified = set(
        db.session.scalars(
            select(Notification.user_id).where(Notification.kind == "bishop_emergency_transfer")
        )
    )
    assert {church_user.id, new.id, old.id, admin.id} <= notified
    db.session.refresh(open_handover)
    assert open_handover.status == "cancelled"


def test_create_user_refuses_second_bishop(app: Flask) -> None:
    make_user("bishop")
    res = app.test_cli_runner().invoke(
        args=[
            "create-user", "--name", "Another Bishop", "--gender", "male", "--role", "bishop",
            "--email", "b2@example.test", "--password", "Long-enough-1",
        ]
    )  # fmt: skip
    assert res.exit_code != 0 and "already an active Bishop" in res.output
