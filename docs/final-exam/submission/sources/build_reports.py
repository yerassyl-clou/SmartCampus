"""Build English submission PDFs 06 and 07 for SmartCampus (FINAL-14).

Deterministic ReportLab generator (invariant=1). Run from anywhere:
    python3 docs/final-exam/submission/sources/build_reports.py

Visual design mirrors SmartCampus File 01 (clean editorial A4, restrained
navy/teal palette, horizontal table rules, vector summaries, and clickable
GitHub evidence links). Update the structured lists below when refreshing data.
"""

from __future__ import annotations

import html
from pathlib import Path

from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import (
    HRFlowable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

OUT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/yerassyl-clou/SmartCampus"

# Cohesive palette matching 01-business-case.pdf
NAVY = colors.HexColor("#123454")
TEAL = colors.HexColor("#006F69")
TEAL_BG = colors.HexColor("#EAF4F3")
INK = colors.HexColor("#1F2E3D")
MUTED = colors.HexColor("#56697A")
RULE = colors.HexColor("#C8D4DC")
SOFT = colors.HexColor("#F5F8FA")
AMBER = colors.HexColor("#8E5B13")
AMBER_BG = colors.HexColor("#FCF4E6")
BRICK = colors.HexColor("#9B362F")
BRICK_BG = colors.HexColor("#FAEDEC")
HEAT_LOW = colors.HexColor("#EEF4F2")
HEAT_MED = colors.HexColor("#F6EAD4")
HEAT_HIGH = colors.HexColor("#F2D5D0")
HEAT_CRIT = colors.HexColor("#E8BEB8")

PAGE_W, PAGE_H = A4
MARGIN_X = 16 * mm
BODY_W = PAGE_W - 2 * MARGIN_X

base = getSampleStyleSheet()


def mk(name, **kw):
    kw.setdefault("parent", base["Normal"])
    kw.setdefault("fontName", "Helvetica")
    kw.setdefault("textColor", INK)
    return ParagraphStyle(name=name, **kw)


S_TITLE = mk(
    "TitleE",
    fontName="Helvetica-Bold",
    fontSize=24,
    leading=28,
    textColor=NAVY,
    spaceAfter=4,
)
S_LEAD = mk(
    "LeadE",
    fontSize=11.0,
    leading=15.0,
    textColor=TEAL,
    spaceAfter=10,
)
S_H1 = mk(
    "H1E",
    fontName="Helvetica-Bold",
    fontSize=12.5,
    leading=16,
    textColor=NAVY,
    spaceBefore=10,
    spaceAfter=4,
    keepWithNext=True,
)
S_H2 = mk(
    "H2E",
    fontName="Helvetica-Bold",
    fontSize=9.2,
    leading=12.5,
    textColor=TEAL,
    spaceBefore=6,
    spaceAfter=2,
    keepWithNext=True,
)
S_BODY = mk(
    "BodyE",
    fontSize=8.7,
    leading=12.4,
    textColor=INK,
    spaceAfter=5,
)
S_BULLET = mk(
    "BulletE",
    fontSize=8.5,
    leading=11.9,
    textColor=INK,
    leftIndent=10,
    firstLineIndent=-7,
    spaceAfter=2.5,
)
S_SMALL = mk(
    "SmallE",
    fontSize=7.4,
    leading=10.1,
    textColor=MUTED,
    spaceAfter=2,
)
S_META_K = mk(
    "MetaK",
    fontName="Helvetica-Bold",
    fontSize=6.6,
    leading=8.5,
    textColor=MUTED,
)
S_META_V = mk(
    "MetaV",
    fontName="Helvetica-Bold",
    fontSize=8.3,
    leading=10.5,
    textColor=NAVY,
)
S_META_HOLD = mk(
    "MetaHold",
    fontName="Helvetica-Bold",
    fontSize=8.3,
    leading=10.5,
    textColor=BRICK,
)
S_TH = mk(
    "THE",
    fontName="Helvetica-Bold",
    fontSize=7.1,
    leading=9.1,
    textColor=NAVY,
)
S_TD = mk(
    "TDE",
    fontSize=7.35,
    leading=9.8,
    textColor=INK,
)
S_TD_B = mk(
    "TDBE",
    fontName="Helvetica-Bold",
    fontSize=7.35,
    leading=9.8,
    textColor=NAVY,
)
S_TD_T = mk(
    "TDTE",
    fontSize=6.95,
    leading=9.1,
    textColor=INK,
)
S_TD_TB = mk(
    "TDTBE",
    fontName="Helvetica-Bold",
    fontSize=6.95,
    leading=9.1,
    textColor=NAVY,
)
S_CODE = mk(
    "CodeE",
    fontName="Courier",
    fontSize=6.8,
    leading=9.2,
    textColor=NAVY,
)
S_BADGE_PASS = mk(
    "BadgePass",
    fontName="Helvetica-Bold",
    fontSize=6.4,
    leading=8.2,
    textColor=TEAL,
    alignment=1,
)
S_BADGE_PART = mk(
    "BadgePart",
    fontName="Helvetica-Bold",
    fontSize=6.4,
    leading=8.2,
    textColor=AMBER,
    alignment=1,
)
S_BADGE_BLK = mk(
    "BadgeBlk",
    fontName="Helvetica-Bold",
    fontSize=6.4,
    leading=8.2,
    textColor=BRICK,
    alignment=1,
)


def esc(text: str) -> str:
    return html.escape(text, quote=False)


def link(label: str, url: str) -> str:
    return f'<link href="{url}" color="#006F69">{esc(label)}</link>'


def p(text: str, style=S_BODY) -> Paragraph:
    return Paragraph(text, style)


def b(text: str) -> Paragraph:
    return Paragraph(f"&bull;&nbsp;&nbsp;{text}", S_BULLET)


def section(num: str, title: str):
    return [
        p(f"{num}&nbsp;&nbsp;{esc(title)}", S_H1),
        HRFlowable(width="100%", thickness=0.6, color=RULE, spaceBefore=0, spaceAfter=5),
    ]


def badge(label: str) -> Table:
    up = label.upper()
    if "PASS" in up or "MERGED" in up or "PASSED" in up or "GREEN" in up or "FIXED" in up:
        st, bg, br = S_BADGE_PASS, TEAL_BG, TEAL
    elif "BLOCK" in up or "HOLD" in up or "H x C" in up or "H x H" in up or "M x C" in up:
        st, bg, br = S_BADGE_BLK, BRICK_BG, BRICK
    else:
        st, bg, br = S_BADGE_PART, AMBER_BG, AMBER
    t = Table([[Paragraph(esc(label), st)]], colWidths=[17 * mm])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), bg),
                ("BOX", (0, 0), (-1, -1), 0.45, br),
                ("TOPPADDING", (0, 0), (-1, -1), 2.1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.1),
                ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    return t


def meta_strip(items):
    row = []
    for k, v, is_hold in items:
        row.append(
            [
                p(esc(k.upper()), S_META_K),
                p(esc(v), S_META_HOLD if is_hold else S_META_V),
            ]
        )
    w = BODY_W / len(items)
    t = Table([row], colWidths=[w] * len(items))
    t.setStyle(
        TableStyle(
            [
                ("LINEABOVE", (0, 0), (-1, 0), 0.9, NAVY),
                ("LINEBELOW", (0, 0), (-1, 0), 0.5, RULE),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return t


def clean_table(rows, widths, pad_v=4.2, tight=False, stripe=True, header_bg=SOFT):
    th = S_TH
    td = S_TD_T if tight else S_TD
    tdb = S_TD_TB if tight else S_TD_B
    data = []
    for ri, row in enumerate(rows):
        out_row = []
        for ci, cell in enumerate(row):
            if hasattr(cell, "wrap"):
                out_row.append(cell)
            elif ri == 0:
                out_row.append(Paragraph(str(cell), th))
            elif ci == 0:
                out_row.append(Paragraph(str(cell), tdb))
            else:
                out_row.append(Paragraph(str(cell), td))
        data.append(out_row)
    t = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    cmds = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), pad_v),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad_v),
        ("BACKGROUND", (0, 0), (-1, 0), header_bg),
        ("LINEABOVE", (0, 0), (-1, 0), 0.9, NAVY),
        ("LINEBELOW", (0, 0), (-1, 0), 0.7, NAVY),
        ("LINEBELOW", (0, 1), (-1, -2), 0.35, RULE),
        ("LINEBELOW", (0, -1), (-1, -1), 0.7, NAVY),
    ]
    if stripe:
        for i in range(2, len(rows), 2):
            cmds.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#FAFBFD")))
    t.setStyle(TableStyle(cmds))
    return t


