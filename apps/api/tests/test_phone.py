import json
from pathlib import Path

import pytest

from app.common.phone import normalise_phone, phone_tail

CASES = json.loads((Path(__file__).parent / "fixtures" / "phone_cases.json").read_text())


@pytest.mark.parametrize(("raw", "expected"), CASES["valid"])
def test_valid_numbers_normalise_to_e164(raw: str, expected: str) -> None:
    assert normalise_phone(raw) == expected


@pytest.mark.parametrize("raw", CASES["invalid"])
def test_invalid_numbers_return_none(raw: str) -> None:
    assert normalise_phone(raw) is None


def test_phone_tail() -> None:
    assert phone_tail("+254712345678") == "678"
    assert phone_tail(None) is None
