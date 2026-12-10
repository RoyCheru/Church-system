"""Model registry: import every model module so Alembic autogenerate sees it."""

from app.models.attendance import Job, Service, ServiceAbsenceReason, ServiceAttendance
from app.models.events import Event
from app.models.finance import Collection
from app.models.followups import Followup, FollowupLog
from app.models.forms import Form, FormAnswer, FormField, FormResponse
from app.models.identity import (
    AuthSession,
    BishopHandover,
    Permission,
    Role,
    RolePermission,
    User,
    UserRole,
    UserRoleDepartment,
)
from app.models.imports import ImportBatch, ImportPage, ImportRow
from app.models.meetings import Meeting, MeetingAttendance, MeetingGuest, MeetingSchedule
from app.models.messaging import (
    Message,
    MessageRecipient,
    MessageTemplate,
    SmsGatewayState,
)
from app.models.people import (
    DeletionRequest,
    Department,
    DepartmentLeader,
    DepartmentMember,
    Household,
    HouseholdMember,
    Member,
    PastoralNote,
    normalise_name,
)
from app.models.platform import AuditLog, ChurchSettings, Notification

__all__ = [
    "AuditLog",
    "AuthSession",
    "BishopHandover",
    "ChurchSettings",
    "Collection",
    "DeletionRequest",
    "Department",
    "DepartmentLeader",
    "DepartmentMember",
    "Event",
    "Followup",
    "FollowupLog",
    "Form",
    "FormAnswer",
    "FormField",
    "FormResponse",
    "Household",
    "HouseholdMember",
    "ImportBatch",
    "ImportPage",
    "ImportRow",
    "Job",
    "Meeting",
    "MeetingAttendance",
    "MeetingGuest",
    "MeetingSchedule",
    "Member",
    "Message",
    "MessageRecipient",
    "MessageTemplate",
    "Notification",
    "PastoralNote",
    "Permission",
    "Role",
    "RolePermission",
    "Service",
    "ServiceAbsenceReason",
    "ServiceAttendance",
    "SmsGatewayState",
    "User",
    "UserRole",
    "UserRoleDepartment",
    "normalise_name",
]
