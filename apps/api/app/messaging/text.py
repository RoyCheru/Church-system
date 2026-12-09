"""SMS text: variables, the opt-out line and SMS units (GSM-7 / Unicode)."""

import math
import re
from dataclasses import dataclass

# ADR-021: every SMS ends with a short opt-out line; it counts towards the units.
OPT_OUT = " Reply STOP to opt out."

GSM_BASIC = set(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
GSM_EXTENDED = set("^{}\\[~]|€")  # two characters each
VARIABLES = ("first_name", "event", "date", "time", "church", "child_name")
_VAR = re.compile(r"\{(" + "|".join(VARIABLES) + r")\}")
TITLES = {
    "pastor",
    "bishop",
    "rev",
    "rev.",
    "reverend",
    "deacon",
    "elder",
    "evangelist",
    "mr",
    "mrs",
    "ms",
    "dr",
    "mama",
    "baba",
}


@dataclass(frozen=True)
class Units:
    chars: int
    units: int
    unicode: bool


def units(text: str) -> Units:
    """SMS parts: GSM-7 160 (153 per part when split), Unicode 70 (67)."""
    if all(c in GSM_BASIC or c in GSM_EXTENDED for c in text):
        n = sum(2 if c in GSM_EXTENDED else 1 for c in text)
        return Units(n, 1 if n <= 160 else math.ceil(n / 153), False)
    n = len(text.encode("utf-16-le")) // 2
    return Units(n, 1 if n <= 70 else math.ceil(n / 67), True)


def first_name(full_name: str) -> str:
    """'Pastor Ruth Nyambura' -> 'Ruth'; the greeting uses the person's own name."""
    words = full_name.split()
    for w in words:
        if w.lower() not in TITLES:
            return w
    return words[0] if words else ""


def render(body: str, values: dict[str, str]) -> str:
    """Fill known variables; unknown ones are left as typed. Adds the opt-out line."""
    text = _VAR.sub(lambda m: values.get(m.group(1), m.group(0)), body).strip()
    return text + OPT_OUT
