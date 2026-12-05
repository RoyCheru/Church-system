"""AnthropicExtraction against a fake client: request shape and every failure path.

No network: the SDK client is replaced after construction.
"""

import base64
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2
import pytest

from app.providers.extraction import (
    PAGE_SCHEMA,
    AnthropicExtraction,
    ExtractionFailed,
    build_extraction,
)
from tests.conftest import make_settings

SAMPLE = (Path(__file__).parent / "fixtures" / "registers" / "sample.model.json").read_text()
REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def response(text: str | None, stop_reason: str = "end_turn") -> SimpleNamespace:
    content = [] if text is None else [SimpleNamespace(type="text", text=text)]
    return SimpleNamespace(
        model="claude-opus-5-5",
        stop_reason=stop_reason,
        content=content,
        usage=SimpleNamespace(input_tokens=1200, output_tokens=800),
    )


class FakeMessages:
    def __init__(self, result: Any) -> None:
        self.result = result
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def provider(result: Any) -> tuple[AnthropicExtraction, FakeMessages]:
    p = AnthropicExtraction(
        make_settings(extraction_provider="anthropic", anthropic_api_key="test-key")
    )
    fake = FakeMessages(result)
    p.client = SimpleNamespace(beta=SimpleNamespace(messages=fake))  # type: ignore[assignment]
    return p, fake


def test_request_shape_and_valid_page() -> None:
    p, fake = provider(response(SAMPLE))
    out = p.extract(b"jpeg-bytes", "image/jpeg", "abc")

    assert out.page.rows[0].full_name == "Baraka Mutua"
    assert (out.usage.model, out.usage.input_tokens, out.usage.output_tokens) == (
        "claude-opus-5-5",
        1200,
        800,
    )
    call = fake.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["output_config"]["format"] == {"type": "json_schema", "schema": PAGE_SCHEMA}
    assert call["output_config"]["effort"] == "high"
    image = call["messages"][0]["content"][0]
    assert image["source"]["media_type"] == "image/jpeg"
    assert base64.standard_b64decode(image["source"]["data"]) == b"jpeg-bytes"


@pytest.mark.parametrize(
    ("result", "reason"),
    [
        (response(None, "refusal"), "declined"),
        (response('{"rows": [', "max_tokens"), "too many rows"),
        (response(None), "returned nothing"),
        (response("not json"), "expected format"),
        (response(json.dumps({"headings": [], "rows": [{"phone": "0711"}]})), "expected format"),
    ],
)
def test_unusable_answers_fail_the_page_and_keep_usage(result: Any, reason: str) -> None:
    p, _ = provider(result)
    with pytest.raises(ExtractionFailed) as exc:
        p.extract(b"x", "image/jpeg", "abc")
    assert reason in exc.value.reason
    assert exc.value.usage is not None
    assert exc.value.usage.output_tokens == 800  # tokens were spent; they are still recorded


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (
            anthropic.RateLimitError(
                "slow down", response=httpx2.Response(429, request=REQUEST), body=None
            ),
            "busy",
        ),
        (
            anthropic.BadRequestError(
                "bad", response=httpx2.Response(400, request=REQUEST), body=None
            ),
            "refused the page (400)",
        ),
        (anthropic.APIConnectionError(request=REQUEST), "Could not reach"),
    ],
)
def test_api_errors_become_page_failures(error: Exception, reason: str) -> None:
    p, _ = provider(error)
    with pytest.raises(ExtractionFailed) as exc:
        p.extract(b"x", "image/jpeg", "abc")
    assert reason in exc.value.reason


def test_mock_refused_in_production(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError):
        build_extraction(make_settings(app_env="production"), tmp_path)
