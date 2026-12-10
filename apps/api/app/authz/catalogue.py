"""Permission catalogue and default system roles (brief §4 + ADR-019).

Permissions are data in the database, but their *keys* are defined here because code checks them.
`flask sync-permissions` inserts missing keys and missing system roles; it never overwrites roles
that already exist (they may have been edited in the role editor).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class PermissionDef:
    key: str
    group: str
    description: str


P = PermissionDef

PERMISSIONS: tuple[PermissionDef, ...] = (
    P("dashboard.church", "Dashboard", "View the whole-church dashboard"),
    P("dashboard.department", "Dashboard", "View the department dashboard"),
    P("members.view", "Members", "View members"),
    P("members.view_contacts", "Members", "See members' phone numbers"),
    P("members.edit", "Members", "Add & edit members"),
    P("members.import", "Members", "Import sheets & photos"),
    P("members.approve_membership", "Members", "Confirm visitors as members"),
    P("members.export_data", "Members", "Export member data"),
    P("members.approve_deletion", "Members", "Approve member deletion requests"),
    P("households.manage", "Members", "Manage households"),
    P("departments.manage", "Departments", "Manage departments & leaders"),
    P("attendance.gate", "Attendance", "Take gate register"),
    P("attendance.view_live", "Attendance", "See who has arrived today"),
    P("attendance.mark_early_arrival", "Attendance", "Mark team members as arrived early"),
    P("attendance.backfill", "Attendance", "Record attendance for past Sundays"),
    P("meetings.manage", "Departments", "Manage department meetings"),
    P("meetings.take_register", "Departments", "Take department register"),
    P("visitors.manage", "Visitors", "Manage visitors"),
    P("visitors.quick_add", "Visitors", "Quick-add visitors at the gate"),
    P("followups.view", "Follow-up", "View follow-ups"),
    P("followups.manage", "Follow-up", "Log & manage follow-ups"),
    P("pastoral_notes.view", "Pastoral", "Read pastoral notes"),
    P("pastoral_notes.edit", "Pastoral", "Write pastoral notes"),
    P("pastoral_notes.grant", "Pastoral", "Give or remove pastoral-note access (Bishop only)"),
    P("messages.send", "Messages", "Send SMS & WhatsApp"),
    P("messages.templates.manage", "Messages", "Manage message templates"),
    P("events.manage", "Events & forms", "Manage events"),
    P("forms.manage", "Events & forms", "Manage forms"),
    P("reports.church", "Reports", "View church reports"),
    P("reports.department", "Reports", "View department reports"),
    P("reports.export", "Reports", "Export reports"),
    P("finance.view_totals", "Finance", "View finance totals"),
    P("finance.view_individual", "Finance", "View individual giving"),
    P("finance.record", "Finance", "Record collections"),
    P("finance.verify", "Finance", "Verify collections (second counter)"),
    P("finance.grant", "Finance", "Give or remove finance access (Bishop only)"),
    P("settings.manage", "Administration", "Manage church settings"),
    P("settings.rules", "Administration", "Change automatic rules and who gets alerts"),
    P("roles.manage", "Administration", "Manage users & roles"),
    P("audit.view", "Administration", "View the audit log"),
)

ALL_KEYS: frozenset[str] = frozenset(p.key for p in PERMISSIONS)


def is_sensitive(key: str) -> bool:
    """ADR-011 / ADR-019."""
    return (
        key.startswith("finance.")
        or key.startswith("pastoral_notes.")
        or key == "members.approve_deletion"
    )


SENSITIVE_KEYS: frozenset[str] = frozenset(k for k in ALL_KEYS if is_sensitive(k))

# ADR-030: only the Bishop grants finance / pastoral notes. These keys live on the Bishop role only;
# the role editor can't move them and sync-permissions keeps them there.
RESERVED_GRANT_KEYS: frozenset[str] = frozenset({"finance.grant", "pastoral_notes.grant"})


def authority_for(key: str) -> str:
    """The permission an actor needs (at church scope) to grant or remove a sensitive ``key``."""
    if key.startswith("finance."):
        return "finance.grant"
    if key.startswith("pastoral_notes."):
        return "pastoral_notes.grant"
    return key  # members.approve_deletion: holders grant it (ADR-026)


_LEADER = frozenset(
    {
        "dashboard.department",
        "members.view",
        "members.view_contacts",
        "attendance.view_live",
        "attendance.mark_early_arrival",
        "meetings.manage",
        "meetings.take_register",
        "followups.view",
        "followups.manage",
        "reports.department",
        "reports.export",
        "events.manage",  # their departments' events only (R-33, ADR-043)
    }
)


@dataclass(frozen=True)
class RoleDef:
    system_key: str
    name: str
    description: str
    permissions: frozenset[str]


SYSTEM_ROLES: tuple[RoleDef, ...] = (
    RoleDef(
        "super_admin",
        "Super Admin",
        "Users, roles and settings. No finance or pastoral notes by default.",
        frozenset({"settings.manage", "roles.manage", "audit.view", "members.view"}),
    ),
    RoleDef(
        "bishop",
        "Bishop",
        "Everything, including finance.",
        ALL_KEYS - {"roles.manage", "settings.manage"},
    ),
    RoleDef(
        "secretary",
        "Secretary",
        "Members, imports, visitors, follow-up, messages, events, forms, reports.",
        frozenset(
            {
                "dashboard.church",
                "members.view",
                "members.view_contacts",
                "members.edit",
                "members.import",
                "members.approve_membership",
                "members.export_data",
                "households.manage",
                "departments.manage",
                "attendance.gate",
                "attendance.view_live",
                "attendance.backfill",  # R-50 B, ADR-052
                "visitors.manage",
                "visitors.quick_add",
                "followups.view",
                "followups.manage",
                "messages.send",
                "messages.templates.manage",
                "events.manage",
                "forms.manage",
                "reports.church",
                "reports.department",
                "reports.export",
            }
        ),
    ),
    RoleDef(
        "department_leader",
        "Department Leader",
        "Their department(s) only, including sub-teams.",
        _LEADER,
    ),
    RoleDef(
        "assistant_department_leader",
        "Assistant Department Leader",
        "Same as Department Leader for the departments assigned.",
        _LEADER,
    ),
    RoleDef(
        "gate_usher",
        "Gate Usher",
        "Gate register and quick-add visitors only.",
        frozenset({"attendance.gate", "visitors.quick_add"}),
    ),
    RoleDef(
        "treasurer",
        "Treasurer / Finance Counter",
        "Records and verifies collections. Assigned by the Bishop.",
        frozenset({"finance.record", "finance.verify"}),
    ),
)

LEADER_ROLE_BY_KIND = {"leader": "department_leader", "assistant": "assistant_department_leader"}
