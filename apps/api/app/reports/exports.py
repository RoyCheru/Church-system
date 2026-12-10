"""Report files: Excel (openpyxl) and PDF (ReportLab, pure Python: ADR-042)."""

import io
from datetime import date
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, Line, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

NAVY = colors.HexColor("#1F2A5A")
GOLD = colors.HexColor("#E2A72E")
ORANGE = colors.HexColor("#C2410C")
GREY = colors.HexColor("#E8EBF3")
CATEGORY = {"man": "Man", "woman": "Woman", "child": "Child"}


def month_label(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%B %Y")


def day_label(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b')}"


def scope_label(report: dict[str, Any]) -> str:
    return report["department"]["name"] if report["department"] else "Whole church"


def _pct(value: int | None) -> str:
    return "-" if value is None else f"{value}%"


def _change(value: int | None) -> str:
    if value is None:
        return "-"
    return f"+{value}" if value > 0 else str(value)


def kpi_rows(report: dict[str, Any]) -> list[tuple[str, str]]:
    k = report["kpis"]
    prev = month_label(report["previous_month"])
    rate = k["rate"]
    rate_text = _pct(rate["percent"])
    if k["small"] and rate["sundays"]:
        rate_text += f" ({rate['present']} of {rate['possible']} member-Sundays)"
    v = report["visitors"]
    return [
        (
            "Average attendance",
            "-" if k["average_attendance"] is None else str(k["average_attendance"]),
        ),
        (f"Change vs {prev}", _change(k["change"])),
        ("Attendance rate (members)", f"{rate_text} of {k['members']} members"),
        ("New visitors", f"{v['new']} ({v['need_followup']} need follow-up)"),
        ("Visitors who came back", str(v["returned"])),
        ("Became members", str(v["became_members"])),
        (
            "Services counted",
            f"{k['services_counted']}"
            + (" · all registers closed" if k["all_closed"] else " · some registers open"),
        ),
        (
            "Meeting attendance",
            _pct(report["meetings"]["percent"])
            + f" ({report['meetings']['present']} of {report['meetings']['marked']} marks)"
            + _outside(report["meetings"].get("outside_guests", 0)),
        ),
    ]


def _breakdown(report: dict[str, Any]) -> tuple[str, list[str], list[list[Any]]]:
    if report["scope"] == "church":
        rows = [[r["name"], r["members"], _pct(r["percent"])] for r in report["by_department"]]
        return "Attendance rate by department", ["Department", "Members", "Rate"], rows
    rows = [
        [
            r["full_name"],
            CATEGORY.get(r["category"], ""),
            f"{r['present']} of {r['sundays']}",
            f"{r['meetings_present']} of {r['meetings']}" if r["meetings"] else "-",
        ]
        for r in report["by_member"]
    ]
    return "Attendance by member", ["Member", "Category", "Sundays", "Meetings"], rows


# --- Excel ----------------------------------------------------------------------------------


def _sheet(wb: Workbook, title: str, header: list[str], rows: list[list[Any]]) -> None:
    ws = wb.create_sheet(title[:31])
    ws.append(header)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F2A5A")
    for row in rows:
        ws.append(row)
    for i, _ in enumerate(header, start=1):
        width = max([len(str(header[i - 1]))] + [len(str(r[i - 1])) for r in rows if len(r) >= i])
        ws.column_dimensions[get_column_letter(i)].width = min(max(10, width + 2), 50)
    ws.freeze_panes = "A2"


def _sundays_text(p: dict[str, Any]) -> str:
    """ADR-051: "X of Y Sundays (Z%)"."""
    return f"{p['present']} of {p['sundays']} Sundays ({_pct(p['percent'])})"


def _outside(n: int) -> str:
    """R-49: outside guests are shown beside the meeting rate, never in it."""
    if not n:
        return ""
    return f" · {n} outside {'guest' if n == 1 else 'guests'}"


def xlsx(report: dict[str, Any], church_name: str) -> bytes:
    wb = Workbook()
    summary = wb.create_sheet("Summary")
    wb.remove(wb.worksheets[0])
    summary.append([f"{church_name} · Attendance report"])
    summary["A1"].font = Font(bold=True, size=14)
    summary.append([f"{scope_label(report)} · {month_label(report['month'])}"])
    summary.append([])
    for label, value in kpi_rows(report):
        summary.append([label, value])
    summary.column_dimensions["A"].width = 32
    summary.column_dimensions["B"].width = 48

    prev_avg = report["kpis"]["previous_average"]
    _sheet(
        wb,
        "Sundays",
        ["Date", "Present", "Men", "Women", "Children", "Previous month average"],
        [
            [date.fromisoformat(s["date"]), s["total"], s["man"], s["woman"], s["child"], prev_avg]
            for s in report["sundays"]
        ],
    )
    _title, header, rows = _breakdown(report)
    _sheet(wb, "Departments" if report["scope"] == "church" else "Members", header, rows)
    _sheet(
        wb,
        "Absence reasons",
        ["Reason", "Count"],
        [[r["label"], r["count"]] for r in report["absence_reasons"]],
    )
    _sheet(
        wb,
        "Top attenders",
        ["Member", "Sundays present", "Sundays", "Meetings present"],
        [
            [r["full_name"], r["present"], r["sundays"], r["meetings_present"]]
            for r in report["top_attenders"]
        ],
    )
    _sheet(
        wb,
        "Frequent absentees",
        ["Member", "Sundays present", "Sundays"],
        [[r["full_name"], r["present"], r["sundays"]] for r in report["frequent_absentees"]],
    )
    _sheet(
        wb,
        "Services",
        ["Date", "Time", "Service", "Present", "Register"],
        [
            [date.fromisoformat(s["date"]), s["time"], s["title"], s["present"], s["status"]]
            for s in report["services"]
        ],
    )
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, date):
                    cell.number_format = "d mmm yyyy"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# --- PDF ------------------------------------------------------------------------------------


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "t", parent=base["Title"], textColor=NAVY, alignment=0, fontSize=20
        ),
        "sub": ParagraphStyle(
            "s", parent=base["Normal"], fontSize=11, textColor=colors.HexColor("#475069")
        ),
        "h": ParagraphStyle(
            "h", parent=base["Heading2"], textColor=NAVY, fontSize=13, spaceBefore=10
        ),
        "body": base["Normal"],
    }


