"""Reading a photographed paper register (ADR-016, ADR-017).

The model must answer in ``PAGE_SCHEMA`` (structured outputs). Whatever comes back is validated
again here with Pydantic: a page whose output fails validation is marked failed and none of its
rows are saved (PRD 5.5 AC2). Guesses are labelled by the model and never auto-accepted.
"""

import base64
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.config import Settings

Source = Literal["written", "heading", "guessed"]


class FieldConfidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: float = Field(ge=0, le=1)
    phone: float = Field(ge=0, le=1)
    location: float = Field(ge=0, le=1)
    gender: float = Field(ge=0, le=1)
    age_group: float = Field(ge=0, le=1)


class ExtractedRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str | None = Field(max_length=200)
    phone: str | None = Field(max_length=60)
    location: str | None = Field(max_length=120)
    gender: Literal["male", "female"] | None
    gender_source: Source | None
    age_group: Literal["adult", "child"] | None
    age_group_source: Source | None
    section_heading: str | None = Field(max_length=80)
    confidence: FieldConfidence
    notes: str | None = Field(max_length=500)


class ExtractedPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    headings: list[str] = Field(max_length=20)
    rows: list[ExtractedRow] = Field(max_length=200)


def _nullable(schema: dict[str, Any]) -> dict[str, Any]:
    return {"anyOf": [schema, {"type": "null"}]}


_SOURCE = _nullable({"type": "string", "enum": ["written", "heading", "guessed"]})
_CONF = {"type": "number"}

PAGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "headings": {"type": "array", "items": {"type": "string"}},
        "rows": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "full_name": _nullable({"type": "string"}),
                    "phone": _nullable({"type": "string"}),
                    "location": _nullable({"type": "string"}),
                    "gender": _nullable({"type": "string", "enum": ["male", "female"]}),
                    "gender_source": _SOURCE,
                    "age_group": _nullable({"type": "string", "enum": ["adult", "child"]}),
                    "age_group_source": _SOURCE,
                    "section_heading": _nullable({"type": "string"}),
                    "confidence": {
                        "type": "object",
                        "properties": {
                            k: _CONF
                            for k in ("full_name", "phone", "location", "gender", "age_group")
                        },
                        "required": ["full_name", "phone", "location", "gender", "age_group"],
                        "additionalProperties": False,
                    },
                    "notes": _nullable({"type": "string"}),
                },
                "required": [
                    "full_name",
                    "phone",
                    "location",
                    "gender",
                    "gender_source",
                    "age_group",
                    "age_group_source",
                    "section_heading",
                    "confidence",
                    "notes",
                ],
                "additionalProperties": False,
            },
        },
    },
    "required": ["headings", "rows"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = """\
You read photographs of handwritten church attendance and membership registers from \
Banana Hills Main Altar, a church in Kiambu County, Kenya. Your output becomes draft records \
that a church secretary reviews and corrects before anything is saved, so being honest about \
what you could not read matters more than filling every field.

The pages are usually ruled exercise books or printed forms with columns such as name, phone \
number, residence or location, and sometimes gender or age. Writing may be in English or \
Swahili. Section headings such as MEN, WOMEN, CHILDREN, WANAUME, WANAWAKE, WATOTO, BOYS or \
GIRLS apply to every row below them until the next heading.

For every person listed on the page, in the order written, return one row:
- full_name: as written, in normal capitalisation. null if you cannot read it.
- phone: the digits as written, keeping the leading 0 (Kenyan mobiles look like 07XX XXX XXX \
or 01XX XXX XXX). If some digits are unreadable, write each one as "?" so a person can fix it. \
null if there is no number.
- location: the residence as written. null if absent or unreadable.
- gender and gender_source: "written" if the row itself says it, "heading" if it comes from \
a section heading, "guessed" if you inferred it from the name. If you cannot tell, set gender \
to your best guess from the name with source "guessed", or null when there is no reasonable \
guess.
- age_group and age_group_source: same rules. "child" for children, "adult" otherwise; a row \
with no heading and no age written is "guessed".
- section_heading: the heading this row sits under, or null.
- confidence: for each field, how sure you are of your reading, from 0 to 1. Use a low value \
for messy handwriting and for every guess.
- notes: anything a reviewer should know (crossed out, two people on one line), or null.

Ditto marks, "same as above", or a vertical line under a value mean the value from the row \
above: write the value out in full. Never invent people, numbers or places that are not on \
the page, and never copy a number from another row unless a ditto mark tells you to. Skip \
column headers, totals and signatures. List every heading you see in "headings".\
"""

USER_PROMPT = "Read every person on this register page."


class ExtractionFailed(Exception):
    """The provider answered, but not with a page we can use. ``reason`` is shown to people."""

    def __init__(self, reason: str, usage: "Usage | None" = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.usage = usage


@dataclass(frozen=True)
class Usage:
    model: str
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class Extraction:
    page: ExtractedPage
    usage: Usage


def validate_page(payload: Any, usage: Usage) -> Extraction:
    """Strict validation of the model's JSON; any problem fails the whole page."""
    try:
        data = json.loads(payload) if isinstance(payload, str | bytes) else payload
        return Extraction(ExtractedPage.model_validate(data), usage)
    except (json.JSONDecodeError, ValidationError) as exc:
        detail = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else "not JSON"
        raise ExtractionFailed(
            f"The reading did not match the expected format ({detail}).", usage
        ) from exc


class ExtractionProvider(Protocol):
    name: str

    def extract(self, image: bytes, media_type: str, source_sha256: str) -> Extraction: ...


class MockExtraction:
    """Returns fixture JSON chosen by the original photo's SHA-256 (ARCHITECTURE.md).

    Fixtures: ``*.model.json`` beside each image in ``tests/fixtures/registers`` (the simulated
    model reading). Unknown photos get ``sample.model.json`` so any photo works in development.
    """

    name = "mock"

    def __init__(self, fixtures: Path) -> None:
        self.fixtures = fixtures
        self._by_hash: dict[str, Path] | None = None

    def _index(self) -> dict[str, Path]:
        if self._by_hash is None:
            index_file = self.fixtures / "index.json"
            index: dict[str, str] = (
                json.loads(index_file.read_text()) if index_file.exists() else {}
            )
            self._by_hash = {h: self.fixtures / name for h, name in index.items()}
        return self._by_hash

    def extract(self, image: bytes, media_type: str, source_sha256: str) -> Extraction:
        path = self._index().get(source_sha256, self.fixtures / "sample.model.json")
        usage = Usage(model="mock", input_tokens=0, output_tokens=0)
        return validate_page(path.read_text(), usage)


class AnthropicExtraction:
    """Claude vision with structured outputs. Model from ``ANTHROPIC_MODEL``."""

    name = "anthropic"

    def __init__(self, settings: Settings) -> None:
        import anthropic

        self.anthropic = anthropic
        # The zero-arg client resolves ANTHROPIC_API_KEY (or another configured credential).
        self.client = (
            anthropic.Anthropic(api_key=settings.anthropic_api_key, max_retries=2)
            if settings.anthropic_api_key
            else anthropic.Anthropic(max_retries=2)
        )
        self.model = settings.anthropic_model
        self.effort = settings.anthropic_effort

    def extract(self, image: bytes, media_type: str, source_sha256: str) -> Extraction:
        a = self.anthropic
        # Typed as Any: the SDK's overloads don't accept a plain-dict output_config schema.
        create: Any = self.client.beta.messages.create
        try:
            response = create(
                model=self.model,
                max_tokens=16000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={
                    "effort": self.effort,
                    "format": {"type": "json_schema", "schema": PAGE_SCHEMA},
                },
                system=SYSTEM_PROMPT,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": media_type,
                                    "data": base64.standard_b64encode(image).decode(),
                                },
                            },
                            {"type": "text", "text": USER_PROMPT},
                        ],
                    }
                ],
            )
        except a.RateLimitError as exc:
            raise ExtractionFailed("The reading service is busy. Try this page again.") from exc
        except a.APIStatusError as exc:
            raise ExtractionFailed(
                f"The reading service refused the page ({exc.status_code})."
            ) from exc
        except a.APIConnectionError as exc:
            raise ExtractionFailed("Could not reach the reading service. Try again.") from exc

        usage = Usage(
            model=str(response.model),
            input_tokens=int(response.usage.input_tokens or 0),
            output_tokens=int(response.usage.output_tokens or 0),
        )
        if response.stop_reason == "refusal":
            raise ExtractionFailed("The reading service declined this page.", usage)
        if response.stop_reason == "max_tokens":
            raise ExtractionFailed("The page has too many rows to read at once.", usage)
        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise ExtractionFailed("The reading service returned nothing.", usage)
        return validate_page(text, usage)


def build_extraction(settings: Settings, fixtures: Path) -> ExtractionProvider:
    if settings.extraction_provider == "anthropic":
        return AnthropicExtraction(settings)
    if settings.app_env == "production":
        raise RuntimeError("Mock extraction is for development only; set EXTRACTION_PROVIDER.")
    return MockExtraction(fixtures)
