"""A member's giving statement for one year (PDF), verified gifts only."""

import io
from datetime import date
from typing import Any

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from app.finance.service import METHOD_LABEL, kes
from app.reports.exports import _styles, _table


def statement_pdf(name: str, data: dict[str, Any], church_name: str) -> bytes:
    out = io.BytesIO()
    year = data["year"]
    doc = SimpleDocTemplate(
        out,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"Giving statement {year} · {name}",
        author=church_name,
    )
    st = _styles()
    story: list[Any] = [
        Paragraph(f"{church_name} · Giving statement", st["title"]),
        Paragraph(f"{name} · 1 January to 31 December {year}", st["sub"]),
        Spacer(1, 6 * mm),
        _table(
            ["Type", "Amount"],
            [[t["label"], kes(t["total_cents"])] for t in data["by_type"]]
            + [["Total", kes(data["total_cents"])]],
            [110 * mm, 60 * mm],
        ),
        Paragraph("Gifts", st["h"]),
        _table(
            ["Date", "Type", "Method", "Amount"],
            [
                [
                    f"{date.fromisoformat(g['date']):%-d %b %Y}",
                    g["type_label"],
                    METHOD_LABEL[g["method"]],
                    kes(g["amount_cents"]),
                ]
                for g in sorted(data["gifts"], key=lambda g: g["date"])
            ],
            [35 * mm, 50 * mm, 35 * mm, 50 * mm],
        ),
        Spacer(1, 6 * mm),
        Paragraph(
            "Verified gifts recorded with your name. Envelope and loose offerings without a "
            "name are not included. Thank you for your faithful giving.",
            st["sub"],
        ),
    ]
    doc.build(story)
    return out.getvalue()
