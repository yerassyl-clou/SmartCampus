"""Build files 06 and 07 with ReportLab. Edit the evidence tables below.
Run python3 submission/sources/build_reports.py from docs/final-exam.
"""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

OUT = Path(__file__).resolve().parents[1]
NAVY = colors.HexColor("#163B63")
BLUE = colors.HexColor("#2676A8")
INK = colors.HexColor("#172433")
MUTED = colors.HexColor("#52677A")
PALE = colors.HexColor("#EAF1F7")
RED = colors.HexColor("#A33A35")
GREEN = colors.HexColor("#24724D")
AMBER = colors.HexColor("#8A5B13")

styles = getSampleStyleSheet()
styles.add(
    ParagraphStyle(
        name="TitleX",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=22,
        leading=26,
        textColor=NAVY,
        alignment=0,
        spaceAfter=5 * mm,
    )
)
styles.add(
    ParagraphStyle(
        name="SubX",
        parent=styles["Normal"],
        fontSize=9,
        leading=13,
        textColor=MUTED,
        spaceAfter=5 * mm,
    )
)
styles.add(
    ParagraphStyle(
        name="H1X",
        parent=styles["Heading1"],
        fontSize=14,
        leading=18,
        textColor=NAVY,
        spaceBefore=4 * mm,
        spaceAfter=2 * mm,
        keepWithNext=True,
    )
)
styles.add(
    ParagraphStyle(
        name="H2X",
        parent=styles["Heading2"],
        fontSize=10,
        leading=13,
        textColor=BLUE,
        spaceBefore=3 * mm,
        spaceAfter=1.5 * mm,
        keepWithNext=True,
    )
)
styles.add(
    ParagraphStyle(
        name="BodyX",
        parent=styles["BodyText"],
        fontSize=8.4,
        leading=11.3,
        textColor=INK,
        spaceAfter=2 * mm,
    )
)
styles.add(
    ParagraphStyle(
        name="SmallX",
        parent=styles["BodyText"],
        fontSize=7.3,
        leading=9.3,
        textColor=INK,
    )
)
styles.add(
    ParagraphStyle(
        name="CellX",
        parent=styles["BodyText"],
        fontSize=7.05,
        leading=8.8,
        textColor=INK,
    )
)
styles.add(
    ParagraphStyle(
        name="HeadCellX",
        parent=styles["BodyText"],
        fontName="Helvetica-Bold",
        fontSize=7.2,
        leading=9,
        textColor=colors.white,
    )
)
styles.add(
    ParagraphStyle(
        name="CalloutX",
        parent=styles["BodyText"],
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=12,
        textColor=RED,
        backColor=colors.HexColor("#FFF2EF"),
        borderColor=colors.HexColor("#E5B9B3"),
        borderWidth=0.6,
        borderPadding=7,
        spaceBefore=2 * mm,
        spaceAfter=4 * mm,
    )
)


def P(s, style="BodyX"):
    return Paragraph(
        s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"), styles[style]
    )


def rich(s, style="BodyX"):
    return Paragraph(s, styles[style])


def page(canvas, doc):
    canvas.saveState()
    w, h = A4
    canvas.setFillColor(NAVY)
    canvas.rect(0, h - 13 * mm, w, 13 * mm, fill=1, stroke=0)
    canvas.setFillColor(colors.white)
    canvas.setFont("Helvetica-Bold", 8)
    canvas.drawString(
        18 * mm, h - 8.4 * mm, "SMARTCAMPUS  /  FINAL EXAM REVIEW PACKAGE"
    )
    canvas.setStrokeColor(colors.HexColor("#D1DAE2"))
    canvas.line(18 * mm, 14 * mm, w - 18 * mm, 14 * mm)
    canvas.setFillColor(MUTED)
    canvas.setFont("Helvetica", 7)
    canvas.drawString(18 * mm, 9 * mm, "CANDIDATE FOR REVIEW  |  14 DEC 2026")
    canvas.drawRightString(w - 18 * mm, 9 * mm, f"{doc.page}")
    canvas.restoreState()


def table(rows, widths, header=True, font="CellX"):
    data = []
    for ri, row in enumerate(rows):
        data.append(
            [rich(str(x), "HeadCellX" if header and ri == 0 else font) for x in row]
        )
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
    cmds = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#D4DEE7")),
    ]
    if header:
        cmds += [("BACKGROUND", (0, 0), (-1, 0), NAVY)]
    for i in range(1 if header else 0, len(rows)):
        if i % 2 == 0:
            cmds.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#F5F8FA")))
    t.setStyle(TableStyle(cmds))
    return t


