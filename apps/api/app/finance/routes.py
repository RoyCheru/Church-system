"""Finance endpoints (Phase 9, PRD 5.14). Every one needs a ``finance.*`` permission at church
scope (ADR-048): the Super Admin and department leaders get 403 (AC2)."""

import datetime as dt
import re
import uuid
from datetime import date
from typing import Any, Literal

from flask import Blueprint, Response, request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.audit import service as audit
from app.common.http import current_user, load_current_user, paginate, parse_body, parse_uuid
from app.common.time import NAIROBI, utcnow
from app.errors import ApiError, conflict, forbidden, not_found
from app.extensions import db
from app.finance import service as fs
from app.finance.statement import statement_pdf
from app.models import AuditLog, ChurchSettings, Collection, Member, Service
from app.models.finance import COLLECTION_TYPES
from app.notifications.service import church_holders, notify

bp = Blueprint("finance", __name__, url_prefix="/api/v1")

Type = Literal["tithe", "offering", "thanksgiving", "building_fund", "special_seed"]
MPESA_REF = re.compile(r"^[A-Z0-9]{8,12}$")


def _mpesa(method: str, ref: str | None) -> str | None:
    if method == "cash":
        if ref:
            raise ValueError("Cash has no M-Pesa reference.")
        return None
    ref = (ref or "").strip().upper().replace(" ", "")
    if not MPESA_REF.match(ref):
        raise ValueError("Enter the M-Pesa reference, e.g. SLK4H7Q2TX.")
    return ref


class CollectionBody(BaseModel):
    date: dt.date
    service_id: uuid.UUID | None = None
    type: Type
    amount_cents: int = Field(gt=0, le=100_000_000_00)
    method: Literal["cash", "mpesa"]
    mpesa_ref: str | None = Field(default=None, max_length=20)
    member_id: uuid.UUID | None = None
    verifier_id: uuid.UUID
    note: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _ref(self) -> "CollectionBody":
        self.mpesa_ref = _mpesa(self.method, self.mpesa_ref)
        return self


class CollectionPatch(BaseModel):
    date: dt.date | None = None
    service_id: uuid.UUID | None = None
    type: Type | None = None
    amount_cents: int | None = Field(default=None, gt=0, le=100_000_000_00)
    method: Literal["cash", "mpesa"] | None = None
    mpesa_ref: str | None = Field(default=None, max_length=20)
    member_id: uuid.UUID | None = None
    verifier_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=300)


class RejectBody(BaseModel):
    reason: str = Field(min_length=3, max_length=300)

    @field_validator("reason")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("Say why it is rejected.")
        return v


def _today() -> date:
    return utcnow().astimezone(NAIROBI).date()


def _month_arg() -> date:
    raw = request.args.get("month")
    if not raw:
        return _today().replace(day=1)
    try:
        return date.fromisoformat(f"{raw}-01")
    except ValueError as exc:
        raise ApiError(422, "validation_error", "month is YYYY-MM.") from exc


def _check_refs(service_id: uuid.UUID | None, member_id: uuid.UUID | None, on: date) -> None:
    if service_id is not None:
        svc = db.session.get(Service, service_id)
        if svc is None:
            raise ApiError(
                422,
                "validation_error",
                "Service not found.",
                {"fields": {"service_id": "Not found."}},
            )
        if svc.date != on:
            raise ApiError(
                422,
                "validation_error",
                "That service is on another day.",
                {"fields": {"service_id": "Choose a service on this date."}},
            )
    if member_id is not None:
        m = db.session.get(Member, member_id)
        if m is None or m.deleted_at is not None or m.anonymised_at is not None:
            raise ApiError(
                422,
                "validation_error",
                "Member not found.",
                {"fields": {"member_id": "Not found."}},
            )


def _check_date(on: date) -> None:
    if on > _today():
        raise ApiError(
            422,
            "validation_error",
            "The date can't be in the future.",
            {"fields": {"date": "Too late."}},
        )


