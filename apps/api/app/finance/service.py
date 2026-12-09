"""Collections: the two-person rule, locking, totals and individual giving (ADR-048)."""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import ColumnElement, extract, func, or_, select

from app.authz.core import can_church
from app.errors import ApiError, forbidden, not_found
from app.extensions import db
from app.models import AuditLog, Collection, Member, Service, User
from app.models.finance import COLLECTION_TYPES

TYPE_LABEL = {
    "tithe": "Tithe",
    "offering": "Offering",
    "thanksgiving": "Thanksgiving",
    "building_fund": "Building fund",
    "special_seed": "Special seed",
}
METHOD_LABEL = {"cash": "Cash", "mpesa": "M-Pesa"}
FINANCE_ANY = ("finance.record", "finance.verify", "finance.view_totals")


def finance_audit() -> ColumnElement[bool]:
    """Audit entries about money: hidden from anyone without ``finance.view_totals``."""
    return or_(AuditLog.entity == "collection", AuditLog.action.like("giving.%"))


def require_church(user: User, *perms: str) -> None:
    """Finance is church-scope only (ADR-048): a department-scoped holder is refused."""
    if not any(can_church(user, p) for p in perms):
        raise forbidden()


def get(collection_id: uuid.UUID) -> Collection:
    c = db.session.get(Collection, collection_id)
    if c is None:
        raise not_found("Collection not found.")
    return c


def check_verifier(verifier_id: uuid.UUID, counter: User) -> User:
    """AC1: an active church-scope holder of ``finance.verify`` who is not the counter."""
    if verifier_id == counter.id:
        raise ApiError(
            422,
            "same_person",
            "The verifier must be a different person from the counter.",
            {"fields": {"verifier_id": "Choose someone else to verify."}},
        )
    v = db.session.get(User, verifier_id)
    if v is None or not v.is_active or not can_church(v, "finance.verify"):
        raise ApiError(
            422,
            "validation_error",
            "This person can't verify collections.",
            {"fields": {"verifier_id": "Choose someone who can verify collections."}},
        )
    return v


