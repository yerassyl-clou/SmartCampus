"""Rebuild from repository root: python3 docs/final-exam/submission/sources/build_09.py

Requires ReportLab. Verified byte-identical with Python 3.12.1 and ReportLab 5.1.3;
the PDF is written next to the sources directory. Draft requires owner review.
"""
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.lib.utils import simpleSplit
output_path = str(Path(__file__).resolve().parent.parent / '09-project-performance-and-retrospective.pdf')
pdf_canvas = canvas.Canvas(output_path, pagesize=A4, invariant=1)
page_width, page_height = A4
blue = HexColor('#174b7c')
grey = HexColor('#475569')
pale = HexColor('#eaf1f8')
ink = HexColor('#172332')

def text(x, y, s, size=9, bold=False, color=ink):
    pdf_canvas.setFillColor(color)
    pdf_canvas.setFont('Helvetica-Bold' if bold else 'Helvetica', size)
    pdf_canvas.drawString(x, y, s)

def para(x, y, s, width=510, size=9, leading=13):
    for line in simpleSplit(s, 'Helvetica', size, width):
        text(x, y, line, size)
        y -= leading
    return y

def link(x, y, label, url):
    text(x, y, label, 8, False, blue)
    pdf_canvas.linkURL(url, (x, y - 2, x + stringWidth(label, 'Helvetica', 8), y + 10), relative=0)

def header(title, sub):
    pdf_canvas.setFillColor(blue)
    pdf_canvas.rect(0, page_height - 83, page_width, 83, fill=1, stroke=0)
    text(42, page_height - 42, title, 19, True, white)
    text(42, page_height - 62, sub, 9, False, white)

def foot(n):
    pdf_canvas.setStrokeColor(HexColor('#ccd7e2'))
    pdf_canvas.line(42, 36, page_width - 42, 36)
    text(42, 23, 'PRELIMINARY  |  14 Dec 2026  |  Asia/Almaty (UTC+05)', 8, color=grey)
    text(page_width - 55, 23, str(n), 8, color=grey)
header('SmartCampus project performance', 'FINAL exam item 9  |  prepared by Danaya for review')
y = page_height - 108
text(42, y, 'By 8 December, three FINAL task PRs had merged', 14, True)
y -= 20
y = para(42, y, 'Git records one merged task on 26 November and three by 28 November. The chart uses the 21 FINAL tasks listed on 8 December as a fixed reference. Earlier scope changes are unknown. Merge counts alone cannot establish accepted scope, ClickUp transitions or human effort. Page 2 shows the dated board observations.', 510, 9, 13)
y -= 8
text(42, y, 'Git merges across the 21 tasks listed on 8 December', 11, True)
y -= 12
left = 85
right = 520
bottom = y - 160
top = y - 10
pdf_canvas.setStrokeColor(HexColor('#d5e0ea'))
for v in [0, 5, 10, 15, 20, 21]:
    yy = bottom + (top - bottom) * v / 21
    pdf_canvas.line(left, yy, right, yy)
    text(59, yy - 3, str(v), 8, color=grey)
xs = [120, 180, 480]
done = [1, 3, 3]
rem = [20, 18, 18]
for vals, col in [(done, blue), (rem, HexColor('#d77937'))]:
    pdf_canvas.setStrokeColor(col)
    pdf_canvas.setLineWidth(2)
    for i in range(2):
        y0 = bottom + (top - bottom) * vals[i] / 21
        y1 = bottom + (top - bottom) * vals[i + 1] / 21
        pdf_canvas.line(xs[i], y0, xs[i + 1], y0)
        pdf_canvas.line(xs[i + 1], y0, xs[i + 1], y1)
    for x, v in zip(xs, vals):
        yy = bottom + (top - bottom) * v / 21
        pdf_canvas.setFillColor(col)
        pdf_canvas.circle(x, yy, 3, fill=1, stroke=0)
        text(x + 6, yy + 3, str(v), 8, True, col)
for x, l in zip(xs, ['26 Nov', '28 Nov', '8 Dec']):
    text(x - 16, bottom - 15, l, 8, color=grey)
text(100, bottom - 33, 'Merged task PRs', 8, True, blue)
text(290, bottom - 33, 'Tasks without a merged PR', 8, True, HexColor('#b85e25'))
y = bottom - 55
text(42, y, 'Dated milestones and daily performance', 11, True)
y -= 16
for date, desc in [('24 Nov', 'Gleb source has one partial event; scope totals unknown.'), ('26 Nov', '19:05 - FINAL-01 merged (#50); cumulative 1.'), ('28 Nov', '00:07 - FINAL-02 (#51); 00:34 - FINAL-06 (#53); cumulative 3.'), ('8 Dec', 'Git merge observation: 3 merged items; 18 of historical 21-task snapshot not yet merged.'), ('11 Dec', 'Yerassyl confirmed protected demo Preview browser verification for #54; not private workspace or pilot evidence.'), ('14 Dec', 'Dated board observation: 3 FINAL tasks Done and 18 remaining; historical snapshot, not current board state or completion evidence.')]:
    text(42, y, date, 9, True)
    y = para(105, y, desc, 445, 9, 12) - 3