def status_bar_chart() -> Drawing:
    """Horizontal stacked bar summarizing T01-T16 outcomes."""
    w = BODY_W
    h = 46
    d = Drawing(w, h)
    total = 16.0
    segs = [
        (1, TEAL, "1 PASS* (6%)"),
        (9, colors.HexColor("#C9923E"), "9 PARTIAL (56%)"),
        (6, BRICK, "6 BLOCKED (38%)"),
    ]
    d.add(
        String(
            0,
            h - 9,
            "RELEASE CASEBOOK STATUS  (16 REQUIRED END-TO-END CASES, T01-T16)",
            fontName="Helvetica-Bold",
            fontSize=6.8,
            fillColor=MUTED,
        )
    )
    bar_y = 18
    bar_h = 15
    x = 0.0
    for count, col, label in segs:
        sw = (count / total) * w
        d.add(Rect(x, bar_y, sw, bar_h, fillColor=col, strokeColor=colors.white, strokeWidth=1.0))
        if sw > 42:
            d.add(
                String(
                    x + sw / 2,
                    bar_y + 4.8,
                    label,
                    fontName="Helvetica-Bold",
                    fontSize=7.0,
                    fillColor=colors.white,
                    textAnchor="middle",
                )
            )
        x += sw
    # Legend line below
    lx = 0.0
    legend = [
        (TEAL, "1 PASS* - offline guest demo only", 122),
        (colors.HexColor("#C9923E"), "9 PARTIAL - local pass; hosted gates open", 158),
        (BRICK, "6 BLOCKED - hosted or device gate open", 140),
    ]
    for col, txt, step in legend:
        d.add(Rect(lx, 3.5, 7, 7, fillColor=col, strokeColor=None))
        d.add(
            String(
                lx + 10,
                4.2,
                txt,
                fontName="Helvetica",
                fontSize=6.5,
                fillColor=MUTED,
            )
        )
        lx += step
    return d


def risk_heatmap() -> Drawing:
    """Clean 3x3 Likelihood x Impact matrix plotting canonical #72 risks."""
    w = BODY_W
    h = 152
    d = Drawing(w, h)
    left = 68
    grid_w = w - left - 6
    cell_w = grid_w / 3.0
    cell_h = 38
    top_y = h - 20

    # Column headers
    cols = ["LOW LIKELIHOOD", "MEDIUM LIKELIHOOD", "HIGH LIKELIHOOD"]
    for ci, name in enumerate(cols):
        d.add(
            String(
                left + ci * cell_w + cell_w / 2,
                top_y + 6,
                name,
                fontName="Helvetica-Bold",
                fontSize=6.8,
                fillColor=MUTED,
                textAnchor="middle",
            )
        )

    # Rows top-to-bottom: Critical, High, Medium impact
    row_defs = [
        ("CRITICAL", "IMPACT", [HEAT_MED, HEAT_HIGH, HEAT_CRIT]),
        ("HIGH", "IMPACT", [HEAT_LOW, HEAT_MED, HEAT_HIGH]),
        ("MEDIUM", "IMPACT", [HEAT_LOW, HEAT_MED, HEAT_MED]),
    ]
    # Canonical #72 RSK-V2-01..08 positions: (row_idx, col_idx) -> list of lines
    cells = {
        (0, 1): ["RSK-V2-03", "Tenant leak / bypass"],
        (0, 2): ["RSK-V2-01", "Privacy / legal authority"],
        (1, 1): [
            "RSK-V2-02  OAuth / identity",
            "RSK-V2-08  Citation / date error",
        ],
        (1, 2): [
            "RSK-V2-04  Upload / TUS / cap",
            "RSK-V2-05  Groq quota / cost",
            "RSK-V2-06  Capacity / LMS cutoff",
        ],
        (2, 1): ["RSK-V2-07", "Weak pilot response (unmeasured)"],
    }

    for ri, (label1, label2, fills) in enumerate(row_defs):
        y = top_y - (ri + 1) * cell_h
        d.add(
            String(
                left - 8,
                y + cell_h / 2 + 2,
                label1,
                fontName="Helvetica-Bold",
                fontSize=7.0,
                fillColor=NAVY,
                textAnchor="end",
            )
        )
        d.add(
            String(
                left - 8,
                y + cell_h / 2 - 7,
                label2,
                fontName="Helvetica",
                fontSize=6.0,
                fillColor=MUTED,
                textAnchor="end",
            )
        )
        for ci in range(3):
            x = left + ci * cell_w
            d.add(
                Rect(
                    x,
                    y,
                    cell_w,
                    cell_h,
                    fillColor=fills[ci],
                    strokeColor=colors.white,
                    strokeWidth=1.8,
                )
            )
            lines = cells.get((ri, ci))
            if not lines:
                d.add(
                    String(
                        x + cell_w / 2,
                        y + cell_h / 2 - 2,
                        "-",
                        fontName="Helvetica",
                        fontSize=9,
                        fillColor=MUTED,
                        textAnchor="middle",
                    )
                )
            elif len(lines) == 2 and not lines[0].startswith("RSK-V2-02"):
                d.add(
                    String(
                        x + 8,
                        y + cell_h / 2 + 3,
                        lines[0],
                        fontName="Helvetica-Bold",
                        fontSize=7.3,
                        fillColor=NAVY,
                    )
                )
                d.add(
                    String(
                        x + 8,
                        y + cell_h / 2 - 6,
                        lines[1],
                        fontName="Helvetica",
                        fontSize=6.8,
                        fillColor=INK,
                    )
                )
            else:
                start_y = y + cell_h - 10 if len(lines) == 3 else y + cell_h / 2 + 4
                step = 10 if len(lines) == 3 else 11
                for li, txt in enumerate(lines):
                    d.add(
                        String(
                            x + 8,
                            start_y - li * step,
                            txt,
                            fontName="Helvetica-Bold" if li == 0 or "RSK-" in txt else "Helvetica",
                            fontSize=6.6,
                            fillColor=NAVY,
                        )
                    )

    # Legend bar
    d.add(Line(left, 16, left + grid_w, 16, strokeColor=RULE, strokeWidth=0.5))
    lx = left
    for col, txt in [
        (HEAT_LOW, "Lower exposure"),
        (HEAT_MED, "Moderate (monitor)"),
        (HEAT_HIGH, "High (mitigate before launch)"),
        (HEAT_CRIT, "Critical (blocks public GO)"),
    ]:
        d.add(Rect(lx, 3.5, 9, 8, fillColor=col, strokeColor=RULE, strokeWidth=0.4))
        d.add(String(lx + 12, 4.8, txt, fontName="Helvetica", fontSize=6.5, fillColor=MUTED))
        lx += 82 if "Lower" in txt else (88 if "Moderate" in txt else (120 if "High" in txt else 110))
    return d


