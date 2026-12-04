"""Kenyan phone normalisation to E.164 (ADR-008).

Accepts 07XXXXXXXX, 01XXXXXXXX, +2547XXXXXXXX, 2547XXXXXXXX (and the 1-series), with spaces,
dashes, dots or brackets. Returns None for anything that is not a valid Kenyan mobile number.
"""

import re

_STRIP = re.compile(r"[\s\-().]")


def normalise_phone(raw: str | None) -> str | None:
    if raw is None:
        return None
    s = _STRIP.sub("", raw.strip())
    if s.startswith("+"):
        s = s[1:]
    if not s.isdigit():
        return None
    if s.startswith("254"):
        local = s[3:]
    elif s.startswith("0"):
        local = s[1:]
    else:
        local = s
    if len(local) == 9 and local[0] in "17":
        return f"+254{local}"
    return None


def phone_tail(phone: str | None, digits: int = 3) -> str | None:
    return phone[-digits:] if phone else None