def _table(header: list[str], rows: list[list[Any]], widths: list[float] | None = None) -> Table:
    t = Table(
        [header, *rows] if rows else [header, ["None"] + [""] * (len(header) - 1)],
        colWidths=widths,
        repeatRows=1,
    )
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F6FA")]),
                ("GRID", (0, 0), (-1, -1), 0.25, GREY),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return t


def _sunday_chart(report: dict[str, Any], width: float) -> Drawing:
    sundays = report["sundays"]
    height = 60 * mm
    d = Drawing(width, height)
    if not sundays:
        d.add(String(0, height / 2, "No Sundays counted this month.", fontSize=10))
        return d
    chart = VerticalBarChart()
    chart.x, chart.y = 24, 18
    chart.width, chart.height = width - 40, height - 34
    chart.data = [[s["total"] for s in sundays]]
    chart.categoryAxis.categoryNames = [day_label(s["date"]) for s in sundays]
    top = max([s["total"] for s in sundays] + [report["kpis"]["previous_average"] or 0, 1])
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = int(top * 1.2) + 1
    chart.bars[0].fillColor = NAVY
    chart.bars[0].strokeColor = None
    chart.barLabelFormat = "%d"
    chart.barLabels.nudge = 7
    chart.barLabels.fontSize = 8
    d.add(chart)
    prev = report["kpis"]["previous_average"]
    if prev:
        y = chart.y + chart.height * prev / chart.valueAxis.valueMax
        d.add(
            Line(
                chart.x,
                y,
                chart.x + chart.width,
                y,
                strokeColor=GOLD,
                strokeWidth=1.5,
                strokeDashArray=[4, 3],
            )
        )
    return d


