"""Render the sprint-board PDF from a dated ClickUp extract.

Run with ReportLab installed: python render_task_board.py SNAPSHOT.json
"""

import argparse
from datetime import date, datetime
from html import escape
import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Table, TableStyle


STYLES = getSampleStyleSheet()
STYLES.add(ParagraphStyle("BoardBody", parent=STYLES["BodyText"], fontSize=8, leading=11, spaceAfter=4))
STYLES.add(ParagraphStyle("BoardTable", parent=STYLES["BodyText"], fontSize=7, leading=9))
STYLES.add(ParagraphStyle("BoardTitle", parent=STYLES["Title"], fontSize=18, leading=22,
                          textColor=HexColor("#16324f"), spaceAfter=9))
STYLES.add(ParagraphStyle("BoardSection", parent=STYLES["Heading2"], fontSize=11, leading=14,
                          textColor=HexColor("#16324f"), spaceBefore=9, spaceAfter=5))


def link(label, url):
    return f'<link href="{escape(url, quote=True)}">{escape(label)}</link>'


def task_table(tasks, estimate_heading):
    rows = [["Task / owner", "Status", "Due (Almaty)", "Priority", estimate_heading]]
    for task in tasks:
        identifier = link(task["id"], task["decision_url"])
        owners = escape(", ".join(task["owners"]))
        title = escape(task["title"])
        due = datetime.fromisoformat(task["due"]).strftime("%d %b %H:%M")
        rows.append([
            f'<b>{identifier}</b> {title}<br/><font color="#536779">{owners}</font>',
            task["status"].title(), due, task["priority"] or "Unspecified",
            task["plan_hours_on_dec08"] or "Not reported",
        ])
    table = Table(
        [[Paragraph(value, STYLES["BoardTable"]) for value in row] for row in rows],
        colWidths=[83 * mm, 22 * mm, 25 * mm, 15 * mm, 24 * mm], repeatRows=1,
    )
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HexColor("#dbe8f2")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, HexColor("#f5f8fb")]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.3, HexColor("#c6d2da")),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return table


def render(snapshot_path, output):
    snapshot = json.loads(snapshot_path.read_text())
    stamp = date.fromisoformat(snapshot["date"]).strftime("%d %B %Y")
    board = link("Open the ClickUp project board", snapshot["board_url"])
    screenshot = snapshot.get("screenshot")
    screenshot_note = (
        "A dated capture from the authenticated project board appears after the decision history."
        if screenshot else "The authenticated board image is still due. This draft includes the dated connector readback."
    )
    count = snapshot["counts"]
    counts = ", ".join(f"{count.get(key, 0)} {key.title()}"
                       for key in ("done", "review", "in progress", "to do"))
    final = [task for task in snapshot["tasks"] if task["id"].startswith("FINAL-")]
    historical = [task for task in snapshot["tasks"] if task["id"].startswith("SIS")]
    body = STYLES["BoardBody"]
    title = STYLES["BoardTitle"]
    heading = STYLES["BoardSection"]
    story = [
        Paragraph("Sprint backlog and task board", title),
        Paragraph(f"<b>{stamp} ClickUp readback</b> | SmartCampus | Asia/Almaty", body),
        Paragraph(f"The {count['total']}-task readback recorded {counts}. {board}. {screenshot_note}", body),
        Paragraph("Final sprint tasks", heading),
        Paragraph("Owners are Yerassyl Babayev, Danaya Aliyeva, Gleb Yurtayev and Ratislav Ovchinnikov. "
                  "Statuses and deadlines come from ClickUp. The 8 December replan supplies the recorded estimates "
                  "and remaining owner-hour ranges. Actual effort and current owner capacity remain unknown.", body),
        task_table(final, "Plan h / range"),
        PageBreak(),
        Paragraph("Sprint decisions and next steps", title),
    ]
    if historical:
        story.extend([
            Paragraph("The due dates cover December evidence verification. Estimates are the planned time for that work.", body),
            task_table(historical, "Plan h"),
        ])
    story.extend([
        Paragraph("Decision history", heading),
        Paragraph("<b>26 November.</b> The initial board evidence recorded all 21 FINAL tasks and 20 native dependencies. "
                  + link("FINAL-01 baseline", "https://github.com/yerassyl-clou/SmartCampus/pull/50"), body),
        Paragraph("<b>8 December.</b> The independent review reopened six historical checks and re-planned the final sprint. "
                  "Public release remained on hold pending accepted staging, independent qualification and operator GO. "
                  + link("Release decision and dependencies", "https://app.clickup.com/t/z8q7hby8e0#comment-1100310000250985"), body),
        Paragraph("<b>11 December.</b> The PM authorized review of the limited SIS12 evidence. The SIS89 interim "
                  "scope was approved subject to Gleb’s independent check. The end-of-day and historical records remain unverified. "
                  + link("SIS12 evidence decisions", "https://github.com/yerassyl-clou/SmartCampus/pull/67") + " | "
                  + link("SIS89 evidence decision", "https://github.com/yerassyl-clou/SmartCampus/pull/66"), body),
        *(Paragraph(escape(line), body) for line in snapshot.get("decisions", [])),
        Paragraph("The next board refresh is due 18 December. The ten-file portfolio review is planned for 19 December.", body),
    ])
    if snapshot.get("work"):
        story.append(Paragraph("Remaining work by owner", heading))
        story.extend(Paragraph(escape(line), body) for line in snapshot["work"])
    if screenshot:
        frame = Image(str(snapshot_path.parent / screenshot["file"]), width=169 * mm, height=179 * mm, kind="proportional")
        story.extend([
            PageBreak(), Paragraph("ClickUp board capture", title),
            Paragraph(escape(screenshot["caption"]), body), frame,
            Paragraph(board + ". The tables record tasks outside the visible board viewport.", body),
        ])

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(HexColor("#657582"))
        canvas.drawString(20 * mm, 13 * mm, f"SmartCampus | {stamp} ClickUp readback")
        canvas.drawRightString(190 * mm, 13 * mm, str(doc.page))

    pdf = SimpleDocTemplate(str(output), pagesize=A4, rightMargin=20 * mm, leftMargin=20 * mm,
                            topMargin=16 * mm, bottomMargin=20 * mm,
                            title="SmartCampus Sprint Backlog and Task Board", author="SmartCampus")
    pdf.build(story, onFirstPage=footer, onLaterPages=footer)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1]
                        / "submission/04-sprint-backlog-and-task-board.pdf")
    args = parser.parse_args()
    render(args.snapshot, args.output)
