"""Monthly reports and the member Attendance tab (PRD 5.10, 5.11).

- The whole church needs ``reports.church`` at church scope. One department needs
  ``reports.church`` or ``reports.department`` for it; a department outside scope is a 404.
- Exports also need ``reports.export`` for the same scope, and are audited (ids and month only).
- A member's attendance is readable by whoever can view the member (``members.view``); its PDF
  also needs ``reports.export`` for that member.
"""

from typing import Any

from flask import Blueprint, Response, request
from sqlalchemy import select

from app.attendance.services import nairobi_today
from app.audit import service as audit
from app.authz.core import CHURCH, can, can_church, scope_for
from app.common.http import current_user, parse_uuid, require
from app.errors import ApiError, forbidden, not_found
from app.extensions import db
from app.members.scope import get_member, in_scope
from app.models import ChurchSettings, Department, User
from app.reports import exports
from app.reports import service as rs

bp = Blueprint("reports", __name__, url_prefix="/api/v1")

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
VIEW = ("reports.church", "reports.department")


def church_name() -> str:
    s = db.session.get(ChurchSettings, 1)
    if s is None:
        return "Banana Hills"
    return f"{s.name} {s.branch}".strip() if s.branch else s.name


def _department(user: User) -> Department | None:
    raw = request.args.get("department_id")
    if not raw:
        if not can_church(user, "reports.church"):
            raise forbidden("You can see reports for your departments only.")
        return None
    d = db.session.get(Department, parse_uuid(raw))
    if d is None or d.deleted_at is not None or not any(can(user, p, d.id) for p in VIEW):
        raise not_found("Department not found.")
    return d


def _can_export(user: User, d: Department | None) -> bool:
    return can_church(user, "reports.export") if d is None else can(user, "reports.export", d.id)


def _report(user: User) -> tuple[dict[str, Any], Department | None]:
    d = _department(user)
    today = nairobi_today()
    month = rs.as_month(request.args.get("month"), today)
    return rs.monthly(month, today, d), d


def _options(user: User) -> list[dict[str, str]]:
    ids: set[Any] = set()
    for perm in VIEW:
        s = scope_for(user, perm)
        if s == CHURCH:
            ids = {None}
            break
        if s:
            ids |= set(s)
    stmt = select(Department).where(Department.deleted_at.is_(None), Department.active.is_(True))
    if ids == {None}:
        stmt = stmt.where(Department.parent_id.is_(None))
    else:
        stmt = stmt.where(Department.id.in_(list(ids)))
    depts = list(db.session.scalars(stmt.order_by(Department.name)))
    have = {d.id for d in depts}
    return [{"id": str(d.id), "name": d.name} for d in depts if d.parent_id not in have]


@bp.get("/reports/options")
@require(*VIEW)
def report_options() -> dict[str, Any]:
    user = current_user()
    return {
        "church": can_church(user, "reports.church"),
        "departments": _options(user),
        "can_export_church": can_church(user, "reports.export"),
    }


@bp.get("/reports/monthly")
@require(*VIEW)
def monthly_report() -> dict[str, Any]:
    user = current_user()
    report, d = _report(user)
    return {**report, "can_export": _can_export(user, d)}


def _download(body: bytes, mime: str, filename: str) -> Response:
    return Response(
        body,
        mimetype=mime,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


def _filename(report: dict[str, Any], ext: str) -> str:
    who = report["department"]["name"] if report["department"] else "whole-church"
    slug = "".join(c if c.isalnum() else "-" for c in who.lower()).strip("-") or "department"
    return f"attendance-{slug}-{report['month'][:7]}.{ext}"


def _export(kind: str) -> Response:
    user = current_user()
    report, d = _report(user)
    if not _can_export(user, d):
        raise forbidden("You do not have permission to export reports.")
    name = church_name()
    body = exports.pdf(report, name) if kind == "pdf" else exports.xlsx(report, name)
    audit.record(
        "report.exported",
        "report",
        None,
        after={
            "format": kind,
            "month": report["month"][:7],
            "department_id": str(d.id) if d else None,
        },
    )
    db.session.commit()
    mime = "application/pdf" if kind == "pdf" else XLSX
    return _download(body, mime, _filename(report, kind))


@bp.get("/reports/monthly.pdf")
@require("reports.export")
def monthly_pdf() -> Response:
    return _export("pdf")


@bp.get("/reports/monthly.xlsx")
@require("reports.export")
def monthly_xlsx() -> Response:
    return _export("xlsx")


@bp.get("/members/<member_id>/attendance")
@require("members.view")
def member_attendance(member_id: str) -> dict[str, Any]:
    user = current_user()
    m = get_member(user, parse_uuid(member_id))
    period = request.args.get("period", "month")
    if period not in rs.PERIODS:
        raise ApiError(422, "validation_error", "period must be month, 3months or year.")
    today = nairobi_today()
    month = rs.as_month(request.args.get("month"), today) if request.args.get("month") else None
    return {
        **rs.member_attendance(m, today, period, month),
        "can_export": in_scope(user, "reports.export", m),
    }


@bp.get("/members/<member_id>/attendance.pdf")
@require("members.view")
def member_attendance_pdf(member_id: str) -> Response:
    user = current_user()
    m = get_member(user, parse_uuid(member_id))
    if not in_scope(user, "reports.export", m):
        raise forbidden("You do not have permission to export reports.")
    data = rs.member_attendance(m, nairobi_today())
    body = exports.member_pdf({"full_name": m.full_name}, data, church_name())
    audit.record("member_attendance.exported", "member", m.id, after={"format": "pdf"})
    db.session.commit()
    return _download(body, "application/pdf", f"attendance-{str(m.id)[:8]}.pdf")
