"""Sensitive-permission rules (ADR-011, ADR-019, ADR-026)."""

from collections.abc import Callable

from flask.testing import FlaskClient
from sqlalchemy import select

from app.extensions import db
from app.models import AuditLog, Notification, User, UserRole
from tests.conftest import Headers
from tests.factories import make_user, role

Auth = Callable[[User], Headers]


def _bishop_notifications(bishop: User) -> list[Notification]:
    return list(
        db.session.scalars(
            select(Notification).where(
                Notification.user_id == bishop.id,
                Notification.kind == "sensitive_permission_changed",
            )
        )
    )


def test_super_admin_cannot_add_finance_to_any_role(client: FlaskClient, auth: Auth) -> None:
    admin = make_user("super_admin", with_member=False)
    secretary = role("secretary")
    res = client.patch(
        f"/api/v1/roles/{secretary.id}",
        json={"permissions": [*sorted(secretary.permission_keys), "finance.view_totals"]},
        headers=auth(admin),
    )
    assert res.status_code == 403
    assert res.get_json()["error"]["details"]["permissions"] == ["finance.view_totals"]


def test_super_admin_cannot_create_role_with_sensitive_permission(
    client: FlaskClient, auth: Auth
) -> None:
    admin = make_user("super_admin", with_member=False)
    res = client.post(
        "/api/v1/roles",
        json={"name": "Sneaky", "permissions": ["members.view", "pastoral_notes.view"]},
        headers=auth(admin),
    )
    assert res.status_code == 403


def test_super_admin_cannot_assign_treasurer_role(client: FlaskClient, auth: Auth) -> None:
    admin = make_user("super_admin", with_member=False)
    target = make_user()
    res = client.post(
        f"/api/v1/users/{target.id}/roles",
        json={"role_id": str(role("treasurer").id)},
        headers=auth(admin),
    )
    assert res.status_code == 403


def test_super_admin_cannot_give_themselves_bishop(client: FlaskClient, auth: Auth) -> None:
    admin = make_user("super_admin")
    res = client.post(
        f"/api/v1/users/{admin.id}/roles",
        json={"role_id": str(role("bishop").id)},
        headers=auth(admin),
    )
    assert res.status_code == 403


def test_bishop_assigns_treasurer_and_is_notified_and_audited(
    client: FlaskClient, auth: Auth
) -> None:
    bishop = make_user("bishop")
    target = make_user()
    res = client.post(
        f"/api/v1/users/{target.id}/roles",
        json={"role_id": str(role("treasurer").id)},
        headers=auth(bishop),
    )
    assert res.status_code == 201, res.get_json()
    assert [r["system_key"] for r in res.get_json()["roles"]] == ["treasurer"]
    assert len(_bishop_notifications(bishop)) == 1
    assert db.session.scalar(
        select(AuditLog.id).where(AuditLog.action == "sensitive_permission_changed")
    )


def test_bishop_cannot_assign_treasurer_to_self(client: FlaskClient, auth: Auth) -> None:
    bishop = make_user("bishop")
    res = client.post(
        f"/api/v1/users/{bishop.id}/roles",
        json={"role_id": str(role("treasurer").id)},
        headers=auth(bishop),
    )
    assert res.status_code == 403


def test_bishop_cannot_assign_non_sensitive_roles(client: FlaskClient, auth: Auth) -> None:
    bishop = make_user("bishop")
    target = make_user()
    res = client.post(
        f"/api/v1/users/{target.id}/roles",
        json={"role_id": str(role("secretary").id)},
        headers=auth(bishop),
    )
    assert res.status_code == 403


def test_bishop_grants_pastoral_notes_view_to_secretary_role(
    client: FlaskClient, auth: Auth
) -> None:
    bishop = make_user("bishop")
    secretary = role("secretary")
    wanted = [*sorted(secretary.permission_keys), "pastoral_notes.view"]
    res = client.patch(
        f"/api/v1/roles/{secretary.id}", json={"permissions": wanted}, headers=auth(bishop)
    )
    assert res.status_code == 200, res.get_json()
    assert "pastoral_notes.view" in res.get_json()["permissions"]
    assert len(_bishop_notifications(bishop)) == 1


def test_bishop_cannot_change_non_sensitive_permissions(client: FlaskClient, auth: Auth) -> None:
    bishop = make_user("bishop")
    secretary = role("secretary")
    wanted = sorted(secretary.permission_keys - {"members.edit"})
    res = client.patch(
        f"/api/v1/roles/{secretary.id}", json={"permissions": wanted}, headers=auth(bishop)
    )
    assert res.status_code == 403


def test_no_self_grant_through_a_role_you_hold(client: FlaskClient, auth: Auth) -> None:
    bishop = make_user("bishop")
    db.session.add(UserRole(user_id=bishop.id, role_id=role("secretary").id, scope="church"))
    db.session.commit()
    secretary = role("secretary")
    res = client.patch(
        f"/api/v1/roles/{secretary.id}",
        json={"permissions": [*sorted(secretary.permission_keys), "pastoral_notes.view"]},
        headers=auth(bishop),
    )
    assert res.status_code == 403


def test_revoking_sensitive_role_needs_a_holder(client: FlaskClient, auth: Auth) -> None:
    admin = make_user("super_admin", with_member=False)
    treasurer = make_user("treasurer")
    ur = db.session.scalar(select(UserRole).where(UserRole.user_id == treasurer.id))
    assert ur is not None
    url = f"/api/v1/users/{treasurer.id}/roles/{ur.id}"
    assert client.delete(url, headers=auth(admin)).status_code == 403
    bishop = make_user("bishop")
    assert client.delete(url, headers=auth(bishop)).status_code == 200
    assert len(_bishop_notifications(bishop)) == 1


def test_treasurer_may_pass_on_only_what_they_hold(client: FlaskClient, auth: Auth) -> None:
    """Holder rule taken literally: a treasurer holds record+verify, so may grant the role."""
    treasurer = make_user("treasurer")
    target = make_user()
    ok = client.post(
        f"/api/v1/users/{target.id}/roles",
        json={"role_id": str(role("treasurer").id)},
        headers=auth(treasurer),
    )
    assert ok.status_code == 201
    other = make_user()
    denied = client.post(
        f"/api/v1/users/{other.id}/roles",
        json={"role_id": str(role("bishop").id)},
        headers=auth(treasurer),
    )
    assert denied.status_code == 403
