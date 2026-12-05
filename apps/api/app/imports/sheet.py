"""CSV / XLSX reading, header detection and column auto-mapping (PRD 5.4)."""

import csv
import io
import zipfile
from dataclasses import dataclass

from openpyxl import load_workbook

from app.imports.normalise import clean, heading_meaning, key

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 2000
MAX_COLS = 40

FIELDS = (
    "full_name",
    "first_name",
    "last_name",
    "phone",
    "location",
    "gender",
    "age_group",
    "age",
    "birth_year",
)

FIELD_LABELS = {
    "full_name": "Full name",
    "first_name": "First name",
    "last_name": "Other names",
    "phone": "Phone",
    "location": "Location",
    "gender": "Gender",
    "age_group": "Adult / child",
    "age": "Age",
    "birth_year": "Year or date of birth",
}

SYNONYMS: dict[str, set[str]] = {
    "full_name": {
        "name", "names", "full name", "full names", "member", "member name", "members name",
        "jina", "majina", "jina kamili", "majina kamili", "name of member", "visitor name",
    },
    "first_name": {"first name", "firstname", "given name", "jina la kwanza", "fname"},
    "last_name": {
        "last name", "lastname", "surname", "other names", "other name", "family name",
        "second name", "jina la mwisho", "lname",
    },
    "phone": {
        "phone", "phone no", "phone number", "phone num", "tel", "tel no", "telephone",
        "mobile", "mobile no", "mobile number", "cell", "cell no", "contact", "contacts",
        "simu", "namba ya simu", "nambari ya simu", "no ya simu", "number", "phone contact",
    },
    "location": {
        "location", "residence", "estate", "area", "village", "home", "address", "makazi",
        "mtaa", "eneo", "kijiji", "where from", "home area", "place", "town", "stage",
    },
    "gender": {"gender", "sex", "m/f", "jinsia", "male/female", "m f"},
    "age_group": {
        "age group", "agegroup", "category", "adult/child", "group", "kundi", "type",
        "adult or child", "class",
    },
    "age": {"age", "umri", "age yrs", "age years"},
    "birth_year": {
        "year of birth", "birth year", "yob", "born", "dob", "date of birth", "birthday",
        "mwaka wa kuzaliwa", "tarehe ya kuzaliwa",
    },
}  # fmt: skip

_LOOKUP = {syn: field for field, syns in SYNONYMS.items() for syn in syns}


class SheetError(Exception):
    pass


@dataclass
class Sheet:
    grid: list[list[str]]
    header_row: int | None
    mapping: dict[str, str]  # column index (as str) -> field


def _rows_csv(data: bytes) -> list[list[str]]:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:  # pragma: no cover - cp1252 decodes almost anything
        raise SheetError("Could not read the file's text.")
    sample = text[:4096]
    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(sample, ",;\t")
    except csv.Error:
        dialect = csv.excel
    return [list(r) for r in csv.reader(io.StringIO(text), dialect)]


def _rows_xlsx(data: bytes) -> list[list[str]]:
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as exc:
        raise SheetError("This doesn't look like an Excel (.xlsx) file.") from exc
    try:
        ws = wb.worksheets[0]
        rows: list[list[str]] = []
        for values in ws.iter_rows(values_only=True):
            rows.append([clean(v) or "" for v in values[:MAX_COLS]])
            if len(rows) > MAX_ROWS + 20:
                break
        return rows
    finally:
        wb.close()


def read_grid(filename: str, data: bytes) -> list[list[str]]:
    if len(data) > MAX_BYTES:
        raise SheetError("The file is larger than 5 MB.")
    name = filename.lower()
    if name.endswith((".xlsx", ".xlsm")):
        rows = _rows_xlsx(data)
    elif name.endswith((".csv", ".txt")):
        rows = _rows_csv(data)
    elif name.endswith(".xls"):
        raise SheetError("Old .xls files aren't supported. Save it as .xlsx or .csv first.")
    else:
        raise SheetError("Upload a .csv or .xlsx file.")
    grid = [[clean(c) or "" for c in r[:MAX_COLS]] for r in rows]
    # Trim empty trailing columns and fully empty rows at the end.
    width = max((max((i + 1 for i, c in enumerate(r) if c), default=0) for r in grid), default=0)
    grid = [r[:width] + [""] * (width - len(r[:width])) for r in grid]
    while grid and not any(grid[-1]):
        grid.pop()
    if not grid or width == 0:
        raise SheetError("The file is empty.")
    data_rows = sum(1 for r in grid if any(r))
    if data_rows > MAX_ROWS + 1:
        raise SheetError(f"The file has more than {MAX_ROWS} rows. Split it into smaller files.")
    return grid


def field_for_header(text: str) -> str | None:
    k = key(text)
    if k in _LOOKUP:
        return _LOOKUP[k]
    # "Phone No.", "Name of member (in full)", "Tel 1": try leading words.
    words = k.split()
    for n in range(len(words) - 1, 0, -1):
        if (prefix := " ".join(words[:n])) in _LOOKUP:
            return _LOOKUP[prefix]
    return None


def detect(grid: list[list[str]]) -> Sheet:
    """Pick the header row (most recognised headers in the first 10 rows) and map columns."""
    best_row: int | None = None
    best_mapping: dict[str, str] = {}
    for i, row in enumerate(grid[:10]):
        mapping: dict[str, str] = {}
        for col, cell in enumerate(row):
            field = field_for_header(cell) if cell else None
            if field and field not in mapping.values():
                mapping[str(col)] = field
        names = {"full_name", "first_name", "last_name"} & set(mapping.values())
        if names and len(mapping) > len(best_mapping):
            best_row, best_mapping = i, mapping
    return Sheet(grid=grid, header_row=best_row, mapping=best_mapping)


def is_heading_row(row: list[str]) -> str | None:
    """A row with a single filled cell that reads like a section heading ("WOMEN")."""
    filled = [c for c in row if c]
    if len(filled) == 1 and heading_meaning(filled[0]) is not None:
        return filled[0]
    return None
