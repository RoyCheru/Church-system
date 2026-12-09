"""Phase 8: automatic messages (PRD 5.13, ADR-025, R-32) and the Android gateway adapter."""

import base64
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import httpx2
import pytest
import time_machine
from flask import Flask
from sqlalchemy import select

from app.extensions import db
from app.jobs import runner
from app.messaging import auto
from app.models import ChurchSettings, Event, Followup, Message, MessageRecipient
from app.providers.sms import (
    AndroidGateway,
    MockSms,
    SmsError,
    SmsTemporaryError,
    verify_signature,
)
from tests.factories import make_department, make_member

MONDAY = datetime(2026, 12, 14, 6, 0, tzinfo=UTC)  # Mon 09:00 Nairobi
SUNDAY = date(2026, 12, 13)


@pytest.fixture(autouse=True)
def monday() -> Iterator[None]:
    with time_machine.travel(MONDAY, tick=False):
        yield


@pytest.fixture
def gateway(app: Flask, monkeypatch: pytest.MonkeyPatch) -> MockSms:
    mock = MockSms()
    monkeypatch.setitem(app.extensions, "sms", mock)
    return mock


def switches(**on: bool) -> None:
    s = db.session.get(ChurchSettings, 1)
    assert s is not None
    s.auto_messages = {**dict(s.auto_messages or {}), **on}
    db.session.commit()


def autos(source: str) -> list[Message]:
    return list(db.session.scalars(select(Message).where(Message.source == source)))


def texts(m: Message) -> list[str]:
    return [
        r.text or ""
        for r in db.session.scalars(
            select(MessageRecipient).where(MessageRecipient.message_id == m.id)
        )
    ]


def test_welcome_monday_after_first_visit_once(gateway: MockSms) -> None:
    make_member("Kelvin Mutiso", status="visitor", first_visit_date=SUNDAY, phone="+254711000001")
    make_member(
        "Old Visitor",
        status="visitor",
        first_visit_date=SUNDAY - timedelta(days=7),
        phone="+254711000002",
    )
    runner.tick(10)
    runner.tick(10)  # same day: nothing new
    [m] = autos("auto:welcome")
    assert m.auto_key == f"welcome:{SUNDAY}"
    [text] = texts(m)
    assert text.startswith("Hello Kelvin, thank you for worshipping with us")
    assert text.endswith("Reply STOP to opt out.")
    runner.tick(10)  # the dispatch hands it over
    assert [p for _, p, _ in gateway.sent] == ["+254711000001"]


def test_switched_off_sends_nothing(gateway: MockSms) -> None:
    switches(welcome_visitor_sms=False, birthday_sms=False)
    make_member("Kelvin Mutiso", status="visitor", first_visit_date=SUNDAY, phone="+254711000001")
    make_member("Bday", date_of_birth=date(1990, 12, 14), phone="+254711000003")
    auto.daily(MONDAY)
    assert db.session.scalar(select(Message.id)) is None


def test_birthdays_adults_and_child_to_guardian(gateway: MockSms) -> None:
    parent = make_member("Pastor Ruth Nyambura", gender="female", phone="+254711000010")
    make_member("Adult Bday", date_of_birth=date(1990, 12, 14), phone="+254711000011")
    make_member("Not Today", date_of_birth=date(1990, 12, 15), phone="+254711000012")
    make_member(
        "Tim Kid", age_group="child", guardian_member_id=parent.id, date_of_birth=date(2018, 12, 14)
    )
    auto.daily(MONDAY)
    [bday] = autos("auto:birthday")
    assert [t.split("!")[0] for t in texts(bday)] == ["Happy birthday Adult"]
    assert autos("auto:child_birthday") == []  # off by default (ADR-025)

    switches(child_birthday_sms=True)
    auto.daily(MONDAY)
    [kid] = autos("auto:child_birthday")
    [text] = texts(kid)
    assert text.startswith("Hello Ruth, happy birthday to Tim from all of us")
    assert len(autos("auto:birthday")) == 1  # still once


def test_event_reminder_goes_when_due_and_is_marked_sent(gateway: MockSms) -> None:
    choir = make_department("Choir")
    singer = make_member("Singer", departments=[choir], phone="+254711000020")
    make_member("Not In Choir", phone="+254711000021")
    e = Event(
        title="Choir retreat",
        department_id=choir.id,
        starts_at=MONDAY + timedelta(days=5),
        reminder_status="scheduled",
        reminder_scheduled_for=MONDAY + timedelta(hours=1),
    )
    db.session.add(e)
    db.session.commit()
    runner.tick(10)
    assert autos("auto:event_reminder") == []  # not yet
    with time_machine.travel(MONDAY + timedelta(hours=1, minutes=5), tick=False):
        runner.tick(10)
        runner.tick(10)
    [m] = autos("auto:event_reminder")
    db.session.refresh(e)
    assert e.reminder_status == "sent" and e.reminder_message_id == m.id
    [text] = texts(m)
    assert "Choir retreat on Sat 19 Dec" in text
    assert [p for _, p, _ in gateway.sent] == [singer.phone]


