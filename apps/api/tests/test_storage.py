"""Storage providers: the Supabase client against a fake transport, and the mock's keys."""

import json

import httpx2
import pytest

from app.providers.storage import MockStorage, StorageError, SupabaseStorage


def test_supabase_requests() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.path.startswith("/storage/v1/object/sign/"):
            return httpx2.Response(200, json={"signedURL": "/object/sign/private/a/b.jpg?token=t"})
        if request.method == "GET":
            return httpx2.Response(200, content=b"img")
        return httpx2.Response(200, json={})

    s = SupabaseStorage(
        "https://x.supabase.co", "svc-key", "private", 600, httpx2.MockTransport(handler)
    )
    s.put("a/b.jpg", b"img", "image/jpeg")
    assert s.get("a/b.jpg") == b"img"
    url = s.signed_url("a/b.jpg")
    s.delete(["a/b.jpg"])

    put, get, sign, delete = seen
    assert (put.method, put.url.path) == ("POST", "/storage/v1/object/private/a/b.jpg")
    assert put.headers["authorization"] == "Bearer svc-key"
    assert put.headers["x-upsert"] == "true"
    assert get.url.path == "/storage/v1/object/authenticated/private/a/b.jpg"
    assert json.loads(sign.content) == {"expiresIn": 600}
    assert url == "https://x.supabase.co/storage/v1/object/sign/private/a/b.jpg?token=t"
    assert (delete.method, json.loads(delete.content)) == ("DELETE", {"prefixes": ["a/b.jpg"]})


def test_supabase_errors_are_raised() -> None:
    transport = httpx2.MockTransport(lambda r: httpx2.Response(403, json={"error": "nope"}))
    s = SupabaseStorage("https://x.supabase.co", "k", "private", 60, transport)
    with pytest.raises(StorageError, match="403"):
        s.put("a.jpg", b"x", "image/jpeg")


@pytest.mark.parametrize("key", ["../etc/passwd", "/abs", "a/../../b", "a\\b", ""])
def test_unsafe_keys_refused(tmp_path, key: str) -> None:  # type: ignore[no-untyped-def]
    s = MockStorage(tmp_path, "secret", "http://api", 60)
    with pytest.raises(StorageError):
        s.put(key, b"x", "text/plain")
