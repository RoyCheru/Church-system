"""Phase 8: SMS through the gateway (PRD 5.13, ADR-046, ADR-047), with the mock provider.

AC1 (adapted to R-40): signed gateway reports move recipients to sent/delivered/failed.
AC2: retried ticks never send twice. AC3: opted-out members are never messaged.
"""

import hashlib
import hmac
import json
import threading
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import time_machine
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import select

from app.extensions import db
from app.jobs import runner
from app.messaging import service as svc
from app.messaging import text as tx
from app.models import (
    AuditLog,
    Member,
    Message,
    MessageRecipient,
    Notification,
    SmsGatewayState,
    User,
)
from app.providers.sms import MockSms, SendResult
from tests.conftest import Headers
from tests.factories import make_department, make_member, make_user

Auth = Callable[[User], Headers]
NOW = datetime(2026, 12, 16, 7, 0, tzinfo=UTC)  # Wed 10:00 Nairobi
KEY = "test-signing-key"


@pytest.fixture(autouse=True)
def frozen() -> Iterator[None]:
    with time_machine.travel(NOW, tick=False):
        yield


@pytest.fixture
def gateway(app: Flask, monkeypatch: pytest.MonkeyPatch) -> MockSms:
    mock = MockSms()
    monkeypatch.setitem(app.extensions, "sms", mock)
    monkeypatch.setattr(app.extensions["settings"], "android_sms_signing_key", KEY)
    return mock


@pytest.fixture
def secretary() -> User:
    return make_user("secretary")


_phone = iter(range(10_000, 99_999))


def person(name: str = "Grace Wanjiru", **kw: Any) -> Member:
    kw.setdefault("phone", f"+2547110{next(_phone):05d}")
    return make_member(name, gender=str(kw.pop("gender", "female")), **kw)


def send(
    client: FlaskClient, h: Headers, audience: dict[str, object], **kw: object
) -> dict[str, Any]:
    res = client.post(
        "/api/v1/messages",
        json={"audience": audience, "body": "Hello {first_name}", **kw},
        headers=h,
    )
    body: dict[str, Any] = res.get_json()
    assert res.status_code == 201, body
    return body


def recipients(message_id: str) -> list[MessageRecipient]:
    return list(
        db.session.scalars(
            select(MessageRecipient).where(MessageRecipient.message_id == uuid.UUID(message_id))
        )
    )


def signed(
    body: dict[str, object], ts: int | None = None, key: str = KEY
) -> tuple[bytes, dict[str, str]]:
    raw = json.dumps(body).encode()
    stamp = str(ts if ts is not None else int(NOW.timestamp()))
    sig = hmac.new(key.encode(), raw + stamp.encode(), hashlib.sha256).hexdigest()
    return raw, {"X-Signature": sig, "X-Timestamp": stamp, "Content-Type": "application/json"}


def report(
    client: FlaskClient, event: str, payload: dict[str, object], ts: int | None = None
) -> int:
    raw, headers = signed({"event": event, "payload": payload, "id": "e1", "deviceId": "d"}, ts)
    return client.post("/api/v1/webhooks/sms/android", data=raw, headers=headers).status_code


# --- text -------------------------------------------------------------------------------------


def test_units_gsm_and_unicode_count_the_opt_out_line() -> None:
    assert tx.units("a" * 160) == tx.Units(160, 1, False)
    assert tx.units("a" * 161).units == 2
    assert tx.units("a" * 306).units == 2 and tx.units("a" * 307).units == 3
    assert tx.units("€" * 80).chars == 160  # extension characters count twice
    assert tx.units("Habari 🙏").unicode
    assert tx.units("ü" * 70).units == 1  # in the GSM alphabet
    assert tx.units("ś" * 71).units == 2
    text = tx.render("Hello {first_name}, see you at {church}", {"first_name": "Ruth"})
    assert text == "Hello Ruth, see you at {church}" + tx.OPT_OUT
    assert tx.first_name("Pastor Ruth Nyambura") == "Ruth"


