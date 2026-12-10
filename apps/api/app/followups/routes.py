"""Follow-ups and the visitors screen (Phase 7, PRD 5.12). Visibility in ``service``."""

import uuid
from typing import Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.audit import service as audit
from app.authz.core import CHURCH, Scope, scope_for
from app.common.http import current_user, paginate, parse_body, parse_uuid, require
from app.common.time import NAIROBI, utcnow
from app.errors import ApiError, conflict, not_found
from app.extensions import db
from app.followups import service as fs
from app.members.scope import get_member
from app.models import Followup, FollowupLog, Member
from app.models.followups import FOLLOWUP_KINDS

bp = Blueprint("followups", __name__, url_prefix="/api/v1")


class LogBody(BaseModel):
    method: Literal["call", "sms", "visit", "whatsapp"]
    outcome: Literal["reached", "no_answer", "will_come", "moved_away", "other"]
    note: str | None = Field(default=None, max_length=500)
    keep_open: bool = False
    # R-50 C: why they missed their most recent Sunday (Sunday follow-ups only).
    absence_reason: Literal["sick", "travel", "work", "family", "no_reason", "other"] | None = None


class DismissBody(BaseModel):
    note: str | None = Field(default=None, max_length=500)


def _uuid_arg(name: str) -> uuid.UUID | None:
    raw = request.args.get(name)
    return parse_uuid(raw) if raw else None


@bp.get("/followups")
@require("followups.view")
def list_followups() -> dict[str, Any]:
    user = current_user()
    status = request.args.get("status", "open")
    if status not in ("open", "closed"):
        raise ApiError(422, "validation_error", "status is open or closed.")
    kind = request.args.get("kind")
    if kind and kind not in FOLLOWUP_KINDS:
        raise ApiError(422, "validation_error", "Unknown follow-up kind.")
    stmt = (
        select(Followup)
        .join(Member, Member.id == Followup.member_id)
        .where(Followup.status == status, fs.visible_clause(user))
    )
    if kind:
        stmt = stmt.where(Followup.kind == kind)
    department = _uuid_arg("department_id")
    if department:
        stmt = stmt.where(Followup.department_id == department)
    order = Followup.opened_at.desc() if status == "open" else Followup.closed_at.desc()
    rows, page = paginate(stmt.order_by(order, Member.full_name))
    return {"items": fs.serialise_many(user, rows), **page}


@bp.get("/followups/summary")
@require("followups.view")
def summary() -> dict[str, Any]:
    user = current_user()
    rows = db.session.execute(
        select(Followup.kind, func.count())
        .join(Member, Member.id == Followup.member_id)
        .where(Followup.status == "open", fs.visible_clause(user))
        .group_by(Followup.kind)
    )
    counts = {k: 0 for k in FOLLOWUP_KINDS}
    for kind, n in rows:
        counts[kind] = n
    return {"open": counts, "total": sum(counts.values())}


@bp.get("/followups/<followup_id>")
@require("followups.view")
def get_one(followup_id: str) -> dict[str, Any]:
    user = current_user()
    f = fs.get_followup(user, parse_uuid(followup_id))
    if f is None:
        raise not_found("Follow-up not found.")
    return fs.serialise_many(user, [f], all_logs=True)[0]


def _managed(followup_id: str) -> Followup:
    user = current_user()
    fid = parse_uuid(followup_id)
    f = fs.get_followup(user, fid, "followups.manage")
    if f is None:
        if fs.get_followup(user, fid) is not None:
            raise ApiError(403, "forbidden", "You can't act on this follow-up.")
        raise not_found("Follow-up not found.")
    return f


@bp.post("/followups/<followup_id>/logs")
@require("followups.manage")
def log_followup(followup_id: str) -> tuple[dict[str, Any], int]:
    user = current_user()
    f = _managed(followup_id)
    body = parse_body(LogBody)
    if f.status != "open":
        raise conflict("This follow-up is already closed.")
    now = utcnow()
    note = (body.note or "").strip() or None
    entry = FollowupLog(
        followup_id=f.id,
        method=body.method,
        outcome=body.outcome,
        note=note,
        by_user=user.id,
        at=now,
    )
    db.session.add(entry)
    if body.absence_reason and f.kind in ("visitor_not_returned", "member_absent_sundays"):
        from app.attendance import absent
        from app.attendance.services import nairobi_today
        from app.models import Member

        member = db.session.get(Member, f.member_id)
        missed = absent.last_missed_service(member, nairobi_today()) if member else None
        if member is not None and missed is not None:
            absent.set_reason(user, missed, member, body.absence_reason, note)
    if not body.keep_open:
        f.status, f.closed_reason, f.closed_at, f.closed_by = "closed", "logged", now, user.id
    audit.record(
        "followup.logged",
        "followup",
        f.id,
        after={"method": body.method, "outcome": body.outcome, "closed": not body.keep_open},
    )
    db.session.commit()
    return fs.serialise_many(user, [f], all_logs=True)[0], 201


@bp.post("/followups/<followup_id>/dismiss")
@require("followups.manage")
def dismiss(followup_id: str) -> dict[str, Any]:
    user = current_user()
    f = _managed(followup_id)
    body = parse_body(DismissBody)
    if f.status != "open":
        raise conflict("This follow-up is already closed.")
    note = (body.note or "").strip() or None
    f.status, f.closed_reason, f.closed_at, f.closed_by = "closed", "dismissed", utcnow(), user.id
    if note:
        f.detail = {**f.detail, "dismiss_note": note}
    audit.record("followup.dismissed", "followup", f.id)
    db.session.commit()
    return fs.serialise_many(user, [f], all_logs=True)[0]


@bp.get("/members/<member_id>/followups")
@require("followups.view")
def member_followups(member_id: str) -> dict[str, Any]:
    user = current_user()
    member = get_member(user, parse_uuid(member_id))
    rows = db.session.scalars(
        select(Followup)
        .join(Member, Member.id == Followup.member_id)
        .where(Followup.member_id == member.id, fs.visible_clause(user))
        .order_by(Followup.opened_at.desc())
        .limit(20)
    ).all()
    return {"items": fs.serialise_many(user, list(rows), all_logs=True)}


def _visitor_scope() -> Scope:
    user = current_user()
    if scope_for(user, "visitors.manage") == CHURCH:
        return CHURCH
    scope = scope_for(user, "followups.view")
    if scope is None:
        raise ApiError(403, "forbidden", "You don't have access to visitors.")
    return scope


@bp.get("/visitors")
@require("visitors.manage", "followups.view")
def list_visitors() -> dict[str, Any]:
    user = current_user()
    filt = request.args.get("filter", "all")
    if filt not in ("need", "attending", "followed", "all"):
        raise ApiError(422, "validation_error", "filter is need, attending, followed or all.")
    now = utcnow()
    return fs.visitors(user, _visitor_scope(), now.astimezone(NAIROBI).date(), now, filt)