def user_names(ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = db.session.execute(
        select(User.id, Member.full_name, User.email)
        .join(Member, Member.id == User.member_id, isouter=True)
        .where(User.id.in_(list(ids)))
    )
    return {uid: name or email or "User" for uid, name, email in rows}


def can_see_name(user: User, c: Collection) -> bool:
    """R-45: names on named gifts with view_individual, or for that entry's two people."""
    return can_church(user, "finance.view_individual") or user.id in (c.counted_by, c.verified_by)


def actions(user: User, c: Collection) -> dict[str, bool]:
    pending = c.status == "pending_verification"
    return {
        "verify": pending and user.id == c.verified_by and user.id != c.counted_by,
        "edit": pending and user.id == c.counted_by and can_church(user, "finance.record"),
        "reject": (pending and user.id == c.verified_by)
        or (
            c.status == "verified"
            and user.id != c.counted_by
            and can_church(user, "finance.verify")
            and can_church(user, "finance.view_totals")
        ),
    }


def serialise_many(user: User, rows: list[Collection]) -> list[dict[str, Any]]:
    people = user_names(
        {c.counted_by for c in rows}
        | {c.verified_by for c in rows}
        | {c.rejected_by for c in rows if c.rejected_by}
    )
    member_ids = {c.member_id for c in rows if c.member_id}
    members: dict[uuid.UUID, str] = {}
    if member_ids:
        members = {
            mid: name
            for mid, name in db.session.execute(
                select(Member.id, Member.full_name).where(Member.id.in_(list(member_ids)))
            )
        }
    services: dict[uuid.UUID, str] = {}
    service_ids = {c.service_id for c in rows if c.service_id}
    if service_ids:
        services = {
            sid: title
            for sid, title in db.session.execute(
                select(Service.id, Service.title).where(Service.id.in_(list(service_ids)))
            )
        }
    out = []
    for c in rows:
        named = c.member_id is not None
        show = named and can_see_name(user, c)
        out.append(
            {
                "id": str(c.id),
                "date": c.date.isoformat(),
                "service_id": str(c.service_id) if c.service_id else None,
                "service": services.get(c.service_id) if c.service_id else None,
                "type": c.type,
                "type_label": TYPE_LABEL[c.type],
                "amount_cents": c.amount_cents,
                "method": c.method,
                "mpesa_ref": c.mpesa_ref,
                "named": named,
                "member_id": str(c.member_id) if show else None,
                "member_name": members.get(c.member_id) if show and c.member_id else None,
                "note": c.note,
                "status": c.status,
                "counted_by": {"id": str(c.counted_by), "name": people.get(c.counted_by)},
                "verified_by": {"id": str(c.verified_by), "name": people.get(c.verified_by)},
                "verified_at": c.verified_at.isoformat() if c.verified_at else None,
                "reject_reason": c.reject_reason,
                "rejected_by": people.get(c.rejected_by) if c.rejected_by else None,
                "rejected_at": c.rejected_at.isoformat() if c.rejected_at else None,
                "created_at": c.created_at.isoformat(),
                "can": actions(user, c),
            }
        )
    return out


def audit_view(c: Collection) -> dict[str, Any]:
    """What goes in the audit log (no member name, only the id)."""
    return {
        "date": c.date.isoformat(),
        "service_id": str(c.service_id) if c.service_id else None,
        "type": c.type,
        "amount_cents": c.amount_cents,
        "method": c.method,
        "mpesa_ref": c.mpesa_ref,
        "member_id": str(c.member_id) if c.member_id else None,
        "note": c.note,
        "verified_by": str(c.verified_by),
        "status": c.status,
    }


# --- totals ------------------------------------------------------------------------------------


def month_range(month: date) -> tuple[date, date]:
    start = month.replace(day=1)
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return start, end


def shift(month: date, n: int) -> date:
    k = month.year * 12 + month.month - 1 + n
    return date(k // 12, k % 12 + 1, 1)


def totals_by_type(start: date, end: date, status: str = "verified") -> dict[str, int]:
    out = {t: 0 for t in COLLECTION_TYPES}
    for t, total in db.session.execute(
        select(Collection.type, func.sum(Collection.amount_cents))
        .where(Collection.status == status, Collection.date >= start, Collection.date < end)
        .group_by(Collection.type)
    ):
        out[t] = int(total or 0)
    return out


def change(now_total: int, before: int) -> int | None:
    if before <= 0:
        return None
    return round((now_total - before) * 100 / before)


def summary(month: date) -> dict[str, Any]:
    start, end = month_range(month)
    by_type = totals_by_type(start, end)
    total = sum(by_type.values())
    prev_start, prev_end = month_range(shift(month, -1))
    prev_total = sum(totals_by_type(prev_start, prev_end).values())
    pending = totals_by_type(start, end, "pending_verification")
    trend = []
    for i in range(5, -1, -1):
        m = shift(month, -i)
        s, e = month_range(m)
        trend.append(
            {"month": m.isoformat()[:7], "total_cents": sum(totals_by_type(s, e).values())}
        )
    return {
        "month": start.isoformat()[:7],
        "total_cents": total,
        "by_type": [
            {"type": t, "label": TYPE_LABEL[t], "total_cents": by_type[t]} for t in COLLECTION_TYPES
        ],
        "previous_month": prev_start.isoformat()[:7],
        "previous_total_cents": prev_total,
        "change_percent": change(total, prev_total),
        "pending_cents": sum(pending.values()),
        "pending_count": int(
            db.session.scalar(
                select(func.count())
                .select_from(Collection)
                .where(
                    Collection.status == "pending_verification",
                    Collection.date >= start,
                    Collection.date < end,
                )
            )
            or 0
        ),
        "trend": trend,
    }


# --- one member's giving -----------------------------------------------------------------------


def giving(member_id: uuid.UUID, year: int) -> dict[str, Any]:
    """Verified gifts in a calendar year: by month, by type, and the list."""
    rows = list(
        db.session.scalars(
            select(Collection)
            .where(
                Collection.member_id == member_id,
                Collection.status == "verified",
                extract("year", Collection.date) == year,
            )
            .order_by(Collection.date.desc(), Collection.created_at.desc())
        )
    )
    months = [0] * 12
    by_type = {t: 0 for t in COLLECTION_TYPES}
    for c in rows:
        months[c.date.month - 1] += c.amount_cents
        by_type[c.type] += c.amount_cents
    years = sorted(
        {
            int(y)
            for y in db.session.scalars(
                select(extract("year", Collection.date))
                .where(Collection.member_id == member_id, Collection.status == "verified")
                .distinct()
            )
        }
        | {year},
        reverse=True,
    )
    return {
        "year": year,
        "years": years,
        "total_cents": sum(months),
        "months": [
            {"month": f"{year}-{i + 1:02d}", "total_cents": v} for i, v in enumerate(months)
        ],
        "by_type": [
            {"type": t, "label": TYPE_LABEL[t], "total_cents": by_type[t]}
            for t in COLLECTION_TYPES
            if by_type[t]
        ],
        "gifts": [
            {
                "id": str(c.id),
                "date": c.date.isoformat(),
                "type": c.type,
                "type_label": TYPE_LABEL[c.type],
                "amount_cents": c.amount_cents,
                "method": c.method,
            }
            for c in rows
        ],
    }


def kes(cents: int) -> str:
    value = cents / 100
    return f"KES {value:,.0f}" if cents % 100 == 0 else f"KES {value:,.2f}"
