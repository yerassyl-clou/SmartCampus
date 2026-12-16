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
    canvas.drawString(18 * mm, 9 * mm, "FINAL-14 QA VALIDATED  |  16 DEC 2026")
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
        author="Ratislav Ovchinnikov / SmartCampus QA",
    )
    d.build(story, onFirstPage=page, onLaterPages=page)


# 06 testing report
s = [
    rich("06  |  Testing Report", "TitleX"),
    P(
        "SmartCampus • English submission candidate • evidence cut-off: 16 December 2026 • QA owner: Ratislav Ovchinnikov",
        "SubX",
    ),
    rich("PARTIAL LOCAL VERIFICATION  /  PUBLIC RELEASE HOLD", "CalloutX"),
]
s += [
    rich("1. Scope and method", "H1X"),
    P(
        "This report consolidates release cases T01-T16 from the FINAL-14 casebook (#58) anchored on stacked backend candidate aff14e6 (merging FINAL-04 9df9119, FINAL-08 c00d314, and FINAL-11 aff14e6). Status reflects the strongest result supported by acceptance criteria, not simply the presence of code or an isolated fixture test. PASS means the bounded scenario passed in the named local mode. PARTIAL means material hosted or integrated acceptance conditions remain unverified. BLOCKED means no qualifying execution exists for the acceptance path."
    ),
    P(
        "On 16 December, backend remediation closed synthetic integration blockers F04-CONTRACT-01 (v2.1.0 contracts/fixtures matching #54/#60 decoders and FINAL-18 JSON/CSV metrics parity), F13-CONSENT-01 (persisted (owner, notice_version) consent, explicit decline/stale state, and rollover enforcement), and F11-SOURCE-01 (optional chunk_id excerpt resolution under ownership/consent binding while preserving document-level fallback). Hosted persistence (F08-STORE-01) and live provider quota metering (F11-PROVIDER-01) remain fail-closed pending FINAL-03/05/07/09."
    ),
]
s += [
    rich("2. Execution summary", "H1X"),
    table(
        [
            ["Evidence set", "Revision / scope", "Result", "Boundary"],
            [
                "Historical baselines",
                "a24ea7c backend fixture; 6c328b2 merged shell in Chromium",
                "142 backend pytest passed; 85 Chromium cases passed (20.4 s)",
                "30 Nov baseline; predates 16 Dec #55-#58 updates",
            ],
            [
                "16 Dec contracts & parity",
                "FINAL-04 9df9119; test_v2_contracts.py & check_metrics.py",
                "5 contract tests + 19 metrics parity checks passed locally",
                "Python 3.9.6 stdlib/contract validation; no hosted DB",
            ],
            [
                "16 Dec stacked API fixes",
                "FINAL-08 c00d314, FINAL-11 aff14e6, FINAL-14 release suite",
                "py_compile clean locally; Python 3.12 pytest queued on PR CI",
                "Full Python 3.12 pytest + Node 22 Playwright run via PR push",
            ],
            [
                "Danaya & stage checkpoints",
                "#54 + #60 with #57; #62 / 3b20c2a coordinator replay",
                "25 service + 104 Playwright (#60); 34 scoped Chromium (#62)",
                "Non-additive local synthetic runs; upload/provider held",
            ],
            [
                "Offline demo",
                "Authored and labeled guest replay (demo/chat, EN/RU/KK)",
                "Course, deadlines, and citations verified; sign-in held",
                "Offline evidence does not establish hosted behavior",
            ],
        ],
        [27 * mm, 45 * mm, 47 * mm, 46 * mm],
    ),
]
s += [
    P(
        "The 16-case release tally remains 1 PASS* (offline demo), 9 PARTIAL, and 6 BLOCKED. Local synthetic runs exercise consent persistence/rollover, two-owner isolation, course/deadline CRUD, non-first-chunk source citations, chat retry/timeout semantics, explicit-date extraction vs undated Week 8, and JSON/CSV metrics parity."
    ),
    P(
        "Hosted execution remains blocked on accepted Supabase RLS/Storage/parser/quota integrations (FINAL-03/05/07/09), integrated FINAL-10/12 CI, an operator-signed stage manifest and rollback (FINAL-13/17), and physical defense-laptop offline playback verification (F20-ACCESS-01)."
    ),
]
s += [rich("3. Sixteen-case results", "H1X")]
case_rows = [
    ["Case", "Result", "Observed evidence and remaining gap"],
    [
        "T01 Guest journey",
        "PASS*",
        "Labeled guest course, deadline, and three-locale citation replay verified on public ASGI entrypoint; sign-in held.",
    ],
    [
        "T02 External registration",
        "BLOCKED",
        "Held auth/cancellation UX only. No accepted external Google registration, persistence, or token-free hosted logs.",
    ],
    [
        "T03 Isolation",
        "PARTIAL",
        "Two synthetic identities separated; F13-CONSENT-01 persisted consent/rollover and F11-SOURCE-01 chunk ownership checked. Direct cloud API/RLS unqualified.",
    ],
    [
        "T04 Course lifecycle",
        "PARTIAL",
        "Fixture create/rename/delete, created_at, document_count, owned_count/course_limit=10, and v2.1.0 #54/#60 decoder parity verified. Hosted store held (F08-STORE-01).",
    ],
    [
        "T05 Private upload",
        "BLOCKED",
        "Upload held (F08-STORE-01). No accepted private Storage upload, parser, or hosted locator at aff14e6.",
    ],
    [
        "T06 Parser / recovery",
        "BLOCKED",
        "Parser/lease checks exist on unaccepted branch #43; no accepted stored-byte recovery run against integrated candidate.",
    ],
    [
        "T07 Quota / duplicate / TUS",
        "BLOCKED",
        "Storage reservation/cleanup and quota RPCs await approved FINAL-05/07 integration.",
    ],
    [
        "T08 Revocation / deletion",
        "PARTIAL",
        "Fixture course deletion cascades deadlines/threads/source access; cloud Storage/chunk cleanup and late retry remain open.",
    ],
    [
        "T09 Grounded chat",
        "PARTIAL",
        "Guest EN/RU/KK, two-section chunk_id excerpt lookup (F11-SOURCE-01), and assistant role parity checked. Real Groq & hosted retrieval held (F11-PROVIDER-01).",
    ],
    [
        "T10 Chat history",
        "PARTIAL",
        "Synthetic Q/A persisted across fixture readback/retry; foreign owner gets 404. Hosted identity and pagination open.",
    ],
    [
        "T11 Provider / idempotency",
        "PARTIAL",
        "Mock Groq single bounded request and terminal timeout replay verified. Distributed G09 quota ledger and receipt metering remain held (F11-PROVIDER-01).",
    ],
    [
        "T12 Dates / deadlines",
        "PARTIAL",
        "Explicit date confirmed once; Week 8 undated (422); non-first-chunk source binding and manual deadline CRUD verified. Hosted provenance open.",
    ],
    [
        "T13 Account deletion",
        "BLOCKED",
        "No accepted hosted account revocation or remote row/object cleanup adapter.",
    ],
    [
        "T14 UI / localization",
        "PARTIAL",
        "375/1440 px, EN/RU/KK, light/dark, and keyboard drawer checked in prior Playwright runs. Integrated FINAL-10/12 CI run queued on PR push.",
    ],
    [
        "T15 Analytics / parity",
        "PARTIAL",
        "Student analytics denied (403); v2.1.0 JSON/CSV parity (19 checks) passed via check_metrics.py. Authorized hosted SQL/API/UI/CSV parity pending.",
    ],
    [
        "T16 Release / rollback",
        "BLOCKED",
        "No signed stage/prod manifest, rollback proof, or offline defense-laptop playback verification (F20-ACCESS-01); HOLD maintained.",
    ],
]
s += [table(case_rows, [26 * mm, 19 * mm, 120 * mm])]
s += [
    P(
        "*PASS is limited to offline/local authored guest demonstration. It is not a hosted or public production pass.",
        "SmallX",
    )
]
s += [
    rich("4. Findings and next verification", "H1X"),
    rich(
        "<b>Keep release HOLD.</b> Do not represent local synthetic or offline results as public release, live analytics, real AI integration, or hosted acceptance. Push PRs #55-#58 to execute full Python 3.12 pytest and Node 22 Playwright in GitHub Actions, then re-run held cases only against one authorized, versioned stage after FINAL-03/05/07/09 and FINAL-13 prerequisites are accepted."
    ),
    P(
        "Document acceptance requires private Storage, parser, exact 10,000,000-byte cap reconciliation, duplicate/retry behavior, source provenance, deletion cleanup, and cross-owner denial. Analytics acceptance requires authorized admin success and SQL/API/UI/CSV parity over one approved Almaty window/cohort/cutoff. Preserve unavailable values as unknown."
    ),
    rich("5. Reproducibility and provenance", "H1X"),
    P(
        "Case inventory and plan are maintained in docs/final-exam/quality/cases.csv and TEST_PLAN.md (#58), built on stacked PRs #55 (9df9119), #56 (c00d314), and #57 (aff14e6). Both PDFs 06 and 07 are built deterministically with ReportLab (invariant=1) from docs/final-exam/submission/sources/build_reports.py and verified by identical SHA-256 hashes across two consecutive runs."
    ),
    P(
        "Review status: validated QA candidate prepared by Ratislav Ovchinnikov (16 Dec 2026); PR CI run and Yerassyl formal review acceptance required before FINAL-14 merge.",
        "SmallX",
    ),
]
doc("06-testing-report.pdf", s)

