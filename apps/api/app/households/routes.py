"""Households (Phase 2). Households cross departments, so ``households.manage`` is checked at
church scope. Audit entries carry ids only (ADR-032)."""

import uuid
from typing import Any, Literal

from flask import Blueprint, Response, make_response, request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import selectinload

from app.audit import service as audit
from app.authz.core import can_church
from app.common.http import current_user, paginate, parse_body, parse_uuid, require
from app.common.time import utcnow
from app.errors import ApiError, conflict, forbidden, not_found
from app.extensions import db
from app.models import Household, HouseholdMember, Member, normalise_name

bp = Blueprint("households", __name__, url_prefix="/api/v1/households")

Relation = Literal["parent", "child", "spouse", "other"]


class MemberLink(BaseModel):
    member_id: uuid.UUID
    relation: Relation


class CreateBody(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    members: list[MemberLink] = Field(default_factory=list)


class RenameBody(BaseModel):
    name: str = Field(min_length=2, max_length=120)


def _guard() -> None:
    if not can_church(current_user(), "households.manage"):
        raise forbidden()


def serialise(h: Household) -> dict[str, Any]:
    rows = sorted(
        (x for x in h.members if x.member.deleted_at is None),
        key=lambda x: (
            ["parent", "spouse", "child", "other"].index(x.relation),
            x.member.full_name,
        ),
    )
    return {
        "id": str(h.id),
        "name": h.name,
        "members": [
            {
                "id": str(x.member_id),
                "full_name": x.member.full_name,
                "category": x.member.category,
                "relation": x.relation,
            }
            for x in rows
        ],
    }


def _get(household_id: str) -> Household:
    h = db.session.get(Household, parse_uuid(household_id))
    if h is None or h.deleted_at is not None:
        raise not_found("Household not found.")
    return h


def _add_member(h: Household, link: MemberLink) -> None:
    member = db.session.get(Member, link.member_id)
    if member is None or member.deleted_at is not None:
        raise ApiError(422, "validation_error", "Member not found.")
    existing = db.session.scalar(
        select(HouseholdMember).where(HouseholdMember.member_id == member.id)
    )
    if existing is not None:
        if existing.household_id == h.id:
            raise conflict(f"{member.full_name} is already in this household.")
        raise conflict(
            f"{member.full_name} already belongs to another household. Remove them there first.",
            household_id=str(existing.household_id),
        )
    db.session.add(HouseholdMember(household_id=h.id, member_id=member.id, relation=link.relation))


@bp.get("")
@require("households.manage")
def list_households() -> dict[str, Any]:
    _guard()
    stmt = (
        select(Household)
        .where(Household.deleted_at.is_(None))
        .options(selectinload(Household.members).selectinload(HouseholdMember.member))
        .order_by(func.lower(Household.name))
    )
    q = (request.args.get("q") or "").strip()
    if q:
        in_house = select(HouseholdMember.household_id).join(
            Member, Member.id == HouseholdMember.member_id
        )
        stmt = stmt.where(
            Household.name.ilike(f"%{q}%")
            | Household.id.in_(
                in_house.where(Member.name_normalised.contains(normalise_name(q), autoescape=True))
            )
        )
    items, meta = paginate(stmt)
    return {"items": [serialise(h) for h in items], **meta}


@bp.post("")
@require("households.manage")
def create() -> tuple[dict[str, Any], int]:
    _guard()
    body = parse_body(CreateBody)
    h = Household(name=" ".join(body.name.split()))
    db.session.add(h)
    db.session.flush()
    for link in body.members:
        _add_member(h, link)
    db.session.flush()
    db.session.refresh(h)
    audit.record(
        "household.created",
        "household",
        h.id,
        after={"member_ids": [str(m.member_id) for m in body.members]},
    )
    db.session.commit()
    return serialise(h), 201


@bp.get("/<household_id>")
@require("households.manage")
def get_one(household_id: str) -> dict[str, Any]:
    _guard()
    return serialise(_get(household_id))


@bp.patch("/<household_id>")
@require("households.manage")
def rename(household_id: str) -> dict[str, Any]:
    _guard()
    h = _get(household_id)
    h.name = " ".join(parse_body(RenameBody).name.split())
    audit.record("household.renamed", "household", h.id)
    db.session.commit()
    return serialise(h)


@bp.delete("/<household_id>")
@require("households.manage")
def remove(household_id: str) -> Response:
    _guard()
    h = _get(household_id)
    h.deleted_at = utcnow()
    db.session.execute(delete(HouseholdMember).where(HouseholdMember.household_id == h.id))
    audit.record("household.deleted", "household", h.id)
    db.session.commit()
    return make_response("", 204)


@bp.post("/<household_id>/members")
@require("households.manage")
def add_member(household_id: str) -> tuple[dict[str, Any], int]:
    _guard()
    h = _get(household_id)
    link = parse_body(MemberLink)
    _add_member(h, link)
    audit.record(
        "household.member_added", "household", h.id, after={"member_id": str(link.member_id)}
    )
    db.session.commit()
    db.session.refresh(h)
    return serialise(h), 201


@bp.delete("/<household_id>/members/<member_id>")
@require("households.manage")
def remove_member(household_id: str, member_id: str) -> dict[str, Any]:
    _guard()
    h = _get(household_id)
    row = db.session.scalar(
        select(HouseholdMember).where(
            HouseholdMember.household_id == h.id,
            HouseholdMember.member_id == parse_uuid(member_id),
        )
    )
    if row is None:
        raise not_found("This person is not in the household.")
    db.session.delete(row)
    audit.record("household.member_removed", "household", h.id, after={"member_id": member_id})
    db.session.commit()
    db.session.refresh(h)
    return serialise(h)
