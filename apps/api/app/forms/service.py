"""Forms: field rules, phone matching and the changes a response proposes (ADR-049)."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import func, select

from app.authz.core import can_church
from app.common.time import NAIROBI, utcnow
from app.errors import forbidden, not_found
from app.extensions import db
from app.members.scope import live_member
from app.models import (
    Department,
    DepartmentLeader,
    Form,
    FormAnswer,
    FormField,
    FormResponse,
    Member,
    User,
    normalise_name,
)

GENDER_OPTIONS = ["Male", "Female"]
CONSENT_OPTIONS = ["Yes", "No"]
CONSENT_LABEL = "Can the church send you SMS? You can ask us to stop at any time."
ATTR_LABEL = {
    "full_name": "Full name",
    "phone": "Phone number",
    "location": "Location",
    "gender": "Gender",
    "birth_year": "Year of birth",
    "date_of_birth": "Date of birth",
    "department": "Department interest",
    "consent": "SMS",
}
# Linked fields a general form may use: only for matching and for adding a new member.
GENERAL_MAPS = ("full_name", "phone")
FIXED_OPTIONS = {"gender": GENDER_OPTIONS, "consent": CONSENT_OPTIONS}


def nairobi_today() -> date:
    return utcnow().astimezone(NAIROBI).date()


def is_open(form: Form) -> bool:
    if form.closed_at is not None:
        return False
    return form.closes_on is None or form.closes_on >= nairobi_today()


def require_manage(user: User) -> None:
    """Forms are church-wide: a church-scope ``forms.manage`` is needed."""
    if not can_church(user, "forms.manage"):
        raise forbidden()


def can_review(user: User) -> bool:
    return can_church(user, "forms.manage") and can_church(user, "members.edit")


def require_review(user: User) -> None:
    if not can_review(user):
        raise forbidden("Reviewing answers also needs permission to edit members.")


def get_form(form_id: uuid.UUID) -> Form:
    form = db.session.get(Form, form_id)
    if form is None or form.deleted_at is not None:
        raise not_found("Form not found.")
    return form


def department_names() -> list[str]:
    return list(
        db.session.scalars(
            select(Department.name).where(Department.deleted_at.is_(None)).order_by(Department.name)
        )
    )


def options_for(field: FormField) -> list[str]:
    if field.maps_to in FIXED_OPTIONS:
        return FIXED_OPTIONS[field.maps_to]
    if field.maps_to == "department":
        return department_names()
    return [str(o) for o in field.options or []]


def fields_of(form_id: uuid.UUID, *, include_removed: bool = False) -> list[FormField]:
    stmt = select(FormField).where(FormField.form_id == form_id)
    if not include_removed:
        stmt = stmt.where(FormField.removed_at.is_(None))
    return list(
        db.session.scalars(stmt.order_by(FormField.removed_at.is_not(None), FormField.position))
    )


def answered_field_ids(form_id: uuid.UUID) -> set[uuid.UUID]:
    rows = db.session.scalars(
        select(FormAnswer.field_id)
        .join(FormField, FormField.id == FormAnswer.field_id)
        .where(FormField.form_id == form_id)
        .distinct()
    )
    return set(rows)


def serialise_field(f: FormField, answered: set[uuid.UUID] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(f.id),
        "label": f.label,
        "type": f.type,
        "options": options_for(f),
        "required": f.required,
        "maps_to": f.maps_to,
        "system": f.system,
    }
    if answered is not None:
        out["has_answers"] = f.id in answered
    return out


def counts(form_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
    if not form_ids:
        return {}
    rows = db.session.execute(
        select(
            FormResponse.form_id,
            func.count(),
            func.count().filter(FormResponse.review_status == "pending"),
        )
        .where(FormResponse.form_id.in_(form_ids))
        .group_by(FormResponse.form_id)
    )
    return {fid: (int(total), int(pending)) for fid, total, pending in rows}


def public_url(form: Form, origin: str) -> str:
    return f"{origin.rstrip('/')}/f/{form.public_slug}"


def serialise_form(
    form: Form, origin: str, n: tuple[int, int] = (0, 0), *, full: bool = False
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(form.id),
        "title": form.title,
        "description": form.description,
        "kind": form.kind,
        "slug": form.public_slug,
        "public_url": public_url(form, origin),
        "closes_on": form.closes_on.isoformat() if form.closes_on else None,
        "closed_at": form.closed_at.isoformat() if form.closed_at else None,
        "open": is_open(form),
        "responses": n[0],
        "pending": n[1],
        "created_at": form.created_at.isoformat(),
    }
    if full:
        answered = answered_field_ids(form.id)
        out["fields"] = [serialise_field(f, answered) for f in fields_of(form.id)]
    return out


# --- matching ---


def candidates(phone: str | None) -> list[Member]:
    if not phone:
        return []
    return list(
        db.session.scalars(
            select(Member).where(live_member(), Member.phone == phone).order_by(Member.full_name)
        )
    )


def match(phone: str | None) -> tuple[str, uuid.UUID | None]:
    found = candidates(phone)
    if len(found) == 1:
        return "matched", found[0].id
    return ("several" if found else "none"), None


def phone_field(fields: list[FormField]) -> FormField | None:
    for f in fields:
        if f.maps_to == "phone":
            return f
    return next((f for f in fields if f.type == "phone"), None)


# --- answers and proposed changes ---


def answers_of(response_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[uuid.UUID, str]]:
    out: dict[uuid.UUID, dict[uuid.UUID, str]] = {r: {} for r in response_ids}
    if not response_ids:
        return out
    for a in db.session.scalars(select(FormAnswer).where(FormAnswer.response_id.in_(response_ids))):
        out[a.response_id][a.field_id] = a.value
    return out


def mapped_values(fields: list[FormField], answers: dict[uuid.UUID, str]) -> dict[str, str]:
    """Linked attribute -> the raw answer (live fields only)."""
    return {
        f.maps_to: answers[f.id]
        for f in fields
        if f.maps_to and f.removed_at is None and answers.get(f.id) not in (None, "")
    }


def _same_text(a: str | None, b: str | None) -> bool:
    return normalise_name(a or "") == normalise_name(b or "")


def _consent_now(m: Member) -> str:
    if m.sms_opt_out:
        return "Opted out"
    return {"given": "Agreed", "withdrawn": "Withdrawn"}.get(m.consent_status, "Not asked yet")


def proposed(values: dict[str, str], m: Member) -> list[dict[str, Any]]:
    """Each change the answers would make to ``m``: old -> new (R-47)."""
    out: list[dict[str, Any]] = []

    def add(key: str, old: Any, new: Any) -> None:
        out.append({"key": key, "label": ATTR_LABEL[key], "old": old, "new": new})

    if (v := values.get("full_name")) and not _same_text(v, m.full_name):
        add("full_name", m.full_name, v.strip())
    if (v := values.get("location")) and not _same_text(v, m.location):
        add("location", m.location, v.strip())
    if (v := values.get("gender")) and v.lower() != m.gender:
        add("gender", m.gender.title(), v)
    if (v := values.get("birth_year")) and int(v) != m.birth_year:
        add("birth_year", m.birth_year, int(v))
    if (v := values.get("date_of_birth")) and date.fromisoformat(v) != m.date_of_birth:
        add("date_of_birth", m.date_of_birth.isoformat() if m.date_of_birth else None, v)
    if v := values.get("department"):
        add("department", None, v)
    if v := values.get("consent"):
        agreed = m.consent_status == "given" and not m.sms_opt_out
        if v == "Yes" and not agreed:
            add("consent", _consent_now(m), "Yes, send SMS")
        elif v == "No" and not m.sms_opt_out:
            add("consent", _consent_now(m), "No SMS")
    return out


def apply_change(key: str, value: str, m: Member, user: User, now: datetime) -> None:
    if key == "full_name":
        m.full_name = value.strip()
        m.name_normalised = normalise_name(m.full_name)
    elif key == "location":
        m.location = value.strip()
    elif key == "gender":
        m.gender = value.lower()
    elif key == "birth_year":
        m.birth_year = int(value)
    elif key == "date_of_birth":
        m.date_of_birth = date.fromisoformat(value)
    elif key == "consent":
        set_consent(m, value, user, now)


def set_consent(m: Member, answer: str, user: User, now: datetime) -> None:
    """ADR-021 / R-48: Yes records consent by form; No opts out of SMS."""
    if answer == "Yes":
        m.consent_status = "given"
        m.consent_method = "form"
        m.consent_given_at = now
        m.consent_recorded_by = user.id
        m.sms_opt_out = False
    elif answer == "No":
        m.sms_opt_out = True


def department_leader_users(name: str) -> tuple[Department | None, set[uuid.UUID]]:
    dept = db.session.scalar(
        select(Department).where(Department.deleted_at.is_(None), Department.name == name)
    )
    if dept is None:
        return None, set()
    users = db.session.scalars(
        select(User.id)
        .join(DepartmentLeader, DepartmentLeader.member_id == User.member_id)
        .where(DepartmentLeader.department_id == dept.id, User.is_active.is_(True))
    )
    return dept, set(users)


def member_name(member_id: uuid.UUID | None) -> dict[str, Any] | None:
    if member_id is None:
        return None
    m = db.session.get(Member, member_id)
    return {"id": str(m.id), "full_name": m.full_name} if m else None


def serialise_response(
    r: FormResponse,
    form: Form,
    fields: list[FormField],
    answers: dict[uuid.UUID, str],
    user: User,
    *,
    chosen: uuid.UUID | None = None,
) -> dict[str, Any]:
    values = mapped_values(fields, answers)
    member = db.session.get(Member, r.matched_member_id) if r.matched_member_id else None
    out: dict[str, Any] = {
        "id": str(r.id),
        "form_id": str(form.id),
        "submitted_at": r.submitted_at.isoformat(),
        "answers": [
            {
                "field_id": str(f.id),
                "label": f.label,
                "type": f.type,
                "value": answers.get(f.id),
                "removed": f.removed_at is not None,
            }
            for f in fields
            if f.id in answers
        ],
        "phone": r.phone,
        "match_status": r.match_status,
        "member": {"id": str(member.id), "full_name": member.full_name} if member else None,
        "candidates": [],
        "review_status": r.review_status,
        "reviewed_by": None,
        "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
        "review_note": r.review_note,
        "applied": r.applied,
        "changes": None,
        "suggested": {
            k: values.get(k)
            for k in ("full_name", "location", "gender", "birth_year", "date_of_birth")
        }
        | {"phone": r.phone},
    }
    if r.reviewed_by:
        reviewer = db.session.get(User, r.reviewed_by)
        out["reviewed_by"] = reviewer.display_name if reviewer else None
    pending = r.review_status == "pending"
    if pending and r.match_status == "several":
        out["candidates"] = [
            {"id": str(m.id), "full_name": m.full_name, "location": m.location}
            for m in candidates(r.phone)
        ]
    target = member if r.match_status == "matched" else None
    if chosen and r.match_status == "several":
        target = next((m for m in candidates(r.phone) if m.id == chosen), None)
    if pending and form.kind == "contact_update" and target and target.deleted_at is None:
        out["changes"] = proposed(values, target)
        out["member"] = {"id": str(target.id), "full_name": target.full_name}
    review = pending and can_review(user)
    out["can"] = {
        "approve": review and (form.kind == "general" or r.match_status != "none"),
        "reject": review,
        "convert": review and r.match_status != "matched",
    }
    return out