# 07 risk and issue register
s = [
    rich("07  |  Risk and Issue Register", "TitleX"),
    P(
        "SmartCampus • English submission candidate • status cut-off: 16 December 2026 • QA owner: Ratislav Ovchinnikov",
        "SubX",
    ),
    rich("RELEASE POSTURE  /  HOLD", "CalloutX"),
    P(
        "Consolidated register for PR #58 (FINAL-14) and submission file 07. Named action owners follow team handoffs; formal owner dispositions and hosted CI runs remain subject to team sign-off."
    ),
]
s += [
    rich("1. Cross-reference rule", "H1X"),
    P(
        "Cross-references use file 02 story IDs V2-US01-V2-US12 and release cases T01-T16, paired with QA issue IDs R14-01..R14-04 from docs/final-exam/risk/ISSUE_LOG.md. Risk IDs R-01..R-09 remain stable across the package; the V2-US07 class conflict noted against Gleb #43 stays explicitly flagged until owner reconciliation."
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
        "R-01 Hosted identity, notice consent config, and durable data are unqualified; synthetic fixtures risk misreading.",
        "High / Critical",
        "F13-CONSENT-01 solved locally (c00d314); hosted store stays fail-closed (F08-STORE-01); no accepted stage.",
        "V2-US02, US03; T02-T04, T10",
        "Yerassyl + Ratislav + Gleb: gate hosted access; bind accepted G03 adapter; retest fresh-account persistence/isolation.",
        "Open",
    ],
    [
        "R-02 Cross-owner exposure or incomplete revocation may leak student material or history.",
        "Medium / Critical",
        "Synthetic two-owner and chunk_id isolation passed (aff14e6); hosted RLS/Storage and remote cleanup unqualified.",
        "V2-US02-US05, US07; T03, T08, T13",
        "Gleb + Ratislav: direct API/DB/Storage two-owner checks, deletion cascade, and late-retry verification before enabling.",
        "Open",
    ],
    [
        "R-03 Intake, parser, or cleanup may accept unsafe content or leak reserved quota/objects.",
        "High / High",
        "Uploads held; byte-cap disagreement (10 MiB in #43 vs 10,000,000 bytes contract, R14-02).",
        "V2-US04; T05-T08",
        "Gleb + Ratislav: reconcile 10,000,000-byte boundary; wire FINAL-05/07 parser/reservation adapters; test all failure classes.",
        "Open",
    ],
    [
        "R-04 AI chat may ground against wrong section chunks or trigger duplicate/unmetered provider calls.",
        "Medium / Critical",
        "F11-SOURCE-01 resolved locally (aff14e6); provider selector stays 503 (F11-PROVIDER-01) pending G09 ledger.",
        "V2-US05; T09-T11",
        "Ratislav + Gleb: keep real provider disabled until distributed G09 quota and retrieval allowlist pass stage verification.",
        "Open",
    ],
    [
        "R-05 Dates may lose section provenance or confuse explicit vs relative dates on real uploads.",
        "Medium / High",
        "Two-section synthetic candidate/chunk lookup verified (aff14e6); stored PDF/DOCX bytes pending.",
        "V2-US06; T12",
        "Danaya + Ratislav: verify file/page/section confirmation on hosted FINAL-05 uploads; keep Week 8 undated.",
        "Open",
    ],
    [
        "R-06 Analytics may overstate usage or diverge across SQL, API, UI, and CSV exports.",
        "Medium / High",
        "check_metrics.py JSON/CSV parity (19 checks) & 403 student denial verified; authorized hosted aggregate unrun.",
        "V2-US09; T15",
        "Yerassyl + Gleb + Ratislav: verify authorized stage parity for approved Almaty window/cohort/cutoff; keep unavailable as null.",
        "Open",
    ],
    [
        "R-07 Incomplete deployment target, rollback, or defense-laptop demo availability could disrupt release or defense.",
        "Medium / Critical",
        "R14-03 open: no signed stage/prod manifest/rollback; F20-ACCESS-01 offline laptop MP4 & instructor access unchecked.",
        "V2-US02, US09, US12; T16",
        "Yerassyl + team: retain HOLD; complete release checklist and test offline MP4 & instructor permissions on defense hardware.",
        "Open",
    ],
    [
        "R-08 File 02/07 crosswalk mismatch may persist if V2-US07 conflict goes unreconciled.",
        "Medium / Medium",
        "File 02 notes V2-US07 conflict in PR #43 draft.",
        "V2-US07; T13",
        "Danaya + Gleb: reconcile class/mapping explicitly; Ratislav keeps flag visible until accepted.",
        "Open",
    ],
    [
        "R-09 Provider billing/receipt uncertainty or quota exhaustion may cause unbounded spend.",
        "Medium / High",
        "#43 notes quota exhaustion and missing billing records; actual spend remains unknown.",
        "V2-US05, US09; T11, T15",
        "Gleb + Yerassyl: keep paid provider disabled until hard cap and receipt evidence are verified.",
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
        "R14-01: G03/07/09 remain open; F08-STORE-01 (503 storage_unavailable) and F11-PROVIDER-01 (503 provider_unavailable) remain fail-closed.",
        "V2-US02-US09; T02-T16",
        "Gleb merges accepted adapters (#52/#68-#70); Ratislav wires and retests T03-T13.",
        "Open",
    ],
    [
        "I-02",
        "R14-02: PR #43 draft accepts 10 MiB while v2 contract limits uploads to 10,000,000 bytes.",
        "V2-US04; T05-T07",
        "Gleb reconciles byte boundary and reruns size/lease boundary checks.",
        "Open",
    ],
    [
        "I-03",
        "R14-03: Signed FINAL-13/17 stage manifest/rollback and F20-ACCESS-01 offline laptop playback/instructor access check remain pending.",
        "V2-US09, US12; T16",
        "Yerassyl supplies immutable target/rollback; team completes defense-laptop MP4 playback & rehearsal.",
        "Open",
    ],
    [
        "I-04",
        "R14-04: Combined #54/#60 runs are local only; FINAL-10/12 merged CI & authorized T15 SQL/API/UI/CSV parity remain open.",
        "V2-US03-US09; T04-T15",
        "Danaya + Ratislav + Yerassyl verify merged PR CI and authorized stage parity.",
        "Open",
    ],
    [
        "I-05",
        "Closed locally: F04-CONTRACT-01 (9df9119), F13-CONSENT-01 (c00d314), F11-SOURCE-01 (aff14e6) fixed on PRs #55-#57.",
        "V2-US03, US05, US06, US09",
        "Pending GitHub write push + Python 3.12 / Node 22 CI confirmation and Yerassyl PR review.",
        "Review",
    ],
    [
        "I-06",
        "Approved V2-US07 class conflict vs Gleb #43 draft label and unrecorded #43 billing actuals.",
        "V2-US07; File 02 note",
        "Danaya + Gleb + Yerassyl reconcile explicitly; do not infer or fabricate financial actuals.",
        "Open",
    ],
    [
        "I-07",
        "Two npm ci dependency advisories, Starlette TestClient deprecation, and local Python 3.9.6 vs CI Python 3.12 runtime gap.",
        "Quality / Tech Debt",
        "Assess advisories separately in frontend dependency review; execute full suite in CI Python 3.12.",
        "Open",
    ],
]
s += [table(issue_rows, [12 * mm, 60 * mm, 26 * mm, 51 * mm, 15 * mm])]
s += [
    rich("4. Change register", "H1X"),
    P(
        "Since the 14 Dec draft register, Ratislav closed the synthetic API remediation items F04-CONTRACT-01 (9df9119), F13-CONSENT-01 (c00d314), and F11-SOURCE-01 (aff14e6) across stacked branches PR #55-#57 and added release qualification assertions in PR #58. No new product scope was added, and no hosted gate was relaxed: F08-STORE-01, F11-PROVIDER-01, R14-01..04, and F20-ACCESS-01 remain explicitly open until upstream producer branches, release manifests, and physical laptop checks complete. Actual human hours and AI/provider spend remain null/unknown."
    ),
    rich("5. Monitoring and escalation", "H1X"),
    P(
        "Review whenever an accepted Gleb/Danaya producer revision lands, PR #55-#58 GitHub Actions CI completes, or FINAL-13 stage configuration changes. Escalate immediately on failed cross-owner denial, consent bypass on notice rollover, source leakage after deletion, bypassable metering, or target mismatch. Preserve sanitized evidence and keep hosted mode HOLD until cleared."
    ),
    P(
        "Review status: validated 16 Dec 2026 QA export (Ratislav Ovchinnikov); risk dispositions and hosted clearance require human team acceptance. Release posture: HOLD.",
        "SmallX",
    ),
]
doc("07-risk-and-issue-register.pdf", s)
