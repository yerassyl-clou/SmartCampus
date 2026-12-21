#!/usr/bin/env python3
"""Build file 08 from its editable Markdown and normalized CSV inputs."""

from __future__ import annotations

import csv
import html
import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parents[4]
DOCS = ROOT / "docs" / "final-exam"
OUT = DOCS / "submission" / "08-financial-and-resource-management-report.pdf"
NAVY = colors.HexColor("#18324B")
BLUE = colors.HexColor("#275D7A")
TEAL = colors.HexColor("#17807C")
PALE = colors.HexColor("#EAF1F5")
INK = colors.HexColor("#202B35")
MUTED = colors.HexColor("#5E6B75")
RULE = colors.HexColor("#CBD5DC")
RED = colors.HexColor("#A73B3B")


def styles():
    base = getSampleStyleSheet()
    base.add(ParagraphStyle(
        "ReportTitle", parent=base["Title"], fontName="Helvetica-Bold",
        fontSize=20, leading=24, textColor=NAVY, alignment=TA_CENTER,
        spaceAfter=8,
    ))
    base.add(ParagraphStyle(
        "ReportMeta", parent=base["BodyText"], fontName="Helvetica",
        fontSize=8, leading=10, textColor=MUTED, alignment=TA_CENTER,
        spaceAfter=5,
    ))
    base.add(ParagraphStyle(
        "Section", parent=base["Heading2"], fontName="Helvetica-Bold",
        fontSize=12, leading=15, textColor=BLUE, spaceBefore=9,
        spaceAfter=5, keepWithNext=True,
    ))
    base.add(ParagraphStyle(
        "Subsection", parent=base["Heading3"], fontName="Helvetica-Bold",
        fontSize=9.5, leading=12, textColor=NAVY, spaceBefore=6,
        spaceAfter=4, keepWithNext=True,
    ))
    base.add(ParagraphStyle(
        "BodyReport", parent=base["BodyText"], fontName="Helvetica",
        fontSize=8.3, leading=11.2, textColor=INK, spaceAfter=5,
    ))
    base.add(ParagraphStyle(
        "BulletReport", parent=base["BodyReport"], leftIndent=11,
        firstLineIndent=-7, spaceAfter=3,
    ))
    base.add(ParagraphStyle(
        "TableHead", parent=base["BodyText"], fontName="Helvetica-Bold",
        fontSize=6.7, leading=8.2, textColor=colors.white, spaceAfter=0,
    ))
    base.add(ParagraphStyle(
        "TableCell", parent=base["BodyText"], fontName="Helvetica",
        fontSize=6.5, leading=8.1, textColor=INK, spaceAfter=0,
    ))
    base.add(ParagraphStyle(
        "Callout", parent=base["BodyText"], fontName="Helvetica-Bold",
        fontSize=8, leading=11, textColor=RED, backColor=PALE,
        borderColor=RULE, borderWidth=0.5, borderPadding=6, spaceAfter=7,
    ))
    return base