def test_we_missed_you_once_per_followup(gateway: MockSms) -> None:
    m = make_member("Absent One", phone="+254711000030")
    f = Followup(
        kind="member_absent_sundays",
        member_id=m.id,
        anchor_date=SUNDAY,
        dedupe_key=f"member_absent_sundays:{m.id}:-:{SUNDAY}",
        status="open",
        detail={},
        opened_at=MONDAY - timedelta(days=1),
    )
    db.session.add(f)
    db.session.commit()
    auto.daily(MONDAY)
    assert autos("auto:we_missed_you") == []  # off by default
    switches(we_missed_you_sms=True)
    auto.daily(MONDAY)
    auto.daily(MONDAY)
    assert len(autos("auto:we_missed_you")) == 1


def test_edited_template_is_used(gateway: MockSms) -> None:
    from app.models import MessageTemplate

    auto.ensure_default_templates()
    t = db.session.scalar(select(MessageTemplate).where(MessageTemplate.kind == "birthday"))
    assert t is not None
    t.body = "Baraka {first_name}!"
    db.session.commit()
    make_member("Bday Person", date_of_birth=date(1990, 12, 14), phone="+254711000040")
    auto.daily(MONDAY)
    [m] = autos("auto:birthday")
    assert texts(m) == ["Baraka Bday! Reply STOP to opt out."]


# --- the Android gateway adapter (fake HTTP) --------------------------------------------------


def _gateway(handler) -> AndroidGateway:  # type: ignore[no-untyped-def]
    return AndroidGateway(
        "https://gw.test/3rdparty/v1", "user", "pass", httpx2.MockTransport(handler)
    )


def test_android_send_shape_auth_and_states() -> None:
    seen: list[httpx2.Request] = []

    def handler(req: httpx2.Request) -> httpx2.Response:
        seen.append(req)
        body = json.loads(req.content)
        return httpx2.Response(
            202,
            json={
                "id": body["id"],
                "state": "Pending",
                "recipients": [{"phoneNumber": body["phoneNumbers"][0], "state": "Pending"}],
            },
        )

    rid = str(uuid.uuid4())
    result = _gateway(handler).send(rid, "+254711000001", "Hi")
    assert result.state == "submitted"
    req = seen[0]
    assert req.url == "https://gw.test/3rdparty/v1/messages"
    assert req.headers["authorization"] == "Basic " + base64.b64encode(b"user:pass").decode()
    body = json.loads(req.content)
    assert body["id"] == rid and body["phoneNumbers"] == ["+254711000001"]
    assert body["textMessage"] == {"text": "Hi"} and body["withDeliveryReport"] is True


def test_android_duplicate_busy_and_rejected() -> None:
    def respond(code: int, payload: dict[str, str] | None = None) -> AndroidGateway:
        return _gateway(lambda r: httpx2.Response(code, json=payload or {}))

    assert respond(409, {"message": "same ID"}).send("x", "+254711", "t").state == "submitted"
    with pytest.raises(SmsTemporaryError):
        respond(503).send("x", "+254711", "t")
    with pytest.raises(SmsTemporaryError):
        respond(401).send("x", "+254711", "t")
    with pytest.raises(SmsError, match="invalid phone"):
        respond(400, {"message": "invalid phone"}).send("x", "+254711", "t")

    def boom(r: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("down")

    with pytest.raises(SmsTemporaryError):
        _gateway(boom).send("x", "+254711", "t")


def test_android_status_and_device() -> None:
    def handler(req: httpx2.Request) -> httpx2.Response:
        if req.url.path.endswith("/devices"):
            return httpx2.Response(
                200,
                json=[
                    {"id": "old", "name": "Old", "lastSeen": "2026-12-01T10:00:00Z"},
                    {
                        "id": "dev1",
                        "name": "Church phone",
                        "lastSeen": "2026-12-14T05:58:00Z",
                        "simCards": [{"slotIndex": 0, "phoneNumber": "+254712345678"}],
                    },
                ],
            )
        if req.url.path.endswith("/gone"):
            return httpx2.Response(404, json={})
        return httpx2.Response(
            200,
            json={
                "id": "m",
                "state": "Failed",
                "recipients": [
                    {"phoneNumber": "+254711", "state": "Failed", "error": "No service"}
                ],
            },
        )

    gw = _gateway(handler)
    st = gw.status("m")
    assert st is not None and (st.state, st.reason) == ("failed", "No service")
    assert gw.status("gone") is None
    d = gw.device()
    assert d is not None and d.id == "dev1" and d.phone_number == "+254712345678"
    assert d.last_seen == datetime(2026, 12, 14, 5, 58, tzinfo=UTC)


def test_signature_check() -> None:
    import hashlib
    import hmac

    body, ts = b'{"event":"sms:sent"}', str(int(MONDAY.timestamp()))
    sig = hmac.new(b"k", body + ts.encode(), hashlib.sha256).hexdigest()
    assert verify_signature(body, sig, ts, "k", MONDAY)
    assert not verify_signature(body + b" ", sig, ts, "k", MONDAY)
    assert not verify_signature(body, sig, ts, "k", MONDAY + timedelta(minutes=6))
    assert not verify_signature(body, sig, "abc", "k", MONDAY)
    assert not verify_signature(body, None, ts, "k", MONDAY)
