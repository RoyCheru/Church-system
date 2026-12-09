"""Delete-on-request: request → Bishop approves → member anonymised in place (ADR-014, ADR-032)."""

import uuid
from typing import Any

from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import delete, or_, select, update

from app.audit import service as audit
from app.auth import sessions
from app.authz.core import can, invalidate_permissions_cache
from app.authz.leadership import remove_leader
from app.bishop.service import ensure_bishop_remains
from app.common.http import current_user, parse_body, parse_uuid, require
from app.common.time import utcnow
from app.errors import ApiError, conflict, forbidden, not_found
from app.extensions import db
from app.followups.engine import close_for_member
from app.members.scope import get_member, in_scope, require_in_scope
from app.models import (
    AuditLog,
    DeletionRequest,
    DepartmentLeader,
    DepartmentMember,
    FormAnswer,
    FormResponse,
    HouseholdMember,
    ImportRow,
    Member,
    MessageRecipient,
    PastoralNote,
    User,
    UserRole,
)
from app.models.followups import FOLLOWUP_KINDS, Followup, FollowupLog
from app.notifications.service import church_holders, notify

bp = Blueprint("deletion", __name__, url_prefix="/api/v1")

REMOVED_NAME = "Removed member"


class RequestBody(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


class DecideBody(BaseModel):
    note: str | None = Field(default=None, max_length=500)


def _user_name(user_id: uuid.UUID | None) -> str | None:
    if user_id is None:
        return None
    u = db.session.get(User, user_id)
    return u.display_name if u else None


def serialise(r: DeletionRequest) -> dict[str, Any]:
    member = db.session.get(Member, r.member_id)
    return {
        "id": str(r.id),
        "member": {"id": str(r.member_id), "full_name": member.full_name if member else None},
        "reason": r.reason,
        "status": r.status,
        "requested_by": _user_name(r.requested_by),
        "decided_by": _user_name(r.decided_by),
        "decided_at": r.decided_at.isoformat() if r.decided_at else None,
        "decision_note": r.decision_note,
        "created_at": r.created_at.isoformat(),
    }


def anonymise(member: Member, actor: User, request_id: uuid.UUID) -> None:
    """ADR-032. One transaction; the caller commits."""
    login = db.session.scalar(select(User).where(User.member_id == member.id))
    if login is not None:
        ensure_bishop_remains([login.id])

    for leader in db.session.scalars(
        select(DepartmentLeader).where(DepartmentLeader.member_id == member.id)
    ).all():
        remove_leader(leader, actor)  # also removes the derived scope

    now = utcnow()
    db.session.execute(
        update(DepartmentMember)
        .where(DepartmentMember.member_id == member.id, DepartmentMember.left_at.is_(None))
        .values(left_at=now)
    )
    db.session.execute(delete(HouseholdMember).where(HouseholdMember.member_id == member.id))
    db.session.execute(delete(PastoralNote).where(PastoralNote.member_id == member.id))
    # The import row that created or matched this person keeps no personal values.
    db.session.execute(
        update(ImportRow)
        .where(
            or_(
                ImportRow.resulting_member_id == member.id,
                ImportRow.duplicate_member_id == member.id,
            )
        )
        .values(
            full_name=None,
            phone_raw=None,
            phone=None,
            location=None,
            gender_raw=None,
            birth_year=None,
            notes=None,
            raw=None,
        )
    )
    # Other people's links to this person.
    db.session.execute(
        update(Member)
        .where(Member.invited_by_member_id == member.id)
        .values(invited_by_member_id=None)
    )
    db.session.execute(
        update(Member).where(Member.guardian_member_id == member.id).values(guardian_member_id=None)
    )
    # Follow-ups: open ones close; what was written about the person goes.
    close_for_member(member.id, FOLLOWUP_KINDS, "dismissed", now, actor.id)
    followup_ids = select(Followup.id).where(Followup.member_id == member.id)
    db.session.execute(
        update(FollowupLog).where(FollowupLog.followup_id.in_(followup_ids)).values(note=None)
    )
    db.session.execute(update(Followup).where(Followup.member_id == member.id).values(detail={}))
    # Messages: their phone and personalised text go; anything not yet handed over is cancelled.
    db.session.execute(
        update(MessageRecipient)
        .where(MessageRecipient.member_id == member.id, MessageRecipient.status == "queued")
        .values(status="cancelled", updated_at=now)
    )
    db.session.execute(
        update(MessageRecipient)
        .where(MessageRecipient.member_id == member.id)
        .values(phone=None, text=None)
    )
    # Form answers: what they wrote goes; the responses stay as unlinked counts (ADR-049).
    their_responses = select(FormResponse.id).where(FormResponse.matched_member_id == member.id)
    db.session.execute(delete(FormAnswer).where(FormAnswer.response_id.in_(their_responses)))
    db.session.execute(
        update(FormResponse)
        .where(FormResponse.matched_member_id == member.id)
        .values(phone=None, ip_hash=None, applied=None, review_note=None, matched_member_id=None)
    )

    member.full_name = REMOVED_NAME
    member.name_normalised = REMOVED_NAME.lower()
    member.phone = None
    member.location = None
    member.date_of_birth = None
    member.birth_year = None
    member.invited_by_member_id = None
    member.guardian_member_id = None
    member.consent_status = "withdrawn"
    member.sms_opt_out = True
    member.anonymised_at = now
    member.deleted_at = member.deleted_at or now

    if login is not None:
        sessions.revoke_all(login.id)
        db.session.execute(delete(UserRole).where(UserRole.user_id == login.id))
        login.is_active = False
        login.email = f"removed-{login.id}@removed.invalid"
        login.phone = None
        login.must_change_password = True
        db.session.execute(
            update(AuditLog)
            .where(
                AuditLog.entity == "user",
                AuditLog.entity_id == str(login.id),
                or_(AuditLog.before.is_not(None), AuditLog.after.is_not(None)),
            )
            .values(before=None, after={"redacted": f"deletion request {request_id}"})
        )
        invalidate_permissions_cache()

    audit.record("member.anonymised", "member", member.id, after={"request_id": str(request_id)})


@bp.post("/members/<member_id>/deletion-requests")
@require("members.edit")
def create_request(member_id: str) -> tuple[dict[str, Any], int]:
    user = current_user()
    member = get_member(user, parse_uuid(member_id))
    require_in_scope(user, "members.edit", member)
    body = parse_body(RequestBody)
    pending = db.session.scalar(
        select(DeletionRequest.id).where(
            DeletionRequest.member_id == member.id, DeletionRequest.status == "pending"
        )
    )
    if pending is not None:
        raise conflict("A deletion request for this person is already waiting for approval.")
    req = DeletionRequest(member_id=member.id, requested_by=user.id, reason=body.reason.strip())
    db.session.add(req)
    db.session.flush()
    audit.record("deletion_request.created", "member", member.id, after={"request_id": str(req.id)})
    notify(
        church_holders("members.approve_deletion") - {user.id},
        "deletion_request",
        "Deletion request needs your decision",
        f"{user.display_name} asked to remove a member's personal data.",
        link=f"/members/{member.id}",
    )
    db.session.commit()
    return serialise(req), 201


@bp.get("/deletion-requests")
@require("members.approve_deletion", "members.edit")
def list_requests() -> dict[str, Any]:
    user = current_user()
    status = request.args.get("status", "pending")
    stmt = select(DeletionRequest).order_by(DeletionRequest.created_at.desc()).limit(100)
    if status in {"pending", "rejected", "completed"}:
        stmt = stmt.where(DeletionRequest.status == status)
    rows = db.session.scalars(stmt).all()
    out = []
    for r in rows:
        member = db.session.get(Member, r.member_id)
        if member is None:
            continue
        if member.anonymised_at is None and not (
            in_scope(user, "members.approve_deletion", member)
            or in_scope(user, "members.edit", member)
        ):
            continue
        out.append(serialise(r))
    return {"items": out, "can_approve": can(user, "members.approve_deletion")}


def _decidable(request_id: str) -> tuple[User, DeletionRequest, Member]:
    user = current_user()
    req = db.session.get(DeletionRequest, parse_uuid(request_id))
    if req is None:
        raise not_found("Request not found.")
    member = db.session.get(Member, req.member_id)
    if member is None:
        raise not_found("Request not found.")
    if not in_scope(user, "members.approve_deletion", member):
        raise forbidden()
    if req.status != "pending":
        raise conflict("This request has already been decided.")
    return user, req, member


@bp.post("/deletion-requests/<request_id>/approve")
@require("members.approve_deletion")
def approve(request_id: str) -> dict[str, Any]:
    user, req, member = _decidable(request_id)
    body = parse_body(DecideBody)
    if member.anonymised_at is not None:
        raise ApiError(409, "conflict", "This person's data has already been removed.")
    anonymise(member, user, req.id)
    req.status, req.decided_by, req.decided_at = "completed", user.id, utcnow()
    req.decision_note = body.note
    req.reason = None  # free text may name the person
    if req.requested_by and req.requested_by != user.id:
        notify(
            [req.requested_by],
            "deletion_request",
            "Deletion request approved",
            "The member's personal data has been removed.",
        )
    db.session.commit()
    return serialise(req)


@bp.post("/deletion-requests/<request_id>/reject")
@require("members.approve_deletion")
def reject(request_id: str) -> dict[str, Any]:
    user, req, member = _decidable(request_id)
    body = parse_body(DecideBody)
    req.status, req.decided_by, req.decided_at = "rejected", user.id, utcnow()
    req.decision_note = body.note
    audit.record(
        "deletion_request.rejected", "member", member.id, after={"request_id": str(req.id)}
    )
    if req.requested_by and req.requested_by != user.id:
        notify(
            [req.requested_by],
            "deletion_request",
            "Deletion request not approved",
            body.note or "The Bishop did not approve the request.",
            link=f"/members/{member.id}",
        )
    db.session.commit()
    return serialise(req)
