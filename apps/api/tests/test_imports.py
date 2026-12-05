"""Imports: review before save, duplicates, commit, undo, photo reading, limits (Phase 3)."""

import io
import json
import uuid
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import time_machine
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import func, select

from app.common.time import utcnow
from app.extensions import db
from app.members.deletion import anonymise
from app.models import (
    AuditLog,
    ChurchSettings,
    DepartmentMember,
    ImportRow,
    Member,
    Role,
    RolePermission,
    User,
    UserRole,
)
from app.providers.extraction import Extraction, ExtractionFailed, Usage, validate_page
from tests.conftest import Headers
from tests.factories import make_department, make_member, make_user

Auth = Callable[[User], Headers]
FIXTURES = Path(__file__).parent / "fixtures" / "registers"

SHEET = """BANANA HILLS MEMBERS
Name,Phone No.,Residence,Sex
MEN,,,
Peter Kamau,0722 000 101,Ruaka,
John Otieno,722000102,Karuri,
WOMEN,,,
Grace Wanjiru,0711 000 004,Banana,
Mary Njeri,0722 000 104,Gachie,
CHILDREN,,,
Baraka Mwangi,,Ruaka,M
Neema Achieng,,Ruaka,X
"""


def members_count() -> int:
    return int(db.session.scalar(select(func.count()).select_from(Member)) or 0)


def upload_sheet(client: FlaskClient, h: Headers, text: str = SHEET, **form: str) -> dict[str, Any]:
    data: dict[str, Any] = {"file": (io.BytesIO(text.encode()), "members.csv"), **form}
    res = client.post("/api/v1/imports/sheet", data=data, headers=h)
    assert res.status_code == 201, res.get_json()
    body: dict[str, Any] = res.get_json()
    return body


