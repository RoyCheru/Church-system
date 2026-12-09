"""Phase 10: forms, public answers matched by phone, review before any change (ADR-049).

AC1 a contact-update response changes a member only after approval; AC2 an unmatched response
can become a new member.
"""

import io
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
import time_machine
from flask.testing import FlaskClient
from openpyxl import load_workbook
from sqlalchemy import func, select

from app import create_app
from app.extensions import db, limiter
from app.members.deletion import anonymise
from app.models import AuditLog, FormAnswer, FormResponse, Member, Notification, User
from tests.conftest import Headers, make_settings
from tests.factories import leader_of, make_department, make_member, make_user

Auth = Callable[[User], Headers]
NOW = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)  # Wed 9 Dec, 12:00 Nairobi


@pytest.fixture(autouse=True)
def frozen() -> Iterator[None]:
    with time_machine.travel(NOW, tick=False):
        yield


@pytest.fixture
def secretary() -> User:
    return make_user("secretary")


def new_form(
    client: FlaskClient, h: Headers, kind: str = "contact_update", **kw: Any
) -> dict[str, Any]:
    res = client.post(
        "/api/v1/forms",
        json={"title": "Update your contact details", "kind": kind, **kw},
        headers=h,
    )
    assert res.status_code == 201, res.get_json()
    body: dict[str, Any] = res.get_json()
    return body


def field_id(form: dict[str, Any], maps_to: str) -> str:
    return str(next(f["id"] for f in form["fields"] if f["maps_to"] == maps_to))


def save_fields(
    client: FlaskClient, h: Headers, form: dict[str, Any], fields: list[dict[str, Any]]
) -> tuple[int, dict[str, Any]]:
    res = client.patch(f"/api/v1/forms/{form['id']}", json={"fields": fields}, headers=h)
    return res.status_code, res.get_json()


def as_body(f: dict[str, Any]) -> dict[str, Any]:
    return {k: f[k] for k in ("id", "label", "type", "options", "required", "maps_to")}


def full_contact_form(client: FlaskClient, h: Headers) -> dict[str, Any]:
    """Name, phone, location (starters) + gender, year of birth, department interest."""
    form = new_form(client, h)
    fields = [as_body(f) for f in form["fields"] if not f["system"]] + [
        {"label": "Gender", "type": "choice", "maps_to": "gender", "required": False},
        {"label": "Year of birth", "type": "number", "maps_to": "birth_year"},
        {
            "label": "Which department would you like to join?",
            "type": "choice",
            "maps_to": "department",
        },
    ]
    code, body = save_fields(client, h, form, fields)
    assert code == 200, body
    return body


def submit(client: FlaskClient, form: dict[str, Any], answers: dict[str, Any], **kw: Any) -> Any:
    res = client.post(
        f"/api/v1/public/forms/{form['slug']}/responses", json={"answers": answers, **kw}
    )
    return res


def answer(form: dict[str, Any], **by_map: Any) -> dict[str, Any]:
    return {field_id(form, k): v for k, v in by_map.items()}


def only_response(client: FlaskClient, h: Headers, form: dict[str, Any]) -> dict[str, Any]:
    items = client.get(f"/api/v1/forms/{form['id']}/responses", headers=h).get_json()["items"]
    assert len(items) == 1
    r: dict[str, Any] = items[0]
    return r


# --- builder ---------------------------------------------------------------------------------