def make_canvas_class(num_label: str, footer_title: str):
    class NumberedCanvas(pdfcanvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_page_states = []

        def showPage(self):
            self._saved_page_states.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved_page_states)
            for state in self._saved_page_states:
                self.__dict__.update(state)
                self._draw_chrome(total)
                super().showPage()
            super().save()

        def _draw_chrome(self, total: int):
            self.saveState()
            # Top eyebrow matching 01-business-case.pdf
            self.setFillColor(TEAL)
            self.setFont("Helvetica-Bold", 7.8)
            self.drawString(
                MARGIN_X,
                PAGE_H - 12.2 * mm,
                f"SMARTCAMPUS   /   IT PROJECT MANAGEMENT   /   {num_label}",
            )
            self.drawRightString(
                PAGE_W - MARGIN_X,
                PAGE_H - 12.2 * mm,
                "20 DEC 2026   /   FINAL-14 REVIEW CANDIDATE",
            )
            self.setStrokeColor(RULE)
            self.setLineWidth(0.6)
            self.line(MARGIN_X, PAGE_H - 14.8 * mm, PAGE_W - MARGIN_X, PAGE_H - 14.8 * mm)

            # Bottom footer
            self.line(MARGIN_X, 13.5 * mm, PAGE_W - MARGIN_X, 13.5 * mm)
            self.setFillColor(MUTED)
            self.setFont("Helvetica", 7.3)
            self.drawString(MARGIN_X, 8.6 * mm, footer_title)
            self.drawRightString(
                PAGE_W - MARGIN_X,
                8.6 * mm,
                f"Ratislav Ovchinnikov  |  Page {self._pageNumber} of {total}",
            )
            self.restoreState()

    return NumberedCanvas


def build_pdf(filename: str, title: str, num_label: str, footer_title: str, story):
    doc = SimpleDocTemplate(
        str(OUT / filename),
        pagesize=A4,
        invariant=1,
        leftMargin=MARGIN_X,
        rightMargin=MARGIN_X,
        topMargin=19 * mm,
        bottomMargin=17.5 * mm,
        title=title,
        author="Ratislav Ovchinnikov",
        subject="SmartCampus IT Project Management Final Exam Deliverable",
    )
    doc.build(story, canvasmaker=make_canvas_class(num_label, footer_title))


# =====================================================================
# FILE 06 — TESTING REPORT
# =====================================================================
s06 = [
    p("Testing Report", S_TITLE),
    p(
        "Can SmartCampus keep student documents private and cite the exact syllabus section? "
        "Local checks say yes; hosted release qualification remains on hold.",
        S_LEAD,
    ),
    meta_strip(
        [
            ("Deliverable", "File 06 (FINAL-14, PR #58)", False),
            ("QA Owner / Reviewer", "Ratislav O. / Yerassyl B.", False),
            ("Evidence Cut-off", "20 December 2026", False),
            ("Release Decision", "HOLD (demo only)", True),
        ]
    ),
    Spacer(1, 10),
    status_bar_chart(),
    Spacer(1, 6),
    p(
        "This report covers the sixteen required end-to-end test cases (T01-T16) for SmartCampus, "
        "a course workspace where KBTU students upload syllabi, confirm deadlines, and ask questions "
        "linked to exact source passages. Results are graded strictly by what the acceptance criteria "
        "require: a passing unit test or fixture never counts as a hosted production pass."
    ),
]
s06 += section("1.", "Test plan and verification layers")
s06 += [
    p(
        "Because SmartCampus combines an offline classroom demo with a private backend and future "
        "cloud services, testing is split into three separate layers. We keep the layers distinct so "
        "a reviewer can tell at a glance what actually ran on a real browser or server versus what "
        "was verified only against synthetic fixtures."
    ),
    clean_table(
        [
            ["Layer", "Environment & tools", "What it tests", "What it cannot prove"],
            [
                "Offline guest demo",
                "Authored Design Research dataset on public ASGI route; Chromium replay in EN, RU, and KK",
                "Course browsing, prepared deadline card, exact quote drawer, and clear non-live labeling (T01)",
                "Google login, private file uploads, database durability, or live AI responses",
            ],
            [
                "Local synthetic stack",
                "Python 3.12 pytest (210 tests), metrics parity checker (19 checks), Node 22 build, Playwright Chromium",
                "API v2.1.0 contracts, versioned consent rollover, two-owner isolation, chunk lookup, deadline extraction, and legacy DB migration",
                "Hosted Supabase RLS/Storage, TUS resume, distributed Groq billing, or multi-account cloud cleanup",
            ],
            [
                "Hosted stage & defense",
                "Approved cloud staging target + physical defense laptop without internet",
                "External OAuth, 10,000,000-byte Storage uploads, real Groq quotas, admin parity, rollback, and offline backup playback",
                "Not yet qualified inside FINAL-14; blocks any public launch or pilot recruitment",
            ],
        ],
        [28 * mm, 48 * mm, 53 * mm, 49 * mm],
        pad_v=4.6,
    ),
    Spacer(1, 5),
    p(
        "<b>Entry and exit rules.</b> A case is marked <b>PASS*</b> only when its full scenario passed "
        "in the stated mode (currently T01 offline guest demo). <b>PARTIAL</b> means core logic or "
        "synthetic paths pass, while hosted or integrated checks remain open. <b>BLOCKED</b> means "
        "no qualifying run exists yet for the required acceptance path."
    ),
]
s06 += section("2.", "Summary of test scope by user goal")
s06 += [
    clean_table(
        [
            ["Area", "Cases", "Coverage", "Current posture"],
            [
                "Guest demo & accessibility",
                "T01, T14",
                "EN/RU/KK localization, light/dark theme, 375 px mobile and 1440 px desktop, keyboard drawer navigation",
                "T01 passes offline; T14 awaits integrated FINAL-10/12 CI",
            ],
            [
                "Identity, privacy & isolation",
                "T02, T03, T08, T13",
                "Consent notice versioning, decline/stale handling, two-owner access checks, deletion cascade",
                "Local isolation passes; hosted OAuth and remote deletion open",
            ],
            [
                "Courses & private uploads",
                "T04, T05, T06, T07",
                "CRUD, 10-course cap, PDF/DOCX intake, 10,000,000-byte limit, duplicate/TUS recovery",
                "CRUD verified locally; hosted Storage/TUS blocked",
            ],
            [
                "Grounded AI & deadlines",
                "T09, T10, T11, T12",
                "Section-level chunk citations, retry/timeout idempotency, explicit vs undated Week 8, legacy DB upgrade",
                "Local paths verified; live Groq ledger and client wiring open",
            ],
            [
                "Analytics & release control",
                "T15, T16",
                "Student 403 denial, JSON/CSV metric parity, release manifest, rollback, offline defense video",
                "Offline parity passes; hosted SQL parity and rollback blocked",
            ],
        ],
        [40 * mm, 24 * mm, 64 * mm, 50 * mm],
        pad_v=4.0,
    ),
    Spacer(1, 6),
    p(
        "<i>Note on reading this document:</i> Prose stays focused on behavior and decisions. "
        "Exact commit hashes, workflow run IDs, and clickable GitHub links are collected in "
        "Sections 3 and 8 so every claim can be audited in seconds.",
        S_SMALL,
    ),
    PageBreak(),
]