def rows_by_name(view: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {r["full_name"]: r for r in view["rows"] if r["full_name"]}


def patch_row(
    client: FlaskClient, h: Headers, view: dict[str, Any], row_id: str, **body: Any
) -> dict[str, Any]:
    res = client.patch(f"/api/v1/imports/{view['batch']['id']}/rows/{row_id}", json=body, headers=h)
    assert res.status_code == 200, res.get_json()
    out: dict[str, Any] = res.get_json()
    return out


@pytest.fixture
def secretary() -> User:
    return make_user("secretary")


# --- sheet ---


def test_sheet_is_reviewed_before_anything_is_saved(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    existing = make_member("Grace Wanjiru", gender="female", phone="+254711000004")
    before = members_count()
    h = auth(secretary)
    view = upload_sheet(client, h)

    assert members_count() == before  # AC1: nothing written yet
    assert view["batch"]["status"] == "review"
    rows = rows_by_name(view)
    assert set(rows) == {
        "Peter Kamau", "John Otieno", "Grace Wanjiru", "Mary Njeri", "Baraka Mwangi",
        "Neema Achieng",
    }  # fmt: skip
    assert rows["Peter Kamau"]["gender"] == "male"  # from the MEN heading
    assert rows["Mary Njeri"]["category"] == "woman"
    assert rows["John Otieno"]["phone"] == "+254722000102"
    assert rows["Baraka Mwangi"]["category"] == "child"

    neema = rows["Neema Achieng"]  # AC2: "X" is flagged, never guessed
    assert neema["gender"] is None and neema["gender_raw"] == "X"
    assert [i["code"] for i in neema["issues"]] == ["gender_unknown"]
    assert neema["needs_review"]

    grace = rows["Grace Wanjiru"]
    assert grace["duplicate"]["member"]["id"] == str(existing.id)
    assert grace["decision"] == "skip"
    assert grace["issues"][0]["message"] == "Possible duplicate of Grace Wanjiru (…0004)"

    s = view["summary"]
    assert (s["rows"], s["men"], s["women"], s["children"]) == (6, 2, 2, 2)
    assert (s["need_review"], s["duplicates"], s["will_import"]) == (1, 1, 5)
    assert s["can_commit"] is False
    assert view["mapping"]["columns"][1]["field"] == "phone"


def test_commit_blocked_until_rows_are_fixed_then_creates_members(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    dept = make_department("Choir")
    h = auth(secretary)
    view = upload_sheet(client, h, department_id=str(dept.id))
    batch_id = view["batch"]["id"]
    res = client.post(f"/api/v1/imports/{batch_id}/commit", headers=h)
    assert res.status_code == 409
    assert res.get_json()["error"]["code"] == "import_not_ready"

    neema = rows_by_name(view)["Neema Achieng"]
    view = patch_row(client, h, view, neema["id"], gender="female")
    assert view["summary"]["can_commit"] is True
    before = members_count()
    res = client.post(f"/api/v1/imports/{batch_id}/commit", headers=h)
    assert res.status_code == 200, res.get_json()
    out = res.get_json()
    assert out["batch"]["status"] == "completed"
    assert out["batch"]["counts"] == {"created": 6, "merged": 0, "skipped": 0}
    assert members_count() == before + 6

    created = db.session.scalars(select(Member).where(Member.import_batch_id == batch_id)).all()
    assert {m.source for m in created} == {"sheet"}
    assert {m.consent_status for m in created} == {"pending"}
    assert {m.status for m in created} == {"member"}
    neema_m = next(m for m in created if m.full_name == "Neema Achieng")
    assert (neema_m.gender, neema_m.age_group) == ("female", "child")
    in_dept = db.session.scalar(
        select(func.count())
        .select_from(DepartmentMember)
        .where(DepartmentMember.department_id == dept.id)
    )
    assert in_dept == 6
    actions = set(
        db.session.scalars(select(AuditLog.action).where(AuditLog.entity == "import_batch"))
    )
    assert {"import.uploaded", "import.committed"} <= actions

    again = client.post(f"/api/v1/imports/{batch_id}/commit", headers=h)
    assert again.status_code == 409


def test_duplicate_in_the_same_sheet_and_skip_duplicates(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    h = auth(secretary)
    view = upload_sheet(
        client, h, "Name,Phone,Gender\nAnn Wairimu,0722000201,F\nANN WAIRIMU,,F\nTom,0722000201,M\n"
    )
    rows = view["rows"]
    assert rows[0]["duplicate"] is None and rows[0]["decision"] == "import"
    assert rows[1]["duplicate"]["row_no"] == 2 and rows[1]["decision"] == "skip"
    assert rows[1]["issues"][0]["message"] == "Also listed on row 2"
    assert rows[2]["duplicate"]["row_no"] == 2  # same phone

    view = patch_row(client, h, view, rows[2]["id"], decision="import")
    assert view["rows"][2]["decision"] == "import"
    res = client.post(f"/api/v1/imports/{view['batch']['id']}/skip-duplicates", headers=h)
    assert [r["decision"] for r in res.get_json()["rows"]] == ["import", "skip", "skip"]

    # Fixing the phone removes the duplicate, and the row is imported again.
    view = patch_row(client, h, view, rows[2]["id"], phone="0733 000 999")
    assert view["rows"][2]["duplicate"] is None
    assert view["rows"][2]["decision"] == "import"


def test_merge_fills_only_empty_fields_and_undo_puts_them_back(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    existing = make_member("Lucy Wangari", gender="female", location="Gachie")
    h = auth(secretary)
    view = upload_sheet(client, h, "Name,Phone,Location,Gender\nLucy Wangari,0745118260,Ruaka,F\n")
    row = view["rows"][0]
    assert row["decision"] == "skip"
    view = patch_row(client, h, view, row["id"], decision="merge")
    res = client.post(f"/api/v1/imports/{view['batch']['id']}/commit", headers=h)
    assert res.get_json()["batch"]["counts"]["merged"] == 1
    db.session.refresh(existing)
    assert existing.phone == "+254745118260"
    assert existing.location == "Gachie"  # not overwritten

    res = client.post(f"/api/v1/imports/{view['batch']['id']}/undo", headers=h)
    assert res.status_code == 200
    assert res.get_json()["undo"]["restored"] == 1
    db.session.refresh(existing)
    assert existing.phone is None and existing.location == "Gachie"


def test_merge_only_for_duplicates(client: FlaskClient, auth: Auth, secretary: User) -> None:
    h = auth(secretary)
    view = upload_sheet(client, h, "Name,Gender\nNew Person,M\n")
    res = client.patch(
        f"/api/v1/imports/{view['batch']['id']}/rows/{view['rows'][0]['id']}",
        json={"decision": "merge"},
        headers=h,
    )
    assert res.status_code == 422


def test_mapping_change_rebuilds_rows(client: FlaskClient, auth: Auth, secretary: User) -> None:
    h = auth(secretary)
    view = upload_sheet(client, h, "Person,Contact,Notes\nJoy Atieno,0722000301,F\n")
    assert view["mapping"]["columns"][0]["field"] == "ignore"  # "Person" isn't a known header
    assert view["rows"] == []
    batch_id = view["batch"]["id"]
    bad = client.put(
        f"/api/v1/imports/{batch_id}/mapping", json={"columns": {"1": "phone"}}, headers=h
    )
    assert bad.status_code == 422  # no name column
    res = client.put(
        f"/api/v1/imports/{batch_id}/mapping",
        json={"header_row": 0, "columns": {"0": "full_name", "1": "phone", "2": "gender"}},
        headers=h,
    )
    assert res.status_code == 200, res.get_json()
    row = res.get_json()["rows"][0]
    assert (row["full_name"], row["phone"], row["gender"]) == (
        "Joy Atieno",
        "+254722000301",
        "female",
    )


def test_no_age_column_sets_adults_and_says_so(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    view = upload_sheet(client, auth(secretary), "Name,Gender\nJoy Atieno,F\n")
    assert view["rows"][0]["age_group"] == "adult"
    assert view["rows"][0]["needs_review"] is False
    assert "no age column" in view["batch"]["notes"][0]


def test_visitor_import_and_membership_permission(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    view = upload_sheet(client, auth(secretary), "Name,Gender\nJoy Atieno,F\n", status="visitor")
    client.post(f"/api/v1/imports/{view['batch']['id']}/commit", headers=auth(secretary))
    m = db.session.scalar(select(Member).where(Member.full_name == "Joy Atieno"))
    assert m is not None and m.status == "visitor" and m.first_visit_date is not None


# --- undo ---


def test_undo_removes_exactly_the_untouched_members_of_the_batch(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    other = make_member("Someone Else")
    h = auth(secretary)
    view = upload_sheet(client, h, "Name,Gender\nAmos Kibet,M\nBeth Moraa,F\nCarol Auma,F\n")
    batch_id = view["batch"]["id"]
    client.post(f"/api/v1/imports/{batch_id}/commit", headers=h)
    beth = db.session.scalar(select(Member).where(Member.full_name == "Beth Moraa"))
    assert beth is not None
    # Someone edits Beth after the import: she must be kept.
    res = client.patch(f"/api/v1/members/{beth.id}", json={"location": "Ruaka"}, headers=h)
    assert res.status_code == 200

    res = client.post(f"/api/v1/imports/{batch_id}/undo", headers=h)
    assert res.status_code == 200
    result = res.get_json()["undo"]
    assert result["removed"] == 2
    assert [k["full_name"] for k in result["kept"]] == ["Beth Moraa"]
    names = set(db.session.scalars(select(Member.full_name)))
    assert "Amos Kibet" not in names and "Carol Auma" not in names
    assert {"Beth Moraa", other.full_name} <= names
    assert res.get_json()["batch"]["status"] == "undone"
    entry = db.session.scalar(select(AuditLog).where(AuditLog.action == "import.undone"))
    assert entry is not None and entry.after == {"removed": 2, "restored": 0, "kept": 1}
    assert client.post(f"/api/v1/imports/{batch_id}/undo", headers=h).status_code == 409


def test_undo_only_within_24_hours(client: FlaskClient, auth: Auth, secretary: User) -> None:
    h = auth(secretary)
    view = upload_sheet(client, h, "Name,Gender\nAmos Kibet,M\n")
    batch_id = view["batch"]["id"]
    client.post(f"/api/v1/imports/{batch_id}/commit", headers=h)
    with time_machine.travel(utcnow() + timedelta(hours=24, minutes=1)):
        res = client.post(f"/api/v1/imports/{batch_id}/undo", headers=auth(secretary))
        assert res.status_code == 409
        assert res.get_json()["error"]["code"] == "undo_expired"
    with time_machine.travel(utcnow() + timedelta(hours=23)):
        assert (
            client.post(f"/api/v1/imports/{batch_id}/undo", headers=auth(secretary)).status_code
            == 200
        )


def test_cancel_discards_an_unsaved_import(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    h = auth(secretary)
    view = upload_sheet(client, h, "Name,Gender\nAmos Kibet,M\n")
    res = client.post(f"/api/v1/imports/{view['batch']['id']}/cancel", headers=h)
    assert res.get_json()["batch"]["status"] == "cancelled"
    assert res.get_json()["rows"] == []
    assert (
        client.post(f"/api/v1/imports/{view['batch']['id']}/commit", headers=h).status_code == 409
    )


def test_history(client: FlaskClient, auth: Auth, secretary: User) -> None:
    h = auth(secretary)
    upload_sheet(client, h, "Name,Gender\nAmos Kibet,M\n")
    res = client.get("/api/v1/imports", headers=h)
    item = res.get_json()["items"][0]
    assert item["source"] == "sheet" and item["filename"] == "members.csv"
    assert item["uploaded_by"] == secretary.display_name


def test_anonymising_a_member_clears_their_import_row(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    h = auth(secretary)
    view = upload_sheet(client, h, "Name,Phone,Gender\nAmos Kibet,0722000501,M\n")
    client.post(f"/api/v1/imports/{view['batch']['id']}/commit", headers=h)
    m = db.session.scalar(select(Member).where(Member.full_name == "Amos Kibet"))
    assert m is not None
    anonymise(m, make_user("bishop"), uuid.uuid4())
    db.session.commit()
    row = db.session.scalar(select(ImportRow).where(ImportRow.resulting_member_id == m.id))
    assert row is not None and row.full_name is None and row.phone is None and row.raw is None


# --- photos ---


def upload_photos(client: FlaskClient, h: Headers, *names: str) -> Any:
    files = [(io.BytesIO((FIXTURES / n).read_bytes()), n) for n in names]
    return client.post(
        "/api/v1/imports/photo", data={"files": files, "status": "member"}, headers=h
    )


def test_photo_pages_are_read_one_by_one_and_guesses_need_confirming(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    h = auth(secretary)
    res = upload_photos(client, h, "01.jpg", "04.jpg")
    assert res.status_code == 201, res.get_json()
    view = res.get_json()
    assert view["batch"]["status"] == "reading"
    assert [p["status"] for p in view["pages"]] == ["pending", "pending"]
    thumb = client.get(view["pages"][0]["thumb_url"].removeprefix("http://localhost:5050"))
    assert thumb.status_code == 200 and thumb.mimetype == "image/jpeg"
    assert members_count() == 1  # the secretary's own member record only

    batch_id = view["batch"]["id"]
    view = client.post(f"/api/v1/imports/{batch_id}/pages/1/read", headers=h).get_json()
    assert view["batch"]["status"] == "reading"
    expected = json.loads((FIXTURES / "01.expected.json").read_text())["rows"]
    page1 = [r for r in view["rows"] if r["page"] == 1]
    assert len(page1) == len(expected)
    assert page1[0]["full_name"] == expected[0]["full_name"]
    assert page1[0]["gender"] == expected[0]["gender"]

    view = client.post(f"/api/v1/imports/{batch_id}/pages/2/read", headers=h).get_json()
    assert view["batch"]["status"] == "review"
    guessed = [r for r in view["rows"] if r["guessed"]]
    assert guessed  # page 4 has no headings: genders are guesses
    assert all(r["needs_review"] for r in guessed)  # AC3: never auto-accepted
    assert view["summary"]["can_commit"] is False

    for r in view["rows"]:
        if r["needs_review"]:
            fix: dict[str, Any] = {"confirm": True}
            if any(i["code"] == "phone_unreadable" for i in r["issues"]):
                fix["phone"] = ""
            view = patch_row(client, h, view, r["id"], **fix)
    assert view["summary"]["can_commit"] is True, view["summary"]
    before = members_count()
    res = client.post(f"/api/v1/imports/{batch_id}/commit", headers=h)
    assert res.status_code == 200
    created = res.get_json()["batch"]["counts"]["created"]
    assert members_count() == before + created
    assert {
        m.source
        for m in db.session.scalars(select(Member).where(Member.import_batch_id == batch_id))
    } == {"image"}


class BadReader:
    name = "bad"

    def extract(self, image: bytes, media_type: str, source_sha256: str) -> Extraction:
        return validate_page('{"rows": [{"full_name": "X"}]}', Usage(model="test"))


class FailingReader:
    name = "failing"

    def extract(self, image: bytes, media_type: str, source_sha256: str) -> Extraction:
        raise ExtractionFailed(
            "The reading service declined this page.", Usage(model="test", input_tokens=5)
        )


def test_invalid_model_output_fails_the_page_with_no_rows(
    app: Flask, client: FlaskClient, auth: Auth, secretary: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.extensions, "extraction", BadReader())
    h = auth(secretary)
    batch_id = upload_photos(client, h, "02.jpg").get_json()["batch"]["id"]
    view = client.post(f"/api/v1/imports/{batch_id}/pages/1/read", headers=h).get_json()
    page = view["pages"][0]
    assert page["status"] == "failed"
    assert "expected format" in page["error"]
    assert view["rows"] == []  # AC2: no partial rows
    assert page["can_retry"] is True
    assert view["batch"]["status"] == "review"

    monkeypatch.setitem(app.extensions, "extraction", FailingReader())
    for _ in range(2):
        client.post(f"/api/v1/imports/{batch_id}/pages/1/read", headers=h)
    view = client.get(f"/api/v1/imports/{batch_id}", headers=h).get_json()
    assert view["pages"][0]["can_retry"] is False
    assert view["batch"]["status"] == "failed"
    res = client.post(f"/api/v1/imports/{batch_id}/pages/1/read", headers=h)
    assert res.status_code == 409


def test_page_limits(client: FlaskClient, auth: Auth, secretary: User) -> None:
    settings = db.session.get(ChurchSettings, 1)
    assert settings is not None
    settings.import_limits = {"max_pages_per_batch": 2, "max_pages_per_day": 2}
    db.session.commit()
    h = auth(secretary)
    res = upload_photos(client, h, "01.jpg", "02.jpg", "03.jpg")
    assert res.status_code == 422 and res.get_json()["error"]["code"] == "too_many_pages"

    first = upload_photos(client, h, "01.jpg", "02.jpg").get_json()["batch"]["id"]
    second = upload_photos(client, h, "03.jpg").get_json()["batch"]["id"]
    assert client.post(f"/api/v1/imports/{first}/pages/1/read", headers=h).status_code == 200
    assert client.post(f"/api/v1/imports/{first}/pages/2/read", headers=h).status_code == 200
    res = client.post(f"/api/v1/imports/{second}/pages/1/read", headers=h)
    assert res.status_code == 429
    assert res.get_json()["error"]["code"] == "daily_page_limit"


def test_bad_photo_rejected(client: FlaskClient, auth: Auth, secretary: User) -> None:
    res = client.post(
        "/api/v1/imports/photo",
        data={"files": [(io.BytesIO(b"not an image"), "page.heic")]},
        headers=auth(secretary),
    )
    assert res.status_code == 422 and res.get_json()["error"]["code"] == "bad_photo"


def test_signed_file_links_cannot_be_forged(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    view = upload_photos(client, auth(secretary), "01.jpg").get_json()
    url = view["pages"][0]["image_url"].removeprefix("http://localhost:5050")
    assert client.get(url).status_code == 200
    assert client.get(url.replace("sig=", "sig=0")).status_code == 404
    other = url.replace("page-1.jpg", "page-1-original.jpg")
    assert client.get(other).status_code == 404
    with time_machine.travel(utcnow() + timedelta(hours=1)):
        assert client.get(url).status_code == 404


# --- permissions ---


def test_only_church_wide_importers(client: FlaskClient, auth: Auth) -> None:
    dept = make_department()
    scoped = make_user("secretary", departments=[dept])  # members.import, but not church-wide
    res = client.post(
        "/api/v1/imports/sheet",
        data={"file": (io.BytesIO(b"Name\nA\n"), "a.csv")},
        headers=auth(scoped),
    )
    assert res.status_code == 403
    assert (
        client.get(
            "/api/v1/imports", headers=auth(make_user("department_leader", departments=[dept]))
        ).status_code
        == 403
    )


def test_full_members_need_membership_approval(client: FlaskClient, auth: Auth) -> None:
    role = Role(name="Importer", description="test", is_system=False)
    role.permissions = [RolePermission(permission_key="members.import")]
    db.session.add(role)
    user = make_user()
    db.session.add(UserRole(user_id=user.id, role_id=role.id, scope="church"))
    db.session.commit()
    h = auth(user)
    data = {"file": (io.BytesIO(b"Name,Gender\nA B,M\n"), "a.csv"), "status": "member"}
    assert client.post("/api/v1/imports/sheet", data=data, headers=h).status_code == 403
    data = {"file": (io.BytesIO(b"Name,Gender\nA B,M\n"), "a.csv"), "status": "visitor"}
    assert client.post("/api/v1/imports/sheet", data=data, headers=h).status_code == 201


def test_eval_command_prints_accuracy(app: Flask) -> None:
    result = app.test_cli_runner().invoke(args=["eval-extraction", "--provider", "mock"])
    assert result.exit_code == 0, result.output
    assert "Overall field accuracy" in result.output
    assert "full_name" in result.output