def _save(c: Collection) -> None:
    try:
        db.session.flush()
    except IntegrityError as exc:
        db.session.rollback()
        if "uq_collections_mpesa_ref" in str(exc.orig):
            raise ApiError(
                409,
                "duplicate_mpesa_ref",
                "This M-Pesa reference is already recorded.",
                {"fields": {"mpesa_ref": "Already recorded."}},
            ) from exc
        if "two_people" in str(exc.orig):
            raise ApiError(
                422, "same_person", "The verifier must be a different person from the counter."
            ) from exc
        raise


def _ask_to_verify(c: Collection, counter_name: str) -> None:
    notify(
        [c.verified_by],
        "finance.verify",
        f"Please verify {fs.TYPE_LABEL[c.type].lower()} of {fs.kes(c.amount_cents)}",
        f"Counted by {counter_name} on {c.date:%a %-d %b}. Confirm the amount, or reject it.",
        link=f"/finance?collection={c.id}",
    )


def _one(c: Collection) -> dict[str, Any]:
    return fs.serialise_many(current_user(), [c])[0]


# --- reading ------------------------------------------------------------------------------------


@bp.get("/finance/summary")
def summary() -> dict[str, Any]:
    fs.require_church(load_current_user(), "finance.view_totals")
    return fs.summary(_month_arg())


@bp.get("/collections")
def list_collections() -> dict[str, Any]:
    user = load_current_user()
    fs.require_church(user, *fs.FINANCE_ANY)
    start, end = fs.month_range(_month_arg())
    stmt = select(Collection).where(Collection.date >= start, Collection.date < end)
    status = request.args.get("status")
    if status == "mine":  # waiting for me to verify
        stmt = select(Collection).where(
            Collection.status == "pending_verification", Collection.verified_by == user.id
        )
    elif status:
        if status not in ("pending_verification", "verified", "rejected"):
            raise ApiError(422, "validation_error", "Unknown status.")
        stmt = stmt.where(Collection.status == status)
    rows, page = paginate(stmt.order_by(Collection.date.desc(), Collection.created_at.desc()))
    return {"items": fs.serialise_many(user, rows), **page}


@bp.get("/collections/<collection_id>")
def get_collection(collection_id: str) -> dict[str, Any]:
    fs.require_church(load_current_user(), *fs.FINANCE_ANY)
    return _one(fs.get(parse_uuid(collection_id)))


@bp.get("/finance/options")
def options() -> dict[str, Any]:
    user = load_current_user()
    fs.require_church(user, "finance.record")
    raw = request.args.get("date")
    try:
        on = date.fromisoformat(raw) if raw else _today()
    except ValueError as exc:
        raise ApiError(422, "validation_error", "date is YYYY-MM-DD.") from exc
    ids = church_holders("finance.verify") - {user.id}
    names = fs.user_names(ids)
    services = db.session.execute(
        select(Service.id, Service.title, Service.start_time)
        .where(Service.date == on)
        .order_by(Service.start_time)
    ).all()
    return {
        "date": on.isoformat(),
        "verifiers": sorted(
            ({"id": str(i), "name": names.get(i, "User")} for i in ids), key=lambda v: v["name"]
        ),
        "services": [
            {"id": str(sid), "title": title, "time": t.strftime("%H:%M")}
            for sid, title, t in services
        ],
        "types": [{"type": t, "label": fs.TYPE_LABEL[t]} for t in COLLECTION_TYPES],
        "me": {"id": str(user.id), "name": fs.user_names({user.id}).get(user.id)},
    }


@bp.get("/finance/members")
def member_search() -> dict[str, Any]:
    """Names only, for a named gift (the Treasurer has no ``members.view``)."""
    fs.require_church(load_current_user(), "finance.record")
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return {"items": []}
    rows = db.session.execute(
        select(Member.id, Member.full_name)
        .where(
            Member.deleted_at.is_(None),
            Member.anonymised_at.is_(None),
            Member.is_placeholder.is_(False),
            Member.full_name.ilike(f"%{q}%"),
        )
        .order_by(Member.full_name)
        .limit(10)
    )
    return {"items": [{"id": str(i), "name": n} for i, n in rows]}