# Page 2 — Execution Evidence + Defects, Fixes & Retests
s06 += section("3.", "Execution evidence (actual runs)")
s06 += [
    p(
        "Every line below records a real test run with its revision and boundary. "
        "Earlier November baselines are kept separate from December remediation runs and from "
        "the upstream release-candidate merge on main."
    ),
    clean_table(
        [
            ["Run / suite", "Branch & revision", "Observed result", "CI / link", "Boundary"],
            [
                "30 Nov baselines",
                "a24ea7c; 6c328b2 (main)",
                "142 backend pytest; 85 Chromium (20.4 s)",
                "Historical baseline",
                "Predates 16-20 Dec #55-#58 fixes",
            ],
            [
                "Danaya & stage replays",
                "#54+#60+#57; #62 / 3b20c2a",
                "25 service + 104 PW (#60); 34 Chrom. (#62)",
                "Local synthetic",
                "Non-additive; excludes hosted upload/AI",
            ],
            [
                "PR #55 contract & CI",
                "final-04-api-ci (364cfb3)",
                "191 passed, 1 skipped; 19/19 metrics",
                f"Local ({link('hist. 46461559463', f'{REPO}/actions/runs/46461559463')})",
                "No Actions run on 364cfb3 yet",
            ],
            [
                "PR #56 workspace API",
                "final-08-workspace-api (3900952)",
                "194 passed, 1 skipped; exact-head CI green",
                link("CI 50606724533", f"{REPO}/actions/runs/50606724533"),
                "Fixture store; hosted stays fail-closed",
            ],
            [
                "PR #57 chat & deadlines",
                "final-11-chat-ext.-api (dd36e06)",
                "208 passed, 1 skipped; exact-head CI green",
                link("CI 50606708016", f"{REPO}/actions/runs/50606708016"),
                "Danaya chunk_id handoff pending",
            ],
            [
                "PR #58 release QA",
                "final-14-release-qa (607ff64)",
                "210 passed, 1 skipped; 19/19 metrics",
                link("CI 50506177489", f"{REPO}/actions/runs/50506177489"),
                "PDF refresh needs new run after push",
            ],
            [
                "Upstream main (#78)",
                "main (063c9e3, 20 Dec)",
                "Integration merge passed GitHub Actions",
                link("CI 50589183206", f"{REPO}/actions/runs/50589183206"),
                "Separate from #58; not rescored here",
            ],
        ],
        [31 * mm, 39 * mm, 44 * mm, 29 * mm, 35 * mm],
        pad_v=2.4,
        tight=True,
    ),
    Spacer(1, 2),
    p(
        "Prior 19 Dec intermediate CI runs: PR #55 9df9119 (no run: workflow rename conflict), "
        "PR #56 dc5b47f (50471923705), PR #57 f9d44ae (50471944409), PR #58 c04ea9d (50471076231). "
        "Earlier PR #58 137bc7e passed 49789613919 after fixing a consent assertion failure on 1cc3766 (49778967069).",
        S_SMALL,
    ),
]
s06 += section("4.", "Errors found, fixes applied, and retests")
s06 += [
    p(
        "Testing directly shaped the codebase before freeze. The table below links each concrete "
        "problem caught during QA or peer review to the change made and the retest outcome."
    ),
    clean_table(
        [
            ["Issue ID", "Problem found", "Fix / change made", "Retest result", "State"],
            [
                "F04-CONTRACT-01",
                "API v2 examples and fixtures drifted from frontend decoders (consent_state, decline status, stale notice, Week 8 chunk reuse).",
                "Updated API_V2.md & api-v2-fixtures.json: accepted/missing/declined/stale states, decline 200, stale 422, distinct Week 8 chunk_id (...0006).",
                "Round-trip test asserts distinct chunk lookup (191 passed locally).",
                badge("FIXED LOCAL"),
            ],
            [
                "F13-CONSENT-01",
                "Consent was not stored per (owner, notice_version), risking silent bypass on wording updates.",
                "Added versioned consent storage with explicit decline and stale rollover checks on workspace_api.",
                "Decline, restart & rollover pass (PR #56 CI 50606724533).",
                badge("FIXED LOCAL"),
            ],
            [
                "F11-SOURCE-01",
                "Opening a citation could show the document's first section instead of the cited excerpt.",
                "Added optional chunk_id lookup on GET /documents/{id}/source with owner/consent checks & fallback; sent handoffs to Danaya.",
                "Two-section lookup passes (PR #57 CI 50606708016); client pending.",
                badge("PARTIAL"),
            ],
            [
                "PR #55 CI conflict",
                "Rename conflict between pull-request.yml and final-ci.yml skipped CI on 9df9119.",
                "Merged main into PR #55 (364cfb3), kept pull-request.yml with requirements.txt, PostgreSQL tests & Node 22 checks.",
                "Local pytest passes; exact-head run on 364cfb3 still pending.",
                badge("PARTIAL"),
            ],
            [
                "Session collision",
                "After merging #74, two routers claimed GET/DELETE /api/v2/session, breaking 404 auth-off contract.",
                "Kept #74 session_router as single owner (404 + no-store when auth off); workspace_api serves /session/consent & CRUD.",
                "Boundary checks pass on #56 (50606724533) & #58 (50506177489).",
                badge("FIXED LOCAL"),
            ],
            [
                "deadlines.origin",
                "Older SQLite DBs lacked the origin column needed to separate manual vs extracted dates.",
                "Added idempotent PRAGMA check and ALTER TABLE deadlines ADD COLUMN origin DEFAULT 'manual' in workspace.py.",
                "Upgrade test keeps manual rows & dedupes retry (#57 CI 50606708016).",
                badge("FIXED LOCAL"),
            ],
            [
                "T16 CSV quoting",
                "Unquoted commas in cases.csv row T16 parsed as 10 columns instead of 8.",
                "Quoted observation text and verified 16 rows x 8 fields with unchanged 1/9/6 tally.",
                "Programmatic CSV check passed on PR #58 (607ff64).",
                badge("FIXED LOCAL"),
            ],
            [
                "Upload cap drift",
                "Historical PR #43 draft mixed 10 MiB (10,485,760 B) with the 10,000,000-byte contract.",
                "Reconciled offline in PR #69 (96f682c) on main; historical discrepancy left labeled in reports.",
                "Local 10,000,000 B cap accepted; hosted Storage/TUS open.",
                badge("PARTIAL"),
            ],
            [
                "F08-STORE-01 /\nF11-PROVIDER-01",
                "Hosted database persistence and Groq quota ledger are not wired on PRs #55-#58.",
                "Left both boundaries fail-closed (HTTP 503) rather than substituting silent mocks.",
                "Disabled routes fail safely with no-store headers.",
                badge("BLOCKED"),
            ],
        ],
        [29.5 * mm, 38.5 * mm, 49 * mm, 40 * mm, 21 * mm],
        pad_v=2.2,
        tight=True,
    ),
    Spacer(1, 3),
    p(
        "<b>Key takeaway:</b> QA caught three student-facing issues before freeze (API drift, "
        "version-blind consent, wrong-section citations), while failing closed (HTTP 503) kept "
        "fixtures from ever masquerading as a production backend.",
        S_SMALL,
    ),
    PageBreak(),
]

