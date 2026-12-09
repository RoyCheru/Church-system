"""Forms endpoints (Phase 10, PRD 5.15, ADR-049).

Staff routes need church-scope ``forms.manage``; reviewing also needs ``members.edit`` (R-47).
The public routes need no login: rate-limited per IP, with a honeypot, and never reveal whether
a phone number is known.
"""

import hashlib
import io
import re
import secrets
import uuid
from datetime import date
from typing import Any, Literal

import segno
from flask import Blueprint, Response, current_app, request
from openpyxl import Workbook
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.audit import service as audit
from app.authz.core import can_church
from app.common.http import load_current_user, paginate, parse_body, parse_uuid
from app.common.phone import normalise_phone
from app.common.time import NAIROBI, utcnow
from app.config import Settings
from app.errors import ApiError, conflict, forbidden, not_found
from app.extensions import db, limiter
from app.forms import service as fs
from app.members.routes import duplicates_of
from app.models import (
    ChurchSettings,
    Form,
    FormAnswer,
    FormField,
    FormResponse,
    Member,
    normalise_name,
)
from app.models.forms import MAPS_TO
from app.notifications.service import notify
from app.reports.exports import _sheet

bp = Blueprint("forms", __name__, url_prefix="/api/v1")
public_bp = Blueprint("public_forms", __name__, url_prefix="/api/v1/public")

FieldType = Literal["short_text", "phone", "choice", "date", "number", "rating"]
MAX_FIELDS = 30
MAX_TEXT = 300


def _settings() -> Settings:
    settings: Settings = current_app.extensions["settings"]
    return settings


def _origin() -> str:
    return _settings().app_origin


# --- bodies ---


class FieldBody(BaseModel):
    id: uuid.UUID | None = None
    label: str = Field(min_length=1, max_length=200)
    type: FieldType
    options: list[str] = Field(default_factory=list, max_length=20)
    required: bool = False
    maps_to: str | None = None

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Give the question a label.")
        return v

    @field_validator("options")
    @classmethod
    def _options(cls, v: list[str]) -> list[str]:
        out = [o.strip() for o in v if o.strip()]
        if any(len(o) > 80 for o in out):
            raise ValueError("Keep each choice under 80 characters.")
        if len({o.lower() for o in out}) != len(out):
            raise ValueError("Each choice must be different.")
        return out


