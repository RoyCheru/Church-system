"""Private file storage behind one interface (ADR-004, ADR-016).

- ``mock``: files under ``STORAGE_DIR`` (git-ignored ``apps/api/var/``), served by the API through
  short-lived HMAC-signed URLs, the same shape as Supabase signed URLs. Refused in production.
- ``supabase``: a private Supabase Storage bucket through its REST API.
"""

import hashlib
import hmac
import time
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

import httpx2

from app.config import Settings


class StorageError(Exception):
    pass


class StorageProvider(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None: ...
    def get(self, key: str) -> bytes: ...
    def signed_url(self, key: str) -> str: ...
    def delete(self, keys: list[str]) -> None: ...


def _check_key(key: str) -> str:
    if not key or key.startswith("/") or ".." in key.split("/") or "\\" in key:
        raise StorageError(f"Bad storage key: {key!r}")
    return key


class MockStorage:
    def __init__(self, root: Path, secret: str, api_origin: str, seconds: int) -> None:
        self.root = root
        self.secret = secret.encode()
        self.api_origin = api_origin.rstrip("/")
        self.seconds = seconds

    def _path(self, key: str) -> Path:
        return self.root / _check_key(key)

    def put(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get(self, key: str) -> bytes:
        try:
            return self._path(key).read_bytes()
        except FileNotFoundError as exc:
            raise StorageError(f"Missing file: {key}") from exc

    def signature(self, key: str, expires: int) -> str:
        msg = f"{key}:{expires}".encode()
        return hmac.new(self.secret, msg, hashlib.sha256).hexdigest()

    def verify(self, key: str, expires: int, sig: str) -> bool:
        if expires < int(time.time()):
            return False
        return hmac.compare_digest(self.signature(key, expires), sig)

    def signed_url(self, key: str) -> str:
        expires = int(time.time()) + self.seconds
        sig = self.signature(_check_key(key), expires)
        return f"{self.api_origin}/api/v1/files/{quote(key)}?expires={expires}&sig={sig}"

    def delete(self, keys: list[str]) -> None:
        for key in keys:
            self._path(key).unlink(missing_ok=True)


class SupabaseStorage:
    """Supabase Storage REST API (https://supabase.com/docs/reference/api storage endpoints)."""

    def __init__(
        self,
        url: str,
        service_key: str,
        bucket: str,
        seconds: int,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        self.base = f"{url.rstrip('/')}/storage/v1"
        self.bucket = bucket
        self.seconds = seconds
        self.http = httpx2.Client(
            headers={"Authorization": f"Bearer {service_key}", "apikey": service_key},
            timeout=30.0,
            transport=transport,
        )

    def _object(self, key: str) -> str:
        return f"{self.base}/object/{self.bucket}/{quote(_check_key(key))}"

    def _raise(self, res: httpx2.Response, what: str) -> None:
        if res.status_code >= 400:
            raise StorageError(f"Storage {what} failed ({res.status_code}).")

    def put(self, key: str, data: bytes, content_type: str) -> None:
        res = self.http.post(
            self._object(key),
            content=data,
            headers={"Content-Type": content_type, "x-upsert": "true"},
        )
        self._raise(res, "upload")

    def get(self, key: str) -> bytes:
        res = self.http.get(f"{self.base}/object/authenticated/{self.bucket}/{quote(key)}")
        self._raise(res, "download")
        return res.content

    def signed_url(self, key: str) -> str:
        res = self.http.post(
            f"{self.base}/object/sign/{self.bucket}/{quote(_check_key(key))}",
            json={"expiresIn": self.seconds},
        )
        self._raise(res, "signing")
        path = str(res.json().get("signedURL") or res.json().get("signedUrl") or "")
        if not path:
            raise StorageError("Storage signing returned no URL.")
        return f"{self.base}{path}" if path.startswith("/") else path

    def delete(self, keys: list[str]) -> None:
        if not keys:
            return
        res = self.http.request(
            "DELETE", f"{self.base}/object/{self.bucket}", json={"prefixes": keys}
        )
        self._raise(res, "delete")


def build_storage(settings: Settings) -> StorageProvider:
    if settings.storage_provider == "supabase":
        if not settings.supabase_url or not settings.supabase_service_key:
            raise RuntimeError(
                "STORAGE_PROVIDER=supabase needs SUPABASE_URL and SUPABASE_SERVICE_KEY."
            )
        return SupabaseStorage(
            settings.supabase_url,
            settings.supabase_service_key,
            settings.supabase_bucket,
            settings.signed_url_seconds,
        )
    if settings.app_env == "production":
        raise RuntimeError("Mock storage is for development only; set STORAGE_PROVIDER=supabase.")
    root = Path(settings.storage_dir)
    if settings.app_env == "test":
        root = root / "test"
    return MockStorage(root, settings.secret_key, settings.api_origin, settings.signed_url_seconds)
