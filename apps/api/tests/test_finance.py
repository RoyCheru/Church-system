"""Phase 9: collections, two-person verification, totals and individual giving (ADR-048).

AC1 same person can't count and verify; AC2 Super Admin and leaders 403 on every finance
endpoint; AC3 every individual-giving read is audited.
"""

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from typing import Any

import pytest
import time_machine
from flask.testing import FlaskClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import AuditLog, Collection, Notification, User
from tests.conftest import Headers
from tests.factories import make_department, make_member, make_user

Auth = Callable[[User], Headers]
NOW = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)  # Wed 9 Dec, 12:00 Nairobi
ZERO = "00000000-0000-0000-0000-000000000000"


@pytest.fixture(autouse=True)
def frozen() -> Iterator[None]:
    with time_machine.travel(NOW, tick=False):
        yield


@pytest.fixture
def bishop() -> User:
    return make_user("bishop")


@pytest.fixture
def treasurer() -> User:
    return make_user("treasurer")


def record(
    client: FlaskClient, h: Headers, verifier: User, **kw: Any
) -> tuple[int, dict[str, Any]]:
    body: dict[str, Any] = {
        "date": "2026-12-06",
        "type": "offering",
        "amount_cents": 3_120_000,
        "method": "cash",
        "verifier_id": str(verifier.id),
        **kw,
    }
    res = client.post("/api/v1/collections", json=body, headers=h)
    return res.status_code, res.get_json()


def ok(client: FlaskClient, h: Headers, verifier: User, **kw: Any) -> dict[str, Any]:
    code, body = record(client, h, verifier, **kw)
    assert code == 201, body
    return body


# --- AC1: two people --------------------------------------------------------------------------


def test_counter_cannot_verify_own_entry(
    client: FlaskClient, auth: Auth, bishop: User, treasurer: User
) -> None:
    code, body = record(client, auth(treasurer), treasurer)
    assert code == 422 and body["error"]["code"] == "same_person"
    c = ok(client, auth(treasurer), bishop)
    assert c["status"] == "pending_verification" and c["can"]["verify"] is False
    # Even if the counter somehow became the named verifier, the database refuses.
    with pytest.raises(IntegrityError):
        db.session.execute(
            text("UPDATE collections SET verified_by = counted_by WHERE id = :id"),
            {"id": c["id"]},
        )
        db.session.flush()
    db.session.rollback()
    res = client.post(f"/api/v1/collections/{c['id']}/verify", headers=auth(treasurer))
    assert res.status_code == 403


def test_only_the_named_verifier_confirms_and_is_notified(
    client: FlaskClient, auth: Auth, bishop: User, treasurer: User
) -> None:
    other = make_user("treasurer")
    c = ok(client, auth(treasurer), bishop)
    note = db.session.scalar(select(Notification).where(Notification.kind == "finance.verify"))
    assert note is not None and note.user_id == bishop.id
    assert "KES 31,200" in note.title
    assert (
        client.post(f"/api/v1/collections/{c['id']}/verify", headers=auth(other)).status_code == 403
    )
    res = client.post(f"/api/v1/collections/{c['id']}/verify", headers=auth(bishop))
    assert res.status_code == 200 and res.get_json()["status"] == "verified"
    again = client.post(f"/api/v1/collections/{c['id']}/verify", headers=auth(bishop))
    assert again.status_code == 409
    actions = set(
        db.session.scalars(select(AuditLog.action).where(AuditLog.entity == "collection"))
    )
    assert actions == {"collection.created", "collection.verified"}


def test_verifier_must_hold_verify_at_church_scope(
    client: FlaskClient, auth: Auth, treasurer: User
) -> None:
    secretary = make_user("secretary")
    code, body = record(client, auth(treasurer), secretary)
    assert code == 422 and "verifier_id" in body["error"]["details"]["fields"]
    inactive = make_user("treasurer", is_active=False)
    assert record(client, auth(treasurer), inactive)[0] == 422


# --- R-44: edits and locking -----------------------------------------------------------------