def markup(text: str) -> str:
    value = html.escape(text, quote=False)
    value = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", value)
    value = re.sub(r"`([^`]+)`", r'<font name="Courier">\1</font>', value)
    value = re.sub(
        r"\[([^\]]+)\]\(([^)]+)\)",
        r'<link href="\2" color="#275D7A">\1</link>',
        value,
    )
    return value


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def markdown_table(path: Path, heading: str) -> list[list[str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    try:
        start = lines.index(heading) + 1
    except ValueError as exc:
        raise ValueError(f"Missing Markdown table heading {heading!r} in {path}") from exc
    table_lines = []
    for line in lines[start:]:
        if not line.startswith("|"):
            if table_lines:
                break
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
            continue
        table_lines.append(cells)
    if len(table_lines) < 2:
        raise ValueError(f"No data rows under {heading!r} in {path}")
    expected = len(table_lines[0])
    if any(len(row) != expected for row in table_lines):
        raise ValueError(f"Malformed Markdown table under {heading!r} in {path}")
    return table_lines


def styled_table(rows: list[list[str]], widths: list[float], style_set) -> Table:
    converted = []
    for row_index, row in enumerate(rows):
        paragraph_style = style_set["TableHead" if row_index == 0 else "TableCell"]
        converted.append([Paragraph(markup(str(cell)), paragraph_style) for cell in row])
    table = Table(converted, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.35, RULE),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return table


class ScopeChart(Flowable):
    def __init__(self):
        super().__init__()
        self.width = A4[0] - 34 * mm
        self.height = 133 * mm

    def _axes(self, canvas, x, y, width, height, max_y, ticks, title,
              x_labels, points, total_label):
        canvas.setFont("Helvetica-Bold", 8)
        canvas.setFillColor(NAVY)
        canvas.drawString(x, y + height + 12, title)
        left, right, bottom, top = x + 28, x + width - 8, y + 22, y + height - 5
        canvas.setStrokeColor(RULE)
        canvas.setLineWidth(0.5)
        canvas.line(left, bottom, left, top)
        canvas.line(left, bottom, right, bottom)
        canvas.setFont("Helvetica", 6.5)
        canvas.setFillColor(MUTED)
        for tick in ticks:
            ty = bottom + (top - bottom) * tick / max_y
            canvas.setStrokeColor(PALE)
            canvas.line(left, ty, right, ty)
            canvas.drawRightString(left - 5, ty - 2, str(tick))
        canvas.saveState()
        canvas.setDash(3, 2)
        canvas.setStrokeColor(MUTED)
        total_y = bottom + (top - bottom)
        canvas.line(left, total_y, right, total_y)
        canvas.restoreState()
        canvas.setFillColor(MUTED)
        canvas.drawRightString(right, top + 2, total_label)
        count = len(x_labels)
        xs = [left + 14 + i * (right - left - 28) / max(1, count - 1)
              for i in range(count)]
        for i, label in enumerate(x_labels):
            canvas.setFillColor(MUTED)
            canvas.setFont("Helvetica", 6.4)
            for line_number, text in enumerate(label.splitlines()):
                canvas.drawCentredString(xs[i], bottom - 13 - line_number * 7, text)
        for index, value, label in points:
            if value is None:
                canvas.setFillColor(RED)
                canvas.setFont("Helvetica-Bold", 7)
                canvas.drawCentredString(xs[index], bottom + 7, "unknown")
                continue
            py = bottom + (top - bottom) * value / max_y
            canvas.setFillColor(TEAL)
            canvas.circle(xs[index], py, 3.2, stroke=0, fill=1)
            canvas.setFillColor(INK)
            canvas.setFont("Helvetica-Bold", 7)
            canvas.drawCentredString(xs[index], py + 7, label)

    def draw(self):
        canvas = self.canv
        panel_h = 53 * mm
        x = 0
        width = self.width
        burnup = load_csv(DOCS / "monitoring" / "BURNUP.csv")
        final_rows = [row for row in burnup if row["series_id"] == "FINAL21"]
        final_labels = []
        for row in final_rows:
            day = row["cutoff_date_almaty"].split("-")[2]
            cutoff = row["cutoff_time_almaty"] or "time n/r"
            final_labels.append(f"{day} Dec\n{cutoff}")
        final_points = [
            (
                i,
                int(row["accepted_done"]) if row["accepted_done"].isdigit() else None,
                f'{row["accepted_done"]} / {row["scope_total"]}',
            )
            for i, row in enumerate(final_rows)
        ]
        final_total = int(final_rows[0]["scope_total"])
        self._axes(
            canvas, x, 72 * mm, width, panel_h, final_total,
            [0, final_total // 3, 2 * final_total // 3, final_total],
            "FINAL exam board status · Done tasks (count, not story points)",
            final_labels, final_points, f"scope = {final_total}",
        )
        sis_rows = [
            row for row in burnup
            if row["series_id"] == "SIS89" and row["cutoff_time_almaty"] != "start"
        ]
        sis_labels = [
            f'{row["cutoff_date_almaty"].split("-")[2]} '
            f'{"Oct" if row["cutoff_date_almaty"].split("-")[1] == "10" else "Nov"}\n'
            f'{row["cutoff_time_almaty"]}'
            for row in sis_rows
        ]
        sis_points = [
            (
                i,
                int(row["accepted_done"]) if row["accepted_done"].isdigit() else None,
                row["accepted_done"] if row["accepted_done"].isdigit() else "",
            )
            for i, row in enumerate(sis_rows)
        ]
        sis_total = int(sis_rows[0]["scope_total"])
        self._axes(
            canvas, x, 4 * mm, width, panel_h, sis_total,
            [0, sis_total // 4, sis_total // 2, 3 * sis_total // 4, sis_total],
            "Historical SIS89 development scope · story points",
            sis_labels, sis_points, f"planned total = {sis_total} SP",
        )


def forecast_table(style_set) -> Table:
    rows = load_csv(DOCS / "finance" / "FORECAST.csv")
    annual = [row for row in rows if row["period"] == "ANNUAL TOTAL"]
    table_rows = [[
        "Scenario", "Dept.\nmonths", "Revenue\nUSD", "Fixed\nUSD", "Variable\nUSD",
        "Startup\nUSD", "Net forecast\nUSD", "Actual",
    ]]
    for row in annual:
        table_rows.append([
            row["scenario"], row["department_months"], row["revenue_usd"],
            row["fixed_cost_usd"], row["variable_cost_usd"],
            row["startup_cost_usd"], row["net_usd"], "Unknown",
        ])
    widths = [value * mm for value in [28, 14, 21, 20, 20, 20, 28, 21]]
    return styled_table(table_rows, widths, style_set)


def actuals_table(style_set) -> Table:
    source = DOCS / "finance" / "ACTUALS.md"
    source_rows = markdown_table(source, "## Money and service usage")
    rows = [["Resource / period", "Approved cap", "Forecast / plan",
             "Supported actual", "Variance", "Evidence / limitation"]]
    for row in source_rows[1:]:
        period, resource, budget, forecast, actual, unit, variance, evidence = row
        if resource == "Academic projection":
            continue
        rows.append([
            f"{resource} / {period} / {unit}", budget, forecast, actual,
            variance, evidence,
        ])
    widths = [value * mm for value in [28, 22, 32, 25, 18, 47]]
    return styled_table(rows, widths, style_set)


def effort_table(style_set) -> Table:
    rows = markdown_table(DOCS / "finance" / "ACTUALS.md", "## Workload and effort")
    widths = [value * mm for value in [28, 72, 22, 50]]
    return styled_table(rows, widths, style_set)


def contributors_table(style_set) -> Table:
    source_rows = markdown_table(
        DOCS / "contributions" / "TEAM_CONTRIBUTION.md",
        "## Owner evidence matrix",
    )
    rows = [[
        "Owner", "Supported contribution evidence", "Actual human time",
        "Owner confirmation / share", "Cost evidence",
    ]]
    for row in source_rows[1:]:
        owner, work, human_time, confirmation, cost = row
        rows.append([owner, work, human_time, confirmation, cost])
    widths = [value * mm for value in [20, 52, 33, 38, 29]]
    return styled_table(rows, widths, style_set)


def build_story(md: str, style_set) -> list:
    story = []
    paragraph_lines: list[str] = []

    def flush_paragraph() -> None:
        if paragraph_lines:
            story.append(Paragraph(markup(" ".join(paragraph_lines)), style_set["BodyReport"]))
            paragraph_lines.clear()

    for line in md.splitlines():
        stripped = line.strip()
        if not stripped:
            flush_paragraph()
            continue
        if stripped == "{{FORECAST}}":
            flush_paragraph()
            story.extend([forecast_table(style_set), Spacer(1, 5)])
        elif stripped == "{{ACTUALS}}":
            flush_paragraph()
            story.extend([actuals_table(style_set), Spacer(1, 5)])
        elif stripped == "{{EFFORT}}":
            flush_paragraph()
            story.extend([effort_table(style_set), Spacer(1, 5)])
        elif stripped == "{{CHARTS}}":
            flush_paragraph()
            story.extend([
                ScopeChart(),
                Paragraph(
                    "Markers are discrete observations; no daily V2 values are "
                    "interpolated or connected. The 17/18 Dec FINAL aggregates "
                    "are reviewer-attested pending the permissioned all-task "
                    "export. SIS89 is a separate historical SP series; final "
                    "4 Nov EOD is unknown.",
                    style_set["BodyReport"],
                ),
            ])
        elif stripped == "{{CONTRIBUTORS}}":
            flush_paragraph()
            story.extend([contributors_table(style_set), Spacer(1, 5)])
        elif stripped.startswith("# "):
            flush_paragraph()
            story.append(Paragraph(markup(stripped[2:]), style_set["ReportTitle"]))
        elif stripped.startswith("## "):
            flush_paragraph()
            story.append(Paragraph(markup(stripped[3:]), style_set["Section"]))
        elif stripped.startswith("### "):
            flush_paragraph()
            story.append(Paragraph(markup(stripped[4:]), style_set["Subsection"]))
        elif stripped.startswith("- "):
            flush_paragraph()
            story.append(Paragraph("- " + markup(stripped[2:]), style_set["BulletReport"]))
        elif stripped.startswith("**") and stripped.endswith("**") and len(stripped) < 190:
            flush_paragraph()
            story.append(Paragraph(markup(stripped), style_set["ReportMeta"]))
        else:
            paragraph_lines.append(stripped)
    flush_paragraph()
    return story


class FinancialReport(BaseDocTemplate):
    def __init__(self, path: Path):
        super().__init__(
            str(path), pagesize=A4, leftMargin=17 * mm, rightMargin=17 * mm,
            topMargin=17 * mm, bottomMargin=18 * mm,
            title="Financial and Resource Management Report",
            author="SmartCampus FINAL-19",
        )
        frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height,
                      id="main")
        self.addPageTemplates([
            PageTemplate(id="report", frames=frame, onPage=self.decorate)
        ])

    @staticmethod
    def decorate(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(RULE)
        canvas.line(17 * mm, 13 * mm, A4[0] - 17 * mm, 13 * mm)
        canvas.setFillColor(MUTED)
        canvas.setFont("Helvetica", 7.3)
        canvas.drawString(17 * mm, 8.5 * mm, "SmartCampus · FINAL-19 — actual performance, finances and contributions · Submission copy")
        canvas.drawRightString(A4[0] - 17 * mm, 8.5 * mm, f"Page {doc.page}")
        canvas.restoreState()


def validate_forecast() -> None:
    rows = load_csv(DOCS / "finance" / "FORECAST.csv")
    months = [row for row in rows if row["scenario"] == "Historical baseline"
              and row["period"].startswith("M")]
    if len(months) != 12 or [row["period"] for row in months] != [
        f"M{i}" for i in range(1, 13)
    ]:
        raise ValueError("Historical forecast must contain ordered M1-M12 rows")
    annual = {row["scenario"]: row for row in rows if row["period"] == "ANNUAL TOTAL"}
    expected = {
        "Historical baseline": ("5600", "1920", "840", "800", "2040"),
        "Downside half-demand": ("2400", "1920", "360", "800", "-680"),
        "Downside exactly 14": ("2800", "1920", "420", "800", "-340"),
    }
    for scenario, values in expected.items():
        row = annual[scenario]
        actuals = tuple(row[key] for key in (
            "revenue_usd", "fixed_cost_usd", "variable_cost_usd",
            "startup_cost_usd", "net_usd",
        ))
        if actuals != values:
            raise ValueError(f"{scenario} changed: {actuals} != {values}")
        calculated = (int(row["revenue_usd"]) - int(row["fixed_cost_usd"])
                      - int(row["variable_cost_usd"]) - int(row["startup_cost_usd"]))
        if calculated != int(row["net_usd"]):
            raise ValueError(f"{scenario} arithmetic does not reconcile")

    monthly_fields = (
        "department_months", "revenue_usd", "fixed_cost_usd",
        "variable_cost_usd", "startup_cost_usd", "net_usd",
        "cumulative_net_usd",
    )
    blank_series = all(
        not any(row[field] for field in monthly_fields)
        and row["classification"] == "historical_monthly_allocation_unverified"
        and row["source_or_limit"]
        for row in months
    )
    complete_series = all(
        all(row[field] for field in monthly_fields)
        and row["classification"] == "historical_forecast_source_backed"
        and row["source_or_limit"]
        for row in months
    )
    if not (blank_series or complete_series):
        raise ValueError(
            "Monthly forecast must be wholly marked unavailable or fully "
            "source-backed and reconciled"
        )
    if complete_series:
        totals = {
            field: sum(int(row[field]) for row in months)
            for field in monthly_fields[:-1]
        }
        baseline = annual["Historical baseline"]
        expected_totals = {
            "department_months": int(baseline["department_months"]),
            "revenue_usd": int(baseline["revenue_usd"]),
            "fixed_cost_usd": int(baseline["fixed_cost_usd"]),
            "variable_cost_usd": int(baseline["variable_cost_usd"]),
            "startup_cost_usd": int(baseline["startup_cost_usd"]),
            "net_usd": int(baseline["net_usd"]),
        }
        if totals != expected_totals:
            raise ValueError(
                f"Monthly forecast does not reconcile to annual baseline: {totals}"
            )
        startup_months = [
            row for row in months if int(row["startup_cost_usd"]) != 0
        ]
        if (
            len(startup_months) != 1
            or int(startup_months[0]["startup_cost_usd"])
            != int(baseline["startup_cost_usd"])
        ):
            raise ValueError("The annual startup cost must be charged exactly once")
        cumulative = 0
        for month in months:
            calculated = (
                int(month["revenue_usd"])
                - int(month["fixed_cost_usd"])
                - int(month["variable_cost_usd"])
                - int(month["startup_cost_usd"])
            )
            if calculated != int(month["net_usd"]):
                raise ValueError(
                    f"{month['period']} monthly net does not reconcile"
                )
            cumulative += calculated
            if cumulative != int(month["cumulative_net_usd"]):
                raise ValueError(
                    f"{month['period']} cumulative net does not reconcile"
                )

def main() -> None:
    validate_forecast()
    source = DOCS / "submission" / "sources" / "08-financial-resource-management-report.md"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    report = FinancialReport(OUT)
    report.build(build_story(source.read_text(encoding="utf-8"), styles()))
    print(f"Built {OUT.relative_to(ROOT)} from editable Markdown and CSV inputs")


if __name__ == "__main__":
    main()
