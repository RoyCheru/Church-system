"""Every default role against every endpoint so far (server-side enforcement)."""

from collections.abc import Callable

import pytest
from flask.testing import FlaskClient

from app.models import User
from tests.conftest import Headers
from tests.factories import make_department, make_member, make_user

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
LEADERS = {"department_leader", "assistant_department_leader"}
VIEWERS = {"super_admin", "bishop", "secretary", *LEADERS}  # members.view (ushers: ADR-012)
EDITORS = {"bishop", "secretary"}  # members.edit
GATE = {"bishop", "secretary", "gate_usher"}  # attendance.gate at church scope (ADR-012)
LIVE = {"bishop", "secretary", *LEADERS}  # attendance.view_live
EARLY = {"bishop", *LEADERS}  # attendance.mark_early_arrival
MEETINGS = {"bishop", *LEADERS}  # meetings.manage / meetings.take_register
DASH = {"bishop", "secretary", *LEADERS}  # dashboard.*, events.manage (R-33), reports.*
FOLLOWUPS = {"bishop", "secretary", *LEADERS}  # followups.view / .manage; visitors.manage
SENDERS = {"bishop", "secretary"}  # messages.send / messages.templates.manage, church scope
FIN_ANY = {"bishop", "treasurer"}  # finance.record / verify / view_totals (church scope)
FORMS = {"bishop", "secretary"}  # forms.manage (+ members.edit to review), church scope

