"""/api/v1/imports: sheet and register-photo imports with a review step (Phase 3).

Every route needs ``members.import`` at church scope.
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from app.audit import service as audit
from app.authz.core import can, can_church
from app.common.http import current_user, paginate, parse_body, parse_uuid, require
from app.common.time import utcnow
from app.errors import ApiError, conflict, forbidden, not_found
from app.extensions import db
from app.imports import service
from app.imports.images import PhotoError, prepare
from app.imports.normalise import phone_fields, tidy_name, tidy_place
from app.imports.sheet import FIELD_LABELS, FIELDS, SheetError, detect, read_grid
from app.models import Department, ImportBatch, ImportPage, ImportRow, User
from app.providers import extraction, storage
from app.providers.extraction import ExtractionFailed

bp = Blueprint("imports", __name__, url_prefix="/api/v1/imports")


def _importer() -> User:
    user = current_user()
    if not can_church(user, "members.import"):
        raise forbidden("Imports need church-wide import permission.")
    return user


def _batch(batch_id: str, *, lock: bool = False) -> ImportBatch:
    stmt = select(ImportBatch).where(ImportBatch.id == parse_uuid(batch_id))
    if lock:
        stmt = stmt.with_for_update()
    batch = db.session.scalar(stmt)
    if batch is None:
        raise not_found("Import not found.")
    return batch


def _options(user: User) -> dict[str, Any]:
    status = request.form.get("status") or "member"
    if status not in ("member", "visitor"):
        raise ApiError(422, "validation_error", "Status must be member or visitor.")
    if status == "member" and not can(user, "members.approve_membership"):
        raise forbidden("Only someone who confirms members can import full members.")
    dept_id = request.form.get("department_id") or None
    if dept_id:
        dept = db.session.get(Department, parse_uuid(dept_id))
        if dept is None or dept.deleted_at is not None:
            raise ApiError(422, "validation_error", "That department doesn't exist.")
        dept_id = str(dept.id)
    return {"status": status, "department_id": dept_id}


def _user_name(user_id: uuid.UUID | None) -> str | None:
    u = db.session.get(User, user_id) if user_id else None
    return u.display_name if u else None


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _batch_info(b: ImportBatch) -> dict[str, Any]:
    dept_id = (b.options or {}).get("department_id")
    dept = db.session.get(Department, uuid.UUID(dept_id)) if dept_id else None
    return {
        "id": str(b.id),
        "source": b.source,
        "status": b.status,
        "filename": b.filename,
        "uploaded_by": _user_name(b.uploaded_by),
        "created_at": b.created_at.isoformat(),
        "options": {
            "status": (b.options or {}).get("status", "member"),
            "department": {"id": str(dept.id), "name": dept.name} if dept else None,
        },
        "notes": b.notes or [],
        "counts": b.counts or {},
        "page_count": len(b.pages),
        "committed_at": _iso(b.committed_at),
        "committed_by": _user_name(b.committed_by),
        "undone_at": _iso(b.undone_at),
        "undo_until": _iso(service.undo_until(b)),
        "can_undo": service.can_undo(b),
    }


def _row(b: ImportBatch, r: ImportRow, members: dict[uuid.UUID, Any]) -> dict[str, Any]:
    row_issues = service.issues(b, r, members)
    dup = members.get(r.duplicate_member_id) if r.duplicate_member_id else None
    return {
        "id": str(r.id),
        "row_no": r.row_no,
        "page": r.row_no // service.PAGE_ROW_BASE if b.source == "image" else None,
        "full_name": r.full_name,
        "phone": r.phone,
        "phone_raw": r.phone_raw,
        "location": r.location,
        "gender": r.gender,
        "gender_raw": r.gender_raw,
        "age_group": r.age_group,
        "birth_year": r.birth_year,
        "category": service.category(r),
        "section_heading": r.section_heading,
        "notes": r.notes,
        "confidence": r.confidence,
        "guessed": r.guessed,
        "confirmed": r.confirmed,
        "issues": row_issues,
        "needs_review": service.needs_review(row_issues, r),
        "duplicate": (
            {
                "member": {"id": str(dup.id), "full_name": dup.full_name} if dup else None,
                "row_no": r.duplicate_row_no,
            }
            if dup or r.duplicate_row_no is not None
            else None
        ),
        "decision": r.decision,
        "resulting_member_id": str(r.resulting_member_id) if r.resulting_member_id else None,
    }


def _page(p: ImportPage) -> dict[str, Any]:
    s = storage()
    return {
        "page_no": p.page_no,
        "status": p.status,
        "error": p.error,
        "headings": p.headings or [],
        "attempts": p.attempts,
        "can_retry": p.status == "failed" and p.attempts < service.MAX_ATTEMPTS,
        "thumb_url": s.signed_url(p.thumb_key),
        "image_url": s.signed_url(p.image_key),
    }


def view(b: ImportBatch) -> dict[str, Any]:
    rows = service.batch_rows(b)
    members = service.duplicate_members(rows)
    out: dict[str, Any] = {
        "batch": _batch_info(b),
        "pages": [_page(p) for p in b.pages],
        "rows": [_row(b, r, members) for r in rows],
        "summary": service.summary(b, rows, members),
        "limits": service.limits(),
    }
    if b.source == "sheet" and b.grid is not None:
        header = b.grid[b.header_row] if b.header_row is not None else None
        width = max((len(r) for r in b.grid), default=0)
        samples = [r for r in b.grid[(b.header_row or -1) + 1 :] if any(r)][:3]
        out["mapping"] = {
            "header_row": b.header_row,
            "columns": [
                {
                    "index": i,
                    "header": header[i] if header and i < len(header) else None,
                    "field": (b.mapping or {}).get(str(i), "ignore"),
                    "samples": [r[i] for r in samples if i < len(r) and r[i]],
                }
                for i in range(width)
            ],
            "fields": [{"key": f, "label": FIELD_LABELS[f]} for f in FIELDS],
        }
    return out


# --- history ---


@bp.get("")
@require("members.import")
def history() -> dict[str, Any]:
    _importer()
    stmt = select(ImportBatch).order_by(ImportBatch.created_at.desc())
    items, meta = paginate(stmt)
    return {"items": [_batch_info(b) for b in items], **meta}


@bp.get("/<batch_id>")
@require("members.import")
def get_one(batch_id: str) -> dict[str, Any]:
    _importer()
    return view(_batch(batch_id))


# --- upload ---


@bp.post("/sheet")
@require("members.import")
def upload_sheet() -> tuple[dict[str, Any], int]:
    user = _importer()
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        raise ApiError(422, "validation_error", "Choose a .csv or .xlsx file.")
    options = _options(user)
    try:
        grid = read_grid(upload.filename, upload.read())
    except SheetError as exc:
        raise ApiError(422, "bad_sheet", str(exc)) from exc
    sheet = detect(grid)
    batch = ImportBatch(
        source="sheet",
        status="review",
        filename=upload.filename[:200],
        uploaded_by=user.id,
        options=options,
        grid=sheet.grid,
        header_row=sheet.header_row,
        mapping=sheet.mapping,
    )
    db.session.add(batch)
    db.session.flush()
    rows = service.rows_from_sheet(batch)
    db.session.add_all(rows)
    service.refresh_duplicates(batch, rows)
    audit.record(
        "import.uploaded", "import_batch", batch.id, after={"source": "sheet", "rows": len(rows)}
    )
    db.session.commit()
    return view(batch), 201


@bp.post("/photo")
@require("members.import")
def upload_photos() -> tuple[dict[str, Any], int]:
    user = _importer()
    files = [f for f in request.files.getlist("files") if f and f.filename]
    if not files:
        raise ApiError(422, "validation_error", "Choose at least one photo.")
    limit = service.limits()["max_pages_per_batch"]
    if len(files) > limit:
        raise ApiError(422, "too_many_pages", f"Upload at most {limit} pages at a time.")
    options = _options(user)
    try:
        photos = [prepare(f.read()) for f in files]
    except PhotoError as exc:
        raise ApiError(422, "bad_photo", str(exc)) from exc

    batch = ImportBatch(
        source="image",
        status="reading",
        filename=(files[0].filename or "")[:200] if len(files) == 1 else f"{len(files)} photos",
        uploaded_by=user.id,
        options=options,
    )
    db.session.add(batch)
    db.session.flush()
    s = storage()
    keys: list[str] = []
    try:
        for n, photo in enumerate(photos, start=1):
            base = f"imports/{batch.id}/page-{n}"
            page = ImportPage(
                batch_id=batch.id,
                page_no=n,
                original_key=f"{base}-original.{photo.original_ext}",
                image_key=f"{base}.jpg",
                thumb_key=f"{base}-thumb.jpg",
                sha256=photo.sha256,
            )
            s.put(page.original_key, photo.original, photo.original_type)
            s.put(page.image_key, photo.page, "image/jpeg")
            s.put(page.thumb_key, photo.thumb, "image/jpeg")
            keys += [page.original_key, page.image_key, page.thumb_key]
            batch.pages.append(page)
    except Exception:
        db.session.rollback()
        s.delete(keys)
        raise
    audit.record(
        "import.uploaded", "import_batch", batch.id, after={"source": "image", "pages": len(photos)}
    )
    db.session.commit()
    return view(batch), 201


# --- sheet mapping ---


class MappingBody(BaseModel):
    columns: dict[str, str]
    header_row: int | None = Field(default=None, ge=0, le=20)


@bp.put("/<batch_id>/mapping")
@require("members.import")
def set_mapping(batch_id: str) -> dict[str, Any]:
    _importer()
    batch = _batch(batch_id, lock=True)
    if batch.source != "sheet" or batch.status != "review" or batch.grid is None:
        raise conflict("Columns can only be changed on a sheet that hasn't been saved.")
    body = parse_body(MappingBody)
    width = max((len(r) for r in batch.grid), default=0)
    if any(f not in FIELDS and f != "ignore" for f in body.columns.values()):
        raise ApiError(422, "validation_error", "Unknown field.")
    chosen = {c: f for c, f in body.columns.items() if f != "ignore"}
    if any(not c.isdigit() or int(c) >= width for c in body.columns):
        raise ApiError(422, "validation_error", "Unknown column.")
    if len(set(chosen.values())) != len(chosen):
        raise ApiError(422, "validation_error", "Each field can only be used for one column.")
    if not {"full_name", "first_name", "last_name"} & set(chosen.values()):
        raise ApiError(422, "validation_error", "Choose the column that holds names.")
    if "header_row" in body.model_fields_set:
        if body.header_row is not None and body.header_row >= len(batch.grid):
            raise ApiError(422, "validation_error", "Unknown header row.")
        batch.header_row = body.header_row
    batch.mapping = chosen
    db.session.execute(delete(ImportRow).where(ImportRow.batch_id == batch.id))
    rows = service.rows_from_sheet(batch)
    db.session.add_all(rows)
    service.refresh_duplicates(batch, rows)
    db.session.commit()
    return view(batch)


# --- reading photos (one request per page, ADR-034) ---


@bp.post("/<batch_id>/pages/<int:page_no>/read")
@require("members.import")
def read_page(batch_id: str, page_no: int) -> dict[str, Any]:
    user = _importer()
    batch = _batch(batch_id, lock=True)
    if batch.source != "image" or batch.status not in ("reading", "review"):
        raise conflict("This import isn't waiting for pages to be read.")
    page = next((p for p in batch.pages if p.page_no == page_no), None)
    if page is None:
        raise not_found("Page not found.")
    if page.status == "done":
        return view(batch)
    if page.attempts >= service.MAX_ATTEMPTS:
        raise conflict("This page has been tried three times. Type these names in by hand.")
    limit = service.limits()["max_pages_per_day"]
    if service.pages_read_today() >= limit:
        raise ApiError(
            429,
            "daily_page_limit",
            f"Today's limit of {limit} pages has been reached. Try tomorrow.",
        )

    page.attempts += 1
    page.read_at = utcnow()
    try:
        result = extraction().extract(storage().get(page.image_key), "image/jpeg", page.sha256)
    except ExtractionFailed as exc:
        page.status, page.error = "failed", exc.reason
        if exc.usage:
            page.model = exc.usage.model
            page.input_tokens, page.output_tokens = exc.usage.input_tokens, exc.usage.output_tokens
    else:
        page.status, page.error = "done", None
        page.model = result.usage.model
        page.input_tokens, page.output_tokens = (
            result.usage.input_tokens,
            result.usage.output_tokens,
        )
        page.headings = result.page.headings
        db.session.execute(delete(ImportRow).where(ImportRow.page_id == page.id))
        new_rows = service.rows_from_page(batch, page, result)
        db.session.add_all(new_rows)
        db.session.flush()
        service.refresh_duplicates(batch, service.batch_rows(batch))

    if all(p.status != "pending" for p in batch.pages):
        has_rows = db.session.scalar(
            select(func.count()).select_from(ImportRow).where(ImportRow.batch_id == batch.id)
        )
        all_failed = all(p.status == "failed" for p in batch.pages)
        out_of_tries = all(p.attempts >= service.MAX_ATTEMPTS for p in batch.pages)
        batch.status = "failed" if (all_failed and not has_rows and out_of_tries) else "review"
    audit.record(
        "import.page_read",
        "import_batch",
        batch.id,
        after={"page": page_no, "status": page.status, "provider": extraction().name},
        actor=user,
    )
    db.session.commit()
    return view(batch)


# --- review ---


class RowPatch(BaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=60)
    location: str | None = Field(default=None, max_length=120)
    gender: Literal["male", "female"] | None = None
    age_group: Literal["adult", "child"] | None = None
    birth_year: int | None = Field(default=None, ge=1900, le=2100)
    decision: Literal["import", "skip", "merge"] | None = None
    confirm: bool | None = None


@bp.patch("/<batch_id>/rows/<row_id>")
@require("members.import")
def edit_row(batch_id: str, row_id: str) -> dict[str, Any]:
    _importer()
    batch = _batch(batch_id, lock=True)
    if batch.status not in ("reading", "review"):
        raise conflict("This import has already been saved or cancelled.")
    row = db.session.get(ImportRow, parse_uuid(row_id))
    if row is None or row.batch_id != batch.id:
        raise not_found("Row not found.")
    body = parse_body(RowPatch)
    fields = body.model_fields_set
    if "full_name" in fields:
        row.full_name = tidy_name(body.full_name)
    if "phone" in fields:
        row.phone_raw, row.phone = phone_fields(body.phone)
    if "location" in fields:
        row.location = tidy_place(body.location)
    if "gender" in fields:
        row.gender, row.gender_raw = body.gender, None
        row.guessed = [g for g in row.guessed if g != "gender"]
    if "age_group" in fields:
        row.age_group = body.age_group
        row.guessed = [g for g in row.guessed if g != "age_group"]
    if "birth_year" in fields:
        row.birth_year = body.birth_year
    if body.confirm:
        row.confirmed = True
    if {"full_name", "phone"} & fields:
        service.refresh_duplicates(batch, service.batch_rows(batch))
    if body.decision:
        if body.decision == "merge" and row.duplicate_member_id is None:
            raise ApiError(422, "validation_error", "Only a possible duplicate can be merged.")
        row.decision = body.decision
        # Skipping or keeping a row can change which later rows count as in-batch duplicates.
        service.refresh_duplicates(batch, service.batch_rows(batch))
    db.session.commit()
    return view(batch)


@bp.post("/<batch_id>/skip-duplicates")
@require("members.import")
def skip_duplicates(batch_id: str) -> dict[str, Any]:
    _importer()
    batch = _batch(batch_id, lock=True)
    if batch.status not in ("reading", "review"):
        raise conflict("This import has already been saved or cancelled.")
    for r in service.batch_rows(batch):
        if r.duplicate_member_id or r.duplicate_row_no is not None:
            r.decision = "skip"
    db.session.commit()
    return view(batch)


# --- save, undo, cancel ---


@bp.post("/<batch_id>/commit")
@require("members.import")
def commit(batch_id: str) -> dict[str, Any]:
    user = _importer()
    batch = _batch(batch_id, lock=True)
    if (batch.options or {}).get("status") == "member" and not can(
        user, "members.approve_membership"
    ):
        raise forbidden("Only someone who confirms members can import full members.")
    counts = service.commit(batch, user)
    audit.record("import.committed", "import_batch", batch.id, after=counts)
    db.session.commit()
    return view(batch)


@bp.post("/<batch_id>/undo")
@require("members.import")
def undo(batch_id: str) -> dict[str, Any]:
    user = _importer()
    batch = _batch(batch_id, lock=True)
    result = service.undo(batch, user)
    audit.record(
        "import.undone",
        "import_batch",
        batch.id,
        after={
            "removed": result["removed"],
            "restored": result["restored"],
            "kept": len(result["kept"]),
        },
    )
    db.session.commit()
    return {**view(batch), "undo": result}


@bp.post("/<batch_id>/cancel")
@require("members.import")
def cancel(batch_id: str) -> dict[str, Any]:
    """Discard an import that was never saved: rows and photos are deleted."""
    _importer()
    batch = _batch(batch_id, lock=True)
    if batch.status not in ("reading", "review", "failed"):
        raise conflict("A saved import can't be cancelled; undo it instead.")
    keys = [k for p in batch.pages for k in (p.original_key, p.image_key, p.thumb_key)]
    db.session.execute(delete(ImportRow).where(ImportRow.batch_id == batch.id))
    for p in list(batch.pages):
        db.session.delete(p)
    batch.status = "cancelled"
    batch.grid = None
    audit.record("import.cancelled", "import_batch", batch.id)
    db.session.commit()
    storage().delete(keys)
    return view(batch)