def pdf(report: dict[str, Any], church_name: str) -> bytes:
    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"Attendance report {report['month'][:7]}",
        author=church_name,
    )
    st = _styles()
    width = A4[0] - 32 * mm
    story: list[Any] = [
        Paragraph(f"{church_name} · Attendance report", st["title"]),
        Paragraph(f"{scope_label(report)} · {month_label(report['month'])}", st["sub"]),
        Spacer(1, 6 * mm),
        _table(
            ["Figure", "Value"], [list(r) for r in kpi_rows(report)], [width * 0.4, width * 0.6]
        ),
        Paragraph("Attendance each Sunday", st["h"]),
    ]
    prev = report["kpis"]["previous_average"]
    if prev:
        story.append(
            Paragraph(
                f"Dashed line = {month_label(report['previous_month'])} average ({prev})", st["sub"]
            )
        )
    story.append(_sunday_chart(report, width))
    title, header, rows = _breakdown(report)
    story += [Paragraph(title, st["h"]), _table(header, rows)]
    story += [
        Paragraph("Absence reasons (department meetings)", st["h"]),
        _table(["Reason", "Count"], [[r["label"], r["count"]] for r in report["absence_reasons"]]),
        Paragraph("Top attenders", st["h"]),
        _table(
            ["Member", "Sundays", "Meetings"],
            [
                [r["full_name"], f"{r['present']} of {r['sundays']}", r["meetings_present"]]
                for r in report["top_attenders"]
            ],
        ),
        Paragraph("Frequent absentees", st["h"]),
        _table(
            ["Member", "Sundays"],
            [
                [r["full_name"], f"{r['present']} of {r['sundays']}"]
                for r in report["frequent_absentees"]
            ],
        ),
        Paragraph("Services", st["h"]),
        _table(
            ["Date", "Time", "Service", "Present", "Register"],
            [
                [day_label(s["date"]), s["time"], s["title"], s["present"], s["status"]]
                for s in report["services"]
            ],
        ),
    ]
    doc.build(story)
    return out.getvalue()


def member_pdf(member: dict[str, Any], data: dict[str, Any], church_name: str) -> bytes:
    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"Attendance · {member['full_name']}",
        author=church_name,
    )
    st = _styles()
    year = data["year"]
    story: list[Any] = [
        Paragraph(f"{church_name} · Attendance", st["title"]),
        Paragraph(member["full_name"], st["sub"]),
        Spacer(1, 6 * mm),
        _table(
            ["Figure", "Value"],
            [
                *(
                    [
                        [
                            data["period"]["label"],
                            _sundays_text(data["period"]),
                        ]
                    ]
                    if data.get("period")
                    else []
                ),
                [f"Sundays in {year.get('year', '')}", _sundays_text(year)],
            ],
        ),
        Paragraph("Last 12 Sundays", st["h"]),
        _table(
            ["Sunday", "Attendance"],
            [
                [
                    day_label(g["date"]),
                    {"present": "Present", "absent": "Absent", "before": "Before first visit"}[
                        g["state"]
                    ],
                ]
                for g in data["last_12"]
            ],
        ),
        Paragraph("Department meetings (last 12 months)", st["h"]),
        _table(
            ["Department", "Present", "Rate"],
            [
                [m["name"], f"{m['present']} of {m['marked']}", _pct(m["percent"])]
                for m in data["meetings"]
            ],
        ),
        Paragraph("Meeting absences", st["h"]),
        _table(
            ["Date", "Meeting", "Department", "Reason"],
            [
                [day_label(a["date"]), a["title"], a["department"] or "", a["reason_label"] or ""]
                for a in data["absences"]
            ],
        ),
    ]
    doc.build(story)
    return out.getvalue()