# Page 3 — Full 16-case matrix
s06 += section("5.", "Sixteen-case acceptance matrix (T01-T16)")
s06 += [
    p(
        "Full results exported from <i>docs/final-exam/quality/cases.csv</i> (16 rows x 8 fields). "
        "Counts remain unchanged at <b>1 PASS*</b>, <b>9 PARTIAL</b>, and <b>6 BLOCKED</b>. "
        "No case was promoted on the strength of fixture-only code.",
        S_SMALL,
    ),
    Spacer(1, 3),
]
case_matrix = [
    ["Case", "Status", "Expected outcome", "Observed evidence and remaining gap"],
    [
        "T01\nGuest journey",
        badge("PASS*"),
        "Anonymous demo course, labeled AI replay, deadline, citation; no personal route.",
        "Labeled guest course, deadline, and EN/RU/KK citation replay verified on public ASGI entrypoint; sign-in stays held.",
    ],
    [
        "T02\nExternal auth",
        badge("BLOCKED"),
        "Non-team Google login persists, signs out, returns; cancel/expired denied; clean logs.",
        "Held auth and cancellation UX checked locally only. No approved external registration run inside FINAL-14.",
    ],
    [
        "T03\nIsolation",
        badge("PARTIAL"),
        "Two accounts and guest isolated across courses, docs, chats, deadlines, and Storage.",
        "Two synthetic identities separated; versioned consent rollover and chunk ownership verified in fixture. Direct cloud RLS unqualified.",
    ],
    [
        "T04\nCourse CRUD",
        badge("PARTIAL"),
        "Create, rename, delete courses with 10-course cap and durable reload.",
        "Fixture CRUD, created_at, document_count, course_limit=10, and v2.1.0 decoder parity pass. Hosted store held (F08-STORE-01).",
    ],
    [
        "T05\nPrivate upload",
        badge("BLOCKED"),
        "10 MB PDF/DOCX upload to private Storage with cross-owner denial.",
        "Upload route held fail-closed (F08-STORE-01); no accepted private Storage upload or hosted locator on this stack.",
    ],
    [
        "T06\nParser & cap",
        badge("BLOCKED"),
        "Reject corrupt, scanned, unsupported, oversize files and release reservations.",
        "PR #69 verified the 10,000,000-byte cap offline (superseding historical #43 10 MiB); hosted Storage/TUS cleanup remains open.",
    ],
    [
        "T07\nQuota & TUS",
        badge("BLOCKED"),
        "Duplicate detection, lease retry, global caps, interrupted TUS resume.",
        "Storage reservation/cleanup and quota RPCs await approved FINAL-05/07 integration.",
    ],
    [
        "T08\nDeletion",
        badge("PARTIAL"),
        "Delete course/doc locks source, cleans Storage/chunks, blocks late retry.",
        "Fixture course deletion cascades deadlines, threads, and source access. Cloud Storage object cleanup unverified.",
    ],
    [
        "T09\nGrounded chat",
        badge("PARTIAL"),
        "Answers cite owned passages in EN/RU/KK; refuses unsupported claims.",
        "EN/RU/KK guest replay, two-section chunk_id lookup, and assistant role parity checked. Real Groq and hosted retrieval held.",
    ],
    [
        "T10\nChat history",
        badge("PARTIAL"),
        "Create/list/reopen threads after logout and reload; pagination cap.",
        "Synthetic Q/A persisted across fixture readback/retry; foreign owner gets 404. Hosted identity and pagination open.",
    ],
    [
        "T11\nIdempotency",
        badge("PARTIAL"),
        "Concurrent identical request hits AI at most once; safe 429/timeout handling.",
        "Single mock-Groq call verified on replay and uncertain timeout. Distributed G09 quota ledger remains held (F11-PROVIDER-01).",
    ],
    [
        "T12\nDeadlines",
        badge("PARTIAL"),
        "Explicit date confirmed once with source; Week 8 undated; manual CRUD.",
        "Fresh/local fixture passes extraction, undated 422, chunk binding, and legacy deadlines.origin upgrade (PR #57 CI 50606708016). Hosted provenance open.",
    ],
    [
        "T13\nAcct. deletion",
        badge("BLOCKED"),
        "Revoke session/RLS and remove rows/files before final confirmation.",
        "No accepted hosted account-deletion adapter on PR #58 stack. (See Sec. 6 note on separate PR #78 disposable rehearsal.)",
    ],
    [
        "T14\nUI & locales",
        badge("PARTIAL"),
        "Mobile/desktop layout, keyboard/zoom, light/dark, EN/RU/KK error strings.",
        "375/1440 px, EN/RU/KK, themes, and keyboard drawer passed in prior Playwright runs. Integrated FINAL-10/12 CI pending.",
    ],
    [
        "T15\nAnalytics",
        badge("PARTIAL"),
        "Protected dashboard; SQL = API = UI/CSV parity; staff/guest excluded.",
        "Student denied (403); #70 v2.7.0 slice (2/4/5 of 6; midnight null/0/0; unavailable null/null) passes locally + 19/19 checks. Hosted parity pending.",
    ],
    [
        "T16\nRelease",
        badge("BLOCKED"),
        "Signed manifest, $0 plan, rollback proof, offline defense-laptop check.",
        "No signed stage/prod manifest, rollback proof, or physical defense-laptop MP4 check (F20-ACCESS-01); HOLD maintained.",
    ],
]
s06 += [
    clean_table(case_matrix, [23 * mm, 19.5 * mm, 49.5 * mm, 86 * mm], pad_v=3.45, tight=True),
    Spacer(1, 5),
    p(
        "*PASS is restricted to the offline, authored guest demonstration (T01). "
        "It must not be presented as a hosted deployment, live user adoption, or paid AI pass.",
        S_SMALL,
    ),
    Spacer(1, 5),
    p(
        "<b>Why not promote T12 or T13 automatically?</b> PR #57 CI (50606708016) confirms the "
        "local upgrade migration, yet Danaya's frontend clients (#54 and #60) still need to pass "
        "<code>chunk_id</code> on source requests and hosted file provenance is not yet verified. "
        "Similarly, upstream PR #78 rehearsed T13 on disposable PostgreSQL separately from this stack.",
        S_SMALL,
    ),
    PageBreak(),
]

# Page 4 — Upstream PR #78 context, Release Recommendation & Provenance
s06 += section("6.", "Upstream integration context (20 December 2026)")
s06 += [
    p(
        "After the PR #58 qualification stack was frozen on 19 December, Yerassyl merged "
        f"{link('PR #78 (063c9e3)', f'{REPO}/pull/78')} into <i>main</i> on 20 December 2026 "
        f"({link('CI 50589183206', f'{REPO}/actions/runs/50589183206')}, passed). That integration "
        "branch combines PRs #77, #79, #80, and #81 — adding verified JWT claim resolution under "
        "managed Auth RLS, Supabase pooler TLS CA checks, a 52-student synthetic cohort test, "
        "excluded-demo metric checks, and a disposable-PostgreSQL rehearsal of account deletion (T13)."
    ),
    p(
        "<b>Strict QA boundary.</b> Because PR #78 changed backend files independently of PR #58, "
        "this report does <i>not</i> merge those changes silently or copy its pass status onto "
        "T01-T16. Before lifting HOLD, the team must pick one single release commit and re-run "
        "the held hosted cases against it."
    ),
]
s06 += section("7.", "Release recommendation and remaining gates")
s06 += [
    p(
        "<b>Recommendation: keep public release on HOLD; use File 05 offline prototype and the "
        "backup video for the final exam defense.</b> Three concrete gates must close before "
        "inviting real students:"
    ),
    b(
        "<b>Hosted identity & storage wiring (FINAL-05/07/08).</b> Bind one approved persistent "
        "store and unified Google OAuth + consent session flow on the selected candidate, then "
        "pass two-account API, database RLS, private Storage, and cleanup tests."
    ),
    b(
        "<b>Client citation & provider controls (FINAL-10/11/12).</b> Update Danaya's source "
        "clients (#54 ServiceCourseDocuments.jsx:65, #60 chatClient.js:79-81) to pass "
        "<code>?chunk_id=</code>, confirm US07 ownership wording, and verify hard Groq quota "
        "reservation and receipt metering before enabling paid calls."
    ),
    b(
        "<b>Release manifest, rollback & defense device (FINAL-13/17/20).</b> Sign one exact "
        "stage/rollback manifest and run the offline backup MP4 plus examiner-equivalent link "
        "check directly on the physical laptop used for the defense (F20-ACCESS-01)."
    ),
]
s06 += section("8.", "Reproducibility, commands, and sources")
s06 += [
    clean_table(
        [
            ["Item", "Command / location / exact identifier"],
            [
                "Backend suite",
                "<font name='Courier' size='6.7'>python -m pytest backend/tests -q</font> (Python 3.12.16, requirements.txt) — 210 passed, 1 skipped, 1 warning",
            ],
            [
                "Metrics parity check",
                "<font name='Courier' size='6.7'>python docs/final-exam/pilot/check_metrics.py</font> — 19/19 checks passed",
            ],
            [
                "Casebook integrity",
                f"{link('docs/final-exam/quality/cases.csv', f'{REPO}/blob/codex/final-14-release-qa/docs/final-exam/quality/cases.csv')} — 16 rows x 8 fields (T16 quoted; 1 PASS* / 9 PARTIAL / 6 BLOCKED)",
            ],
            [
                "PDF build source",
                f"{link('docs/final-exam/submission/sources/build_reports.py', f'{REPO}/blob/codex/final-14-release-qa/docs/final-exam/submission/sources/build_reports.py')} — ReportLab, <font name='Courier' size='6.7'>invariant=1</font>, double-run SHA-256 verified",
            ],
            [
                "Related PRs",
                f"{link('#55 (FINAL-04)', f'{REPO}/pull/55')} &middot; {link('#56 (FINAL-08)', f'{REPO}/pull/56')} &middot; {link('#57 (FINAL-11)', f'{REPO}/pull/57')} &middot; {link('#58 (FINAL-14)', f'{REPO}/pull/58')} &middot; {link('#78 (main)', f'{REPO}/pull/78')}",
            ],
            [
                "AI assistance & effort",
                "Codex (30 Nov) and Antigravity (16-20 Dec) assisted with test execution, fixes, and report formatting. Planned owner estimate: 135 min; actual human minutes: unknown (not tracked).",
            ],
        ],
        [36 * mm, 142 * mm],
        pad_v=4.4,
    ),
    Spacer(1, 14),
    HRFlowable(width="100%", thickness=0.5, color=RULE, spaceBefore=0, spaceAfter=6),
    clean_table(
        [
            ["Role", "Name", "Status / signature note"],
            [
                "QA & Report Owner",
                "Ratislav Ovchinnikov (ratislavka)",
                "Submitted as FINAL-14 review candidate (20 Dec 2026)",
            ],
            [
                "Formal Reviewer",
                "Yerassyl Babayev (yerassyl-clou)",
                "Pending independent review of updated PDF bytes & PR #55 CI",
            ],
            [
                "US07 / Client Owner",
                "Danaya Aliyeva",
                "US07 wording confirmation & #54/#60 chunk_id updates pending",
            ],
        ],
        [38 * mm, 52 * mm, 88 * mm],
        pad_v=4.2,
        stripe=False,
    ),
]