def doc(name, story):
    d = SimpleDocTemplate(
        str(OUT / name),
        pagesize=A4,
        invariant=1,
        rightMargin=17 * mm,
        leftMargin=17 * mm,
        topMargin=19 * mm,
        bottomMargin=19 * mm,
        title=name.replace(".pdf", ""),
        author="SmartCampus project team",
    )
    d.build(story, onFirstPage=page, onLaterPages=page)


# 06 testing report
s = [
    rich("06  |  Testing Report", "TitleX"),
    P("SmartCampus • English candidate • evidence cut-off: 14 December 2026", "SubX"),
    rich("PARTIAL LOCAL VERIFICATION  /  PUBLIC RELEASE HOLD", "CalloutX"),
]
s += [
    rich("1. Scope and method", "H1X"),
    P(
        "This report consolidates release cases T01-T16 from the current casebook in #58 / fdb250e. Status reflects the strongest result supported by acceptance criteria, not simply the presence of code or a related test. PASS means the bounded scenario passed in the named local mode. PARTIAL means material acceptance conditions remain unverified. BLOCKED means there is no qualifying execution of the acceptance path."
    ),
    P(
        "The 14 December combined application checkpoint used ordinary Vite /app routes with loopback FastAPI, temporary SQLite, seeded synthetic chunks, synthetic session tokens and a synthetic answer selector. It used a disposable composition based on #54 / effc821 and #60 / 5c18a07. It is not hosted persistence, real OAuth, public-user or production evidence. The offline guest/demo path is separate."
    ),
]
s += [
    rich("2. Execution summary", "H1X"),
    table(
        [
            ["Evidence set", "Revision / scope", "Result", "Boundary"],
            [
                "Backend baseline",
                "FINAL-11 fixture a24ea7cb8d0c234468a0858047fb29c52f15a385; #58 requalification",
                "142 passed; 1 Starlette deprecation warning",
                "Disposable synthetic fixture; no hosted qualification",
            ],
            [
                "Frontend regression",
                "Merged shell at 6c328b2; Chromium",
                "85 passed (20.4 s); build passed",
                "FINAL-10/12 and hosted storage outside that baseline",
            ],
            [
                "Danaya’s combined run",
                "#54 + #60 with #57, local synthetic services; Chromium 375/1440 CSS px",
                "25 service tests + 104 Playwright cases passed; build passed",
                "Synthetic identity/data/selector; no external provider or real student; upload held",
            ],
            [
                "Coordinator composition",
                "Tree 3451bed7, #58 fdb250e, #62 3b20c2a, synthetic FastAPI; scoped Chromium + two viewport normal routes",
                "Build passed; 25 service tests; 34 scoped Chromium checks; 2 viewport route checks",
                "Separate run from #57/#60; synthetic only; counts are not additive",
            ],
            [
                "Offline demo",
                "Authored and labeled guest replay",
                "Course, deadlines and citations observed in EN/RU/KK; sign-in held",
                "Offline evidence does not establish hosted behavior",
            ],
        ],
        [26 * mm, 46 * mm, 47 * mm, 46 * mm],
    ),
]
s += [
    P(
        "The original 16-case release assessment remains 1 pass, 9 partial and 6 blocked. The two local runs have overlapping coverage. The team has no independent hosted requalification."
    ),
    P(
        "The combined run exercised synthetic two-owner denial, course/deadline CRUD, source/excerpt behavior, chat persistence across local service restart, citation rendering, explicit-date confirmation, relative-date rejection, keyboard/focus behavior and responsive layouts. Synthetic student metrics/export returned 403. Authorized aggregate success and SQL/API/UI/CSV parity were not established."
    ),
]
s += [rich("3. Sixteen-case results", "H1X")]
case_rows = [
    ["Case", "Result", "Observed evidence and remaining gap"],
    [
        "T01 Guest journey",
        "PASS*",
        "Labeled guest course, deadline and citation replay in three locales; sign-in held. No personal-state route or live AI claim.",
    ],
    [
        "T02 External registration",
        "BLOCKED",
        "Held auth/cancellation UX only. No accepted external Google registration, persistence, return/logout or hosted token/log proof.",
    ],
    [
        "T03 Isolation",
        "PARTIAL",
        "Two synthetic owners/guest separated for course, thread and excerpt; mismatched course did not request history; student analytics denied. Hosted API/RLS/Storage unqualified.",
    ],
    [
        "T04 Course lifecycle",
        "PARTIAL",
        "Fixture create/open/rename/reopen/delete passed; hosted durability and 10-course cap unverified.",
    ],
    [
        "T05 Private upload",
        "BLOCKED",
        "Upload stayed held. No accepted hosted private upload, parser or production locator. TUS transport evidence is separate.",
    ],
    [
        "T06 Parser/recovery",
        "BLOCKED",
        "No accepted stored-byte tests for corrupt, encrypted, scanned, unsupported/oversize files and reservation release.",
    ],
    [
        "T07 Quota/duplicate/TUS",
        "BLOCKED",
        "Earlier local resume exists; integrated cross-owner caps, reservation, duplicate/retry, cleanup and distributed quota remain unqualified.",
    ],
    [
        "T08 Revocation/deletion",
        "PARTIAL",
        "Fixture course deletion removed related thread/source access; cloud object/chunk cleanup, expiry and late retry remain open.",
    ],
    [
        "T09 Grounded chat",
        "PARTIAL",
        "Synthetic selector returned exact French excerpt/section; EN/RU/KK UI exercised. Hosted retrieval/provider and adversarial source checks unverified.",
    ],
    [
        "T10 Chat history",
        "PARTIAL",
        "Synthetic Q/A persisted across local service restart; fresh synthetic session recovered it; retry reused key. Hosted identity/durable history/pagination open.",
    ],
    [
        "T11 Provider/idempotency",
        "PARTIAL",
        "Mock Groq request/terminal timeout and local idempotent retry checked. Distributed limits and real provider receipt/metering untested.",
    ],
    [
        "T12 Dates/deadlines",
        "PARTIAL",
        "Explicit date confirmed and reloaded; Week 8 only rejectable; fixture CRUD passed. Hosted source-byte provenance and timezone-boundary data open.",
    ],
    [
        "T13 Account deletion",
        "BLOCKED",
        "No accepted hosted account revocation and remote row/object cleanup.",
    ],
    [
        "T14 UI/localization",
        "PARTIAL",
        "375/1440 CSS px, EN/RU/KK, light/dark, keyboard/source drawer and overflow exercised. Full production states and 200% zoom remain open.",
    ],
    [
        "T15 Analytics/parity",
        "PARTIAL",
        "Student denied; synthetic metrics/export returned 403. No authorized aggregate success or SQL/API/UI/CSV parity. Missing data is not zero.",
    ],
    [
        "T16 Release/rollback",
        "BLOCKED",
        "No signed target/rollback, startup/expiry/HTTPS/CSP evidence. #58 and #62 retain HOLD/demo-only boundary.",
    ],
]
s += [table(case_rows, [22 * mm, 22 * mm, 121 * mm])]
s += [
    P(
        "*PASS is limited to offline/local authored guest demonstration. It is not a production pass.",
        "SmallX",
    )
]
s += [
    rich("4. Findings and next verification", "H1X"),
    rich(
        "<b>Keep release HOLD.</b> Do not describe local synthetic or offline results as public release, live analytics, real AI integration or hosted acceptance. Re-run held cases only against one authorized, versioned stage after producer contracts and deployment/rollback prerequisites are accepted. Capture exact revision, environment, case, fixture, timestamp, sanitized evidence and independent reviewer disposition."
    ),
    P(
        "Document acceptance requires private Storage, parser, exact byte cap, duplicate/retry behavior, source provenance, deletion cleanup and cross-owner denial. Analytics acceptance requires authorized admin success and SQL/API/UI/CSV parity over one approved Almaty window/cohort/cutoff. Preserve unavailable values as unknown."
    ),
    rich("5. Reproducibility and provenance", "H1X"),
    P(
        "The case inventory and test plan were extracted from #58 / fdb250e. The requalified backend and prior frontend baseline counts are stated above. The combined 14 December observations and reproduction recipe are recorded in #60 UX_INTEGRATION_QA.md; #54 COURSE_SERVICE_QA.md supplies service scope. #61 is contribution/cost evidence, not a test run. See the combined replay in #62 at 3b20c2a. The next independent check must use the same candidate."
    ),
    P(
        "Review status: candidate export; owner and independent reviewer acceptance pending.",
        "SmallX",
    ),
]
doc("06-testing-report.pdf", s)

