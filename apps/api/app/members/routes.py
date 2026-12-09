"""Members: list/search, CRUD, membership, consent, pastoral notes, data export (Phase 2).

Scoping: ``members.view`` decides who is visible (404 otherwise); contacts need
``members.view_contacts``; changes need ``members.edit`` for that member (ADR-010, ADR-012).
Member audit entries list changed field *names*, never personal values (ADR-032).
"""

import json
import re
import uuid
from datetime import date
from typing import Any, Literal

from flask import Blueprint, Response, make_response, request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import Select, and_, case, delete, func, or_, select

from app.audit import service as audit
from app.authz.core import can, can_church, department_subtree
from app.common.http import current_user, paginate, parse_body, parse_uuid, require
from app.common.phone import normalise_phone
from app.common.time import utcnow
from app.errors import ApiError, conflict, forbidden, not_found
from app.extensions import db
from app.followups import engine
from app.members.scope import (
    get_member,
    in_scope,
    live_member,
    member_department_ids,
    members_in_departments,
    require_in_scope,
    scope_clause,
)
from app.members.serialise import (
    ContactPolicy,
    departments_by_member,
    detail,
    summary,
)
from app.models import (
    Department,
    DepartmentLeader,
    DepartmentMember,
    HouseholdMember,
    Member,
    PastoralNote,
    User,
    normalise_name,
)

bp = Blueprint("members", __name__, url_prefix="/api/v1/members")

Gender = Literal["male", "female"]
AgeGroup = Literal["adult", "child"]
Status = Literal["visitor", "member", "inactive"]
CATEGORY_SQL = case(
    (Member.age_group == "child", "child"),
    (Member.gender == "male", "man"),
    else_="woman",
)  # ADR-009: same rule as Member.category
CATEGORY_COND = {
    "child": Member.age_group == "child",
    "man": and_(Member.age_group == "adult", Member.gender == "male"),
    "woman": and_(Member.age_group == "adult", Member.gender == "female"),
}


def _clean_phone(v: str | None) -> str | None:
    if v is None or v.strip() == "":
        return None
    p = normalise_phone(v)
    if p is None:
        raise ValueError("Enter a Kenyan mobile number, e.g. 0712 345 678.")
    return p


def _clean_text(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.split())
    return v or None