def test_counter_edits_pending_reassigns_and_verified_is_locked(
    client: FlaskClient, auth: Auth, bishop: User, treasurer: User
) -> None:
    other = make_user("treasurer")
    c = ok(client, auth(treasurer), bishop)
    h = auth(treasurer)
    res = client.patch(
        f"/api/v1/collections/{c['id']}",
        json={"amount_cents": 3_150_000, "verifier_id": str(other.id)},
        headers=h,
    )
    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    assert body["amount_cents"] == 3_150_000 and body["status"] == "pending_verification"
    assert body["verified_by"]["id"] == str(other.id)
    kinds = [
        n.kind
        for n in db.session.scalars(select(Notification).where(Notification.user_id == bishop.id))
    ]
    assert "finance.reassigned" in kinds
    log = db.session.scalar(select(AuditLog).where(AuditLog.action == "collection.updated"))
    assert log is not None and log.before["amount_cents"] == 3_120_000  # type: ignore[index]
    # Someone else can't edit it; the verifier can't either.
    assert (
        client.patch(
            f"/api/v1/collections/{c['id']}", json={"amount_cents": 1}, headers=auth(other)
        ).status_code
        == 403
    )
    assert (
        client.post(f"/api/v1/collections/{c['id']}/verify", headers=auth(other)).status_code == 200
    )
    locked = client.patch(f"/api/v1/collections/{c['id']}", json={"amount_cents": 1}, headers=h)
    assert locked.status_code == 409


def test_reject_pending_by_verifier_and_verified_by_bishop_only(
    client: FlaskClient, auth: Auth, bishop: User, treasurer: User
) -> None:
    other = make_user("treasurer")
    a = ok(client, auth(treasurer), other)
    res = client.post(
        f"/api/v1/collections/{a['id']}/reject",
        json={"reason": "Counted twice"},
        headers=auth(other),
    )
    assert res.status_code == 200 and res.get_json()["status"] == "rejected"
    note = db.session.scalar(select(Notification).where(Notification.kind == "finance.rejected"))
    assert note is not None and note.user_id == treasurer.id

    b = ok(client, auth(treasurer), other, type="tithe", amount_cents=500_000)
    client.post(f"/api/v1/collections/{b['id']}/verify", headers=auth(other))
    # The verifier (a Treasurer, no view_totals) can't reject a verified entry; the Bishop can.
    assert (
        client.post(
            f"/api/v1/collections/{b['id']}/reject",
            json={"reason": "Wrong amount"},
            headers=auth(other),
        ).status_code
        == 403
    )
    res = client.post(
        f"/api/v1/collections/{b['id']}/reject",
        json={"reason": "Wrong amount"},
        headers=auth(bishop),
    )
    assert res.status_code == 200
    assert res.get_json()["rejected_by"] is not None
    assert (
        db.session.scalar(select(Collection).where(Collection.id == uuid.UUID(b["id"]))) is not None
    )


def test_mpesa_reference_required_and_unique(
    client: FlaskClient, auth: Auth, bishop: User, treasurer: User
) -> None:
    h = auth(treasurer)
    assert record(client, h, bishop, method="mpesa")[0] == 422
    assert record(client, h, bishop, method="cash", mpesa_ref="SLK4H7Q2TX")[0] == 422
    ok(client, h, bishop, method="mpesa", mpesa_ref="slk4h7q2tx")
    code, body = record(client, h, bishop, method="mpesa", mpesa_ref="SLK4H7Q2TX")
    assert code == 409 and body["error"]["code"] == "duplicate_mpesa_ref"
    assert record(client, h, bishop, date="2026-12-10")[0] == 422  # future
    assert record(client, h, bishop, amount_cents=0)[0] == 422


# --- totals ----------------------------------------------------------------------------------


