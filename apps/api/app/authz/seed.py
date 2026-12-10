"""Idempotent sync of permissions, system roles and the church settings row."""

from typing import Any

from sqlalchemy import delete, select

from app.authz.catalogue import PERMISSIONS, RESERVED_GRANT_KEYS, SYSTEM_ROLES, is_sensitive
from app.extensions import db
from app.models import ChurchSettings, Permission, Role, RolePermission

DEFAULT_RULES: dict[str, Any] = {
    "visitor_missed_sundays": 2,
    "membership_after_visits": 4,
    "member_absent_sundays": 3,
    "inactive_after_weeks": 8,
    "dept_meetings_missed": 3,
    "register_lock_hours": 48,
    # Phase 10b (R-50): backfill window and who the Absent list includes.
    "backfill_previous_months": 1,
    "absent_visitor_weeks": 8,
    # Phase 7: each automatic rule can be switched off (missing = on).
    "visitor_followup_on": True,
    "membership_suggestion_on": True,
    "member_absence_on": True,
    "inactive_on": True,
    "dept_meetings_on": True,
}
DEFAULT_AUTO_MESSAGES: dict[str, Any] = {
    "welcome_visitor_sms": True,
    "birthday_sms": True,
    "child_birthday_sms": False,
    "we_missed_you_sms": False,
    "event_reminders": True,
    "digest_sms": True,  # R-35: the Monday follow-up summary also by SMS
}
DEFAULT_RETENTION: dict[str, Any] = {
    "_status": "provisional — to confirm with the Bishop (ADR-024)",
    "finance_years": 7,
    "attendance_anonymise_years_after_inactive": 5,
    "visitor_anonymise_months": 12,
    "message_log_months": 12,
    "audit_log_years": 5,
    "register_photo_days": 90,
}


def _pin_reserved_keys() -> None:
    """ADR-030: the grant keys belong to the Bishop role and nowhere else."""
    bishop = db.session.scalar(select(Role).where(Role.system_key == "bishop"))
    stray = delete(RolePermission).where(RolePermission.permission_key.in_(RESERVED_GRANT_KEYS))
    if bishop is not None:
        stray = stray.where(RolePermission.role_id != bishop.id)
    db.session.execute(stray)
    if bishop is not None:
        for key in sorted(RESERVED_GRANT_KEYS - bishop.permission_keys):
            bishop.permissions.append(RolePermission(permission_key=key))


def sync_permissions() -> dict[str, int]:
    created_perms = created_roles = 0
    existing = {p.key: p for p in db.session.scalars(select(Permission))}
    for p in PERMISSIONS:
        row = existing.get(p.key)
        if row is None:
            db.session.add(
                Permission(
                    key=p.key,
                    group=p.group,
                    description=p.description,
                    is_sensitive=is_sensitive(p.key),
                )
            )
            created_perms += 1
        else:
            row.group, row.description = p.group, p.description
            row.is_sensitive = is_sensitive(p.key)
    db.session.flush()

    for r in SYSTEM_ROLES:
        role = db.session.scalar(select(Role).where(Role.system_key == r.system_key))
        if role is not None:
            continue  # never overwrite an existing role: it may have been edited
        role = Role(name=r.name, description=r.description, is_system=True, system_key=r.system_key)
        role.permissions = [RolePermission(permission_key=k) for k in sorted(r.permissions)]
        db.session.add(role)
        created_roles += 1
    db.session.flush()
    _pin_reserved_keys()

    if db.session.get(ChurchSettings, 1) is None:
        db.session.add(
            ChurchSettings(
                id=1,
                name="Banana Hills",
                branch="Main Altar",
                location="Banana Hill, Kiambu",
                sms_sender_id="BHMAINALTAR",
                sms_rate_cents=0,  # bundle rate, set in Settings (R-40)
                service_times=[{"weekday": "sunday", "time": "09:00", "title": "Main service"}],
                rules=DEFAULT_RULES,
                auto_messages=DEFAULT_AUTO_MESSAGES,
                alert_recipients={},
                retention=DEFAULT_RETENTION,
                import_limits={"max_pages_per_batch": 10, "pages_per_day": 50},
            )
        )
    db.session.commit()
    return {"permissions_created": created_perms, "roles_created": created_roles}