build_pdf(
    "06-testing-report.pdf",
    "SmartCampus 06 - Testing Report",
    "06",
    "SmartCampus  /  Testing Report (FINAL-14, PR #58)",
    s06,
)


# =====================================================================
# FILE 07 — RISK AND ISSUE REGISTER
# =====================================================================
s07 = [
    p("Risk and Issue Register", S_TITLE),
    p(
        "Nine active risks, seven tracked incidents, and a documented change trail: SmartCampus "
        "holds public release until privacy, storage, and AI cost controls are proven.",
        S_LEAD,
    ),
    meta_strip(
        [
            ("Deliverable", "File 07 (FINAL-14, PR #58)", False),
            ("Owners", "Ratislav O. (QA) / Gleb (F15)", False),
            ("Status Cut-off", "20 December 2026", False),
            ("Release Posture", "HOLD (no public GO)", True),
        ]
    ),
    Spacer(1, 8),
    risk_heatmap(),
    Spacer(1, 3),
    p(
        "Canonical baseline ratings from FINAL-15 PR #72 (4dd1bc0). Companion QA risks R-08 "
        "(US07 wording conflict) and R-09 (Groq billing uncertainty) appear in Section 2.",
        S_SMALL,
    ),
]
s07 += section("1.", "Cross-reference rule and canonical #72 crosswalk")
s07 += [
    p(
        "To avoid duplicate numbering across documents, this register keeps the eight approved "
        "Task Index risk IDs (<b>RSK-V2-01 to RSK-V2-08</b>) as the canonical spine, links them to "
        "package risks (<b>R-01 to R-09</b>), and keeps QA findings (<b>R14-01 to R14-04</b>) "
        "explicitly labeled as open release issues rather than replacement risk IDs. Per FINAL-15 "
        f"({link('PR #72', f'{REPO}/pull/72')}, 4dd1bc0), <b>US07</b> covers personal-data control "
        "(privacy notice, sign out, account deletion; planned T13), not chat. Danaya's final sign-off "
        "is still pending, so US07 stays marked unresolved."
    ),
    clean_table(
        [
            ["Canonical #72 ID", "Rating", "Accountable owner(s)", "Mapped IDs", "20 Dec posture"],
            [
                "RSK-V2-01  Privacy / legal",
                badge("H x C"),
                "Yerassyl",
                "R-01, R-07; R14-03",
                "Open / HOLD; no authorized public release ID",
            ],
            [
                "RSK-V2-02  Google OAuth / identity",
                badge("M x H"),
                "Yerassyl, Ratislav",
                "R-01; R14-01",
                "Open; #74 merged on Preview; full external flow unverified in #58",
            ],
            [
                "RSK-V2-03  Tenant leak / bypass",
                badge("M x C"),
                "Gleb, Ratislav",
                "R-02; R14-01",
                "Open; local/#75 lab proofs only; PR #78 separate from #58",
            ],
            [
                "RSK-V2-04  Upload / TUS / cap",
                badge("H x H"),
                "Gleb, Danaya, Yerassyl",
                "R-03; R14-02",
                "Open hosted; #69 reconciled 10,000,000 B cap offline",
            ],
            [
                "RSK-V2-05  Groq quota / cost",
                badge("H x H"),
                "Ratislav, Gleb",
                "R-04, R-09; R14-01",
                "Open; F11-PROVIDER-01 fail-closed; actual spend unknown",
            ],
            [
                "RSK-V2-06  Capacity / LMS cutoff",
                badge("H x H"),
                "Yerassyl",
                "R-07; R14-03",
                "Open; 20 Dec exact cutoff hour & human effort unconfirmed",
            ],
            [
                "RSK-V2-07  Weak pilot response",
                badge("M x M"),
                "Danaya, Yerassyl",
                "R-06 context",
                "Unmeasured; recruitment stays paused during HOLD",
            ],
            [
                "RSK-V2-08  Bad citation / date",
                badge("M x H"),
                "Ratislav, Gleb",
                "R-04, R-05; R14-01",
                "Open hosted; F11-SOURCE-01 fixed on PR #57; UI wiring pending",
            ],
        ],
        [43 * mm, 19 * mm, 32 * mm, 26 * mm, 58 * mm],
        pad_v=3.8,
        tight=True,
    ),
    PageBreak(),
]