# --- AC2: no duplicates ----------------------------------------------------------------------


def test_send_now_hands_over_once_each_and_retried_ticks_add_nothing(
    client: FlaskClient, auth: Auth, secretary: User, gateway: MockSms, app: Flask
) -> None:
    for i in range(5):
        person(f"Woman {i}")
    msg = send(client, auth(secretary), {"kind": "women"})
    assert msg["status"] == "sending" and msg["counts"]["total"] == 5
    assert len(gateway.sent) == 5
    assert {t for _, _, t in gateway.sent} >= {"Hello Woman" + tx.OPT_OUT}
    for _ in range(3):
        svc.dispatch()
        runner.tick(5)
    assert len(gateway.sent) == 5
    ids = [i for i, _, _ in gateway.sent]
    assert sorted(ids) == sorted(str(r.id) for r in recipients(msg["id"]))
    log = db.session.scalar(select(AuditLog).where(AuditLog.action == "message.sent"))
    assert log is not None and log.actor_id == secretary.id


def test_people_list_shows_each_recipient_by_status(
    client: FlaskClient, auth: Auth, secretary: User, gateway: MockSms
) -> None:
    """The message screen's People section (it failed with a 500 when anyone was on it)."""
    for name in ("Ann Woman", "Beth Woman"):
        person(name)
    headers = auth(secretary)
    msg = send(client, headers, {"kind": "women"})
    res = client.get(f"/api/v1/messages/{msg['id']}/recipients?page_size=200", headers=headers)
    assert res.status_code == 200
    body = res.get_json()
    assert [r["name"] for r in body["items"]] == ["Ann Woman", "Beth Woman"]
    assert body["total"] == 2 and all(r["phone"] for r in body["items"])
    sent = client.get(f"/api/v1/messages/{msg['id']}/recipients?status=sent", headers=headers)
    assert sent.status_code == 200
    bad = client.get(f"/api/v1/messages/{msg['id']}/recipients?status=nope", headers=headers)
    assert bad.status_code == 422