class MemberFields(BaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    phone: str | None = None
    location: str | None = Field(default=None, max_length=120)
    gender: Gender | None = None
    age_group: AgeGroup | None = None
    birth_year: int | None = Field(default=None, ge=1900, le=2100)
    date_of_birth: date | None = None
    status: Status | None = None
    first_visit_date: date | None = None
    invited_by_member_id: uuid.UUID | None = None
    guardian_member_id: uuid.UUID | None = None
    department_ids: list[uuid.UUID] | None = None
    sms_opt_out: bool | None = None
    confirm_duplicate: bool = False

    _v_phone = field_validator("phone")(_clean_phone)
    _v_text = field_validator("full_name", "location")(_clean_text)

    @model_validator(mode="after")
    def _dates(self) -> "MemberFields":
        today = utcnow().date()
        if self.date_of_birth is not None:
            if self.date_of_birth > today:
                raise ValueError("Date of birth can't be in the future.")
            self.birth_year = self.date_of_birth.year
        if self.birth_year is not None and self.birth_year > today.year:
            raise ValueError("Year of birth can't be in the future.")
        if self.first_visit_date is not None and self.first_visit_date > today:
            raise ValueError("First visit can't be in the future.")
        return self


class CreateMember(MemberFields):
    consent_status: Literal["pending", "given"] = "pending"
    consent_method: Literal["form", "verbal", "paper", "app"] | None = None

    @model_validator(mode="after")
    def _required(self) -> "CreateMember":
        if not self.full_name or len(self.full_name) < 2:
            raise ValueError("Enter the person's full name.")
        if self.gender is None:
            raise ValueError("Choose male or female.")
        if self.consent_status == "given" and self.consent_method is None:
            raise ValueError("Say how consent was given.")
        return self


class ConsentBody(BaseModel):
    status: Literal["given", "withdrawn"]
    method: Literal["form", "verbal", "paper", "app"] | None = None

    @model_validator(mode="after")
    def _method(self) -> "ConsentBody":
        if self.status == "given" and self.method is None:
            raise ValueError("Say how consent was given.")
        return self


class NoteBody(BaseModel):
    body: str = Field(min_length=1, max_length=5000)

    @field_validator("body")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Write something first.")
        return v


# --- helpers ---


def _phone_digits(q: str) -> str | None:
    digits = re.sub(r"\D", "", q)
    if len(digits) < 3:
        return None
    if digits.startswith("0"):
        digits = digits[1:]
    elif digits.startswith("254"):
        digits = digits[3:]
    return digits or None


def _filtered(user: User, base: Select[Any]) -> Select[Any]:
    args = request.args
    q = (args.get("q") or "").strip()
    if q:
        conds = [
            Member.name_normalised.contains(normalise_name(q), autoescape=True),
            Member.location.ilike(f"%{q}%"),
        ]
        digits = _phone_digits(q)
        if digits and can(user, "members.view_contacts"):
            conds.append(Member.phone.contains(digits, autoescape=True))
        base = base.where(or_(*conds))
    category = args.get("category")
    if category in CATEGORY_COND:
        base = base.where(CATEGORY_COND[category])
    status = args.get("status")
    if status in {"visitor", "member", "inactive"}:
        base = base.where(Member.status == status)
    elif args.get("active_only") == "1":
        base = base.where(Member.status != "inactive")
    dept = args.get("department_id")
    if dept:
        dept_id = parse_uuid(dept)
        base = base.where(members_in_departments(department_subtree({dept_id})))
    location = (args.get("location") or "").strip()
    if location:
        base = base.where(func.lower(Member.location) == location.lower())
    return base


def _counts(user: User) -> dict[str, int]:
    row = db.session.execute(
        select(
            func.count(),
            func.count().filter(CATEGORY_SQL == "man"),
            func.count().filter(CATEGORY_SQL == "woman"),
            func.count().filter(CATEGORY_SQL == "child"),
            func.count().filter(Member.status == "visitor"),
            func.count().filter(Member.status == "inactive"),
        ).where(live_member(), scope_clause(user, "members.view"))
    ).one()
    keys = ("people", "men", "women", "children", "visitors", "inactive")
    return {k: int(v) for k, v in zip(keys, row, strict=True)}


def _check_departments(user: User, before: set[uuid.UUID], after: set[uuid.UUID]) -> None:
    changed = before ^ after
    if not changed:
        return
    found = set(
        db.session.scalars(
            select(Department.id).where(Department.id.in_(changed), Department.deleted_at.is_(None))
        )
    )
    if after - before - found:
        raise ApiError(422, "validation_error", "Unknown department.")
    for dept_id in changed:
        if not can(user, "members.edit", dept_id):
            raise forbidden("You can only change departments you look after.")


def _set_departments(member: Member, wanted: set[uuid.UUID]) -> None:
    current = {
        dm.department_id: dm
        for dm in db.session.scalars(
            select(DepartmentMember).where(
                DepartmentMember.member_id == member.id, DepartmentMember.left_at.is_(None)
            )
        )
    }
    now = utcnow()
    for dept_id, dm in current.items():
        if dept_id not in wanted:
            dm.left_at = now
    for dept_id in wanted - set(current):
        db.session.add(
            DepartmentMember(member_id=member.id, department_id=dept_id, joined_at=now.date())
        )


def _related(member_id: uuid.UUID | None, *, adult: bool, label: str) -> None:
    if member_id is None:
        return
    other = db.session.get(Member, member_id)
    if other is None or other.deleted_at is not None:
        raise ApiError(422, "validation_error", f"{label} not found.")
    if adult and other.age_group != "adult":
        raise ApiError(422, "validation_error", f"{label} must be an adult.")


def duplicates_of(
    user: User, name: str | None, phone: str | None, exclude: uuid.UUID | None = None
) -> list[dict[str, Any]]:
    conds = []
    if name:
        conds.append(Member.name_normalised == normalise_name(name))
    if phone:
        conds.append(Member.phone == phone)
    if not conds:
        return []
    stmt = select(Member).where(live_member(), or_(*conds), scope_clause(user, "members.view"))
    if exclude:
        stmt = stmt.where(Member.id != exclude)
    rows = list(db.session.scalars(stmt.order_by(Member.full_name).limit(5)))
    depts = departments_by_member([m.id for m in rows])
    contacts = ContactPolicy(user)
    return [summary(m, depts.get(m.id, []), contacts) for m in rows]


def _raise_if_duplicate(
    user: User, body: MemberFields, name: str | None, phone: str | None, exclude: uuid.UUID | None
) -> None:
    if body.confirm_duplicate:
        return
    dups = duplicates_of(user, name, phone, exclude)
    if dups:
        raise ApiError(
            409,
            "duplicate_member",
            "Someone with this name or phone number is already on the list.",
            {"matches": dups},
        )


# --- list & read ---


@bp.get("")
@require("members.view")
def list_members() -> dict[str, Any]:
    user = current_user()
    stmt = _filtered(
        user, select(Member).where(live_member(), scope_clause(user, "members.view"))
    ).order_by(Member.name_normalised, Member.id)
    items, meta = paginate(stmt)
    depts = departments_by_member([m.id for m in items])
    contacts = ContactPolicy(user)
    return {
        "items": [summary(m, depts.get(m.id, []), contacts) for m in items],
        **meta,
        "counts": _counts(user),
        "can_add": can(user, "members.edit"),
        "can_search_phone": contacts.any,
    }


@bp.get("/locations")
@require("members.view")
def list_locations() -> dict[str, Any]:
    user = current_user()
    rows = db.session.scalars(
        select(Member.location)
        .where(live_member(), scope_clause(user, "members.view"), Member.location.is_not(None))
        .group_by(Member.location)
        .order_by(func.count().desc(), Member.location)
        .limit(50)
    )
    return {"items": [r for r in rows if r]}


@bp.get("/duplicates")
@require("members.edit")
def find_duplicates() -> dict[str, Any]:
    user = current_user()
    phone = _clean_phone(request.args.get("phone")) if request.args.get("phone") else None
    exclude = parse_uuid(request.args["exclude"]) if request.args.get("exclude") else None
    return {"items": duplicates_of(user, request.args.get("name"), phone, exclude)}


@bp.get("/<member_id>")
@require("members.view")
def get_one(member_id: str) -> dict[str, Any]:
    user = current_user()
    return detail(user, get_member(user, parse_uuid(member_id)))


# --- create / update / delete ---


@bp.post("")
@require("members.edit")
def create() -> tuple[dict[str, Any], int]:
    user = current_user()
    body = parse_body(CreateMember)
    assert body.full_name is not None and body.gender is not None  # noqa: S101 (validated)
    wanted = set(body.department_ids or [])
    _check_departments(user, set(), wanted)
    if not wanted and not can_church(user, "members.edit"):
        raise forbidden("Add the person to one of your departments.")
    status = body.status or "member"
    if status == "member" and not can(user, "members.approve_membership"):
        raise forbidden("Only someone who confirms members can add a full member.")
    age_group = body.age_group or "adult"
    if age_group == "adult" and body.guardian_member_id:
        raise ApiError(422, "validation_error", "Only children have a guardian.")
    _related(body.guardian_member_id, adult=True, label="Guardian")
    _related(body.invited_by_member_id, adult=False, label="Inviter")
    _raise_if_duplicate(user, body, body.full_name, body.phone, None)

    now = utcnow()
    member = Member(
        full_name=body.full_name,
        name_normalised=normalise_name(body.full_name),
        phone=body.phone,
        location=body.location,
        gender=body.gender,
        age_group=age_group,
        birth_year=body.birth_year,
        date_of_birth=body.date_of_birth,
        status=status,
        first_visit_date=body.first_visit_date or (now.date() if status == "visitor" else None),
        invited_by_member_id=body.invited_by_member_id,
        guardian_member_id=body.guardian_member_id,
        sms_opt_out=bool(body.sms_opt_out),
        consent_status=body.consent_status,
        consent_method=body.consent_method if body.consent_status == "given" else None,
        consent_given_at=now if body.consent_status == "given" else None,
        consent_recorded_by=user.id if body.consent_status == "given" else None,
        source="manual",
        created_by=user.id,
    )
    db.session.add(member)
    db.session.flush()
    _set_departments(member, wanted)
    audit.record(
        "member.created",
        "member",
        member.id,
        after={"fields": sorted(body.model_fields_set - {"confirm_duplicate"}), "status": status},
    )
    db.session.commit()
    return detail(user, member), 201


@bp.patch("/<member_id>")
@require("members.edit")
def update(member_id: str) -> dict[str, Any]:
    user = current_user()
    member = get_member(user, parse_uuid(member_id))
    require_in_scope(user, "members.edit", member)
    body = parse_body(MemberFields)
    fields = body.model_fields_set - {"confirm_duplicate"}
    for required in ("full_name", "gender", "age_group", "status"):
        if required in fields and getattr(body, required) is None:
            raise ApiError(422, "validation_error", f"{required} can't be empty.")
    if body.full_name is not None and len(body.full_name) < 2:
        raise ApiError(422, "validation_error", "Enter the person's full name.")

    changed: set[str] = set()

    def setattr_if(name: str, value: Any) -> None:
        if getattr(member, name) != value:
            setattr(member, name, value)
            changed.add(name)

    new_name = body.full_name if "full_name" in fields else member.full_name
    new_phone = body.phone if "phone" in fields else member.phone
    if (new_name != member.full_name) or (new_phone != member.phone):
        _raise_if_duplicate(
            user,
            body,
            new_name if new_name != member.full_name else None,
            new_phone if new_phone != member.phone else None,
            member.id,
        )

    if "status" in fields and body.status != member.status:
        if member.status == "visitor" and body.status == "member":
            require_in_scope(user, "members.approve_membership", member)
            member.became_member_at = utcnow()
            member.membership_approved_by = user.id
        setattr_if("status", body.status)
    if "age_group" in fields:
        setattr_if("age_group", body.age_group)
    if "guardian_member_id" in fields:
        if body.guardian_member_id == member.id:
            raise ApiError(422, "validation_error", "A person can't be their own guardian.")
        _related(body.guardian_member_id, adult=True, label="Guardian")
        setattr_if("guardian_member_id", body.guardian_member_id)
    if member.age_group == "adult" and member.guardian_member_id is not None:
        setattr_if("guardian_member_id", None)
    if "invited_by_member_id" in fields:
        if body.invited_by_member_id == member.id:
            raise ApiError(422, "validation_error", "A person can't invite themselves.")
        _related(body.invited_by_member_id, adult=False, label="Inviter")
        setattr_if("invited_by_member_id", body.invited_by_member_id)
    if "full_name" in fields and body.full_name:
        setattr_if("full_name", body.full_name)
        member.name_normalised = normalise_name(body.full_name)
    for name in ("phone", "location", "gender", "first_visit_date"):
        if name in fields:
            setattr_if(name, getattr(body, name))
    if "date_of_birth" in fields or "birth_year" in fields:
        setattr_if("date_of_birth", body.date_of_birth)
        setattr_if("birth_year", body.birth_year)
    if "sms_opt_out" in fields and body.sms_opt_out is not None:
        setattr_if("sms_opt_out", body.sms_opt_out)
    if "department_ids" in fields and body.department_ids is not None:
        before = {
            d
            for d in db.session.scalars(
                select(DepartmentMember.department_id).where(
                    DepartmentMember.member_id == member.id, DepartmentMember.left_at.is_(None)
                )
            )
        }
        wanted = set(body.department_ids)
        _check_departments(user, before, wanted)
        if before != wanted:
            _set_departments(member, wanted)
            changed.add("departments")

    if changed:
        audit.record("member.updated", "member", member.id, after={"fields": sorted(changed)})
    db.session.commit()
    db.session.refresh(member)
    return detail(user, member)


@bp.delete("/<member_id>")
@require("members.edit")
def soft_delete(member_id: str) -> Response:
    user = current_user()
    member = get_member(user, parse_uuid(member_id))
    require_in_scope(user, "members.edit", member)
    login = db.session.scalar(select(User).where(User.member_id == member.id))
    if login is not None and login.is_active:
        raise conflict("This person has an active login. Deactivate it in Settings first.")
    if db.session.scalar(
        select(DepartmentLeader.id).where(DepartmentLeader.member_id == member.id)
    ):
        raise conflict("This person leads a department. Change the leader first.")
    member.deleted_at = utcnow()
    db.session.execute(delete(HouseholdMember).where(HouseholdMember.member_id == member.id))
    audit.record("member.deleted", "member", member.id)
    db.session.commit()
    return make_response("", 204)


@bp.post("/<member_id>/confirm-membership")
@require("members.approve_membership")
def confirm_membership(member_id: str) -> dict[str, Any]:
    user = current_user()
    member = get_member(user, parse_uuid(member_id))
    require_in_scope(user, "members.approve_membership", member)
    if member.status != "visitor":
        raise conflict("Only a visitor can be confirmed as a member.")
    member.status = "member"
    member.became_member_at = utcnow()
    member.membership_approved_by = user.id
    engine.close_for_member(
        member.id,
        ("membership_suggestion", "visitor_not_returned"),
        "confirmed",
        member.became_member_at,
        user.id,
    )
    audit.record("member.membership_confirmed", "member", member.id)
    db.session.commit()
    return detail(user, member)


@bp.post("/<member_id>/consent")
@require("members.edit")
def record_consent(member_id: str) -> dict[str, Any]:
    user = current_user()
    member = get_member(user, parse_uuid(member_id))
    require_in_scope(user, "members.edit", member)
    body = parse_body(ConsentBody)
    before = member.consent_status
    member.consent_status = body.status
    member.consent_recorded_by = user.id
    if body.status == "given":
        member.consent_method = body.method
        member.consent_given_at = utcnow()
    audit.record(
        "member.consent_recorded",
        "member",
        member.id,
        before={"status": before},
        after={"status": body.status, "method": body.method},
    )
    db.session.commit()
    return detail(user, member)


# --- pastoral notes (sensitive) ---


def _note(n: PastoralNote, user: User) -> dict[str, Any]:
    author = db.session.get(User, n.author_id) if n.author_id else None
    return {
        "id": str(n.id),
        "body": n.body,
        "author": author.display_name if author else "Former user",
        "created_at": n.created_at.isoformat(),
        "updated_at": n.updated_at.isoformat(),
        "can_edit": n.author_id == user.id and can(user, "pastoral_notes.edit"),
    }


@bp.get("/<member_id>/pastoral-notes")
@require("pastoral_notes.view")
def list_notes(member_id: str) -> dict[str, Any]:
    user = current_user()
    member = get_member(user, parse_uuid(member_id))
    require_in_scope(user, "pastoral_notes.view", member)
    notes = db.session.scalars(
        select(PastoralNote)
        .where(PastoralNote.member_id == member.id)
        .order_by(PastoralNote.created_at.desc())
    ).all()
    audit.record("pastoral_notes.read", "member", member.id, after={"count": len(notes)})
    db.session.commit()
    return {"items": [_note(n, user) for n in notes]}


@bp.post("/<member_id>/pastoral-notes")
@require("pastoral_notes.edit")
def add_note(member_id: str) -> tuple[dict[str, Any], int]:
    user = current_user()
    member = get_member(user, parse_uuid(member_id))
    require_in_scope(user, "pastoral_notes.edit", member)
    body = parse_body(NoteBody)
    note = PastoralNote(member_id=member.id, body=body.body, author_id=user.id)
    db.session.add(note)
    db.session.flush()
    audit.record("pastoral_note.created", "member", member.id, after={"note_id": str(note.id)})
    db.session.commit()
    return _note(note, user), 201


@bp.patch("/<member_id>/pastoral-notes/<note_id>")
@require("pastoral_notes.edit")
def edit_note(member_id: str, note_id: str) -> dict[str, Any]:
    user = current_user()
    member = get_member(user, parse_uuid(member_id))
    require_in_scope(user, "pastoral_notes.edit", member)
    note = db.session.get(PastoralNote, parse_uuid(note_id))
    if note is None or note.member_id != member.id:
        raise not_found("Note not found.")
    if note.author_id != user.id:
        raise forbidden("Only the person who wrote a note can change it.")
    note.body = parse_body(NoteBody).body
    audit.record("pastoral_note.updated", "member", member.id, after={"note_id": str(note.id)})
    db.session.commit()
    return _note(note, user)


# --- data-access request ---


@bp.get("/<member_id>/export")
@require("members.export_data")
def export(member_id: str) -> Response:
    """Everything held about one person (Kenya DPA data-access request). Audited."""
    user = current_user()
    member = get_member(user, parse_uuid(member_id))
    require_in_scope(user, "members.export_data", member)
    data = detail(user, member)
    data.pop("can", None)
    contacts_hidden = data.get("phone_hidden")
    if contacts_hidden:
        data["phone"] = member.phone  # the export is the full record by definition
        data["phone_hidden"] = False
    history = db.session.scalars(
        select(DepartmentMember).where(DepartmentMember.member_id == member.id)
    )
    names = {d.id: d.name for d in db.session.scalars(select(Department))}
    data["department_history"] = [
        {
            "department": names.get(dm.department_id),
            "role_in_department": dm.role_in_department,
            "joined_at": dm.joined_at.isoformat() if dm.joined_at else None,
            "left_at": dm.left_at.isoformat() if dm.left_at else None,
        }
        for dm in history
    ]
    login = db.session.scalar(select(User).where(User.member_id == member.id))
    data["login"] = (
        {
            "email": login.email,
            "phone": login.phone,
            "active": login.is_active,
            "last_login_at": login.last_login_at.isoformat() if login.last_login_at else None,
            "roles": sorted({ur.role.name for ur in login.roles}),
        }
        if login
        else None
    )
    included_notes = in_scope(user, "pastoral_notes.view", member, member_department_ids(member.id))
    if included_notes:
        notes = db.session.scalars(
            select(PastoralNote).where(PastoralNote.member_id == member.id)
        ).all()
        data["pastoral_notes"] = [_note(n, user) | {"can_edit": None} for n in notes]
    # ADR-019: giving only when the exporter may see individual giving.
    included_giving = can_church(user, "finance.view_individual")
    if included_giving:
        from app.models import Collection

        gifts = db.session.scalars(
            select(Collection)
            .where(Collection.member_id == member.id, Collection.status == "verified")
            .order_by(Collection.date)
        ).all()
        data["giving"] = [
            {
                "date": c.date.isoformat(),
                "type": c.type,
                "amount_cents": c.amount_cents,
                "method": c.method,
            }
            for c in gifts
        ]
    data["exported_at"] = utcnow().isoformat()
    data["exported_by"] = user.display_name
    audit.record(
        "member.exported",
        "member",
        member.id,
        after={"pastoral_notes_included": included_notes, "giving_included": included_giving},
    )
    db.session.commit()
    resp = make_response(json.dumps(data, indent=2, ensure_ascii=False))
    resp.headers["Content-Type"] = "application/json; charset=utf-8"
    resp.headers["Content-Disposition"] = f'attachment; filename="member-{member.id}.json"'
    resp.headers["Cache-Control"] = "no-store"
    return resp