@bp.get("/finance/audit")
def finance_audit() -> dict[str, Any]:
    fs.require_church(load_current_user(), "finance.view_totals")
    rows, page = paginate(select(AuditLog).where(fs.finance_audit()).order_by(AuditLog.at.desc()))
    names = fs.user_names({a.actor_id for a in rows if a.actor_id})
    return {
        "items": [
            {
                "id": str(a.id),
                "action": a.action,
                "entity": a.entity,
                "entity_id": a.entity_id,
                "actor": names.get(a.actor_id) if a.actor_id else None,
                "before": a.before,
                "after": a.after,
                "at": a.at.isoformat(),
            }
            for a in rows
        ],
        **page,
    }


# --- writing ------------------------------------------------------------------------------------


@bp.post("/collections")
def create_collection() -> tuple[dict[str, Any], int]:
    user = load_current_user()
    fs.require_church(user, "finance.record")
    body = parse_body(CollectionBody)
    _check_date(body.date)
    fs.check_verifier(body.verifier_id, user)
    _check_refs(body.service_id, body.member_id, body.date)
    c = Collection(
        date=body.date,
        service_id=body.service_id,
        type=body.type,
        amount_cents=body.amount_cents,
        method=body.method,
        mpesa_ref=body.mpesa_ref,
        member_id=body.member_id,
        note=(body.note or "").strip() or None,
        counted_by=user.id,
        verified_by=body.verifier_id,
        status="pending_verification",
    )
    db.session.add(c)
    _save(c)
    audit.record("collection.created", "collection", c.id, after=fs.audit_view(c))
    _ask_to_verify(c, fs.user_names({user.id}).get(user.id, "someone"))
    db.session.commit()
    return _one(c), 201


@bp.patch("/collections/<collection_id>")
def update_collection(collection_id: str) -> dict[str, Any]:
    user = load_current_user()
    fs.require_church(user, *fs.FINANCE_ANY)
    c = fs.get(parse_uuid(collection_id))
    if c.status != "pending_verification":
        raise conflict("Verified and rejected entries can't be changed (R-44).")
    if c.counted_by != user.id or not fs.actions(user, c)["edit"]:
        raise forbidden("Only the person who counted it can change it.")
    patch = parse_body(CollectionPatch)
    data = patch.model_dump(exclude_unset=True)
    before = fs.audit_view(c)
    old_verifier = c.verified_by
    if "verifier_id" in data:
        if data["verifier_id"] is None:
            raise ApiError(422, "validation_error", "Choose who verifies.")
        fs.check_verifier(data.pop("verifier_id"), user)
        c.verified_by = patch.verifier_id  # type: ignore[assignment]
    for key in ("date", "type", "amount_cents", "service_id", "member_id"):
        if key in data:
            if key in ("date", "type", "amount_cents") and data[key] is None:
                raise ApiError(422, "validation_error", f"{key} is required.")
            setattr(c, key, data[key])
    if "note" in data:
        c.note = (data["note"] or "").strip() or None
    if "method" in data or "mpesa_ref" in data:
        method = data.get("method") or c.method
        try:
            c.mpesa_ref = _mpesa(
                method, data.get("mpesa_ref", c.mpesa_ref if method == c.method else None)
            )
        except ValueError as exc:
            raise ApiError(
                422, "validation_error", str(exc), {"fields": {"mpesa_ref": str(exc)}}
            ) from exc
        c.method = method
    _check_date(c.date)
    _check_refs(c.service_id, c.member_id, c.date)
    after = fs.audit_view(c)
    if after == before:
        return _one(c)
    _save(c)
    audit.record("collection.updated", "collection", c.id, before=before, after=after)
    _ask_to_verify(c, fs.user_names({user.id}).get(user.id, "someone"))
    if old_verifier != c.verified_by:
        notify(
            [old_verifier],
            "finance.reassigned",
            f"{fs.TYPE_LABEL[c.type]} of {fs.kes(c.amount_cents)} no longer needs you",
            "The counter asked someone else to verify it.",
            link="/finance",
        )
    db.session.commit()
    return _one(c)