y -= 5
y = para(42, y, "These are milestone-day observations, not a complete daily activity log. Gleb's 24 Nov row has unknown scope totals. The older sprint CSVs leave actuals blank. The merge series is independently reconstructed, not a recovered source series.", 510, 8.5, 12)
link(42, y - 3, 'PR #50', 'https://github.com/yerassyl-clou/SmartCampus/pull/50')
link(100, y - 3, 'PR #51', 'https://github.com/yerassyl-clou/SmartCampus/pull/51')
link(158, y - 3, 'PR #53', 'https://github.com/yerassyl-clou/SmartCampus/pull/53')
link(216, y - 3, 'Gleb BURNUP.csv at PR #43 SHA', 'https://github.com/yerassyl-clou/SmartCampus/blob/90d412440b31710298aa1e2bb22361007c4825cb/docs/final-exam/monitoring/BURNUP.csv')
foot(1)
pdf_canvas.showPage()
header('Events, lessons and next actions', 'Historical results have narrow samples; future evidence remains pending')
y = page_height - 108
text(42, y, 'Event timeline and changes', 12, True)
y -= 18
for date, s in [('10 Nov', 'QA baseline and scoped feedback recorded; integration and verification followed. Board closure lagged after a ClickUp quota delay.'), ('17-18 Nov', 'The team reassigned 165 planned minutes and published a time logging protocol. Resource gaps and an offline backend test guard were documented.'), ('24 Nov', 'Deadline navigation improved: 2/2 failed to 0/2 failed in two local viewport journeys. Hosted PR checks improved from 0/2 to 2/2 in one comparison; acceptance traceability improved 0/1 to 1/1 for one task.'), ('8 Dec', 'Git showed three merged task PRs out of 21. Adapter #54 and blockers #43/#55/#56 remained open.'), ('11 Dec', 'Yerassyl confirmed protected demo Preview browser checks; readiness remains demo_only and private integration is not established.'), ('14 Dec', 'A separate combined run passed 25 service tests; this does not change the earlier 22-test adapter run. FINAL-17 remains Hold (#63); accepted FINAL-19 inputs are unavailable for this draft. Preserve the 18 Dec evidence refresh.')]:
    text(42, y, date, 9, True)
    y = para(105, y, s, 445, 9, 12) - 6
y -= 3
text(42, y, 'Board observations (separate from merge chart)', 11, True)
y -= 15
y = para(42, y, 'On 11 December the board held 97 tasks. The export contained 27 task rows, including 21 FINAL tasks. Of these, 3 were Done and 18 remained. The 14 December snapshot also recorded 3 Done and 18 remaining among the 21 FINAL tasks. Both counts describe the board only at the time of capture.', 510, 8.3, 11) - 3
link(42, y, '11 Dec board JSON', 'https://github.com/yerassyl-clou/SmartCampus/blob/ff1a6f9244e931282bd78d082758bc3876d87cb6/docs/final-exam/evidence/FINAL-13/board-2026-12-11.json')
link(160, y, '14 Dec board JSON', 'https://github.com/yerassyl-clou/SmartCampus/blob/ff1a6f9244e931282bd78d082758bc3876d87cb6/docs/final-exam/evidence/FINAL-13/board-2026-12-14.json')
y -= 16
y -= 3
text(42, y, 'Lessons and accountable checkpoints', 12, True)
y -= 18
for s in ['Danaya will reconcile the dated milestones with the FINAL-19 sources on 18 December. Each reported change should link to its source and date.', 'The confirmed daily report, accepted scope and changes, dated sprint burnup or burndown, full event timeline and team retrospective remain unavailable. Gleb should supply these along with an agreed improvement action, owner and success measure for the 18 December refresh.', 'Yerassyl / technical owners - review #54 and blockers #43/#55/#56, verify the release Hold in #63, and record dated evidence at the next checkpoint.', 'Team - retain revision-pinned acceptance and automated PR checks; review adoption beyond the one-task and one-PR pilots at the next retrospective.']:
    y = para(52, y, '- ' + s, 495, 9, 12) - 6
y -= 2
y = para(42, y, 'Public adoption metrics are unavailable. Actual human hours and costs are unknown. Hosted usage and release outcomes remain unverified. AI assistance: Codex drafted and formatted this report from cited sources; Danaya must review and approve it.', 510, 9, 12) - 4
text(42, y, 'Evidence links', 10, True)
y -= 15
link(42, y, 'Historical event register', 'https://github.com/yerassyl-clou/SmartCampus/blob/6c328b24f77e54f4e4efc0d520d1ce973510ac78/docs/SIS13/event-timeline/EVENT_TIMELINE.md')
link(170, y, 'Improvement action plan', 'https://github.com/yerassyl-clou/SmartCampus/blob/6c328b24f77e54f4e4efc0d520d1ce973510ac78/docs/SIS13/improvement-plan/ACTION_PLAN.md')
link(310, y, 'Hosted CI run', 'https://github.com/yerassyl-clou/SmartCampus/actions/runs/45393821788')
y -= 15
link(42, y, '#54 Preview confirmation', 'https://github.com/yerassyl-clou/SmartCampus/pull/54#issuecomment-7614109494')
link(160, y, '#55', 'https://github.com/yerassyl-clou/SmartCampus/pull/55')
link(205, y, '#56', 'https://github.com/yerassyl-clou/SmartCampus/pull/56')
link(250, y, '#63 release HOLD', 'https://github.com/yerassyl-clou/SmartCampus/pull/63')
foot(2)
pdf_canvas.save()
