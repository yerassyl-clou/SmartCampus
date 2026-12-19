#!/usr/bin/env python3
"""Render the editable FINAL-15 Markdown sources to review PDFs."""

from __future__ import annotations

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
    Frame,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "docs" / "final-exam" / "submission"
DOCUMENTS = (
    ("business/BUSINESS_CASE.md", "01-business-case.pdf"),
    ("planning/ROADMAP.md", "03-product-roadmap.pdf"),
)

NAVY = colors.HexColor("#18324B")
BLUE = colors.HexColor("#275D7A")
PALE = colors.HexColor("#EAF1F5")
INK = colors.HexColor("#202B35")
MUTED = colors.HexColor("#5E6B75")
RULE = colors.HexColor("#CBD5DC")


def inline_markup(text: str) -> str:
    value = html.escape(text, quote=False)
    value = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", value)
    value = re.sub(r"`([^`]+)`", r'<font name="Courier">\1</font>', value)
    value = re.sub(
        r"\[([^\]]+)\]\(([^)]+)\)",
        r'<link href="\2" color="#275D7A">\1</link>',
        value,
    )
    return value


def make_styles():
    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            "DocTitle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=21,
            leading=26,
            textColor=NAVY,
            alignment=TA_CENTER,
            spaceAfter=12,
        )
    )
    styles.add(
        ParagraphStyle(
            "H2Custom",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=16,
            textColor=BLUE,
            spaceBefore=11,
            spaceAfter=6,
            keepWithNext=True,
        )
    )
    styles.add(
        ParagraphStyle(
            "H3Custom",
            parent=styles["Heading3"],
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=13,
            textColor=NAVY,
            spaceBefore=8,
            spaceAfter=4,
            keepWithNext=True,
        )
    )
    styles.add(
        ParagraphStyle(
            "BodyCustom",
            parent=styles["BodyText"],
            fontName="Helvetica",
            fontSize=8.6,
            leading=12,
            textColor=INK,
            spaceAfter=6,
        )
    )
    styles.add(
        ParagraphStyle(
            "BulletCustom",
            parent=styles["BodyCustom"],
            leftIndent=13,
            firstLineIndent=-8,
            bulletIndent=0,
            spaceAfter=3,
        )
    )
    styles.add(
        ParagraphStyle(
            "TableHeadCustom",
            parent=styles["BodyCustom"],
            fontName="Helvetica-Bold",
            fontSize=7.1,
            leading=9,
            textColor=colors.white,
            spaceAfter=0,
        )
    )
    styles.add(
        ParagraphStyle(
            "TableCellCustom",
            parent=styles["BodyCustom"],
            fontSize=7.0,
            leading=9,
            spaceAfter=0,
        )
    )
    styles.add(
        ParagraphStyle(
            "MetaCustom",
            parent=styles["BodyCustom"],
            fontSize=8,
            leading=10,
            textColor=MUTED,
            alignment=TA_CENTER,
            spaceAfter=10,
        )
    )
    return styles


def table_rows(lines: list[str]) -> list[list[str]]:
    rows = []
    for line in lines:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
            continue
        rows.append(cells)
    return rows


def build_story(markdown: str, styles) -> list:
    lines = markdown.splitlines()
    story = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        if line.startswith("|"):
            block = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                block.append(lines[i].strip())
                i += 1
            rows = table_rows(block)
            if rows:
                col_count = max(len(row) for row in rows)
                normalized = [row + [""] * (col_count - len(row)) for row in rows]
                converted = []
                for row_index, row in enumerate(normalized):
                    style = "TableHeadCustom" if row_index == 0 else "TableCellCustom"
                    converted.append(
                        [Paragraph(inline_markup(cell), styles[style]) for cell in row]
                    )
                usable = A4[0] - 34 * mm
                col_width = usable / col_count
                table = Table(
                    converted,
                    colWidths=[col_width] * col_count,
                    repeatRows=1,
                    hAlign="LEFT",
                )
                table.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("GRID", (0, 0), (-1, -1), 0.35, RULE),
                            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
                            ("LEFTPADDING", (0, 0), (-1, -1), 5),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                            ("TOPPADDING", (0, 0), (-1, -1), 5),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                        ]
                    )
                )
                story.extend([Spacer(1, 3), table, Spacer(1, 6)])
            continue
        if line.startswith("# "):
            story.append(Paragraph(inline_markup(line[2:]), styles["DocTitle"]))
        elif line.startswith("## "):
            story.append(Paragraph(inline_markup(line[3:]), styles["H2Custom"]))
        elif line.startswith("### "):
            story.append(Paragraph(inline_markup(line[4:]), styles["H3Custom"]))
        elif line.startswith("- "):
            story.append(
                Paragraph(
                    "- " + inline_markup(line[2:]), styles["BulletCustom"]
                )
            )
        elif line.startswith("**") and line.endswith("**") and len(line) < 190:
            story.append(Paragraph(inline_markup(line), styles["MetaCustom"]))
        elif line == "---":
            story.append(Spacer(1, 4))
        else:
            paragraph_lines = [line]
            i += 1
            while i < len(lines):
                next_line = lines[i].strip()
                if (
                    not next_line
                    or next_line.startswith(("# ", "## ", "### ", "|", "- "))
                    or next_line == "---"
                    or (
                        next_line.startswith("**")
                        and next_line.endswith("**")
                        and len(next_line) < 190
                    )
                ):
                    break
                paragraph_lines.append(next_line)
                i += 1
            story.append(
                Paragraph(inline_markup(" ".join(paragraph_lines)), styles["BodyCustom"])
            )
            continue
        i += 1
    return story


class ReviewPDF(BaseDocTemplate):
    def __init__(self, filename: Path, title: str):
        super().__init__(
            str(filename),
            pagesize=A4,
            rightMargin=17 * mm,
            leftMargin=17 * mm,
            topMargin=19 * mm,
            bottomMargin=17 * mm,
            title=title,
            author="SmartCampus FINAL-15",
        )
        frame = Frame(
            self.leftMargin,
            self.bottomMargin,
            self.width,
            self.height,
            id="normal",
        )
        self.addPageTemplates(
            [PageTemplate(id="review", frames=frame, onPage=self.decorate)]
        )

    @staticmethod
    def decorate(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(RULE)
        canvas.line(17 * mm, 13 * mm, A4[0] - 17 * mm, 13 * mm)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(17 * mm, 8.5 * mm, "SmartCampus | FINAL-15 — Business Case and Product Roadmap | Owner submission · review pending")
        canvas.drawRightString(A4[0] - 17 * mm, 8.5 * mm, f"Page {doc.page}")
        canvas.restoreState()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    styles = make_styles()
    for source_rel, output_name in DOCUMENTS:
        source = ROOT / "docs" / "final-exam" / source_rel
        output = OUT / output_name
        title = source.stem.replace("_", " ").title()
        document = ReviewPDF(output, title)
        document.build(build_story(source.read_text(encoding="utf-8"), styles))
        print(f"Built {output.relative_to(ROOT)} from {source.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
