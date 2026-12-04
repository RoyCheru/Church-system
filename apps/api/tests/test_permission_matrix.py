"""Every default role against every Phase 1 endpoint (server-side enforcement)."""

from collections.abc import Callable

import pytest
from flask.testing import FlaskClient

from app.models import User
from tests.conftest import Headers
from tests.factories import make_department, make_user

ROLES = [
    "super_admin",
    "bishop",
    "secretary",
    "department_leader",
    "assistant_department_leader",
    "gate_usher",
    "treasurer",
]
ALL = set(ROLES)
ROLE_ADMIN_VIEW = {"super_admin", "bishop", "treasurer"}  # roles.manage or a sensitive perm

# (method, path template, roles allowed past the permission check)
MATRIX: list[tuple[str, str, set[str]]] = [
    ("GET", "/api/v1/auth/me", ALL),
    ("GET", "/api/v1/settings", ALL),
    ("PATCH", "/api/v1/settings", {"super_admin"}),
    ("GET", "/api/v1/notifications", ALL),
    ("GET", "/api/v1/users", ROLE_ADMIN_VIEW),
    ("GET", "/api/v1/users/{other}", ROLE_ADMIN_VIEW),
    ("POST", "/api/v1/users", {"super_admin"}),
    ("PATCH", "/api/v1/users/{other}", {"super_admin"}),
    ("POST", "/api/v1/users/{other}/reset-password", {"super_admin"}),
    ("POST", "/api/v1/users/{other}/deactivate", {"super_admin"}),
    ("POST", "/api/v1/users/{other}/activate", {"super_admin"}),
    ("POST", "/api/v1/users/{other}/roles", ROLE_ADMIN_VIEW),
    ("GET", "/api/v1/roles", ROLE_ADMIN_VIEW),
    ("GET", "/api/v1/permissions", ROLE_ADMIN_VIEW),
    ("POST", "/api/v1/roles", {"super_admin"}),
    ("DELETE", "/api/v1/roles/{missing}", {"super_admin"}),
    ("GET", "/api/v1/audit-logs", {"super_admin", "bishop"}),
]


@pytest.mark.parametrize("role_key", ROLES)
def test_permission_matrix(
    role_key: str, client: FlaskClient, auth: Callable[[User], Headers]
) -> None:
    scoped = role_key in {"department_leader", "assistant_department_leader"}
    user = make_user(role_key, departments=[make_department()] if scoped else None)
    other = make_user()
    h = auth(user)
    for method, template, allowed in MATRIX:
        path = template.format(other=other.id, missing="00000000-0000-0000-0000-000000000000")
        res = client.open(path, method=method, json={}, headers=h)
        if role_key in allowed:
            assert res.status_code != 403, f"{role_key} should reach {method} {path}"
        else:
            assert res.status_code == 403, f"{role_key} must be denied {method} {path}"
            assert res.get_json()["error"]["code"] == "forbidden"


def test_anonymous_gets_401_everywhere(client: FlaskClient) -> None:
    for method, template, _ in MATRIX:
        path = template.format(
            other="00000000-0000-0000-0000-000000000000",
            missing="00000000-0000-0000-0000-000000000000",
        )
        assert client.open(path, method=method, json={}).status_code == 401, path
