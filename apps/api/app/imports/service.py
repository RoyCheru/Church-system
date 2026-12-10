"""Import review logic: rows, issues, duplicates, summary, commit and undo (PRD 5.4/5.5).

Nothing is written to ``members`` until ``commit`` (PRD 5.4 AC1). Undo removes only the members a
batch created that nobody has touched since (ADR-033).
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, exists, func, or_, select

from app.common.phone import phone_tail
from app.common.time import NAIROBI, utcnow
from app.errors import ApiError, conflict
from app.extensions import db
from app.imports.normalise import (
    age_group_from_year,
    clean,
    heading_meaning,
    parse_age,
    parse_age_group,
    parse_birth_year,
    parse_gender,
    phone_fields,
    tidy_name,
    tidy_place,
)
from app.imports.sheet import is_heading_row
from app.models import (
    ChurchSettings,
    DeletionRequest,
    Department,
    DepartmentLeader,
    DepartmentMember,
    HouseholdMember,
    ImportBatch,
    ImportPage,
    ImportRow,
    MeetingAttendance,
    Member,
    PastoralNote,
    ServiceAttendance,
    User,
    normalise_name,
)
from app.providers.extraction import Extraction

UNDO_WINDOW = timedelta(hours=24)
LOW_CONFIDENCE = 70
DEFAULT_LIMITS = {"max_pages_per_batch": 10, "max_pages_per_day": 50}
PAGE_ROW_BASE = 1000  # photo rows are numbered page * 1000 + position
MAX_ATTEMPTS = 3


def limits() -> dict[str, int]:
    row = db.session.get(ChurchSettings, 1)
    configured = (row.import_limits if row else None) or {}
    return {k: int(configured.get(k, v)) for k, v in DEFAULT_LIMITS.items()}


def nairobi_today() -> date:
    return utcnow().astimezone(NAIROBI).date()


def pages_read_today() -> int:
    from app.attendance.backfill import photo_reads_today

    start = datetime.combine(nairobi_today(), datetime.min.time(), NAIROBI)
    pages = int(
        db.session.scalar(
            select(func.count()).select_from(ImportPage).where(ImportPage.read_at >= start)
        )
        or 0
    )
    # Register photos read to pre-fill past attendance share the daily limit (ADR-052).
    return pages + photo_reads_today(nairobi_today())


# --- building rows ---


@dataclass
class SheetContext:
    has_age_info: bool


def rows_from_sheet(batch: ImportBatch) -> list[ImportRow]:
    """Rebuild every row from the stored grid and mapping (edits are lost: the UI warns)."""
    grid = batch.grid or []
    mapping = batch.mapping or {}
    start = (batch.header_row + 1) if batch.header_row is not None else 0
    cols: dict[str, int] = {f: int(c) for c, f in mapping.items() if f != "ignore"}
    today = nairobi_today()

    def cell(row: list[str], field: str) -> str | None:
        i = cols.get(field)
        return clean(row[i]) if i is not None and i < len(row) else None

    has_headings = any(is_heading_row(r) for r in grid[start:])
    has_age_info = has_headings or bool({"age_group", "age", "birth_year"} & set(cols))
    heading: str | None = None
    heading_gender: str | None = None
    heading_age: str | None = None
    rows: list[ImportRow] = []

    for index in range(start, len(grid)):
        row = grid[index]
        if not any(row):
            continue
        if (h := is_heading_row(row)) is not None:
            meaning = heading_meaning(h)
            assert meaning is not None  # noqa: S101 - is_heading_row checked it
            heading, (heading_gender, heading_age) = h, meaning
            continue
        name = cell(row, "full_name") or clean(
            " ".join(p for p in (cell(row, "first_name"), cell(row, "last_name")) if p)
        )
        values = [cell(row, f) for f in cols]
        if not any(values):
            continue

        gender_cell, group_cell = cell(row, "gender"), cell(row, "age_group")
        gender = parse_gender(gender_cell) or parse_gender(group_cell) or heading_gender
        age_group = parse_age_group(group_cell)
        if age_group is None and gender_cell and parse_age_group(gender_cell) == "child":
            age_group = "child"  # "Boy" / "Girl" in the gender column
        birth_year = parse_birth_year(cell(row, "birth_year"), today)
        age_from_age, year_from_age = parse_age(cell(row, "age"), today)
        birth_year = birth_year or year_from_age
        age_group = age_group or age_from_age or age_group_from_year(birth_year, today)
        age_group = age_group or heading_age
        guessed: list[str] = []
        if age_group is None:
            age_group = "adult"
            if has_age_info:
                guessed.append("age_group")

        phone_raw, phone = phone_fields(cell(row, "phone"))
        rows.append(
            ImportRow(
                batch_id=batch.id,
                row_no=index + 1,
                raw={"cells": row},
                full_name=tidy_name(name),
                phone_raw=phone_raw,
                phone=phone,
                location=tidy_place(cell(row, "location")),
                gender=gender,
                gender_raw=(gender_cell or group_cell) if gender is None else None,
                age_group=age_group,
                birth_year=birth_year,
                section_heading=heading,
                guessed=guessed,
                decision="import",
            )
        )
    if not has_age_info and rows:
        batch.notes = [
            "There is no age column, so everyone is set as an adult. Mark children by hand."
        ]
    else:
        batch.notes = []
    return rows


def rows_from_page(batch: ImportBatch, page: ImportPage, result: Extraction) -> list[ImportRow]:
    rows: list[ImportRow] = []
    for i, r in enumerate(result.page.rows):
        heading = heading_meaning(r.section_heading)
        gender: str | None = r.gender
        gender_source: str | None = r.gender_source
        age_group: str | None = r.age_group
        age_source: str | None = r.age_group_source
        if gender is None and heading and heading[0]:
            gender, gender_source = heading[0], "heading"
        if age_group is None and heading and heading[1]:
            age_group, age_source = heading[1], "heading"
        guessed = [
            f
            for f, value, source in (
                ("gender", gender, gender_source),
                ("age_group", age_group, age_source),
            )
            if value is not None and source not in ("written", "heading")
        ]
        conf = r.confidence.model_dump()
        phone_raw, phone = phone_fields(r.phone)
        read_fields = ["full_name"] + [
            f for f, v in (("phone", r.phone), ("location", r.location)) if v
        ]
        read_fields += [f for f in ("gender", "age_group") if f not in guessed]
        rows.append(
            ImportRow(
                batch_id=batch.id,
                page_id=page.id,
                row_no=page.page_no * PAGE_ROW_BASE + i + 1,
                raw=r.model_dump(),
                full_name=tidy_name(r.full_name),
                phone_raw=phone_raw,
                phone=phone,
                location=tidy_place(r.location),
                gender=gender,
                age_group=age_group,
                section_heading=clean(r.section_heading),
                notes=clean(r.notes),
                confidence=round(min(conf[f] for f in read_fields) * 100),
                field_confidence={k: round(v * 100) for k, v in conf.items()},
                guessed=guessed,
                decision="import",
            )
        )
    return rows


# --- duplicates ---


def refresh_duplicates(batch: ImportBatch, rows: list[ImportRow]) -> None:
    """Same normalised name or phone as a live member, or as an earlier row in the batch."""
    names = {normalise_name(r.full_name) for r in rows if r.full_name}
    phones = {r.phone for r in rows if r.phone}
    by_name: dict[str, uuid.UUID] = {}
    by_phone: dict[str, uuid.UUID] = {}
    if names or phones:
        conds = []
        if names:
            conds.append(Member.name_normalised.in_(names))
        if phones:
            conds.append(Member.phone.in_(phones))
        for m in db.session.scalars(
            select(Member)
            .where(Member.deleted_at.is_(None), Member.anonymised_at.is_(None), or_(*conds))
            .order_by(Member.created_at)
        ):
            by_name.setdefault(m.name_normalised, m.id)
            if m.phone:
                by_phone.setdefault(m.phone, m.id)

    seen_name: dict[str, int] = {}
    seen_phone: dict[str, int] = {}
    for r in sorted(rows, key=lambda x: x.row_no):
        name = normalise_name(r.full_name) if r.full_name else None
        member = (by_phone.get(r.phone) if r.phone else None) or (
            by_name.get(name) if name else None
        )
        earlier = (seen_phone.get(r.phone) if r.phone else None) or (
            seen_name.get(name) if name else None
        )
        was_duplicate = r.duplicate_member_id is not None or r.duplicate_row_no is not None
        r.duplicate_member_id = member
        r.duplicate_row_no = None if member else earlier
        is_duplicate = r.duplicate_member_id is not None or r.duplicate_row_no is not None
        if is_duplicate and not was_duplicate and r.decision == "import":
            r.decision = "skip"
        elif (not is_duplicate and was_duplicate and r.decision in ("skip", "merge")) or (
            r.decision == "merge" and r.duplicate_member_id is None
        ):
            r.decision = "import"
        if r.decision != "skip":
            if name:
                seen_name.setdefault(name, r.row_no)
            if r.phone:
                seen_phone.setdefault(r.phone, r.row_no)


# --- issues and summary ---


def row_label(batch: ImportBatch, row_no: int) -> str:
    if batch.source == "image":
        return f"page {row_no // PAGE_ROW_BASE}"
    return f"row {row_no}"


def issues(
    batch: ImportBatch, r: ImportRow, members: dict[uuid.UUID, Member]
) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []

    def add(code: str, level: str, message: str) -> None:
        out.append({"code": code, "level": level, "message": message})

    if not r.full_name:
        add("name_missing", "error", "Name missing")
    if r.phone_raw and not r.phone:
        add("phone_unreadable", "error", "Phone number unreadable")
    if r.gender is None:
        if r.gender_raw:
            add(
                "gender_unknown", "error", f'Gender "{r.gender_raw}" not recognised — choose M or F'
            )
        else:
            add("gender_missing", "error", "Gender missing — choose M or F")
    if r.age_group is None:
        add("age_group_missing", "error", "Adult or child?")
    if not r.confirmed:
        if "gender" in r.guessed:
            add("gender_guessed", "warning", "Gender guessed from name — please confirm")
        if "age_group" in r.guessed:
            reason = "no section heading" if batch.source == "image" else "not clear in the sheet"
            add("age_group_guessed", "warning", f"Age group unclear — {reason}")
        if not r.guessed and r.confidence is not None and r.confidence < LOW_CONFIDENCE:
            add("low_confidence", "warning", "Hard to read — please check")
    if r.duplicate_member_id and (m := members.get(r.duplicate_member_id)):
        tail = phone_tail(m.phone, 4)
        add(
            "duplicate",
            "duplicate",
            f"Possible duplicate of {m.full_name}" + (f" (…{tail})" if tail else ""),
        )
    elif r.duplicate_row_no is not None:
        add(
            "duplicate_in_batch",
            "duplicate",
            f"Also listed on {row_label(batch, r.duplicate_row_no)}",
        )
    return out


def needs_review(row_issues: list[dict[str, str]], r: ImportRow) -> bool:
    return r.decision != "skip" and any(i["level"] in ("error", "warning") for i in row_issues)


def category(r: ImportRow) -> str | None:
    if r.age_group == "child":
        return "child"
    if r.age_group == "adult" and r.gender:
        return "man" if r.gender == "male" else "woman"
    return None


def duplicate_members(rows: list[ImportRow]) -> dict[uuid.UUID, Member]:
    ids = {r.duplicate_member_id for r in rows if r.duplicate_member_id}
    if not ids:
        return {}
    return {m.id: m for m in db.session.scalars(select(Member).where(Member.id.in_(ids)))}


def batch_rows(batch: ImportBatch) -> list[ImportRow]:
    return list(
        db.session.scalars(
            select(ImportRow).where(ImportRow.batch_id == batch.id).order_by(ImportRow.row_no)
        )
    )


def summary(
    batch: ImportBatch, rows: list[ImportRow], members: dict[uuid.UUID, Member]
) -> dict[str, Any]:
    cats = [category(r) for r in rows]
    review = 0
    for r in rows:
        if needs_review(issues(batch, r, members), r):
            review += 1
    duplicates = sum(1 for r in rows if r.duplicate_member_id or r.duplicate_row_no is not None)
    pending = sum(1 for p in batch.pages if p.status == "pending")
    failed = sum(1 for p in batch.pages if p.status == "failed")
    will_import = sum(1 for r in rows if r.decision == "import")
    will_merge = sum(1 for r in rows if r.decision == "merge")
    return {
        "rows": len(rows),
        "men": cats.count("man"),
        "women": cats.count("woman"),
        "children": cats.count("child"),
        "need_review": review,
        "duplicates": duplicates,
        "duplicates_skipped": sum(
            1
            for r in rows
            if r.decision == "skip" and (r.duplicate_member_id or r.duplicate_row_no is not None)
        ),
        "will_import": will_import,
        "will_merge": will_merge,
        "will_skip": sum(1 for r in rows if r.decision == "skip"),
        "pages_pending": pending,
        "pages_failed": failed,
        "can_commit": batch.status == "review"
        and review == 0
        and pending == 0
        and (will_import + will_merge) > 0,
    }


# --- commit and undo ---

MERGE_FIELDS = ("phone", "location", "birth_year")


def commit(batch: ImportBatch, user: User) -> dict[str, int]:
    rows = batch_rows(batch)
    members = duplicate_members(rows)
    s = summary(batch, rows, members)
    if batch.status != "review":
        raise conflict("This import has already been saved or cancelled.")
    if not s["can_commit"]:
        raise ApiError(
            409,
            "import_not_ready",
            "Some rows still need review." if s["need_review"] else "There is nothing to import.",
            {"need_review": s["need_review"], "pages_pending": s["pages_pending"]},
        )
    options = batch.options or {}
    status = options.get("status", "member")
    dept_id = uuid.UUID(options["department_id"]) if options.get("department_id") else None
    if dept_id:
        dept = db.session.get(Department, dept_id)
        if dept is None or dept.deleted_at is not None:
            raise conflict("The department chosen for this import no longer exists.")
    now = utcnow()
    created = merged = 0
    for r in rows:
        if r.decision == "import":
            assert r.full_name and r.gender and r.age_group  # noqa: S101 - can_commit checked
            m = Member(
                full_name=r.full_name,
                name_normalised=normalise_name(r.full_name),
                phone=r.phone,
                location=r.location,
                gender=r.gender,
                age_group=r.age_group,
                birth_year=r.birth_year,
                status=status,
                first_visit_date=now.astimezone(NAIROBI).date() if status == "visitor" else None,
                consent_status="pending",
                source="sheet" if batch.source == "sheet" else "image",
                import_batch_id=batch.id,
                created_by=user.id,
            )
            db.session.add(m)
            db.session.flush()
            if dept_id:
                db.session.add(
                    DepartmentMember(member_id=m.id, department_id=dept_id, joined_at=now.date())
                )
            r.resulting_member_id = m.id
            created += 1
        elif r.decision == "merge":
            target = members.get(r.duplicate_member_id) if r.duplicate_member_id else None
            if target is None or target.deleted_at or target.anonymised_at:
                raise conflict(f"{r.full_name}: the existing member can no longer be merged.")
            filled = []
            for field in MERGE_FIELDS:
                if getattr(target, field) is None and getattr(r, field) is not None:
                    setattr(target, field, getattr(r, field))
                    filled.append(field)
            r.merged_fields = filled
            r.resulting_member_id = target.id
            merged += 1
        r.raw = None
    batch.status = "completed"
    batch.committed_at = now
    batch.committed_by = user.id
    batch.grid = None
    batch.counts = {
        "created": created,
        "merged": merged,
        "skipped": sum(1 for r in rows if r.decision == "skip"),
    }
    return batch.counts


def undo_until(batch: ImportBatch) -> datetime | None:
    return batch.committed_at + UNDO_WINDOW if batch.committed_at else None


def can_undo(batch: ImportBatch) -> bool:
    until = undo_until(batch)
    return batch.status == "completed" and until is not None and utcnow() < until


def _touched(m: Member, batch: ImportBatch) -> bool:
    """Anything done to the member since the import keeps them (ADR-033)."""
    if m.deleted_at or m.anonymised_at or m.updated_at != m.created_at:
        return True
    option_dept = (batch.options or {}).get("department_id")
    checks = [
        select(User.id).where(User.member_id == m.id),
        select(DepartmentLeader.id).where(DepartmentLeader.member_id == m.id),
        select(HouseholdMember.id).where(HouseholdMember.member_id == m.id),
        select(PastoralNote.id).where(PastoralNote.member_id == m.id),
        select(DeletionRequest.id).where(DeletionRequest.member_id == m.id),
        # Attendance is never deleted, so anyone already checked in must stay (Phase 4).
        select(ServiceAttendance.id).where(ServiceAttendance.member_id == m.id),
        select(MeetingAttendance.id).where(MeetingAttendance.member_id == m.id),
        select(Member.id).where(
            or_(Member.guardian_member_id == m.id, Member.invited_by_member_id == m.id)
        ),
        select(DepartmentMember.id).where(
            DepartmentMember.member_id == m.id,
            or_(
                DepartmentMember.department_id != uuid.UUID(option_dept)
                if option_dept
                else DepartmentMember.id.is_not(None),
                DepartmentMember.left_at.is_not(None),
            ),
        ),
    ]
    return any(db.session.scalar(select(exists(q))) for q in checks)


def undo(batch: ImportBatch, user: User) -> dict[str, Any]:
    if batch.status != "completed":
        raise conflict("Only a saved import can be undone.")
    if not can_undo(batch):
        raise ApiError(409, "undo_expired", "Imports can only be undone within 24 hours.")
    removed = restored = 0
    kept: list[dict[str, str]] = []
    for r in batch_rows(batch):
        if r.resulting_member_id is None:
            continue
        m = db.session.get(Member, r.resulting_member_id)
        if m is None:
            continue
        if r.decision == "import":
            if _touched(m, batch):
                kept.append({"id": str(m.id), "full_name": m.full_name})
                continue
            db.session.execute(delete(DepartmentMember).where(DepartmentMember.member_id == m.id))
            r.resulting_member_id = None
            db.session.flush()
            db.session.delete(m)
            removed += 1
        elif r.decision == "merge":
            for field in r.merged_fields or []:
                if getattr(m, field) == getattr(r, field):
                    setattr(m, field, None)
            restored += 1
    batch.status = "undone"
    batch.undone_at = utcnow()
    batch.undone_by = user.id
    batch.counts = {**(batch.counts or {}), "removed": removed, "kept": len(kept)}
    return {"removed": removed, "restored": restored, "kept": kept}