def test_summary_counts_verified_only_with_trend(
    client: FlaskClient, auth: Auth, bishop: User, treasurer: User
) -> None:
    def verified(day: str, kind: str, cents: int) -> None:
        c = ok(client, auth(treasurer), bishop, date=day, type=kind, amount_cents=cents)
        client.post(f"/api/v1/collections/{c['id']}/verify", headers=auth(bishop))

    verified("2026-11-29", "tithe", 1_000_000)
    verified("2026-12-06", "tithe", 800_000)
    verified("2026-12-06", "offering", 400_000)
    ok(client, auth(treasurer), bishop, date="2026-12-06", type="building_fund", amount_cents=99_00)
    s = client.get("/api/v1/finance/summary?month=2026-12", headers=auth(bishop)).get_json()
    assert s["total_cents"] == 1_200_000 and s["change_percent"] == 20
    assert s["pending_cents"] == 9_900 and s["pending_count"] == 1
    by = {t["type"]: t["total_cents"] for t in s["by_type"]}
    assert by["tithe"] == 800_000 and by["building_fund"] == 0
    assert [t["month"] for t in s["trend"]][-2:] == ["2026-11", "2026-12"]
    dash = client.get("/api/v1/dashboard", headers=auth(bishop)).get_json()
    card = next(w for w in dash["widgets"] if w["key"] == "finance_month")
    assert card["data"]["total_cents"] == 1_200_000 and card["data"]["available"] is True


def test_treasurer_sees_entries_not_totals_and_names_rule(
    client: FlaskClient, auth: Auth, bishop: User, treasurer: User
) -> None:
    giver = make_member("Mary Akinyi", "female")
    other = make_user("treasurer")
    c = ok(client, auth(bishop), other, type="tithe", member_id=str(giver.id))
    assert client.get("/api/v1/finance/summary", headers=auth(treasurer)).status_code == 403
    items = client.get("/api/v1/collections?month=2026-12", headers=auth(treasurer)).get_json()[
        "items"
    ]
    assert items[0]["named"] is True and items[0]["member_name"] is None  # not theirs
    mine = client.get(f"/api/v1/collections/{c['id']}", headers=auth(other)).get_json()
    assert mine["member_name"] == "Mary Akinyi"  # the verifier of this entry
    assert (
        client.get(f"/api/v1/collections/{c['id']}", headers=auth(bishop)).get_json()["member_name"]
        == "Mary Akinyi"
    )
    waiting = client.get("/api/v1/collections?status=mine", headers=auth(other)).get_json()
    assert [w["id"] for w in waiting["items"]] == [c["id"]]


def test_options_and_member_search(
    client: FlaskClient, auth: Auth, bishop: User, treasurer: User
) -> None:
    make_member("Mary Akinyi", "female")
    opts = client.get("/api/v1/finance/options?date=2026-12-06", headers=auth(treasurer)).get_json()
    assert [v["id"] for v in opts["verifiers"]] == [str(bishop.id)]  # not themselves
    assert len(opts["types"]) == 5
    found = client.get("/api/v1/finance/members?q=akin", headers=auth(treasurer)).get_json()
    assert [m["name"] for m in found["items"]] == ["Mary Akinyi"]
    assert set(found["items"][0]) == {"id", "name"}


# --- AC3: individual giving is audited --------------------------------------------------------


def test_every_giving_read_and_statement_is_audited(
    client: FlaskClient, auth: Auth, bishop: User, treasurer: User
) -> None:
    giver = make_member("Mary Akinyi", "female")
    for day, cents in (("2026-11-01", 500_000), ("2026-12-06", 250_000)):
        c = ok(
            client,
            auth(treasurer),
            bishop,
            date=day,
            type="tithe",
            amount_cents=cents,
            member_id=str(giver.id),
        )
        client.post(f"/api/v1/collections/{c['id']}/verify", headers=auth(bishop))
    ok(client, auth(treasurer), bishop, type="tithe", amount_cents=1, member_id=str(giver.id))
    h = auth(bishop)
    g = client.get(f"/api/v1/members/{giver.id}/giving?year=2026", headers=h).get_json()
    assert g["total_cents"] == 750_000 and len(g["gifts"]) == 2  # pending not counted
    assert g["months"][10]["total_cents"] == 500_000
    client.get(f"/api/v1/members/{giver.id}/giving", headers=h)
    pdf = client.get(f"/api/v1/members/{giver.id}/giving/statement.pdf?year=2026", headers=h)
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF")
    logs = db.session.scalars(
        select(AuditLog).where(AuditLog.entity_id == str(giver.id)).order_by(AuditLog.at)
    ).all()
    assert [a.action for a in logs] == [
        "giving.viewed",
        "giving.viewed",
        "giving.statement_downloaded",
    ]
    assert all(a.actor_id == bishop.id for a in logs)
    member = client.get(f"/api/v1/members/{giver.id}", headers=h).get_json()
    assert member["can"]["view_giving"] is True