# Page 2 — Active Risks (R-01 to R-09)
s07 += section("2.", "Active risk register (R-01 to R-09)")
s07 += [
    p(
        "No risk below is marked closed merely because a local patch exists. Local fixes reduce "
        "specific failure modes in unit and fixture tests, but every risk affecting student data, "
        "uploads, AI cost, or exam defense stays open until verified on its target environment."
    ),
    clean_table(
        [
            ["ID & risk description", "Rating", "Trigger & current evidence", "Refs", "Owner & mitigation plan", "State"],
            [
                "<b>R-01</b>  Hosted sign-in, consent config, or durable storage fails or gets confused with synthetic fixtures.",
                badge("H x C"),
                "Consent rollover fixed locally (PR #56 CI 50606724533). Store remains fail-closed 503 (F08-STORE-01).",
                "US02-03;\nT02-04, T10",
                "Yerassyl, Ratislav, Gleb: bind approved store and unified OAuth + consent session; retest fresh account.",
                "Open",
            ],
            [
                "<b>R-02</b>  Cross-account access or incomplete deletion could leak a student's syllabus or chat history.",
                badge("M x C"),
                "Two-owner and chunk_id checks pass locally. Hosted RLS/Storage and remote cleanup unqualified on #58.",
                "US02-05,\nUS07; T03,\nT08, T13",
                "Gleb, Ratislav: run two-account API/DB/Storage denial, deletion cascade, and late-retry checks.",
                "Open",
            ],
            [
                "<b>R-03</b>  File upload or parser accepts unsafe files, hits cap mismatch, or strands reserved quota.",
                badge("H x H"),
                "Historical #43 10 MiB mismatch fixed offline by #69 (10,000,000 B). Hosted Storage/TUS cleanup open.",
                "US04;\nT05-T08",
                "Gleb, Ratislav: integrate #69/#70 contracts and approved #75 edge delivery; test resume and cleanup.",
                "Open",
            ],
            [
                "<b>R-04</b>  AI chat cites the wrong section or triggers duplicate/unmetered provider calls.",
                badge("M x C"),
                "F11-SOURCE-01 fixed on PR #57 (CI 50606708016); selector remains 503 (F11-PROVIDER-01) awaiting G09 ledger.",
                "US05;\nT09-T11",
                "Ratislav, Gleb: keep real provider off until transactional quota reservation and client chunk_id land.",
                "Open",
            ],
            [
                "<b>R-05</b>  Extracted deadlines drop section provenance or turn ambiguous terms into wrong dates.",
                badge("M x H"),
                "Explicit date confirmed once; Week 8 stays undated (422); legacy deadlines.origin upgrade verified (PR #57).",
                "US06;\nT12",
                "Danaya, Ratislav: verify file/page/section confirmation on real uploaded PDF/DOCX bytes.",
                "Open",
            ],
            [
                "<b>R-06</b>  Usage metrics overstate activity or diverge across SQL, API, dashboard, and CSV.",
                badge("M x H"),
                "Student 403 and #70 v2.7.0 JSON/CSV slice pass locally (19/19 checks). Hosted aggregate unrun on #58.",
                "US09;\nT15",
                "Yerassyl, Gleb, Ratislav: verify parity over one approved Almaty window/cohort; keep missing values null.",
                "Open",
            ],
            [
                "<b>R-07</b>  Missing release manifest, rollback proof, or defense-laptop check disrupts the exam.",
                badge("M x C"),
                "R14-03 open: no signed target/rollback; F20-ACCESS-01 offline MP4 playback unchecked on defense device.",
                "US02, US09,\nUS12; T16",
                "Yerassyl + team: keep HOLD; test backup MP4 and examiner link access directly on defense hardware.",
                "Open",
            ],
            [
                "<b>R-08</b>  File 02 and File 07 disagree on US07 scope if reconciliation remains unsigned.",
                badge("M x M"),
                "#72 defines US07 as personal-data control (planned T13), not chat. Danaya confirmation pending.",
                "US07;\nT13",
                "Danaya, Gleb: confirm US07 wording in File 02 before freezing final cross-references.",
                "Open",
            ],
            [
                "<b>R-09</b>  Unclear Groq billing receipts or exhausted free quota cause surprise costs.",
                badge("M x H"),
                "#43 flagged quota exhaustion and missing billing records; actual spend remains unknown.",
                "US05, US09;\nT11, T15",
                "Gleb, Yerassyl: keep paid provider disabled until hard cap, receipts, and $0 policy sign-off exist.",
                "Open",
            ],
        ],
        [43 * mm, 18.5 * mm, 36 * mm, 17.5 * mm, 50 * mm, 13 * mm],
        pad_v=4.2,
        tight=True,
    ),
    Spacer(1, 10),
    p(
        "<b>Key distinction on risk ratings.</b> Baseline ratings above follow the approved Task "
        "Index and #72 RISK_REGISTER.md rather than recalculating probabilities from local fixture "
        "passes. Where a real observation is missing (such as pilot turnout RSK-V2-07 or actual "
        "Groq spend R-09), the register records it explicitly as unmeasured or unknown.",
        S_SMALL,
    ),
    PageBreak(),
]

# Page 3 — Issue Log (How we handled problems) + Technical Debt
s07 += section("3.", "Issue log: how the team handled real problems")
s07 += [
    p(
        "Below are the concrete incidents and surprises encountered during the final sprint, "
        "the immediate impact on users or delivery, and how the team actually responded instead "
        "of masking the problem."
    ),
    clean_table(
        [
            ["ID", "Problem / unexpected situation", "Impact", "How the team handled it", "Owner / state"],
            [
                "I-01\n(R14-01)",
                "Hosted persistence (#52) and edge downloads (#75) were not ready when PRs #55-#58 needed testing.",
                "Real CRUD, private downloads, and provider metering could not run on hosted URLs.",
                "Kept F08-STORE-01 and F11-PROVIDER-01 fail-closed (HTTP 503). Separated synthetic lab proofs (#75) from UI claims; Yerassyl merged PR #78 separately on 20 Dec.",
                "Yerassyl, Gleb,\nRatislav / Open",
            ],
            [
                "I-02\n(R14-02)",
                "Historical PR #43 used a 10 MiB file cap while the contract specified 10,000,000 bytes.",
                "Boundary uploads between 10.00 MB and 10.48 MB behaved inconsistently across docs and code.",
                "Standardized on 10,000,000 bytes offline in PR #69 (96f682c) and preserved the historical #43 discrepancy note; hosted Storage/TUS cleanup remains to verify.",
                "Gleb, Yerassyl,\nRatislav / Open",
            ],
            [
                "I-03\n(R14-03)",
                "No signed rollback manifest or physical defense-laptop check of the backup MP4 yet.",
                "Live internet failure during the 7+5 min defense could disrupt the demo.",
                "Verified existing MP4 and File 05 ZIP integrity independently; kept F20-ACCESS-01 open until tested directly on the real defense laptop without internet.",
                "Yerassyl,\nRatislav / Open",
            ],
            [
                "I-04\n(R14-04)",
                "PR #54/#60 frontend runs happened locally, and both clients still omit chunk_id on source lookup.",
                "Clicking a non-first syllabus citation in the UI can still trigger first-chunk fallback or mismatch.",
                "Fixed backend lookup in PR #57 (CI 50606708016) and posted exact line references to Danaya on FINAL-10 (line 65) and FINAL-12 (chatClient.js:79-81).",
                "Danaya, Ratislav,\nYerassyl / Open",
            ],
            [
                "I-05",
                "PR #55 rename conflict (pull-request.yml vs final-ci.yml) silently skipped CI on 9df9119; PR #56 collided with #74 on /api/v2/session.",
                "Broken CI visibility on #55 and a 404-vs-401 contract mismatch on #56.",
                "Resolved rename conflict in 364cfb3 (kept pull-request.yml + PostgreSQL checks) and preserved #74 session_router as single owner. PR #56/#57/#58 CI green; #55 364cfb3 run still pending.",
                "Ratislav /\nPending #55 CI",
            ],
            [
                "I-06",
                "Doc conflict on US07 wording (#72 vs older summary) and missing actual human-hour / billing logs.",
                "Risk of mislabeling user stories or inventing effort/spend numbers in exam reports.",
                "Flagged US07 explicitly as pending Danaya sign-off; recorded actual_minutes as unknown and Groq spend as unknown rather than fabricating estimates.",
                "Danaya, Gleb,\nTeam / Open",
            ],
            [
                "I-07",
                "Two npm ci dependency advisories and one Starlette TestClient deprecation warning on Python 3.12.",
                "Future dependency breakage if ignored during upgrades.",
                "Logged separately from functional pass counts so security/tooling upgrades are scheduled and retested cleanly without distorting release QA results.",
                "Team /\nOpen debt",
            ],
        ],
        [15 * mm, 41 * mm, 30 * mm, 64 * mm, 28 * mm],
        pad_v=3.9,
        tight=True,
    ),
]
s07 += section("4.", "Technical debt list")
s07 += [
    clean_table(
        [
            ["Debt item", "Why it exists", "Priority", "Trigger to fix / verification needed"],
            [
                "Replace SQLite fixture store (F08-STORE-01)",
                "Allows safe offline API development without exposing live Supabase credentials.",
                "High",
                "Before enabling hosted workspace mode; prove persistence across two sessions.",
            ],
            [
                "Transactional AI quota ledger (F11-PROVIDER-01)",
                "Prevents duplicate or unbounded Groq spend on retries and ambiguous timeouts.",
                "High",
                "Before enabling live AI; reserve quota before outbound dispatch (G09).",
            ],
            [
                "npm ci advisories & Starlette TestClient warning",
                "Flagged in dependency install and Python 3.12 pytest output (httpx warning).",
                "Medium",
                "Dedicated maintenance PR after exam freeze; re-run full CI on same head.",
            ],
            [
                "Python 3.10+ type-union floor",
                "FastAPI v2 routes use PEP 604 unions (X | None), incompatible with macOS default Python 3.9.6.",
                "Low",
                "Documented Python 3.12 runtime in CI workflow and .python-version.",
            ],
        ],
        [45 * mm, 50 * mm, 16 * mm, 67 * mm],
        pad_v=4.0,
    ),
    PageBreak(),
]

