"""Sheet parsing and value normalisation (no database)."""

import io
from datetime import date

import pytest
from openpyxl import Workbook

from app.imports.normalise import (
    heading_meaning,
    parse_age,
    parse_age_group,
    parse_birth_year,
    parse_gender,
    phone_fields,
    tidy_name,
)
from app.imports.sheet import SheetError, detect, field_for_header, is_heading_row, read_grid

TODAY = date(2026, 12, 5)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("M", "male"),
        ("male", "male"),
        ("Man", "male"),
        ("Mwanaume", "male"),
        ("MWANAUME", "male"),
        ("Bwana", "male"),
        ("boy", "male"),
        ("F", "female"),
        ("Female", "female"),
        ("woman", "female"),
        ("Mwanamke", "female"),
        ("Bi.", "female"),
        ("Mrs", "female"),
        ("girl", "female"),
        ("X", None),
        ("unknown", None),
        ("", None),
        (None, None),
    ],
)
def test_gender_values(raw: str | None, expected: str | None) -> None:
    assert parse_gender(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Adult", "adult"),
        ("child", "child"),
        ("Mtoto", "child"),
        ("Watoto", "child"),
        ("Woman", "adult"),
        ("Boy", "child"),
        ("Youth?", None),
    ],
)
def test_age_group_values(raw: str, expected: str | None) -> None:
    assert parse_age_group(raw) == expected


def test_age_and_birth_year() -> None:
    assert parse_age("12", TODAY) == ("child", 2014)
    assert parse_age("40 yrs", TODAY) == ("adult", 1986)
    assert parse_age("about forty", TODAY) == (None, None)
    assert parse_birth_year("12/04/1985", TODAY) == 1985
    assert parse_birth_year("1985-04-12", TODAY) == 1985
    assert parse_birth_year("2030", TODAY) is None


@pytest.mark.parametrize(
    ("raw", "e164"),
    [
        ("0722 000 123", "+254722000123"),
        ("722000123", "+254722000123"),  # Excel dropped the 0
        ("+254 722-000-123", "+254722000123"),
        ("0722000123 / 0733000444", "+254722000123"),
        ("07?? 482 916", None),
        ("12345", None),
    ],
)
def test_phone_values(raw: str, e164: str | None) -> None:
    kept, phone = phone_fields(raw)
    assert kept == raw.strip()
    assert phone == e164


def test_names_are_tidied() -> None:
    assert tidy_name("  GRACE   WANJIRU ") == "Grace Wanjiru"
    assert tidy_name("mary-ann o'neil") == "Mary-Ann O'Neil"
    assert tidy_name("McDonald Otieno") == "McDonald Otieno"  # mixed case is left alone


def test_headings() -> None:
    assert heading_meaning("WOMEN") == ("female", "adult")
    assert heading_meaning("Wanaume") == ("male", "adult")
    assert heading_meaning("WATOTO") == (None, "child")
    assert heading_meaning("Girls") == ("female", "child")
    assert heading_meaning("Grace Wanjiru") is None
    assert is_heading_row(["", "MEN", ""]) == "MEN"
    assert is_heading_row(["MEN", "0722"]) is None


@pytest.mark.parametrize(
    ("header", "field"),
    [
        ("Name", "full_name"),
        ("Jina", "full_name"),
        ("Majina Kamili", "full_name"),
        ("Tel", "phone"),
        ("Phone No.", "phone"),
        ("Simu", "phone"),
        ("Namba ya simu", "phone"),
        ("Residence", "location"),
        ("Makazi", "location"),
        ("Sex", "gender"),
        ("M/F", "gender"),
        ("Surname", "last_name"),
        ("First Name", "first_name"),
        ("Age", "age"),
        ("Date of birth", "birth_year"),
        ("Signature", None),
    ],
)
def test_header_synonyms(header: str, field: str | None) -> None:
    assert field_for_header(header) == field


def test_csv_with_title_rows_semicolons_and_bom() -> None:
    data = "﻿BANANA HILLS REGISTER;;\n;;\nJina;Simu;Makazi\nGrace Wanjiru;0711000004;Banana\n"
    sheet = detect(read_grid("list.csv", data.encode("utf-8")))
    assert sheet.header_row == 2
    assert sheet.mapping == {"0": "full_name", "1": "phone", "2": "location"}


def test_csv_windows_1252() -> None:
    data = "Name,Location\nRené Otieno,Ruaká\n".encode("cp1252")
    grid = read_grid("list.csv", data)
    assert grid[1] == ["René Otieno", "Ruaká"]


def test_xlsx_first_sheet_and_numbers() -> None:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["First name", "Surname", "Phone No.", "Gender"])
    ws.append(["Peter", "Kamau", 722000123, "M"])
    buf = io.BytesIO()
    wb.save(buf)
    sheet = detect(read_grid("members.xlsx", buf.getvalue()))
    assert sheet.header_row == 0
    assert sheet.mapping == {"0": "first_name", "1": "last_name", "2": "phone", "3": "gender"}
    assert sheet.grid[1] == ["Peter", "Kamau", "722000123", "M"]


@pytest.mark.parametrize(
    ("name", "data", "message"),
    [
        ("old.xls", b"x", ".xls"),
        ("photo.jpg", b"x", ".csv or .xlsx"),
        ("broken.xlsx", b"not a zip", "Excel"),
        ("empty.csv", b"\n\n", "empty"),
    ],
)
def test_bad_files(name: str, data: bytes, message: str) -> None:
    with pytest.raises(SheetError, match=message):
        read_grid(name, data)


def test_row_and_size_limits() -> None:
    rows = "Name\n" + "".join(f"Person {i}\n" for i in range(2005))
    with pytest.raises(SheetError, match="2000"):
        read_grid("big.csv", rows.encode())
    with pytest.raises(SheetError, match="5 MB"):
        read_grid("huge.csv", b"a" * (5 * 1024 * 1024 + 1))