class FormCreate(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    kind: Literal["general", "contact_update"]
    closes_on: date | None = None


class FormPatch(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    closes_on: date | None = None
    open: bool | None = None
    fields: list[FieldBody] | None = Field(default=None, max_length=MAX_FIELDS)


class ApproveBody(BaseModel):
    apply: list[str] = Field(default_factory=list)
    member_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=300)


class RejectBody(BaseModel):
    note: str | None = Field(default=None, max_length=300)


class ConvertBody(BaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    location: str | None = Field(default=None, max_length=120)
    gender: Literal["male", "female"] | None = None
    age_group: Literal["adult", "child"] = "adult"
    status: Literal["visitor", "member"] = "visitor"
    birth_year: int | None = Field(default=None, ge=1900, le=2100)
    date_of_birth: date | None = None
    confirm_duplicate: bool = False


class PublicAnswers(BaseModel):
    answers: dict[str, str | int | None] = Field(default_factory=dict)
    website: str | None = None  # honeypot: people never see it


# --- builder ---


def _slug(title: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].strip("-") or "form"
    return f"{base}-{secrets.token_hex(3)}"


def _starter_fields(form: Form) -> None:
    if form.kind == "contact_update":
        starters = [
            ("Full name", "short_text", True, "full_name"),
            ("Phone number", "phone", True, "phone"),
            ("Location", "short_text", True, "location"),
        ]
    else:
        starters = [
            ("Full name", "short_text", True, "full_name"),
            ("Phone number", "phone", False, "phone"),
        ]
    for i, (label, kind, required, maps) in enumerate(starters):
        db.session.add(
            FormField(
                form_id=form.id,
                label=label,
                type=kind,
                options=[],
                required=required,
                position=i,
                maps_to=maps,
            )
        )
    if form.kind == "contact_update":
        db.session.add(_consent_field(form.id, len(starters)))


def _consent_field(form_id: uuid.UUID, position: int) -> FormField:
    return FormField(
        form_id=form_id,
        label=fs.CONSENT_LABEL,
        type="choice",
        options=fs.CONSENT_OPTIONS,
        required=True,
        position=position,
        maps_to="consent",
        system=True,
    )


def _check_fields(
    form: Form, wanted: list[FieldBody], existing: dict[uuid.UUID, FormField]
) -> None:
    errors: dict[str, str] = {}
    seen: set[str] = set()
    answered = fs.answered_field_ids(form.id)
    allowed = set(MAPS_TO) - {"consent"} if form.kind == "contact_update" else set(fs.GENERAL_MAPS)
    for i, f in enumerate(wanted):
        key = f"fields.{i}"
        if f.id is not None and f.id not in existing:
            errors[key] = "This question is not on the form."
            continue
        old = existing.get(f.id) if f.id else None
        if old is not None and old.system:
            continue
        if f.maps_to is not None:
            if f.maps_to not in allowed:
                errors[key] = "This question can't be linked to the member record here."
            elif MAPS_TO[f.maps_to] != f.type:
                errors[key] = f"{fs.ATTR_LABEL[f.maps_to]} needs a {MAPS_TO[f.maps_to]} question."
            elif f.maps_to in seen:
                errors[key] = f"{fs.ATTR_LABEL[f.maps_to]} is already linked to another question."
            seen.add(f.maps_to)
        if (
            f.type == "choice"
            and f.maps_to not in ("gender", "department")
            and not 2 <= len(f.options) <= 20
        ):
            errors[key] = "A choice question needs 2 to 20 choices."
        if (
            old is not None
            and old.id in answered
            and (old.type != f.type or old.maps_to != f.maps_to)
        ):
            errors[key] = (
                "People have answered this question, so its type and link can't change. "
                "Remove it and add a new one instead."
            )
    if form.kind == "contact_update" and "phone" not in seen:
        errors["fields"] = "A contact-update form needs a phone number question to find the member."
    if errors:
        raise ApiError(422, "validation_error", "Please check the questions.", {"fields": errors})


def _save_fields(form: Form, wanted: list[FieldBody]) -> None:
    existing = {f.id: f for f in fs.fields_of(form.id)}
    _check_fields(form, wanted, existing)
    answered = fs.answered_field_ids(form.id)
    now = utcnow()
    keep = {f.id for f in wanted if f.id is not None}
    system = [f for f in existing.values() if f.system]
    # 1. Gone: removed if answered (answers stay), otherwise deleted. Links are cleared on the
    #    rest so a link can move between questions without tripping the unique index.
    for f in existing.values():
        if f.system:
            continue
        if f.id not in keep:
            if f.id in answered:
                f.removed_at = now
            else:
                db.session.delete(f)
        elif f.id not in answered:
            f.maps_to = None
    db.session.flush()
    # 2. In the order given; the consent question stays, last.
    position = 0
    for body in wanted:
        old = existing.get(body.id) if body.id else None
        if old is not None and old.system:
            continue
        target = old or FormField(form_id=form.id)
        target.label = body.label
        target.type = body.type
        target.options = body.options if body.type == "choice" and not body.maps_to else []
        target.maps_to = body.maps_to
        target.required = (
            True if body.maps_to == "phone" and form.kind == "contact_update" else (body.required)
        )
        target.position = position
        position += 1
        if old is None:
            db.session.add(target)
    if form.kind == "contact_update":
        if system:
            system[0].position = position
        else:
            db.session.add(_consent_field(form.id, position))
    db.session.flush()


@bp.get("/forms")
def list_forms() -> dict[str, Any]:
    fs.require_manage(load_current_user())
    forms = list(
        db.session.scalars(
            select(Form).where(Form.deleted_at.is_(None)).order_by(Form.created_at.desc())
        )
    )
    n = fs.counts([f.id for f in forms])
    items = [fs.serialise_form(f, _origin(), n.get(f.id, (0, 0))) for f in forms]
    items.sort(key=lambda f: not f["open"])  # open first, newest first within each
    return {"items": items}


@bp.post("/forms")
def create_form() -> tuple[dict[str, Any], int]:
    user = load_current_user()
    fs.require_manage(user)
    body = parse_body(FormCreate)
    form = Form(
        title=body.title.strip(),
        description=(body.description or "").strip() or None,
        kind=body.kind,
        public_slug=_slug(body.title),
        closes_on=body.closes_on,
        created_by=user.id,
    )
    db.session.add(form)
    db.session.flush()
    _starter_fields(form)
    audit.record("form.created", "form", form.id, after={"title": form.title, "kind": form.kind})
    db.session.commit()
    return fs.serialise_form(form, _origin(), full=True), 201


@bp.get("/forms/<form_id>")
def get_form(form_id: str) -> dict[str, Any]:
    fs.require_manage(load_current_user())
    form = fs.get_form(parse_uuid(form_id))
    return fs.serialise_form(form, _origin(), fs.counts([form.id]).get(form.id, (0, 0)), full=True)


@bp.patch("/forms/<form_id>")
def update_form(form_id: str) -> dict[str, Any]:
    fs.require_manage(load_current_user())
    form = fs.get_form(parse_uuid(form_id))
    body = parse_body(FormPatch)
    sent = body.model_fields_set
    if body.title is not None:
        form.title = body.title.strip()
    if "description" in sent:
        form.description = (body.description or "").strip() or None
    if "closes_on" in sent:
        form.closes_on = body.closes_on
    if body.open is not None:
        form.closed_at = None if body.open else form.closed_at or utcnow()
        if body.open and form.closes_on and form.closes_on < fs.nairobi_today():
            form.closes_on = None  # reopening clears a close date already past
    if body.fields is not None:
        _save_fields(form, body.fields)
    audit.record("form.updated", "form", form.id, after={"changed": sorted(sent)})
    db.session.commit()
    return fs.serialise_form(form, _origin(), fs.counts([form.id]).get(form.id, (0, 0)), full=True)


@bp.delete("/forms/<form_id>")
def delete_form(form_id: str) -> Response:
    fs.require_manage(load_current_user())
    form = fs.get_form(parse_uuid(form_id))
    form.deleted_at = utcnow()
    audit.record("form.deleted", "form", form.id, after={"title": form.title})
    db.session.commit()
    return Response(status=204)


@bp.get("/forms/<form_id>/qr.png")
def form_qr(form_id: str) -> Response:
    fs.require_manage(load_current_user())
    form = fs.get_form(parse_uuid(form_id))
    buf = io.BytesIO()
    segno.make(fs.public_url(form, _origin()), error="m").save(buf, kind="png", scale=12, border=2)
    return Response(
        buf.getvalue(),
        mimetype="image/png",
        headers={"Content-Disposition": f'inline; filename="form-{form.public_slug}.png"'},
    )


# --- responses ---


def _response(response_id: str) -> tuple[FormResponse, Form]:
    r = db.session.get(FormResponse, parse_uuid(response_id))
    if r is None:
        raise not_found("Answer not found.")
    form = fs.get_form(r.form_id)
    return r, form


@bp.get("/forms/<form_id>/responses")
def list_responses(form_id: str) -> dict[str, Any]:
    user = load_current_user()
    fs.require_manage(user)
    form = fs.get_form(parse_uuid(form_id))
    stmt = select(FormResponse).where(FormResponse.form_id == form.id)
    status = request.args.get("status")
    if status:
        stmt = stmt.where(FormResponse.review_status == status)
    matched = request.args.get("match")
    if matched:
        stmt = stmt.where(FormResponse.match_status == matched)
    items, meta = paginate(stmt.order_by(FormResponse.submitted_at.desc(), FormResponse.id))
    fields = fs.fields_of(form.id, include_removed=True)
    answers = fs.answers_of([r.id for r in items])
    return {
        "items": [fs.serialise_response(r, form, fields, answers[r.id], user) for r in items],
        **meta,
        "counts": fs.counts([form.id]).get(form.id, (0, 0)),
    }


@bp.get("/form-responses/<response_id>")
def get_response(response_id: str) -> dict[str, Any]:
    user = load_current_user()
    fs.require_manage(user)
    r, form = _response(response_id)
    chosen = parse_uuid(request.args["member_id"]) if request.args.get("member_id") else None
    fields = fs.fields_of(form.id, include_removed=True)
    return fs.serialise_response(r, form, fields, fs.answers_of([r.id])[r.id], user, chosen=chosen)


def _require_pending(r: FormResponse) -> None:
    if r.review_status != "pending":
        raise conflict("This answer has already been reviewed.")


def _done(r: FormResponse, status: str, user_id: uuid.UUID, note: str | None) -> None:
    r.review_status = status
    r.reviewed_by = user_id
    r.reviewed_at = utcnow()
    r.review_note = (note or "").strip() or None


def _tell_leaders(department: str, member: Member) -> None:
    """R-46: nobody is added to a department; its leaders hear about it and decide."""
    dept, users = fs.department_leader_users(department)
    if dept is None or not users:
        return
    notify(
        users,
        "forms.department_interest",
        f"{member.full_name} would like to join {dept.name}",
        "They said so on a church form. Add them to the department if it suits.",
        link=f"/members/{member.id}",
    )


@bp.post("/form-responses/<response_id>/approve")
def approve(response_id: str) -> dict[str, Any]:
    user = load_current_user()
    fs.require_manage(user)
    fs.require_review(user)
    r, form = _response(response_id)
    _require_pending(r)
    body = parse_body(ApproveBody)
    if form.kind == "general":
        _done(r, "reviewed", user.id, body.note)
        audit.record("form_response.reviewed", "form_response", r.id)
        db.session.commit()
        return get_response(response_id)

    if r.match_status == "none":
        raise ApiError(
            422, "not_matched", "No member has this phone number. Add them as a new member instead."
        )
    if r.match_status == "several":
        if body.member_id is None:
            raise ApiError(422, "choose_member", "Several members share this phone. Choose who.")
        member = next((m for m in fs.candidates(r.phone) if m.id == body.member_id), None)
    else:
        member = db.session.get(Member, r.matched_member_id) if r.matched_member_id else None
        if body.member_id is not None and member is not None and body.member_id != member.id:
            raise ApiError(422, "validation_error", "That is not the matched member.")
    if member is None or member.deleted_at is not None or member.anonymised_at is not None:
        raise conflict("That member is no longer on the list.")

    fields = fs.fields_of(form.id, include_removed=True)
    values = fs.mapped_values(fields, fs.answers_of([r.id])[r.id])
    changes = {c["key"]: c for c in fs.proposed(values, member)}
    unknown = [k for k in body.apply if k not in changes]
    if unknown:
        raise ApiError(
            409, "changes_moved", "The member's details changed since you opened this. Reload it."
        )
    now = utcnow()
    before: dict[str, Any] = {}
    after: dict[str, Any] = {}
    for key in body.apply:
        c = changes[key]
        if key == "department":
            _tell_leaders(values["department"], member)
        else:
            fs.apply_change(key, values[key], member, user, now)
        before[key] = c["old"]
        after[key] = c["new"]
    if body.apply:
        audit.record(
            "member.updated",
            "member",
            member.id,
            before=before,
            after={**after, "fields": sorted(after), "source": "form", "response_id": str(r.id)},
        )
    r.matched_member_id = member.id
    r.match_status = "matched"
    r.applied = {"member_id": str(member.id), "changes": [changes[k] for k in body.apply]}
    _done(r, "approved", user.id, body.note)
    audit.record(
        "form_response.approved",
        "form_response",
        r.id,
        after={"member_id": str(member.id), "applied": sorted(body.apply)},
    )
    db.session.commit()
    return get_response(response_id)


@bp.post("/form-responses/<response_id>/reject")
def reject(response_id: str) -> dict[str, Any]:
    user = load_current_user()
    fs.require_manage(user)
    fs.require_review(user)
    r, _form = _response(response_id)
    _require_pending(r)
    body = parse_body(RejectBody)
    _done(r, "rejected", user.id, body.note)
    audit.record("form_response.rejected", "form_response", r.id, after={"note": r.review_note})
    db.session.commit()
    return get_response(response_id)


@bp.post("/form-responses/<response_id>/convert")
def convert(response_id: str) -> tuple[dict[str, Any], int]:
    """AC2: someone not on the list becomes a new member, after the Secretary's review."""
    user = load_current_user()
    fs.require_manage(user)
    fs.require_review(user)
    r, form = _response(response_id)
    _require_pending(r)
    if r.match_status == "matched":
        raise conflict("This person is already a member. Approve their changes instead.")
    body = parse_body(ConvertBody)
    fields = fs.fields_of(form.id, include_removed=True)
    values = fs.mapped_values(fields, fs.answers_of([r.id])[r.id])

    name = (body.full_name or values.get("full_name") or "").strip()
    if len(name) < 2:
        raise ApiError(
            422,
            "validation_error",
            "Enter the person's full name.",
            {"fields": {"full_name": "Required."}},
        )
    phone = normalise_phone(body.phone) if body.phone else r.phone
    if body.phone and phone is None:
        raise ApiError(
            422,
            "validation_error",
            "Enter a Kenyan mobile number.",
            {"fields": {"phone": "Not a Kenyan mobile number."}},
        )
    gender = body.gender or (values["gender"].lower() if values.get("gender") else None)
    if gender is None:
        raise ApiError(
            422, "validation_error", "Choose male or female.", {"fields": {"gender": "Required."}}
        )
    if body.status == "member" and not can_church(user, "members.approve_membership"):
        raise forbidden("Only someone who confirms members can add a full member.")
    if not body.confirm_duplicate:
        dups = duplicates_of(user, name, None)
        if dups:
            raise ApiError(
                409,
                "duplicate_member",
                "Someone with this name is already on the list.",
                {"matches": dups},
            )
    birth_year = body.birth_year or (
        int(values["birth_year"]) if values.get("birth_year") else None
    )
    dob = body.date_of_birth or (
        date.fromisoformat(values["date_of_birth"]) if values.get("date_of_birth") else None
    )
    now = utcnow()
    member = Member(
        full_name=name,
        name_normalised=normalise_name(name),
        phone=phone,
        location=(body.location or values.get("location") or "").strip() or None,
        gender=gender,
        age_group=body.age_group,
        birth_year=birth_year,
        date_of_birth=dob,
        status=body.status,
        first_visit_date=now.astimezone(NAIROBI).date() if body.status == "visitor" else None,
        became_member_at=now if body.status == "member" else None,
        membership_approved_by=user.id if body.status == "member" else None,
        consent_status="pending",
        sms_opt_out=False,
        source="form",
        created_by=user.id,
    )
    if values.get("consent"):
        fs.set_consent(member, values["consent"], user, now)
    db.session.add(member)
    db.session.flush()
    if values.get("department"):
        _tell_leaders(values["department"], member)
    audit.record(
        "member.created",
        "member",
        member.id,
        after={"status": body.status, "source": "form", "response_id": str(r.id)},
    )
    r.matched_member_id = member.id
    r.match_status = "matched"
    r.applied = {"member_id": str(member.id), "created": True}
    _done(r, "converted", user.id, None)
    audit.record(
        "form_response.converted", "form_response", r.id, after={"member_id": str(member.id)}
    )
    db.session.commit()
    return {
        "response": get_response(response_id),
        "member": {"id": str(member.id), "full_name": member.full_name},
    }, 201


@bp.get("/forms/<form_id>/responses.xlsx")
def export_responses(form_id: str) -> Response:
    user = load_current_user()
    fs.require_manage(user)
    form = fs.get_form(parse_uuid(form_id))
    fields = fs.fields_of(form.id, include_removed=True)
    responses = list(
        db.session.scalars(
            select(FormResponse)
            .where(FormResponse.form_id == form.id)
            .order_by(FormResponse.submitted_at)
        )
    )
    answers = fs.answers_of([r.id for r in responses])
    names = {
        m.id: m.full_name
        for m in db.session.scalars(
            select(Member).where(
                Member.id.in_({r.matched_member_id for r in responses if r.matched_member_id})
            )
        )
    }
    header = (
        ["Submitted"]
        + [f.label + (" (removed)" if f.removed_at else "") for f in fields]
        + ["Matched member", "Status"]
    )
    rows: list[list[Any]] = [
        [r.submitted_at.astimezone(NAIROBI).strftime("%Y-%m-%d %H:%M")]
        + [answers[r.id].get(f.id, "") for f in fields]
        + [names.get(r.matched_member_id, "") if r.matched_member_id else "", r.review_status]
        for r in responses
    ]
    wb = Workbook()
    wb.remove(wb.worksheets[0])
    _sheet(wb, "Responses", header, rows)
    buf = io.BytesIO()
    wb.save(buf)
    audit.record("form.responses_exported", "form", form.id, after={"rows": len(rows)})
    db.session.commit()
    safe = re.sub(r"[^A-Za-z0-9]+", "-", form.title).strip("-").lower() or "form"
    return Response(
        buf.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{safe}-responses.xlsx"',
            "Cache-Control": "no-store",
        },
    )


@bp.get("/members/<member_id>/form-responses")
def member_responses(member_id: str) -> dict[str, Any]:
    fs.require_manage(load_current_user())
    mid = parse_uuid(member_id)
    rows = db.session.execute(
        select(FormResponse, Form)
        .join(Form, Form.id == FormResponse.form_id)
        .where(FormResponse.matched_member_id == mid, Form.deleted_at.is_(None))
        .order_by(FormResponse.submitted_at.desc())
        .limit(50)
    )
    return {
        "items": [
            {
                "id": str(r.id),
                "form_id": str(f.id),
                "form_title": f.title,
                "submitted_at": r.submitted_at.isoformat(),
                "review_status": r.review_status,
            }
            for r, f in rows
        ]
    }


# --- public (no login) ---


def _public_form(slug: str) -> Form:
    form = db.session.scalar(
        select(Form).where(Form.public_slug == slug, Form.deleted_at.is_(None))
    )
    if form is None:
        raise not_found("This form doesn't exist. Check the link.")
    return form


def _form_limit() -> str:
    return _settings().form_rate_limit


@public_bp.get("/forms/<slug>")
@limiter.limit("60 per minute")
def public_form(slug: str) -> dict[str, Any]:
    form = _public_form(slug)
    church = db.session.get(ChurchSettings, 1)
    open_ = fs.is_open(form)
    return {
        "title": form.title,
        "description": form.description,
        "church_name": church.name if church else "Church",
        "open": open_,
        "closes_on": form.closes_on.isoformat() if form.closes_on else None,
        "fields": [
            {k: v for k, v in fs.serialise_field(f).items() if k != "maps_to"}
            for f in fs.fields_of(form.id)
        ]
        if open_
        else [],
    }


def _clean(f: FormField, raw: str | int | None) -> str | None:
    """The stored text for one answer, or raise ValueError with a message for the person."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        if f.required:
            raise ValueError("Please answer this question.")
        return None
    text = str(raw).strip()
    if f.type == "short_text":
        if len(text) > MAX_TEXT:
            raise ValueError(f"Please keep it under {MAX_TEXT} characters.")
        if f.maps_to == "full_name" and len(text) < 2:
            raise ValueError("Please write your full name.")
        return text
    if f.type == "phone":
        phone = normalise_phone(text)
        if phone is None:
            raise ValueError("Enter a Kenyan mobile number, e.g. 0712 345 678.")
        return phone
    if f.type == "choice":
        options = fs.options_for(f)
        found = next((o for o in options if o.lower() == text.lower()), None)
        if found is None:
            raise ValueError("Choose one of the options.")
        return found
    if f.type == "date":
        try:
            d = date.fromisoformat(text)
        except ValueError as exc:
            raise ValueError("Enter a date.") from exc
        if f.maps_to == "date_of_birth" and not date(1900, 1, 1) <= d <= fs.nairobi_today():
            raise ValueError("Enter your date of birth.")
        return d.isoformat()
    if not re.fullmatch(r"-?\d{1,9}", text):
        raise ValueError("Enter a whole number.")
    n = int(text)
    if f.type == "rating" and not 1 <= n <= 5:
        raise ValueError("Choose 1 to 5.")
    if f.maps_to == "birth_year" and not 1900 <= n <= fs.nairobi_today().year:
        raise ValueError("Enter the year you were born, e.g. 1985.")
    return str(n)


def _ip_hash() -> str:
    ip = request.remote_addr or "unknown"
    return hashlib.sha256(f"{_settings().secret_key}:{ip}".encode()).hexdigest()


@public_bp.post("/forms/<slug>/responses")
@limiter.limit(_form_limit)
def submit(slug: str) -> tuple[dict[str, Any], int]:
    form = _public_form(slug)
    if not fs.is_open(form):
        raise ApiError(410, "form_closed", "This form is closed. Thank you for your interest.")
    body = parse_body(PublicAnswers)
    if body.website:  # a bot filled the hidden field: say thanks, keep nothing
        return {"ok": True}, 201
    fields = fs.fields_of(form.id)
    errors: dict[str, str] = {}
    clean: dict[uuid.UUID, str] = {}
    for f in fields:
        try:
            value = _clean(f, body.answers.get(str(f.id)))
        except ValueError as exc:
            errors[str(f.id)] = str(exc)
            continue
        if value is not None:
            clean[f.id] = value
    if errors:
        raise ApiError(422, "validation_error", "Please check your answers.", {"fields": errors})
    if not clean:
        raise ApiError(422, "validation_error", "Please answer at least one question.")
    pf = fs.phone_field(fields)
    phone = clean.get(pf.id) if pf else None
    status, member_id = fs.match(phone)
    r = FormResponse(
        form_id=form.id,
        submitted_at=utcnow(),
        phone=phone,
        matched_member_id=member_id,
        match_status=status,
        review_status="pending",
        ip_hash=_ip_hash(),
    )
    db.session.add(r)
    db.session.flush()
    for field_id, value in clean.items():
        db.session.add(FormAnswer(response_id=r.id, field_id=field_id, value=value))
    db.session.commit()
    # Never say whether the phone matched anyone.
    return {"ok": True}, 201