@bp.post("/collections/<collection_id>/verify")
def verify(collection_id: str) -> dict[str, Any]:
    user = load_current_user()
    fs.require_church(user, "finance.verify")
    c = db.session.get(Collection, parse_uuid(collection_id), with_for_update=True)
    if c is None:
        raise not_found("Collection not found.")
    if c.status != "pending_verification":
        raise conflict("This entry is not waiting for verification.")
    if user.id == c.counted_by:  # AC1, belt and braces with the CHECK
        raise forbidden("You counted this; someone else must verify it.")
    if user.id != c.verified_by:
        raise forbidden("Only the person named to verify can confirm it (R-43).")
    c.status, c.verified_at = "verified", utcnow()
    audit.record("collection.verified", "collection", c.id, after={"amount_cents": c.amount_cents})
    db.session.commit()
    return _one(c)


@bp.post("/collections/<collection_id>/reject")
def reject(collection_id: str) -> dict[str, Any]:
    user = load_current_user()
    fs.require_church(user, "finance.verify")
    c = db.session.get(Collection, parse_uuid(collection_id), with_for_update=True)
    if c is None:
        raise not_found("Collection not found.")
    if c.status == "rejected":
        raise conflict("Already rejected.")
    if not fs.actions(user, c)["reject"]:
        raise forbidden(
            "Only the named verifier can reject a pending entry; only the Bishop a verified one."
        )
    body = parse_body(RejectBody)
    before = {"status": c.status}
    c.status, c.verified_at = "rejected", None
    c.reject_reason, c.rejected_by, c.rejected_at = body.reason, user.id, utcnow()
    audit.record(
        "collection.rejected",
        "collection",
        c.id,
        before=before,
        after={"status": "rejected", "reason": body.reason},
    )
    notify(
        [c.counted_by],
        "finance.rejected",
        f"{fs.TYPE_LABEL[c.type]} of {fs.kes(c.amount_cents)} was rejected",
        f"“{body.reason}” Record a corrected entry if needed.",
        link=f"/finance?collection={c.id}",
    )
    db.session.commit()
    return _one(c)


# --- one member's giving (AC3: every read is audited) -------------------------------------------


def _giving_member(member_id: str) -> Member:
    fs.require_church(load_current_user(), "finance.view_individual")
    m = db.session.get(Member, parse_uuid(member_id))
    if m is None or m.deleted_at is not None:
        raise not_found("Member not found.")
    return m


def _year_arg() -> int:
    raw = request.args.get("year")
    if not raw:
        return _today().year
    if not raw.isdigit() or not 2000 <= int(raw) <= 2100:
        raise ApiError(422, "validation_error", "year is e.g. 2026.")
    return int(raw)


@bp.get("/members/<member_id>/giving")
def member_giving(member_id: str) -> dict[str, Any]:
    m = _giving_member(member_id)
    year = _year_arg()
    audit.record("giving.viewed", "member", m.id, after={"year": year})
    db.session.commit()
    return fs.giving(m.id, year)


@bp.get("/members/<member_id>/giving/statement.pdf")
def giving_statement(member_id: str) -> Response:
    m = _giving_member(member_id)
    year = _year_arg()
    data = fs.giving(m.id, year)
    church = db.session.get(ChurchSettings, 1)
    body = statement_pdf(m.full_name, data, church.name if church else "Church")
    audit.record("giving.statement_downloaded", "member", m.id, after={"year": year})
    db.session.commit()
    safe = re.sub(r"[^A-Za-z0-9]+", "-", m.full_name).strip("-").lower() or "member"
    return Response(
        body,
        mimetype="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="giving-{safe}-{year}.pdf"',
            "Cache-Control": "no-store",
        },
    )
