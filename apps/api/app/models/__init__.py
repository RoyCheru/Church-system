"""Model registry: import every model module so Alembic autogenerate sees it."""

from app.models.identity import (
    AuthSession,
    Permission,
    Role,
    RolePermission,
    User,
    UserRole,
    UserRoleDepartment,
)
from app.models.people import Department, DepartmentLeader, Member, normalise_name
from app.models.platform import AuditLog, ChurchSettings, Notification

__all__ = [
    "AuditLog",
    "AuthSession",
    "ChurchSettings",
    "Department",
    "DepartmentLeader",
    "Member",
    "Notification",
    "Permission",
    "Role",
    "RolePermission",
    "User",
    "UserRole",
    "UserRoleDepartment",
    "normalise_name",
]