def test_batches_resume_after_a_crash_without_resending(
    client: FlaskClient,
    auth: Auth,
    secretary: User,
    gateway: MockSms,
    app: Flask,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(app.extensions["settings"], "sms_batch_per_tick", 3)
    for i in range(7):
        person(f"Woman {i}")
    msg = send(client, auth(secretary), {"kind": "women"})
    assert len(gateway.sent) == 3  # first batch at once

    # The process dies after the gateway accepted #4 but before we saved it.
    real_send = gateway.send

    def crash_after(mid: str, phone: str, text: str) -> SendResult:
        real_send(mid, phone, text)
        raise RuntimeError("worker killed")

    monkeypatch.setattr(gateway, "send", crash_after)
    with pytest.raises(RuntimeError):
        svc.hand_over(3)
    db.session.rollback()
    monkeypatch.setattr(gateway, "send", real_send)
    assert len(gateway.sent) == 4

    svc.dispatch()  # the rest; #4 is offered again and the gateway refuses the repeat id
    svc.dispatch()
    assert len(gateway.sent) == 7
    rs = recipients(msg["id"])
    assert {r.status for r in rs} == {"submitted"}
    assert len({i for i, _, _ in gateway.sent}) == 7


def test_gateway_busy_pauses_and_keeps_the_rest_queued(
    client: FlaskClient, auth: Auth, secretary: User, gateway: MockSms
) -> None:
    for i in range(4):
        person(f"Woman {i}")
    gateway.fail_next_temporarily = 1
    msg = send(client, auth(secretary), {"kind": "women"})
    assert len(gateway.sent) == 0
    assert msg["counts"]["queued"] == 4
    svc.dispatch()
    assert len(gateway.sent) == 4


def test_two_dispatchers_never_take_the_same_person(
    app: Flask,
    client: FlaskClient,
    auth: Auth,
    secretary: User,
    gateway: MockSms,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(app.extensions["settings"], "sms_batch_per_tick", 0)
    for i in range(12):
        person(f"Woman {i}")
    send(client, auth(secretary), {"kind": "women"})
    assert gateway.sent == []
    calls: list[str] = []
    lock = threading.Lock()

    def slow_send(mid: str, phone: str, text: str) -> SendResult:
        with lock:
            calls.append(mid)
        return SendResult("submitted")

    monkeypatch.setattr(gateway, "send", slow_send)

    def worker() -> None:
        with app.app_context():
            svc.hand_over(12)
            db.session.remove()

    threads = [threading.Thread(target=worker) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 12 and len(set(calls)) == 12


# --- AC3: opt-outs ---------------------------------------------------------------------------


def test_opted_out_withdrawn_and_no_phone_are_skipped_never_sent(
    client: FlaskClient, auth: Auth, secretary: User, gateway: MockSms
) -> None:
    ok = person("Pending Consent", consent_status="pending")  # R-42: pending may receive
    person("Opted Out", sms_opt_out=True)
    person("Withdrawn", consent_status="withdrawn")
    person("No Phone", phone=None)
    h = auth(secretary)
    pv = client.post(
        "/api/v1/messages/preview", json={"audience": {"kind": "women"}, "body": "Hi"}, headers=h
    ).get_json()
    assert pv["people"] == 4 and pv["recipients"] == 1
    assert pv["skipped"] == {"opted_out": 1, "consent_withdrawn": 1, "no_phone": 1}
    msg = send(client, h, {"kind": "women"})
    assert [p for _, p, _ in gateway.sent] == [ok.phone]
    assert msg["counts"]["skipped"] == 3
    svc.dispatch()
    assert len(gateway.sent) == 1


def test_reply_stop_opts_out(
    client: FlaskClient, auth: Auth, secretary: User, gateway: MockSms
) -> None:
    m = person("Mary Akinyi", phone="+254711222333")
    assert report(client, "sms:received", {"sender": "0711222333", "message": " stop "}) == 200
    db.session.refresh(m)
    assert m.sms_opt_out is True
    send_res = client.post(
        "/api/v1/messages",
        json={"audience": {"kind": "women"}, "body": "Hi"},
        headers=auth(secretary),
    )
    assert send_res.status_code == 422  # nobody left to message
    assert gateway.sent == []


def test_nobody_reachable_is_refused(
    client: FlaskClient, auth: Auth, secretary: User, gateway: MockSms
) -> None:
    person("No Phone", phone=None)
    res = client.post(
        "/api/v1/messages",
        json={"audience": {"kind": "women"}, "body": "Hi"},
        headers=auth(secretary),
    )
    assert res.status_code == 422 and res.get_json()["error"]["code"] == "no_recipients"


# --- AC1: delivery reports -------------------------------------------------------------------


def test_signed_reports_move_recipients_forward_only(
    client: FlaskClient, auth: Auth, secretary: User, gateway: MockSms
) -> None:
    person("A One")
    person("B Two")
    person("C Three", phone="+254711000999")  # the mock fails numbers ending 999
    msg = send(client, auth(secretary), {"kind": "women"})
    rs = {r.phone: r for r in recipients(msg["id"])}
    failed_now = rs["+254711000999"]
    assert failed_now.status == "failed" and failed_now.failure_reason
    a, b = (r for p, r in rs.items() if p != "+254711000999")
    assert report(client, "sms:sent", {"messageId": str(a.id)}) == 200
    assert report(client, "sms:delivered", {"messageId": str(a.id)}) == 200
    assert report(client, "sms:sent", {"messageId": str(a.id)}) == 200  # late: ignored
    assert report(client, "sms:failed", {"messageId": str(b.id), "reason": "No service"}) == 200
    db.session.expire_all()
    assert db.session.get(MessageRecipient, a.id).status == "delivered"  # type: ignore[union-attr]
    rb = db.session.get(MessageRecipient, b.id)
    assert rb is not None and rb.status == "failed" and rb.failure_reason == "No service"
    svc.dispatch()
    body = client.get(f"/api/v1/messages/{msg['id']}", headers=auth(secretary)).get_json()
    assert body["status"] == "done"
    assert (body["counts"]["delivered"], body["counts"]["failed"]) == (1, 2)
    assert report(client, "sms:delivered", {"messageId": str(uuid.uuid4())}) == 200  # unknown


def test_bad_signature_or_old_timestamp_is_refused(client: FlaskClient, gateway: MockSms) -> None:
    raw, headers = signed({"event": "system:ping", "payload": {}}, key="wrong")
    assert client.post("/api/v1/webhooks/sms/android", data=raw, headers=headers).status_code == 401
    old = int((NOW - timedelta(minutes=6)).timestamp())
    assert report(client, "system:ping", {}, ts=old) == 401
    assert client.post("/api/v1/webhooks/sms/android", data=b"{}").status_code == 401
    raw, headers = signed({"nope": 1})
    assert client.post("/api/v1/webhooks/sms/android", data=raw, headers=headers).status_code == 400


def test_poll_closes_reports_that_never_came(
    client: FlaskClient, auth: Auth, secretary: User, gateway: MockSms
) -> None:
    person("A One")
    msg = send(client, auth(secretary), {"kind": "women"})
    svc.dispatch()
    assert recipients(msg["id"])[0].status == "submitted"  # too soon to ask
    with time_machine.travel(NOW + timedelta(minutes=31), tick=False):
        svc.dispatch()
    db.session.expire_all()
    assert recipients(msg["id"])[0].status == "delivered"
    m = db.session.get(Message, uuid.UUID(msg["id"]))
    assert m is not None and m.status == "done"


# --- phone health ----------------------------------------------------------------------------


def test_quiet_phone_blocks_send_now_allows_schedule_and_alerts_once(
    client: FlaskClient, auth: Auth, secretary: User, gateway: MockSms
) -> None:
    person("A One")
    admin = make_user("super_admin")
    gateway.online = False
    h = auth(secretary)
    res = client.post(
        "/api/v1/messages", json={"audience": {"kind": "women"}, "body": "Hi"}, headers=h
    )
    assert res.status_code == 409
    err = res.get_json()["error"]
    assert err["details"]["reason"] == "phone_offline"
    assert "schedule" in err["message"]
    status = client.get("/api/v1/messaging/status", headers=h).get_json()
    assert status["healthy"] is False and "hasn't checked in" in status["message"]
    later = (NOW + timedelta(hours=2)).isoformat()
    msg = send(client, h, {"kind": "women"}, schedule_at=later)
    assert msg["status"] == "scheduled" and gateway.sent == []
    svc.dispatch()
    svc.dispatch()
    alerts = db.session.scalars(
        select(Notification).where(Notification.kind == "messaging.phone_quiet")
    ).all()
    assert {n.user_id for n in alerts} == {admin.id, secretary.id}  # once each

    gateway.online = True
    with time_machine.travel(NOW + timedelta(hours=2, minutes=1), tick=False):
        out = svc.dispatch()
    assert out["healthy"] and out["started"] == 1 and len(gateway.sent) == 1
    state = db.session.get(SmsGatewayState, 1)
    assert state is not None and state.stale is False


def test_ping_webhook_counts_as_checking_in(
    client: FlaskClient, auth: Auth, secretary: User, gateway: MockSms
) -> None:
    gateway.online = False
    svc.refresh_health(NOW)
    assert report(client, "system:ping", {"health": {"status": "pass"}}) == 200
    status = client.get("/api/v1/messaging/status", headers=auth(secretary)).get_json()
    assert status["healthy"] is True and status["phone_number"] == "+254700000000"


# --- schedule, cancel, resend ----------------------------------------------------------------


def test_schedule_cancel_and_resend_failed(
    client: FlaskClient, auth: Auth, secretary: User, gateway: MockSms
) -> None:
    person("A One")
    person("B Two", phone="+254711000999")
    h = auth(secretary)
    later = (NOW + timedelta(hours=1)).isoformat()
    sched = send(client, h, {"kind": "women"}, schedule_at=later)
    res = client.post(f"/api/v1/messages/{sched['id']}/cancel", headers=h)
    assert res.status_code == 200 and res.get_json()["status"] == "cancelled"
    with time_machine.travel(NOW + timedelta(hours=2), tick=False):
        svc.dispatch()
    assert gateway.sent == []
    past = (NOW - timedelta(hours=1)).isoformat()
    bad = client.post(
        "/api/v1/messages",
        json={"audience": {"kind": "women"}, "body": "Hi", "schedule_at": past},
        headers=h,
    )
    assert bad.status_code == 422

    msg = send(client, h, {"kind": "women"})
    assert msg["counts"]["failed"] == 1
    again = client.post(f"/api/v1/messages/{msg['id']}/resend-failed", headers=h)
    assert again.status_code == 201
    body = again.get_json()
    assert body["resend_of"] == msg["id"] and body["counts"]["total"] == 1
    assert len(gateway.sent) == 3


def test_audience_chips_and_department_audience(
    client: FlaskClient, auth: Auth, secretary: User, gateway: MockSms
) -> None:
    choir = make_department("Choir")
    sub = make_department("Choir Altos", parent=choir)
    person("Alto Singer", departments=[sub])
    person("Other Woman")
    person("Man", gender="male")
    person("Visitor V", status="visitor")
    person("Child C", age_group="child")
    h = auth(secretary)
    chips = client.get("/api/v1/messages/audiences", headers=h).get_json()
    counts = {c["kind"]: c["count"] for c in chips["fixed"]}
    # secretary's own member (no phone) is in everyone/men
    assert counts["women"] == 2 and counts["visitors"] == 1
    assert counts["everyone"] == counts["men"] + counts["women"]
    choir_chip = next(d for d in chips["departments"] if d["label"] == "Choir")
    assert choir_chip["count"] == 1
    msg = send(client, h, {"kind": "department", "department_id": str(choir.id)})
    assert msg["title"] == "Choir" and len(gateway.sent) == 1


def test_cost_estimate_uses_bundle_rate(
    client: FlaskClient, auth: Auth, secretary: User, gateway: MockSms
) -> None:
    person("A One")
    person("B Two")
    admin = make_user("super_admin")
    res = client.patch(
        "/api/v1/settings",
        json={"sms_rate_cents": 50, "sms_phone_number": "0712 345 678"},
        headers=auth(admin),
    )
    assert res.status_code == 200 and res.get_json()["sms_phone_number"] == "+254712345678"
    pv = client.post(
        "/api/v1/messages/preview",
        json={"audience": {"kind": "women"}, "body": "x" * 150},
        headers=auth(secretary),
    ).get_json()
    assert pv["units"] == 2 and pv["cost_cents"] == 2 * 2 * 50
    status = client.get("/api/v1/messaging/status", headers=auth(secretary)).get_json()
    assert status["phone_number"] == "+254712345678" and status["rate_cents"] == 50


# --- templates & permissions -----------------------------------------------------------------


def test_templates_crud_and_defaults(client: FlaskClient, auth: Auth, secretary: User) -> None:
    h = auth(secretary)
    items = client.get("/api/v1/message-templates", headers=h).get_json()["items"]
    assert {"welcome", "birthday", "event_reminder"} <= {t["kind"] for t in items}
    made = client.post(
        "/api/v1/message-templates", json={"name": "Prayer", "body": "Pray with us"}, headers=h
    )
    assert made.status_code == 201
    tid = made.get_json()["id"]
    assert (
        client.patch(
            f"/api/v1/message-templates/{tid}", json={"body": "Pray"}, headers=h
        ).get_json()["body"]
        == "Pray"
    )
    assert client.delete(f"/api/v1/message-templates/{tid}", headers=h).status_code == 204
    names = {
        t["name"] for t in client.get("/api/v1/message-templates", headers=h).get_json()["items"]
    }
    assert "Prayer" not in names


@pytest.mark.parametrize(
    "role_key", ["gate_usher", "treasurer", "super_admin", "department_leader"]
)
def test_others_cannot_send(client: FlaskClient, auth: Auth, role_key: str) -> None:
    h = auth(make_user(role_key))
    assert client.get("/api/v1/messages", headers=h).status_code == 403
    assert client.get("/api/v1/messages/audiences", headers=h).status_code == 403
    res = client.post(
        "/api/v1/messages", json={"audience": {"kind": "women"}, "body": "Hi"}, headers=h
    )
    assert res.status_code == 403
    assert (
        client.post(
            "/api/v1/message-templates", json={"name": "x", "body": "y"}, headers=h
        ).status_code
        == 403
    )


def test_department_scoped_sender_is_not_enough(client: FlaskClient, auth: Auth) -> None:
    d = make_department()
    h = auth(make_user("secretary", departments=[d]))
    assert client.get("/api/v1/messages", headers=h).status_code == 403


def test_bishop_can_send(client: FlaskClient, auth: Auth, gateway: MockSms) -> None:
    person("A One")
    send(client, auth(make_user("bishop")), {"kind": "women"})
    assert len(gateway.sent) == 1


# --- Phase 10c: leave people out of one message (R-51, ADR-054) ------------------------------


def test_review_list_and_leaving_people_out_of_one_message(
    client: FlaskClient, auth: Auth, secretary: User, gateway: MockSms
) -> None:
    ann, beth, cara = person("Ann Woman"), person("Beth Woman"), person("Cara Woman")
    nophone = person("Dora Woman", phone=None)
    h = auth(secretary)
    women: dict[str, object] = {"kind": "women"}
    listed = client.post("/api/v1/messages/audience-people", json={"audience": women}, headers=h)
    assert listed.status_code == 200
    items = listed.get_json()["items"]
    assert [i["full_name"] for i in items] == [
        "Ann Woman",
        "Beth Woman",
        "Cara Woman",
        "Dora Woman",
    ]
    assert [i["skip_reason"] for i in items] == [None, None, None, "no_phone"]

    stranger = uuid.uuid4()  # not in the audience: ignored
    audience: dict[str, object] = {
        **women,
        "excluded_ids": [str(beth.id), str(nophone.id), str(stranger)],
    }
    pv = client.post(
        "/api/v1/messages/preview", json={"audience": audience, "body": "Hi"}, headers=h
    ).get_json()
    assert pv["recipients"] == 2
    assert pv["skipped"] == {"left_out": 1, "no_phone": 1}

    msg = send(client, h, audience)
    assert {p for _, p, _ in gateway.sent} == {ann.phone, cara.phone}
    rows = {r.member_id: r for r in recipients(msg["id"])}
    assert rows[beth.id].status == "skipped" and rows[beth.id].skip_reason == "left_out"
    assert rows[beth.id].phone is None and rows[beth.id].cost_cents == 0
    assert rows[nophone.id].skip_reason == "no_phone"
    log = db.session.scalar(select(AuditLog).where(AuditLog.action == "message.sent"))
    assert log is not None and log.after is not None and log.after["left_out"] == 1

    people = client.get(
        f"/api/v1/messages/{msg['id']}/recipients?status=skipped", headers=h
    ).get_json()
    assert {r["name"]: r["skip_reason"] for r in people["items"]} == {
        "Beth Woman": "left_out",
        "Dora Woman": "no_phone",
    }
    # Leaving out is for this message only: the next one reaches Beth.
    again = send(client, h, women)
    assert again["counts"]["total"] == 3  # everyone with a phone
    assert beth.phone in {p for _, p, _ in gateway.sent[-3:]}


def test_leaving_everyone_out_is_refused(
    client: FlaskClient, auth: Auth, secretary: User, gateway: MockSms
) -> None:
    ann = person("Ann Woman")
    res = client.post(
        "/api/v1/messages",
        json={
            "audience": {"kind": "women", "excluded_ids": [str(ann.id)]},
            "body": "Hello",
        },
        headers=auth(secretary),
    )
    assert res.status_code == 422
    assert res.get_json()["error"]["code"] == "no_recipients"
    assert gateway.sent == []
