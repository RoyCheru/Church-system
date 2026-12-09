"""SMS behind one interface (ADR-016, ADR-046).

- ``android``: SMS Gateway for Android, Cloud Server mode (https://docs.sms-gate.app). One gateway
  message per person; our recipient id is the gateway message id, so a repeated hand-over is
  refused with 409 and nobody gets the SMS twice (ADR-047).
- ``mock``: development and tests. Records what was sent; numbers ending in 999 fail.
- ``africastalking``: not set up yet (R-40). See docs/SMS_GATEWAY_SETUP.md, "Later: Africa's
  Talking": implement ``send`` with their bulk SMS API, ``status`` from their delivery reports,
  and ``device`` as "always healthy".
"""

import hashlib
import hmac
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal, Protocol

import httpx2

from app.config import Settings

State = Literal["submitted", "sent", "delivered", "failed"]


class SmsError(Exception):
    """Permanent: this SMS can't be sent as it is (bad number, rejected)."""


class SmsTemporaryError(Exception):
    """Try again later: network, gateway down, queue full, phone offline."""


@dataclass(frozen=True)
class SendResult:
    state: State
    reason: str | None = None


@dataclass(frozen=True)
class Device:
    id: str | None
    name: str | None
    phone_number: str | None
    last_seen: datetime | None


class SmsProvider(Protocol):
    name: str

    def send(self, message_id: str, phone: str, text: str) -> SendResult: ...
    def status(self, message_id: str) -> SendResult | None: ...
    def device(self) -> Device | None: ...


# Gateway message states -> ours (ADR-047). Processed = handed to the phone, not yet sent.
GATEWAY_STATES: dict[str, State] = {
    "Pending": "submitted",
    "Processed": "submitted",
    "Sent": "sent",
    "Delivered": "delivered",
    "Failed": "failed",
    "Cancelled": "failed",
    "Cancelling": "submitted",
}


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


class AndroidGateway:
    """SMS Gateway for Android, cloud mode, Basic auth (ADR-046)."""

    name = "android"

    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        self.http = httpx2.Client(
            base_url=base_url.rstrip("/"),
            auth=(username, password),
            timeout=10.0,
            transport=transport,
        )

    def _state(self, body: dict[str, object]) -> SendResult:
        state = GATEWAY_STATES.get(str(body.get("state")), "submitted")
        reason = None
        recipients = body.get("recipients")
        if isinstance(recipients, list) and recipients and isinstance(recipients[0], dict):
            first = recipients[0]
            state = GATEWAY_STATES.get(str(first.get("state")), state)
            reason = first.get("error") if isinstance(first.get("error"), str) else None
        return SendResult(state, reason if state == "failed" else None)

    def send(self, message_id: str, phone: str, text: str) -> SendResult:
        payload = {
            "id": message_id,
            "textMessage": {"text": text},
            "phoneNumbers": [phone],
            "withDeliveryReport": True,
            "ttl": 86_400,  # the gateway drops it if the phone can't send within a day
        }
        try:
            res = self.http.post("/messages", json=payload)
        except httpx2.HTTPError as exc:
            raise SmsTemporaryError(f"Gateway unreachable: {exc.__class__.__name__}") from exc
        if res.status_code in (200, 201, 202):
            return self._state(res.json())
        if res.status_code == 409:  # already handed over (a retried tick): not sent twice
            return SendResult("submitted")
        if res.status_code in (429, 503) or res.status_code >= 500:
            raise SmsTemporaryError(f"Gateway busy ({res.status_code})")
        if res.status_code in (401, 403):
            raise SmsTemporaryError("Gateway refused the credentials; check ANDROID_SMS_*")
        raise SmsError(_error_text(res))

    def status(self, message_id: str) -> SendResult | None:
        try:
            res = self.http.get(f"/messages/{message_id}")
        except httpx2.HTTPError as exc:
            raise SmsTemporaryError("Gateway unreachable") from exc
        if res.status_code == 404:
            return None
        if res.status_code != 200:
            raise SmsTemporaryError(f"Gateway status {res.status_code}")
        return self._state(res.json())

    def device(self) -> Device | None:
        try:
            res = self.http.get("/devices")
        except httpx2.HTTPError as exc:
            raise SmsTemporaryError("Gateway unreachable") from exc
        if res.status_code != 200:
            raise SmsTemporaryError(f"Gateway devices {res.status_code}")
        devices = [d for d in res.json() if isinstance(d, dict) and not d.get("deletedAt")]
        if not devices:
            return None
        # The most recently seen phone is the church phone.
        d = max(
            devices,
            key=lambda x: _parse_time(x.get("lastSeen")) or datetime.min.replace(tzinfo=UTC),
        )
        phone = None
        sims = d.get("simCards")
        if isinstance(sims, list):
            phone = next(
                (
                    s.get("phoneNumber")
                    for s in sims
                    if isinstance(s, dict) and s.get("phoneNumber")
                ),
                None,
            )
        return Device(
            str(d.get("id")) if d.get("id") else None,
            d.get("name") if isinstance(d.get("name"), str) else None,
            phone,
            _parse_time(d.get("lastSeen")),
        )

    def register_webhooks(self, url: str, events: list[str]) -> list[str]:
        """Register (or replace: fixed ids) one webhook per event. Returns the events done."""
        done = []
        for event in events:
            hook_id = "bhma-" + event.replace(":", "-")
            res = self.http.post("/webhooks", json={"id": hook_id, "url": url, "event": event})
            if res.status_code not in (200, 201):
                raise SmsError(f"Webhook {event}: {_error_text(res)}")
            done.append(event)
        return done


