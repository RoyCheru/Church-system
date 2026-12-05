"""Turning what people write into member fields. Shared by the sheet and photo paths.

Unrecognised gender values come back as ``None`` with the raw text kept: they are flagged for a
person to fix, never guessed silently (PRD 5.4 AC2).
"""

import re
import unicodedata
from datetime import date

from app.common.phone import normalise_phone


def clean(value: object) -> str | None:
    """Cell or field to a trimmed string, or None when empty."""
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = " ".join(str(value).replace("\u00a0", " ").split())
    return text or None


def key(text: str) -> str:
    """Lower-case, accents and punctuation removed: for matching headers and values."""
    plain = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in plain if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^a-z0-9/]+", " ", plain).split())


_WORD = re.compile(r"([^\s\-']+)")


def tidy_name(name: str | None) -> str | None:
    """Collapse spaces; title-case names written all upper or all lower case."""
    text = clean(name)
    if text is None:
        return None
    if text.isupper() or text.islower():
        text = _WORD.sub(lambda m: m.group(1)[:1].upper() + m.group(1)[1:].lower(), text)
    return text[:200]


def tidy_place(place: str | None) -> str | None:
    text = clean(place)
    if text is None:
        return None
    return (tidy_name(text) or text)[:120]


# --- gender and age group ---

_MALE = {
    "m", "male", "man", "men", "mr", "mwanaume", "wanaume", "bwana", "boy", "boys",
    "mvulana", "wavulana", "gents", "gentleman", "father", "baba", "mme",
}  # fmt: skip
_FEMALE = {
    "f", "female", "woman", "women", "mrs", "ms", "miss", "mwanamke", "wanawake", "bi",
    "girl", "girls", "msichana", "wasichana", "lady", "ladies", "mother", "mama",
}  # fmt: skip
_CHILD = {
    "child", "children", "c", "kid", "kids", "mtoto", "watoto", "minor", "boy", "boys",
    "girl", "girls", "mvulana", "wavulana", "msichana", "wasichana", "sunday school",
    "teen", "teens", "under 18", "<18",
}  # fmt: skip
_ADULT = {
    "adult", "adults", "a", "mzima", "watu wazima", "mtu mzima", "man", "men", "woman",
    "women", "mwanaume", "wanaume", "mwanamke", "wanawake", "mr", "mrs", "ms", "miss",
    "gents", "ladies", "over 18", "18+",
}  # fmt: skip


def parse_gender(raw: str | None) -> str | None:
    if raw is None:
        return None
    k = key(raw)
    if k in _MALE:
        return "male"
    if k in _FEMALE:
        return "female"
    return None


def parse_age_group(raw: str | None) -> str | None:
    if raw is None:
        return None
    k = key(raw)
    if k in _CHILD:
        return "child"
    if k in _ADULT:
        return "adult"
    return None


def parse_age(raw: str | None, today: date) -> tuple[str | None, int | None]:
    """An age in years -> (age group, birth year)."""
    if raw is None:
        return None, None
    m = re.fullmatch(r"(\d{1,3})(?:\s*(?:yrs?|years?|miaka))?", key(raw))
    if not m:
        return None, None
    age = int(m.group(1))
    if age > 110:
        return None, None
    return ("child" if age < 18 else "adult"), today.year - age


def parse_birth_year(raw: str | None, today: date) -> int | None:
    """A year, or a date containing one (``1985``, ``12/04/1985``, ``1985-04-12``)."""
    if raw is None:
        return None
    m = re.search(r"\b(19\d{2}|20\d{2})\b", raw)
    if not m:
        return None
    year = int(m.group(1))
    return year if 1900 <= year <= today.year else None


def age_group_from_year(year: int | None, today: date) -> str | None:
    if year is None:
        return None
    return "child" if today.year - year < 18 else "adult"


# --- section headings written across a row ("MEN", "WATOTO") ---

HEADINGS: dict[str, tuple[str | None, str | None]] = {
    **{k: ("male", "adult") for k in ("men", "wanaume", "gents", "male", "males", "brothers")},
    **{
        k: ("female", "adult")
        for k in ("women", "wanawake", "ladies", "female", "females", "sisters", "mothers")
    },
    **{k: (None, "child") for k in ("children", "watoto", "kids", "sunday school")},
    **{k: ("male", "child") for k in ("boys", "wavulana")},
    **{k: ("female", "child") for k in ("girls", "wasichana")},
    **{k: (None, "adult") for k in ("adults", "watu wazima")},
}


def heading_meaning(text: str | None) -> tuple[str | None, str | None] | None:
    """(gender, age group) a heading implies, or None when it is not a heading."""
    if text is None:
        return None
    k = key(text).removesuffix(" section")
    return HEADINGS.get(k)


def phone_fields(raw: str | None) -> tuple[str | None, str | None]:
    """(raw kept for editing, E.164 or None). Only the first of several numbers is used."""
    text = clean(raw)
    if text is None:
        return None, None
    first = re.split(r"[,;/]| or ", text)[0].strip()
    if re.fullmatch(r"7\d{8}|1\d{8}", first):  # spreadsheets drop the leading 0
        first = "0" + first
    return text[:60], normalise_phone(first)
