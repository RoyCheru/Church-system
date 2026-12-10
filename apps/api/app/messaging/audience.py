"""Who a message goes to (PRD 5.13) and who of them can be messaged (ADR-021, R-42)."""

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import ColumnElement, and_, func, select

from app.authz.core import department_subtree
from app.errors import ApiError
from app.extensions import db
from app.members.scope import members_in_departments
from app.models import Department, Followup, Member

Kind = Literal["everyone", "men", "women", "department", "absentees", "visitors", "custom"]


class Audience(BaseModel):
    kind: Kind
    department_id: uuid.UUID | None = None
    member_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2000)
    #: People the sender unticked: left out of this message only (ADR-054).
    excluded_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2000)

    @model_validator(mode="after")
    def _shape(self) -> "Audience":
        if self.kind == "department" and self.department_id is None:
            raise ValueError("Choose a department.")
        if self.kind == "custom" and not self.member_ids:
            raise ValueError("Choose at least one person.")
        return self


def _live() -> ColumnElement[bool]:
    return and_(
        Member.deleted_at.is_(None),
        Member.anonymised_at.is_(None),
        Member.is_placeholder.is_(False),
    )


def clause(a: Audience) -> ColumnElement[bool]:
    """The people in the audience (before checking phones and opt-outs).

    Children have no phone of their own: only adults, except a custom pick.
    """
    adult = Member.age_group == "adult"
    member = Member.status == "member"
    if a.kind == "everyone":
        return and_(_live(), member, adult)
    if a.kind == "men":
        return and_(_live(), member, adult, Member.gender == "male")
    if a.kind == "women":
        return and_(_live(), member, adult, Member.gender == "female")
    if a.kind == "department":
        tree = department_subtree({a.department_id}) if a.department_id else set()
        if not tree:
            raise ApiError(404, "not_found", "Department not found.")
        return and_(_live(), adult, members_in_departments(tree))
    if a.kind == "absentees":
        absent = select(Followup.member_id).where(
            Followup.status == "open", Followup.kind == "member_absent_sundays"
        )
        return and_(_live(), adult, Member.id.in_(absent))
    if a.kind == "visitors":
        return and_(_live(), adult, Member.status == "visitor")
    return and_(_live(), Member.id.in_(a.member_ids))


def skip_reason(m: Member) -> str | None:
    """Why this person gets no SMS: opted out, consent withdrawn (R-42), or no phone."""
    if m.sms_opt_out:
        return "opted_out"
    if m.consent_status == "withdrawn":
        return "consent_withdrawn"
    if not m.phone:
        return "no_phone"
    return None


def reason_for(m: Member, left_out: frozenset[uuid.UUID] = frozenset()) -> str | None:
    """``skip_reason``, or ``left_out`` for someone reachable the sender unticked (ADR-054)."""
    return skip_reason(m) or ("left_out" if m.id in left_out else None)


def people(a: Audience) -> list[Member]:
    return list(db.session.scalars(select(Member).where(clause(a)).order_by(Member.full_name)))


def label(a: Audience) -> str:
    if a.kind == "department":
        name = db.session.scalar(select(Department.name).where(Department.id == a.department_id))
        return name or "Department"
    if a.kind == "custom":
        n = len(a.member_ids)
        return f"{n} {'person' if n == 1 else 'people'}"
    return {
        "everyone": "Everyone",
        "men": "Men",
        "women": "Women",
        "absentees": "Absentees",
        "visitors": "Visitors",
    }[a.kind]


def chips() -> dict[str, Any]:
    """Audience chips with counts (people in each; the preview shows who can't be reached)."""

    def count(a: Audience) -> int:
        return int(
            db.session.scalar(select(func.count()).select_from(Member).where(clause(a))) or 0
        )

    fixed = [
        {"kind": k, "label": label(Audience(kind=k)), "count": count(Audience(kind=k))}
        for k in ("everyone", "men", "women", "absentees", "visitors")
    ]
    depts = []
    for d in db.session.scalars(
        select(Department).where(Department.deleted_at.is_(None)).order_by(Department.name)
    ):
        a = Audience(kind="department", department_id=d.id)
        depts.append(
            {
                "kind": "department",
                "department_id": str(d.id),
                "parent_id": str(d.parent_id) if d.parent_id else None,
                "label": d.name,
                "count": count(a),
            }
        )
    return {"fixed": fixed, "departments": depts}