# (method, path template, roles allowed past the permission check)
MATRIX: list[tuple[str, str, set[str]]] = [
    ("GET", "/api/v1/auth/me", ALL),
    ("GET", "/api/v1/settings", ALL),
    ("PATCH", "/api/v1/settings", {"super_admin", "bishop"}),  # Bishop: rules only (R-39)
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
    # Phase 2: members
    ("GET", "/api/v1/members", VIEWERS),
    ("GET", "/api/v1/members/locations", VIEWERS),
    ("GET", "/api/v1/members/{member}", VIEWERS),
    ("POST", "/api/v1/members", EDITORS),
    ("GET", "/api/v1/members/duplicates", EDITORS),
    ("PATCH", "/api/v1/members/{member}", EDITORS),
    ("DELETE", "/api/v1/members/{missing}", EDITORS),
    ("POST", "/api/v1/members/{member}/confirm-membership", EDITORS),
    ("POST", "/api/v1/members/{member}/consent", EDITORS),
    ("GET", "/api/v1/members/{member}/pastoral-notes", {"bishop"}),
    ("POST", "/api/v1/members/{member}/pastoral-notes", {"bishop"}),
    ("GET", "/api/v1/members/{member}/export", EDITORS),
    ("POST", "/api/v1/members/{member}/deletion-requests", EDITORS),
    ("GET", "/api/v1/deletion-requests", EDITORS),
    ("POST", "/api/v1/deletion-requests/{missing}/approve", {"bishop"}),
    ("POST", "/api/v1/deletion-requests/{missing}/reject", {"bishop"}),
    # Phase 2: households and departments
    ("GET", "/api/v1/households", EDITORS),
    ("POST", "/api/v1/households", EDITORS),
    ("GET", "/api/v1/departments", VIEWERS),
    ("GET", "/api/v1/departments/{missing}", VIEWERS),
    ("POST", "/api/v1/departments", EDITORS),
    ("PATCH", "/api/v1/departments/{missing}", EDITORS),
    ("POST", "/api/v1/departments/{missing}/members", EDITORS),
    ("POST", "/api/v1/departments/{missing}/leaders", EDITORS),
    # Phase 2: Bishop handover (ADR-031)
    ("GET", "/api/v1/bishop-handovers", {"bishop", "super_admin"}),
    ("POST", "/api/v1/bishop-handovers", {"bishop"}),
    ("POST", "/api/v1/bishop-handovers/{missing}/confirm", {"super_admin"}),
    # Phase 3: imports (members.import at church scope)
    ("GET", "/api/v1/imports", EDITORS),
    ("POST", "/api/v1/imports/sheet", EDITORS),
    ("POST", "/api/v1/imports/photo", EDITORS),
    ("GET", "/api/v1/imports/{missing}", EDITORS),
    ("PUT", "/api/v1/imports/{missing}/mapping", EDITORS),
    ("POST", "/api/v1/imports/{missing}/pages/1/read", EDITORS),
    ("PATCH", "/api/v1/imports/{missing}/rows/{missing}", EDITORS),
    ("POST", "/api/v1/imports/{missing}/skip-duplicates", EDITORS),
    ("POST", "/api/v1/imports/{missing}/commit", EDITORS),
    ("POST", "/api/v1/imports/{missing}/undo", EDITORS),
    ("POST", "/api/v1/imports/{missing}/cancel", EDITORS),
    # Phase 4: services, gate, sync, live view
    ("GET", "/api/v1/services/today", GATE | LIVE),
    ("GET", "/api/v1/services?date=2026-12-13", GATE | LIVE),
    ("POST", "/api/v1/services", GATE),
    ("POST", "/api/v1/services/{missing}/close", GATE),
    ("GET", "/api/v1/services/{missing}/summary", GATE),
    ("GET", "/api/v1/services/{missing}/attendance", GATE),
    ("POST", "/api/v1/services/{missing}/attendance/{missing}/void", GATE),
    ("GET", "/api/v1/gate/cache", GATE),
    ("GET", "/api/v1/gate/search?q=grace", GATE),
    ("POST", "/api/v1/sync", GATE | EARLY | MEETINGS),
    ("GET", "/api/v1/services/today/live", LIVE),
    ("POST", "/api/v1/services/{missing}/early-arrivals", EARLY),
    # Phase 5: department meetings
    ("GET", "/api/v1/departments/{missing}/meeting-schedules", MEETINGS),
    ("POST", "/api/v1/departments/{missing}/meeting-schedules", MEETINGS),
    ("PATCH", "/api/v1/meeting-schedules/{missing}", MEETINGS),
    ("DELETE", "/api/v1/meeting-schedules/{missing}", MEETINGS),
    ("GET", "/api/v1/meetings", MEETINGS),
    ("POST", "/api/v1/meetings", MEETINGS),
    ("GET", "/api/v1/meetings/offline-pack", MEETINGS),
    ("GET", "/api/v1/meetings/{missing}", MEETINGS),
    ("PATCH", "/api/v1/meetings/{missing}", MEETINGS),
    ("DELETE", "/api/v1/meetings/{missing}", MEETINGS),
    # Phase 10b (R-50): backfill is for the church office; the Absent list follows follow-ups
    ("GET", "/api/v1/backfill/sundays", EDITORS),
    ("POST", "/api/v1/backfill/sundays/2026-12-13/services", EDITORS),
    ("GET", "/api/v1/services/{missing}/backfill", EDITORS),
    ("PUT", "/api/v1/services/{missing}/backfill", EDITORS),
    ("POST", "/api/v1/services/{missing}/backfill/photo", EDITORS),
    ("GET", "/api/v1/members/{missing}/backfill", EDITORS),
    ("PUT", "/api/v1/members/{missing}/backfill", EDITORS),
    ("GET", "/api/v1/services/{missing}/absent", FOLLOWUPS),
    ("PUT", "/api/v1/services/{missing}/absence-reasons/{missing}", FOLLOWUPS),
    # Phase 10a: outside guests (R-49); making one a visitor is for the church office
    ("POST", "/api/v1/meetings/{missing}/outside-guests", MEETINGS),
    ("DELETE", "/api/v1/meeting-guests/{missing}", MEETINGS),
    ("POST", "/api/v1/meeting-guests/{missing}/convert", EDITORS),
    ("GET", "/api/v1/meetings/{missing}/register", MEETINGS),
    ("PUT", "/api/v1/meetings/{missing}/register", MEETINGS),
    ("GET", "/api/v1/meetings/{missing}/guest-search?q=grace", MEETINGS),
    # Phase 6: dashboard, events, reports, member attendance
    ("GET", "/api/v1/dashboard", DASH),
    ("GET", "/api/v1/events", DASH),
    ("POST", "/api/v1/events", DASH),
    ("GET", "/api/v1/events/{missing}", DASH),
    ("PATCH", "/api/v1/events/{missing}", DASH),
    ("DELETE", "/api/v1/events/{missing}", DASH),
    ("POST", "/api/v1/events/{missing}/reminder", DASH),
    ("DELETE", "/api/v1/events/{missing}/reminder", DASH),
    ("GET", "/api/v1/reports/options", DASH),
    ("GET", "/api/v1/reports/monthly?department_id={missing}", DASH),
    ("GET", "/api/v1/reports/monthly.pdf?department_id={missing}", DASH),
    ("GET", "/api/v1/reports/monthly.xlsx?department_id={missing}", DASH),
    ("GET", "/api/v1/members/{member}/attendance", VIEWERS),
    ("GET", "/api/v1/members/{missing}/attendance.pdf", VIEWERS),
    # Phase 7: follow-ups and visitors
    ("GET", "/api/v1/followups", FOLLOWUPS),
    ("GET", "/api/v1/followups/summary", FOLLOWUPS),
    ("GET", "/api/v1/followups/{missing}", FOLLOWUPS),
    ("POST", "/api/v1/followups/{missing}/logs", FOLLOWUPS),
    ("POST", "/api/v1/followups/{missing}/dismiss", FOLLOWUPS),
    ("GET", "/api/v1/members/{member}/followups", FOLLOWUPS),
    ("GET", "/api/v1/visitors", FOLLOWUPS),
    ("GET", "/api/v1/settings/alert-recipients/options", {"super_admin", "bishop"}),
    # Phase 8: messaging
    ("GET", "/api/v1/message-templates", SENDERS),
    ("POST", "/api/v1/message-templates", SENDERS),
    ("PATCH", "/api/v1/message-templates/{missing}", SENDERS),
    ("DELETE", "/api/v1/message-templates/{missing}", SENDERS),
    ("GET", "/api/v1/messages/audiences", SENDERS),
    ("POST", "/api/v1/messages/preview", SENDERS),
    ("POST", "/api/v1/messages/audience-people", SENDERS),  # Phase 10c
    ("POST", "/api/v1/messages", SENDERS),
    ("GET", "/api/v1/messages", SENDERS),
    ("GET", "/api/v1/messages/{missing}", SENDERS),
    ("GET", "/api/v1/messages/{missing}/recipients", SENDERS),
    ("POST", "/api/v1/messages/{missing}/cancel", SENDERS),
    ("POST", "/api/v1/messages/{missing}/resend-failed", SENDERS),
    ("GET", "/api/v1/messaging/status", {*SENDERS, "super_admin"}),
    # Phase 9: finance (ADR-048). Super Admin and leaders never (AC2).
    ("GET", "/api/v1/finance/summary", {"bishop"}),
    ("GET", "/api/v1/collections", FIN_ANY),
    ("GET", "/api/v1/collections/{missing}", FIN_ANY),
    ("POST", "/api/v1/collections", FIN_ANY),
    ("PATCH", "/api/v1/collections/{missing}", FIN_ANY),
    ("POST", "/api/v1/collections/{missing}/verify", FIN_ANY),
    ("POST", "/api/v1/collections/{missing}/reject", FIN_ANY),
    ("GET", "/api/v1/finance/options", FIN_ANY),
    ("GET", "/api/v1/finance/members", FIN_ANY),
    ("GET", "/api/v1/finance/audit", {"bishop"}),
    ("GET", "/api/v1/members/{member}/giving", {"bishop"}),
    ("GET", "/api/v1/members/{member}/giving/statement.pdf", {"bishop"}),
    # Phase 10: forms (ADR-049). The public form routes need no login and are tested apart.
    ("GET", "/api/v1/forms", FORMS),
    ("POST", "/api/v1/forms", FORMS),
    ("GET", "/api/v1/forms/{missing}", FORMS),
    ("PATCH", "/api/v1/forms/{missing}", FORMS),
    ("DELETE", "/api/v1/forms/{missing}", FORMS),
    ("GET", "/api/v1/forms/{missing}/qr.png", FORMS),
    ("GET", "/api/v1/forms/{missing}/responses", FORMS),
    ("GET", "/api/v1/forms/{missing}/responses.xlsx", FORMS),
    ("GET", "/api/v1/form-responses/{missing}", FORMS),
    ("POST", "/api/v1/form-responses/{missing}/approve", FORMS),
    ("POST", "/api/v1/form-responses/{missing}/reject", FORMS),
    ("POST", "/api/v1/form-responses/{missing}/convert", FORMS),
    ("GET", "/api/v1/members/{member}/form-responses", FORMS),
]


@pytest.mark.parametrize("role_key", ROLES)
def test_permission_matrix(
    role_key: str, client: FlaskClient, auth: Callable[[User], Headers]
) -> None:
    scoped = role_key in {"department_leader", "assistant_department_leader"}
    user = make_user(role_key, departments=[make_department()] if scoped else None)
    other = make_user()
    member = make_member()
    h = auth(user)
    for method, template, allowed in MATRIX:
        path = template.format(
            other=other.id, member=member.id, missing="00000000-0000-0000-0000-000000000000"
        )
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
            member="00000000-0000-0000-0000-000000000000",
            missing="00000000-0000-0000-0000-000000000000",
        )
        assert client.open(path, method=method, json={}).status_code == 401, path
