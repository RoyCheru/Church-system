"""Field accuracy of register reading against the evaluation set (PRD 5.5, ADR-017).

Each ``NN.jpg`` with an ``NN.expected.json`` is read by the chosen provider, normalised exactly as
the import does, then matched row by row to the truth (best name match, so one missed row does
not shift every row after it). Accuracy per field = correct / expected rows.
"""

import difflib
import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.imports import service
from app.imports.images import prepare
from app.models import ImportBatch, ImportPage, normalise_name
from app.providers.extraction import ExtractionFailed, ExtractionProvider

FIELDS = ("full_name", "phone", "location", "gender", "age_group")


@dataclass
class PageResult:
    name: str
    expected: int
    found: int
    matched: int
    correct: dict[str, int] = field(default_factory=dict)
    error: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0


def _same(f: str, got: Any, want: Any) -> bool:
    if f == "full_name":
        return bool(got and want and normalise_name(got) == normalise_name(want))
    if f == "location":
        return (got or "").casefold() == (want or "").casefold()
    return bool(got == want)


def evaluate_page(provider: ExtractionProvider, image_path: Path) -> PageResult:
    truth = json.loads(image_path.with_suffix(".expected.json").read_text())["rows"]
    result = PageResult(image_path.stem, expected=len(truth), found=0, matched=0)
    photo = prepare(image_path.read_bytes())
    try:
        extraction = provider.extract(photo.page, "image/jpeg", photo.sha256)
    except ExtractionFailed as exc:
        result.error = exc.reason
        return result
    result.input_tokens = extraction.usage.input_tokens
    result.output_tokens = extraction.usage.output_tokens
    batch = ImportBatch(id=uuid.uuid4(), source="image")
    page = ImportPage(id=uuid.uuid4(), page_no=1)
    rows = service.rows_from_page(batch, page, extraction)
    result.found = len(rows)

    unused = list(range(len(rows)))
    for want in truth:
        best, score = None, 0.0
        for i in unused:
            ratio = difflib.SequenceMatcher(
                None, normalise_name(rows[i].full_name or ""), normalise_name(want["full_name"])
            ).ratio()
            if ratio > score:
                best, score = i, ratio
        if best is None or score < 0.6:
            continue
        unused.remove(best)
        result.matched += 1
        got = rows[best]
        for f in FIELDS:
            if _same(f, getattr(got, f), want[f]):
                result.correct[f] = result.correct.get(f, 0) + 1
    return result


def run(provider: ExtractionProvider, folder: Path) -> list[PageResult]:
    images = sorted(
        p for p in folder.iterdir() if p.suffix in (".jpg", ".jpeg", ".png")
        and p.with_suffix(".expected.json").exists()
    )  # fmt: skip
    return [evaluate_page(provider, p) for p in images]


def report(results: list[PageResult], provider: str) -> str:
    expected = sum(r.expected for r in results)
    found = sum(r.found for r in results)
    lines = [f"Register reading accuracy ({provider}, {len(results)} pages, {expected} people)", ""]
    header = f"{'page':<6}{'rows':>9}" + "".join(f"{f:>11}" for f in FIELDS)
    lines.append(header)
    for r in results:
        if r.error:
            lines.append(f"{r.name:<6}  FAILED: {r.error}")
            continue
        cells = "".join(f"{r.correct.get(f, 0) / r.expected:>11.0%}" for f in FIELDS)
        lines.append(f"{r.name:<6}{f'{r.found}/{r.expected}':>9}{cells}")
    lines.append("-" * len(header))
    totals = {f: sum(r.correct.get(f, 0) for r in results) for f in FIELDS}
    if expected:
        cells = "".join(f"{totals[f] / expected:>11.0%}" for f in FIELDS)
        lines.append(f"{'all':<6}{f'{found}/{expected}':>9}{cells}")
        overall = sum(totals.values()) / (expected * len(FIELDS))
        lines += ["", f"Overall field accuracy: {overall:.1%}"]
    tokens_in = sum(r.input_tokens for r in results)
    tokens_out = sum(r.output_tokens for r in results)
    if tokens_in or tokens_out:
        lines.append(f"Tokens: {tokens_in} in, {tokens_out} out")
    failed = sum(1 for r in results if r.error)
    if failed:
        lines.append(f"Pages failed: {failed}")
    return "\n".join(lines)