# 07 risk and issue register
s = [
    rich("07  |  Risk and Issue Register", "TitleX"),
    P("SmartCampus • English candidate • status cut-off: 14 December 2026", "SubX"),
    rich("RELEASE POSTURE  /  HOLD", "CalloutX"),
    P(
        "Register owner: project team. Named action owners below follow the available handoffs and require confirmation. Working register; not independent acceptance."
    ),
]
s += [
    rich("1. Cross-reference rule", "H1X"),
    P(
        "Cross-references use file 02 story IDs V2-US01-V2-US12 and its release cases T01-T16. Risk IDs here are stable identifiers introduced for this candidate; file 02 does not already contain these IDs. The V2-US07 class conflict noted against Gleb #43 remains an issue and is not silently remapped."
    ),
]
risk_rows = [
    [
        "ID / risk",
        "Likelihood / impact",
        "Trigger / evidence",
        "File 02 refs",
        "Owner / response",
        "State",
    ],
    [
        "R-01 Hosted identity and durable data are not qualified; local fixture may be mistaken for release evidence.",
        "High / Critical",
        "No accepted stage; #54/#60 used synthetic identities and temporary SQLite.",
        "V2-US02, US03; T02-T04, T10",
        "Yerassyl + Ratislav: gate hosted access; pin authorized stage; test fresh-account persistence/isolation.",
        "Open",
    ],
    [
        "R-02 Cross-owner exposure or incomplete revocation may expose student material/history.",
        "Medium / Critical",
        "Synthetic denial passed; hosted RLS/API/Storage and remote cleanup unqualified.",
        "V2-US02-US05, US07; T03, T08, T13",
        "Gleb + Ratislav: direct API/DB/Storage two-owner checks; deletion and late retry. Disable failed path.",
        "Open",
    ],
    [
        "R-03 Intake/parser/cleanup may accept unsafe content or leave data behind.",
        "High / High",
        "Upload held; no hosted parser/Storage result; byte-cap agreement required.",
        "V2-US04; T05-T08",
        "Gleb: cap/parser/reservation/cleanup; Ratislav: adapter; verify failure classes and cleanup before enable.",
        "Open",
    ],
    [
        "R-04 AI may use an unrelated source or cause duplicate charges.",
        "Medium / Critical",
        "Synthetic citation/idempotency and mock provider checked; hosted retrieval/distributed receipt absent.",
        "V2-US05, T09-T11",
        "Ratislav + Gleb: retrieval allowlist, revocation, distributed quota/idempotency/provider evidence; keep provider disabled until qualified.",
        "Open",
    ],
    [
        "R-05 Dates may be wrong or lose provenance on real documents.",
        "Medium / High",
        "Seeded-text date path only; no accepted stored-byte provenance.",
        "V2-US06; T12",
        "Danaya + Ratislav: verify original file/page/section and confirmation in authorized service; relative text stays undated.",
        "Open",
    ],
    [
        "R-06 Analytics may overstate use or expose protected data if cohorts/windows differ.",
        "Medium / High",
        "Synthetic student got 403; no authorized aggregate success or SQL/API/UI/CSV parity.",
        "V2-US09; T15",
        "Yerassyl + Gleb + Ratislav: approve Almaty window/cohort/cutoff; compare projections and sanitized CSV; unknown stays unknown.",
        "Open",
    ],
    [
        "R-07 Incomplete target/rollback/security posture could cause unsafe or unrecoverable public release.",
        "Medium / Critical",
        "No signed exact stage/prod manifest and rollback; #58/#62 retain HOLD/demo-only.",
        "V2-US02, US09, US12; T16",
        "Yerassyl: retain HOLD until target, rollback, privacy, expiry, HTTPS/CSP and provider mode are reviewed.",
        "Open",
    ],
    [
        "R-08 File 02/07 crosswalk may be mistaken as accepted despite owner conflict.",
        "Medium / Medium",
        "File 02 notes V2-US07 conflict in #43; risk IDs here are newly assigned.",
        "V2-US07; T13",
        "Danaya + Gleb: reconcile approved class/mapping; owner accepts final cross-reference.",
        "Open",
    ],
    [
        "R-09 Provider billing/receipt uncertainty or quota exhaustion may cause unbounded or unrecorded spend.",
        "Medium / High",
        "#43 lists quota exhaustion and missing billing records. Actual spending is unknown.",
        "V2-US05, US09; T11, T15",
        "Gleb + Yerassyl: keep paid provider disabled until limits/receipt evidence; stop at cap; spend remains unknown without receipt.",
        "Open",
    ],
]
s += [
    rich("2. Active risks", "H1X"),
    table(risk_rows, [33 * mm, 20 * mm, 31 * mm, 22 * mm, 43 * mm, 17 * mm]),
]
s += [rich("3. Open issues", "H1X")]
issue_rows = [
    ["ID", "Issue / evidence", "File 02 refs", "Next action / owner", "State"],
    [
        "I-01",
        "Combined routes are synthetic; no hosted qualification for auth, durable data, Storage/parser, provider or analytics success.",
        "V2-US02-US09; T02-T16",
        "Preserve labels; after prerequisites, run exact authorized stage suite. Yerassyl / Ratislav / Gleb.",
        "Open",
    ],
    [
        "I-02",
        "Upload held; handoff needs agreement on 10,000,000-byte cap, authorized TUS resource, finalization, source locator and deletion.",
        "V2-US04; T05-T08",
        "Gleb provides accepted producer behavior; Ratislav wires/tests; then retest.",
        "Open",
    ],
    [
        "I-03",
        "No authorized aggregate result; current 403 is denial evidence, not dashboard/CSV success.",
        "V2-US09; T15",
        "Approve cohort/window/cutoff and run parity after authorized access. Yerassyl / Gleb / Ratislav.",
        "Open",
    ],
    [
        "I-04",
        "No exact release/rollback evidence for public mode.",
        "V2-US02, US09; T16",
        "Keep HOLD; prepare manifest and rollback evidence for review. Yerassyl.",
        "Open",
    ],
    [
        "I-05",
        "Approved V2-US07 class conflicts with #43 draft label.",
        "V2-US07; T13",
        "Owner reconciliation; do not remap by inference. Danaya / Gleb.",
        "Open",
    ],
    [
        "I-06",
        "Historical technical-debt/issues are context, not automatically current defects. #43 billing/quota risks are retained in R-09.",
        "File 02 risk note",
        "Carry forward only after owner/disposition confirmation. Project team.",
        "Open",
    ],
    [
        "I-07",
        "#58 R14-02: #43 draft uses 10 MiB; product contract says 10,000,000 bytes.",
        "V2-US04; T05-T07",
        "Gleb reconcile byte boundary; rerun boundary tests.",
        "Open",
    ],
    [
        "I-08",
        "#58 R14-01/03/04: adapter/reservation, release manifest/rollback and integrated FINAL-10/12/metrics acceptance remain open.",
        "V2-US02-US09; T03-T16",
        "Close only with accepted adapter and authorized-stage evidence; owners per R-01 to R-07.",
        "Open",
    ],
]
s += [table(issue_rows, [12 * mm, 58 * mm, 27 * mm, 52 * mm, 15 * mm])]
s += [
    rich("4. Change register", "H1X"),
    P(
        "No new scope change is accepted. #58 R14-01..04 remain unresolved: hosted adapter/reservation, byte-cap mismatch, missing release/rollback manifest, and incomplete FINAL-10/12 plus provider/analytics evidence. #54/#60 add local service/UI evidence but do not authorize hosted behavior or public release. #61 adds contribution/AI-assistance and cost evidence for other package documents; it does not provide financial actuals for this register. #62 refreshes board/package status and leaves release HOLD. The current #58 debt list requires hosted transactions and atomic provider reservations. Assign the two npm advisories and the Starlette deprecation for separate dependency review and regression testing. #43 quota exhaustion and missing provider receipt/billing remain open; actual spend is unknown. Any scope or risk disposition change requires owner, exact revision, evidence and independent review."
    ),
    rich("5. Monitoring and escalation", "H1X"),
    P(
        "Review when an accepted producer revision, independent review finding, stage manifest or authorization changes. Escalate immediately on failed cross-owner denial, source access after deletion, bypassable metering, real key/private record exposure, or deployment mismatch with signed target. Preserve sanitized evidence and disable affected path until resolved."
    ),
    P(
        "Review status: candidate export; risk owners, priorities and dispositions require human confirmation. Release remains HOLD.",
        "SmallX",
    ),
]
doc("07-risk-and-issue-register.pdf", s)