def _error_text(res: httpx2.Response) -> str:
    try:
        body = res.json()
        message = body.get("message") if isinstance(body, dict) else None
    except ValueError:
        message = None
    return f"{res.status_code}: {message or res.text[:200]}"


@dataclass
class MockSms:
    """Development and tests. ``sent`` lists every hand-over; a repeat id is ignored (409)."""

    name: str = "mock"
    sent: list[tuple[str, str, str]] = field(default_factory=list)
    seen: set[str] = field(default_factory=set)
    online: bool = True
    fail_next_temporarily: int = 0

    def send(self, message_id: str, phone: str, text: str) -> SendResult:
        if self.fail_next_temporarily > 0:
            self.fail_next_temporarily -= 1
            raise SmsTemporaryError("Mock gateway busy")
        if message_id in self.seen:
            return SendResult("submitted")
        self.seen.add(message_id)
        self.sent.append((message_id, phone, text))
        if phone.endswith("999"):
            return SendResult("failed", "RESULT_ERROR_GENERIC_FAILURE")
        return SendResult("submitted")

    def status(self, message_id: str) -> SendResult | None:
        if message_id not in self.seen:
            return None
        phone = next(p for i, p, _ in self.sent if i == message_id)
        if phone.endswith("999"):
            return SendResult("failed", "RESULT_ERROR_GENERIC_FAILURE")
        return SendResult("delivered")

    def device(self) -> Device | None:
        now = datetime.now(UTC)
        return Device("mock-phone", "Mock phone", "+254700000000", now if self.online else None)


class AfricasTalking:
    """Deferred (R-40): needs a paid account. Kept so the interface stays honest."""

    name = "africastalking"

    def send(self, message_id: str, phone: str, text: str) -> SendResult:
        raise SmsTemporaryError("Africa's Talking is not set up yet (R-40).")

    def status(self, message_id: str) -> SendResult | None:
        return None

    def device(self) -> Device | None:
        return None


def verify_signature(
    body: bytes, signature: str | None, timestamp: str | None, key: str, now: datetime
) -> bool:
    """Gateway webhooks: hex HMAC-SHA256 of ``body + X-Timestamp``; reject ±5 minutes."""
    if not signature or not timestamp or not key:
        return False
    try:
        ts = int(timestamp)
    except ValueError:
        return False
    if abs(now.timestamp() - ts) > 300:
        return False
    expected = hmac.new(key.encode(), body + timestamp.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip().lower())


def build_sms(settings: Settings) -> SmsProvider:
    if settings.sms_provider == "android":
        if not settings.android_sms_username or not settings.android_sms_password:
            raise RuntimeError(
                "SMS_PROVIDER=android needs ANDROID_SMS_USERNAME and ANDROID_SMS_PASSWORD."
            )
        return AndroidGateway(
            settings.android_sms_url, settings.android_sms_username, settings.android_sms_password
        )
    if settings.sms_provider == "africastalking":
        return AfricasTalking()
    if settings.app_env == "production":
        raise RuntimeError("Mock SMS is for development only; set SMS_PROVIDER=android.")
    return MockSms()
