"""Rule thresholds, switches and alert recipients from church settings (PRD 5.12, ADR-023)."""

import uuid
from dataclasses import dataclass
from typing import Any

from app.authz.seed import DEFAULT_RULES
from app.extensions import db
from app.models import ChurchSettings
from app.notifications.service import church_holders

SWITCHES = {
    "visitor_not_returned": "visitor_followup_on",
    "member_absent_sundays": "member_absence_on",
    "dept_meetings_missed": "dept_meetings_on",
    "membership_suggestion": "membership_suggestion_on",
    "inactive": "inactive_on",
}
ALERT_TYPES = ("visitor_not_returned", "member_absent_sundays", "membership_suggestion", "digest")


@dataclass(frozen=True)
class Rules:
    visitor_missed_sundays: int
    membership_after_visits: int
    member_absent_sundays: int
    inactive_after_weeks: int
    dept_meetings_missed: int
    on: dict[str, bool]

    def enabled(self, kind: str) -> bool:
        return self.on.get(kind, True)


def _settings() -> ChurchSettings | None:
    return db.session.get(ChurchSettings, 1)


def rules() -> Rules:
    s = _settings()
    raw: dict[str, Any] = {**DEFAULT_RULES, **dict((s.rules if s else None) or {})}
    return Rules(
        visitor_missed_sundays=int(raw["visitor_missed_sundays"]),
        membership_after_visits=int(raw["membership_after_visits"]),
        member_absent_sundays=int(raw["member_absent_sundays"]),
        inactive_after_weeks=int(raw["inactive_after_weeks"]),
        dept_meetings_missed=int(raw["dept_meetings_missed"]),
        on={kind: bool(raw.get(key, True)) for kind, key in SWITCHES.items()},
    )


def recipients(alert: str) -> set[uuid.UUID]:
    """ADR-023: the chosen users who still hold ``followups.manage`` church-wide; else all holders.

    If every chosen user has lost the permission, the alert falls back to all holders rather
    than going nowhere.
    """
    holders = church_holders("followups.manage")
    s = _settings()
    chosen_raw = ((s.alert_recipients if s else None) or {}).get(alert) or []
    chosen: set[uuid.UUID] = set()
    for value in chosen_raw:
        try:
            chosen.add(uuid.UUID(str(value)))
        except ValueError:
            continue
    picked = chosen & holders
    return picked or holders
