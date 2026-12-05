"""Register photos: checked, turned upright, downscaled for reading, thumbnailed for review."""

import hashlib
import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PHOTO_BYTES = 15 * 1024 * 1024
READ_EDGE = 1600  # long edge sent to the reader (cost control, PRD 5.5)
THUMB_EDGE = 480
ACCEPTED = {
    "JPEG": ("image/jpeg", "jpg"),
    "PNG": ("image/png", "png"),
    "WEBP": ("image/webp", "webp"),
}

Image.MAX_IMAGE_PIXELS = 60_000_000  # refuse decompression bombs


class PhotoError(Exception):
    pass


@dataclass(frozen=True)
class Photo:
    original: bytes
    original_type: str
    original_ext: str
    page: bytes  # JPEG, long edge <= READ_EDGE
    thumb: bytes  # JPEG, long edge <= THUMB_EDGE
    sha256: str


def _jpeg(img: Image.Image, edge: int, quality: int) -> bytes:
    copy = img.copy()
    copy.thumbnail((edge, edge), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    copy.save(out, "JPEG", quality=quality, optimize=True)
    return out.getvalue()


def prepare(data: bytes) -> Photo:
    if len(data) > MAX_PHOTO_BYTES:
        raise PhotoError("A photo is larger than 15 MB.")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            fmt = probe.format or ""
            probe.verify()
        if fmt not in ACCEPTED:
            raise PhotoError(
                "Photos must be JPEG, PNG or WebP. On iPhone, choose 'Most compatible'."
            )
        with Image.open(io.BytesIO(data)) as img:
            upright = ImageOps.exif_transpose(img).convert("RGB")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise PhotoError("One of the files isn't a photo we can open (use JPEG or PNG).") from exc
    media_type, ext = ACCEPTED[fmt]
    return Photo(
        original=data,
        original_type=media_type,
        original_ext=ext,
        page=_jpeg(upright, READ_EDGE, 85),
        thumb=_jpeg(upright, THUMB_EDGE, 75),
        sha256=hashlib.sha256(data).hexdigest(),
    )