def test_new_contact_form_starts_linked_with_consent(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    form = new_form(client, auth(secretary), closes_on="2026-12-31")
    assert [(f["label"], f["maps_to"], f["required"]) for f in form["fields"]] == [
        ("Full name", "full_name", True),
        ("Phone number", "phone", True),
        ("Location", "location", True),
        (form["fields"][3]["label"], "consent", True),
    ]
    assert form["fields"][3]["system"] and form["fields"][3]["options"] == ["Yes", "No"]
    assert form["open"] and form["public_url"].endswith(f"/f/{form['slug']}")
    general = new_form(client, auth(secretary), kind="general", title="Youth camp")
    assert not any(f["system"] for f in general["fields"])


def test_builder_rules(client: FlaskClient, auth: Auth, secretary: User) -> None:
    h = auth(secretary)
    form = new_form(client, h)
    base = [as_body(f) for f in form["fields"] if not f["system"]]
    # Each link once; the type must suit it; choices need options.
    dup = [*base, {"label": "Where?", "type": "short_text", "maps_to": "location"}]
    assert save_fields(client, h, form, dup)[0] == 422
    wrong = [*base, {"label": "Born", "type": "short_text", "maps_to": "birth_year"}]
    assert save_fields(client, h, form, wrong)[0] == 422
    few = [*base, {"label": "Pick", "type": "choice", "options": ["Only one"]}]
    assert save_fields(client, h, form, few)[0] == 422
    # A contact form must keep a phone question; consent can't be linked by hand.
    assert save_fields(client, h, form, [base[0], base[2]])[0] == 422
    consent = [
        *base,
        {"label": "SMS?", "type": "choice", "maps_to": "consent", "options": ["Y", "N"]},
    ]
    assert save_fields(client, h, form, consent)[0] == 422
    # Reorder + add; the consent question is kept, last, even when left out.
    code, body = save_fields(
        client,
        h,
        form,
        [base[1], base[0], {"label": "Rate us", "type": "rating", "required": True}],
    )
    assert code == 200, body
    assert [f["label"] for f in body["fields"]][:3] == ["Phone number", "Full name", "Rate us"]
    assert body["fields"][-1]["system"] and len(body["fields"]) == 4
    # General forms may link only name and phone.
    general = new_form(client, h, kind="general", title="Feedback")
    gbase = [as_body(f) for f in general["fields"]]
    bad = [*gbase, {"label": "Where", "type": "short_text", "maps_to": "location"}]
    assert save_fields(client, h, general, bad)[0] == 422


def test_answered_question_is_removed_not_deleted(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    h = auth(secretary)
    form = new_form(client, h)
    form = save_fields(
        client,
        h,
        form,
        [as_body(f) for f in form["fields"] if not f["system"]]
        + [{"label": "Favourite song", "type": "short_text"}],
    )[1]
    song = next(f for f in form["fields"] if f["label"] == "Favourite song")
    res = submit(
        client,
        form,
        answer(
            form, full_name="Mary Akinyi", phone="0712 000 001", location="Kitusuru", consent="Yes"
        )
        | {song["id"]: "Amazing Grace"},
    )
    assert res.status_code == 201
    # Its type can't change now.
    changed = [as_body(f) for f in form["fields"] if not f["system"]]
    changed[-1]["type"] = "number"
    assert save_fields(client, h, form, changed)[0] == 422
    # Leaving it out removes it from the form; the answer stays (and is exported).
    code, body = save_fields(client, h, form, changed[:-1])
    assert code == 200 and all(f["label"] != "Favourite song" for f in body["fields"])
    public = client.get(f"/api/v1/public/forms/{form['slug']}").get_json()
    assert all(f["label"] != "Favourite song" for f in public["fields"])
    r = only_response(client, h, form)
    kept = next(a for a in r["answers"] if a["label"] == "Favourite song")
    assert kept["value"] == "Amazing Grace" and kept["removed"] is True


# --- public form -----------------------------------------------------------------------------


def test_public_form_validates_and_hides_links(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    form = full_contact_form(client, auth(secretary))
    make_department("Worship")
    public = client.get(f"/api/v1/public/forms/{form['slug']}")
    assert public.status_code == 200
    data = public.get_json()
    assert data["open"] and "maps_to" not in data["fields"][0]
    dept = next(f for f in data["fields"] if f["label"].startswith("Which department"))
    assert "Worship" in dept["options"]
    bad = submit(
        client,
        form,
        answer(form, full_name="", phone="12345", gender="Other", birth_year="1700", consent="Yes"),
    )
    assert bad.status_code == 422
    errors = bad.get_json()["error"]["details"]["fields"]
    for key in ("full_name", "phone", "location", "gender", "birth_year"):
        assert field_id(form, key) in errors, key
    assert db.session.scalar(select(func.count()).select_from(FormResponse)) == 0
    assert client.get("/api/v1/public/forms/nope").status_code == 404


def test_honeypot_and_closed_form(client: FlaskClient, auth: Auth, secretary: User) -> None:
    h = auth(secretary)
    form = new_form(client, h, kind="general", title="Feedback")
    fine = answer(form, full_name="Bot Person", phone="0712000009")
    assert submit(client, form, fine, website="http://spam.example").status_code == 201
    assert db.session.scalar(select(func.count()).select_from(FormResponse)) == 0
    client.patch(f"/api/v1/forms/{form['id']}", json={"open": False}, headers=h)
    assert submit(client, form, fine).status_code == 410
    closed = client.get(f"/api/v1/public/forms/{form['slug']}").get_json()
    assert closed["open"] is False and closed["fields"] == []
    # A close date in the past closes it too; reopening clears it.
    client.patch(f"/api/v1/forms/{form['id']}", json={"open": True}, headers=h)
    client.patch(f"/api/v1/forms/{form['id']}", json={"closes_on": "2026-12-08"}, headers=h)
    assert submit(client, form, fine).status_code == 410
    client.patch(f"/api/v1/forms/{form['id']}", json={"open": True}, headers=h)
    assert submit(client, form, fine).status_code == 201


def test_public_answers_rate_limited() -> None:
    app = create_app(make_settings(ratelimit_enabled=True, form_rate_limit="2 per minute"))
    try:
        with app.app_context():
            c = app.test_client()
            codes = [
                c.post("/api/v1/public/forms/none/responses", json={"answers": {}}).status_code
                for _ in range(3)
            ]
            assert codes == [404, 404, 429]
    finally:
        # The limiter is process-wide: leave it off and empty for the tests that follow.
        limiter.reset()
        limiter.enabled = False


# --- matching --------------------------------------------------------------------------------


def test_matching_one_several_none(client: FlaskClient, auth: Auth, secretary: User) -> None:
    h = auth(secretary)
    one = make_member("Mary Akinyi", "female", phone="+254712000001")
    make_member("Dad Otieno", phone="+254712000002")
    make_member("Mum Otieno", "female", phone="+254712000002")
    form = new_form(client, h)
    for name, phone in (
        ("Mary A", "0712 000 001"),
        ("Otieno", "254712000002"),
        ("New Person", "+254 712 999 999"),
    ):
        res = submit(
            client,
            form,
            answer(form, full_name=name, phone=phone, location="Banana", consent="Yes"),
        )
        assert res.status_code == 201 and res.get_json() == {"ok": True}  # says nothing more
    items = client.get(f"/api/v1/forms/{form['id']}/responses", headers=h).get_json()["items"]
    by = {r["phone"]: r for r in items}
    assert by["+254712000001"]["match_status"] == "matched"
    assert by["+254712000001"]["member"]["id"] == str(one.id)
    several = by["+254712000002"]
    assert several["match_status"] == "several" and len(several["candidates"]) == 2
    assert several["changes"] is None
    none = by["+254712999999"]
    assert none["match_status"] == "none" and none["can"] == {
        "approve": False,
        "reject": True,
        "convert": True,
    }
    # Choosing who answered shows that person's changes.
    dad = next(c for c in several["candidates"] if c["full_name"] == "Dad Otieno")
    detail = client.get(
        f"/api/v1/form-responses/{several['id']}?member_id={dad['id']}", headers=h
    ).get_json()
    assert {c["key"] for c in detail["changes"]} >= {"full_name", "location"}


# --- AC1: approval before any change -----------------------------------------------------------


def test_contact_update_applies_only_after_approval(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    h = auth(secretary)
    m = make_member("Mary Akinyi", "female", phone="+254712000001", location="Kitusuru")
    m.birth_year = 1980
    db.session.commit()
    form = full_contact_form(client, h)
    res = submit(
        client,
        form,
        answer(
            form,
            full_name="Mary Akinyi",
            phone="0712000001",
            location="Lower Kabete",
            birth_year="1985",
            consent="Yes",
        ),
    )
    assert res.status_code == 201
    db.session.expire_all()
    member = db.session.get(Member, m.id)
    assert member is not None
    assert (member.location, member.birth_year, member.consent_status) == (
        "Kitusuru",
        1980,
        "pending",
    )

    r = only_response(client, h, form)
    assert r["review_status"] == "pending"
    changes = {c["key"]: c for c in r["changes"]}
    assert set(changes) == {"location", "birth_year", "consent"}  # same name: no change
    assert changes["location"]["old"] == "Kitusuru" and changes["location"]["new"] == "Lower Kabete"

    # The Secretary unticks the year (R-47) and approves the rest.
    res = client.post(
        f"/api/v1/form-responses/{r['id']}/approve",
        json={"apply": ["location", "consent"]},
        headers=h,
    )
    assert res.status_code == 200, res.get_json()
    assert res.get_json()["review_status"] == "approved"
    db.session.expire_all()
    member = db.session.get(Member, m.id)
    assert member is not None
    assert member.location == "Lower Kabete" and member.birth_year == 1980
    assert member.consent_status == "given" and member.consent_method == "form"
    log = db.session.scalar(
        select(AuditLog).where(AuditLog.action == "member.updated", AuditLog.entity_id == str(m.id))
    )
    assert log is not None and log.before == {"location": "Kitusuru", "consent": "Not asked yet"}
    assert log.after is not None and log.after["source"] == "form"
    # Once reviewed it can't be approved again.
    again = client.post(f"/api/v1/form-responses/{r['id']}/approve", json={}, headers=h)
    assert again.status_code == 409


def test_reject_changes_nothing_and_no_opts_out(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    h = auth(secretary)
    m = make_member("Peter K", phone="+254712000003", location="Old place")
    form = new_form(client, h)
    submit(
        client,
        form,
        answer(form, full_name="Peter K", phone="0712000003", location="New", consent="No"),
    )
    r = only_response(client, h, form)
    res = client.post(
        f"/api/v1/form-responses/{r['id']}/reject", json={"note": "Not him"}, headers=h
    )
    assert res.status_code == 200 and res.get_json()["review_status"] == "rejected"
    db.session.expire_all()
    member = db.session.get(Member, m.id)
    assert member is not None and member.location == "Old place" and not member.sms_opt_out

    submit(
        client,
        form,
        answer(form, full_name="Peter K", phone="0712000003", location="Old place", consent="No"),
    )
    items = client.get(f"/api/v1/forms/{form['id']}/responses?status=pending", headers=h).get_json()
    second = items["items"][0]
    assert [c["key"] for c in second["changes"]] == ["consent"]
    client.post(
        f"/api/v1/form-responses/{second['id']}/approve", json={"apply": ["consent"]}, headers=h
    )
    db.session.expire_all()
    member = db.session.get(Member, m.id)
    assert member is not None and member.sms_opt_out is True


def test_several_needs_a_choice(client: FlaskClient, auth: Auth, secretary: User) -> None:
    h = auth(secretary)
    dad = make_member("Dad Otieno", phone="+254712000002", location="A")
    make_member("Mum Otieno", "female", phone="+254712000002", location="A")
    form = new_form(client, h)
    submit(
        client,
        form,
        answer(form, full_name="Dad Otieno", phone="0712000002", location="B", consent="Yes"),
    )
    r = only_response(client, h, form)
    res = client.post(
        f"/api/v1/form-responses/{r['id']}/approve", json={"apply": ["location"]}, headers=h
    )
    assert res.status_code == 422 and res.get_json()["error"]["code"] == "choose_member"
    res = client.post(
        f"/api/v1/form-responses/{r['id']}/approve",
        json={"apply": ["location"], "member_id": str(dad.id)},
        headers=h,
    )
    assert res.status_code == 200, res.get_json()
    db.session.expire_all()
    updated = db.session.get(Member, dad.id)
    assert updated is not None and updated.location == "B"


def test_department_interest_tells_leaders_adds_nobody(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    h = auth(secretary)
    worship = make_department("Worship")
    leader = leader_of(worship)
    m = make_member("Mary Akinyi", "female", phone="+254712000001", location="Kitusuru")
    form = full_contact_form(client, h)
    submit(
        client,
        form,
        answer(
            form,
            full_name="Mary Akinyi",
            phone="0712000001",
            location="Kitusuru",
            department="Worship",
            consent="Yes",
        ),
    )
    r = only_response(client, h, form)
    assert "department" in {c["key"] for c in r["changes"]}
    client.post(
        f"/api/v1/form-responses/{r['id']}/approve", json={"apply": ["department"]}, headers=h
    )
    note = db.session.scalar(
        select(Notification).where(
            Notification.user_id == leader.id, Notification.kind == "forms.department_interest"
        )
    )
    assert note is not None and note.title == "Mary Akinyi would like to join Worship"
    assert note.link == f"/members/{m.id}"
    detail = client.get(f"/api/v1/members/{m.id}", headers=h).get_json()
    assert not detail.get("departments")


# --- AC2: unmatched -> new member ------------------------------------------------------------


def test_unmatched_response_becomes_a_new_member(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    h = auth(secretary)
    form = full_contact_form(client, h)
    submit(
        client,
        form,
        answer(
            form,
            full_name="Grace Wambui",
            phone="0722 333 444",
            location="Banana",
            gender="Female",
            birth_year="1990",
            consent="Yes",
        ),
    )
    r = only_response(client, h, form)
    assert r["match_status"] == "none" and r["suggested"]["full_name"] == "Grace Wambui"
    assert (
        client.post(f"/api/v1/form-responses/{r['id']}/approve", json={}, headers=h).status_code
        == 422
    )
    res = client.post(
        f"/api/v1/form-responses/{r['id']}/convert", json={"status": "visitor"}, headers=h
    )
    assert res.status_code == 201, res.get_json()
    out = res.get_json()
    assert out["response"]["review_status"] == "converted"
    member = db.session.get(Member, uuid.UUID(out["member"]["id"]))
    assert member is not None
    assert (member.full_name, member.phone, member.location, member.gender, member.birth_year) == (
        "Grace Wambui",
        "+254722333444",
        "Banana",
        "female",
        1990,
    )
    assert member.source == "form" and member.status == "visitor"
    assert member.consent_status == "given" and member.consent_method == "form"
    assert db.session.scalar(
        select(AuditLog.id).where(
            AuditLog.action == "member.created", AuditLog.entity_id == str(member.id)
        )
    )
    # Converted once only.
    assert (
        client.post(f"/api/v1/form-responses/{r['id']}/convert", json={}, headers=h).status_code
        == 409
    )


def test_convert_warns_about_a_duplicate_name(
    client: FlaskClient, auth: Auth, secretary: User
) -> None:
    h = auth(secretary)
    make_member("Grace Wambui", "female", phone="+254711111111")
    form = new_form(client, h, kind="general", title="Camp")
    submit(client, form, answer(form, full_name="Grace Wambui", phone="0722333444"))
    r = only_response(client, h, form)
    res = client.post(
        f"/api/v1/form-responses/{r['id']}/convert", json={"gender": "female"}, headers=h
    )
    assert res.status_code == 409 and res.get_json()["error"]["code"] == "duplicate_member"
    res = client.post(
        f"/api/v1/form-responses/{r['id']}/convert",
        json={"gender": "female", "confirm_duplicate": True},
        headers=h,
    )
    assert res.status_code == 201
    # Without a gender answer, the Secretary must choose one.
    submit(client, form, answer(form, full_name="Sam New", phone="0733000000"))
    pending = client.get(
        f"/api/v1/forms/{form['id']}/responses?status=pending", headers=h
    ).get_json()
    sam = pending["items"][0]
    res = client.post(f"/api/v1/form-responses/{sam['id']}/convert", json={}, headers=h)
    assert res.status_code == 422


def test_general_form_is_marked_reviewed(client: FlaskClient, auth: Auth, secretary: User) -> None:
    h = auth(secretary)
    m = make_member("Brian Otieno", phone="+254712000004")
    form = new_form(client, h, kind="general", title="Youth camp registration")
    submit(client, form, answer(form, full_name="Brian", phone="0712000004"))
    r = only_response(client, h, form)
    assert r["member"]["id"] == str(m.id) and r["changes"] is None
    res = client.post(f"/api/v1/form-responses/{r['id']}/approve", json={}, headers=h)
    assert res.status_code == 200 and res.get_json()["review_status"] == "reviewed"
    linked = client.get(f"/api/v1/members/{m.id}/form-responses", headers=h).get_json()["items"]
    assert [x["form_title"] for x in linked] == ["Youth camp registration"]


# --- export, QR, anonymisation ---------------------------------------------------------------


def test_excel_export_and_qr(client: FlaskClient, auth: Auth, secretary: User) -> None:
    h = auth(secretary)
    m = make_member("Mary Akinyi", "female", phone="+254712000001")
    form = new_form(client, h)
    submit(
        client,
        form,
        answer(
            form, full_name="Mary Akinyi", phone="0712000001", location="Kitusuru", consent="Yes"
        ),
    )
    res = client.get(f"/api/v1/forms/{form['id']}/responses.xlsx", headers=h)
    assert res.status_code == 200
    ws = load_workbook(io.BytesIO(res.data)).active
    assert ws is not None
    rows = [[c.value for c in row] for row in ws.iter_rows()]
    assert rows[0][:4] == ["Submitted", "Full name", "Phone number", "Location"]
    assert rows[0][-2:] == ["Matched member", "Status"]
    assert rows[1][1:4] == ["Mary Akinyi", "+254712000001", "Kitusuru"]
    assert rows[1][-2:] == [m.full_name, "pending"]
    assert db.session.scalar(
        select(AuditLog.id).where(AuditLog.action == "form.responses_exported")
    )
    qr = client.get(f"/api/v1/forms/{form['id']}/qr.png", headers=h)
    assert qr.status_code == 200 and qr.data[:8] == b"\x89PNG\r\n\x1a\n"


def test_anonymisation_clears_answers(client: FlaskClient, auth: Auth, secretary: User) -> None:
    h = auth(secretary)
    m = make_member("Mary Akinyi", "female", phone="+254712000001")
    form = new_form(client, h)
    submit(
        client,
        form,
        answer(
            form, full_name="Mary Akinyi", phone="0712000001", location="Kitusuru", consent="Yes"
        ),
    )
    anonymise(m, make_user("bishop"), uuid.uuid4())
    db.session.commit()
    assert db.session.scalar(select(func.count()).select_from(FormAnswer)) == 0
    r = db.session.scalar(select(FormResponse))
    assert r is not None and r.phone is None and r.matched_member_id is None


def test_delete_form(client: FlaskClient, auth: Auth, secretary: User) -> None:
    h = auth(secretary)
    form = new_form(client, h)
    assert client.delete(f"/api/v1/forms/{form['id']}", headers=h).status_code == 204
    assert client.get(f"/api/v1/forms/{form['id']}", headers=h).status_code == 404
    assert client.get(f"/api/v1/public/forms/{form['slug']}").status_code == 404
    assert client.get("/api/v1/forms", headers=h).get_json()["items"] == []


# --- permissions -----------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["gate_usher", "treasurer", "super_admin", "department_leader"])
def test_only_forms_managers(client: FlaskClient, auth: Auth, secretary: User, role: str) -> None:
    form = new_form(client, auth(secretary))
    dept = make_department()
    user = make_user(role, departments=[dept]) if role == "department_leader" else make_user(role)
    h = auth(user)
    fid = form["id"]
    for method, path in (
        ("get", "/api/v1/forms"),
        ("post", "/api/v1/forms"),
        ("get", f"/api/v1/forms/{fid}"),
        ("patch", f"/api/v1/forms/{fid}"),
        ("delete", f"/api/v1/forms/{fid}"),
        ("get", f"/api/v1/forms/{fid}/responses"),
        ("get", f"/api/v1/forms/{fid}/responses.xlsx"),
        ("get", f"/api/v1/forms/{fid}/qr.png"),
    ):
        res = getattr(client, method)(path, json={}, headers=h)
        assert res.status_code == 403, (role, method, path)


def test_review_needs_members_edit(client: FlaskClient, auth: Auth, secretary: User) -> None:
    from app.authz.core import invalidate_permissions_cache
    from app.models import Role, RolePermission

    h = auth(secretary)
    make_member("Mary Akinyi", "female", phone="+254712000001")
    form = new_form(client, h)
    submit(
        client,
        form,
        answer(form, full_name="Mary", phone="0712000001", location="X", consent="Yes"),
    )
    r = only_response(client, h, form)
    # A custom role with forms.manage only can read answers but not review them.
    role = Role(name="Forms helper", description="", system_key=None)
    db.session.add(role)
    db.session.flush()
    db.session.add(RolePermission(role_id=role.id, permission_key="forms.manage"))
    helper = make_user()
    from app.models import UserRole

    db.session.add(UserRole(user_id=helper.id, role_id=role.id, scope="church"))
    db.session.commit()
    invalidate_permissions_cache()
    hh = auth(helper)
    assert client.get(f"/api/v1/forms/{form['id']}/responses", headers=hh).status_code == 200
    item = client.get(f"/api/v1/form-responses/{r['id']}", headers=hh).get_json()
    assert item["can"] == {"approve": False, "reject": False, "convert": False}
    for action in ("approve", "reject", "convert"):
        res = client.post(f"/api/v1/form-responses/{r['id']}/{action}", json={}, headers=hh)
        assert res.status_code == 403, action