def test_export_includes_giving_only_with_view_individual(
    client: FlaskClient, auth: Auth, bishop: User, treasurer: User
) -> None:
    giver = make_member("Mary Akinyi", "female")
    c = ok(client, auth(treasurer), bishop, type="tithe", member_id=str(giver.id))
    client.post(f"/api/v1/collections/{c['id']}/verify", headers=auth(bishop))
    with_giving = client.get(f"/api/v1/members/{giver.id}/export", headers=auth(bishop)).get_json()
    assert with_giving["giving"][0]["amount_cents"] == 3_120_000
    sec = client.get(f"/api/v1/members/{giver.id}/export", headers=auth(make_user("secretary")))
    assert "giving" not in sec.get_json()


def test_general_audit_log_hides_finance_from_super_admin(
    client: FlaskClient, auth: Auth, bishop: User, treasurer: User
) -> None:
    ok(client, auth(treasurer), bishop)
    admin = make_user("super_admin")
    items = client.get("/api/v1/audit-logs?page_size=100", headers=auth(admin)).get_json()["items"]
    assert not any(a["entity"] == "collection" for a in items)
    mine = client.get("/api/v1/audit-logs?page_size=100", headers=auth(bishop)).get_json()["items"]
    assert any(a["entity"] == "collection" for a in mine)
    fin = client.get("/api/v1/finance/audit", headers=auth(bishop)).get_json()["items"]
    assert fin[0]["action"] == "collection.created" and fin[0]["actor"]


# --- AC2: nobody else gets in -----------------------------------------------------------------

ENDPOINTS = [
    ("GET", "/api/v1/finance/summary"),
    ("GET", "/api/v1/collections"),
    ("GET", f"/api/v1/collections/{ZERO}"),
    ("POST", "/api/v1/collections"),
    ("PATCH", f"/api/v1/collections/{ZERO}"),
    ("POST", f"/api/v1/collections/{ZERO}/verify"),
    ("POST", f"/api/v1/collections/{ZERO}/reject"),
    ("GET", "/api/v1/finance/options"),
    ("GET", "/api/v1/finance/members?q=ma"),
    ("GET", "/api/v1/finance/audit"),
    ("GET", "/api/v1/members/{member}/giving"),
    ("GET", "/api/v1/members/{member}/giving/statement.pdf"),
]


@pytest.mark.parametrize(
    "role_key",
    ["super_admin", "department_leader", "assistant_department_leader", "secretary", "gate_usher"],
)
def test_no_finance_access_by_default(client: FlaskClient, auth: Auth, role_key: str) -> None:
    scoped = role_key.endswith("department_leader")
    user = make_user(role_key, departments=[make_department()] if scoped else None)
    member = make_member()
    h = auth(user)
    for method, path in ENDPOINTS:
        res = client.open(path.format(member=member.id), method=method, json={}, headers=h)
        assert res.status_code == 403, f"{role_key} {method} {path} -> {res.status_code}"
    assert db.session.scalar(select(AuditLog).where(AuditLog.action.like("giving.%"))) is None


def test_department_scoped_treasurer_is_refused(client: FlaskClient, auth: Auth) -> None:
    h = auth(make_user("treasurer", departments=[make_department()]))
    assert client.get("/api/v1/collections", headers=h).status_code == 403


def test_dates_by_month(client: FlaskClient, auth: Auth, bishop: User, treasurer: User) -> None:
    ok(client, auth(treasurer), bishop, date="2026-11-30")
    ok(client, auth(treasurer), bishop, date="2026-12-01")
    nov = client.get("/api/v1/collections?month=2026-11", headers=auth(bishop)).get_json()
    assert [i["date"] for i in nov["items"]] == ["2026-11-30"]
    assert date(2026, 12, 1).isoformat() in {
        i["date"]
        for i in client.get("/api/v1/collections", headers=auth(bishop)).get_json()["items"]
    }