# Page 4 — Change Management, Monitoring & References
s07 += section("5.", "Change management log")
s07 += [
    p(
        "No scope change is applied silently. Every adjustment to contracts, size limits, workflow "
        "triggers, or release posture went through a pull request, documented review checklist, "
        "and dated status update. Public release stayed HOLD throughout."
    ),
    clean_table(
        [
            ["Date", "Change / decision", "Driver", "Approval & status"],
            [
                "30 Nov 2026",
                "Set initial public release decision to HOLD after fixture-only qualification (142 backend + 85 UI tests).",
                "No authorized hosted database, OAuth, or rollback manifest available.",
                "Recorded in PR #58 (fdb250e); remains active.",
            ],
            [
                "16-18 Dec",
                "Reconciled upload cap to 10,000,000 B (#69), data contract to DATA_OPS_V2 v2.7.0 (#70), and canonical risk IDs RSK-V2-01..08 (#72).",
                "Peer review caught cap drift, outdated analytics schema, and duplicate risk IDs.",
                "Merged/documented (#69, #70 on main 5b96728; #72 draft docs).",
            ],
            [
                "18 Dec",
                "Kept Preview Google OAuth (#74) owner-only and classified #75 Edge Function as paused-lab direct proof only.",
                "Avoid exposing unverified student routes or overstating lab checks.",
                "#74 merged to main; #75 kept draft pending hosted review.",
            ],
            [
                "19 Dec",
                "Resolved #55 workflow rename (pull-request.yml), kept #74 single session_router on #56, added legacy deadlines.origin upgrade (#57), fixed T16 CSV quoting (#58).",
                "19 Dec targeted review checklists on PRs #55-#58.",
                "PR #56/#57/#58 exact-head CI green; #55 364cfb3 run pending.",
            ],
            [
                "20 Dec",
                "Noted upstream PR #78 merge on main (063c9e3, CI 50589183206) separately without retroactively changing FINAL-14 scores.",
                "Preserve honest per-commit traceability during final exam assembly.",
                "Documented here; requires unified re-run before lifting HOLD.",
            ],
        ],
        [20 * mm, 66 * mm, 47 * mm, 45 * mm],
        pad_v=4.0,
    ),
]
s07 += section("6.", "Monitoring triggers and escalation")
s07 += [
    clean_table(
        [
            ["Event / trigger", "Immediate action", "Decision owner"],
            [
                "Cross-owner data exposure or missing RLS denial",
                "Stop affected API/grant immediately, capture redacted log, retest two-account suite before re-enabling.",
                "Gleb + Yerassyl",
            ],
            [
                "Consent bypass after notice version update",
                "Block personal routes (fail-closed) until stale/declined states enforce re-consent.",
                "Ratislav + Yerassyl",
            ],
            [
                "Source excerpt leaked after course/doc deletion",
                "Revoke signed links, inspect Storage cleanup job, block late-retry recreation.",
                "Gleb + Ratislav",
            ],
            [
                "Unmetered AI call, 429 burst, or target mismatch",
                "Keep real provider selector off (503) and hold public mode until exact quota ledger/manifest matches.",
                "Ratislav + Yerassyl",
            ],
        ],
        [56 * mm, 88 * mm, 34 * mm],
        pad_v=4.2,
    ),
    Spacer(1, 5),
    p(
        "<b>Review cadence.</b> Re-check this register whenever PR #55 (364cfb3) runs CI, "
        "Danaya updates #54/#60 or signs off US07, draft #75 moves out of lab state, or the "
        "team selects one unified commit from PR #78 to qualify for hosted release."
    ),
]
s07 += section("7.", "Supporting records and references")
s07 += [
    clean_table(
        [
            ["Document / record", "Location & status"],
            [
                "FINAL-14 issue log & tech debt",
                f"{link('ISSUE_LOG.md', f'{REPO}/blob/codex/final-14-release-qa/docs/final-exam/risk/ISSUE_LOG.md')} &middot; {link('TECHNICAL_DEBT_LIST.md', f'{REPO}/blob/codex/final-14-release-qa/docs/final-exam/risk/TECHNICAL_DEBT_LIST.md')}",
            ],
            [
                "FINAL-15 canonical risk & change docs",
                f"{link('RISK_REGISTER.md (PR #72)', f'{REPO}/blob/feature/FINAL-15-deliver-docs/docs/final-exam/risk/RISK_REGISTER.md')} &middot; {link('CHANGE_REGISTER.md', f'{REPO}/blob/feature/FINAL-15-deliver-docs/docs/final-exam/risk/CHANGE_REGISTER.md')}",
            ],
            [
                "Companion QA deliverable",
                f"{link('06-testing-report.pdf', f'{REPO}/blob/codex/final-14-release-qa/docs/final-exam/submission/06-testing-report.pdf')} &middot; {link('build_reports.py', f'{REPO}/blob/codex/final-14-release-qa/docs/final-exam/submission/sources/build_reports.py')}",
            ],
            [
                "Verified CI runs (19-20 Dec)",
                f"{link('#56: 50606724533', f'{REPO}/actions/runs/50606724533')} &middot; {link('#57: 50606708016', f'{REPO}/actions/runs/50606708016')} &middot; {link('#58: 50506177489', f'{REPO}/actions/runs/50506177489')} &middot; {link('main #78: 50589183206', f'{REPO}/actions/runs/50589183206')}",
            ],
            [
                "AI assistance disclosure",
                "Codex (30 Nov) and Antigravity (16-20 Dec) assisted with formatting, cross-checking, and ReportLab generation. All risk ratings follow human-approved Task Index / #72 baselines; actual effort and Groq spend remain unknown.",
            ],
        ],
        [48 * mm, 130 * mm],
        pad_v=4.2,
    ),
    Spacer(1, 14),
    HRFlowable(width="100%", thickness=0.5, color=RULE, spaceBefore=0, spaceAfter=6),
    p(
        "<b>Review status:</b> 20 December 2026 FINAL-14 review candidate (Ratislav Ovchinnikov, "
        "incorporating Gleb's FINAL-15 canonical baseline). Formal owner dispositions, US07 "
        "acknowledgment, PR #55 exact-head CI, and hosted release approval remain pending. "
        "Public release posture: <b>HOLD</b>.",
        S_SMALL,
    ),
]

build_pdf(
    "07-risk-and-issue-register.pdf",
    "SmartCampus 07 - Risk and Issue Register",
    "07",
    "SmartCampus  /  Risk and Issue Register (FINAL-14, PR #58)",
    s07,
)
