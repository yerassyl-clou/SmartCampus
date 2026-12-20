#!/usr/bin/env python3
"""Build English submission PDFs 06 and 07 matching the FINAL-15 style.

Matches docs/final-exam/submission/sources/build_documents.py (Gleb, FINAL-15):
  - A4, 17 mm side margins, 19 mm top, 17 mm bottom
  - Palette: NAVY #18324B, BLUE #275D7A, PALE #EAF1F5, INK #202B35,
    MUTED #5E6B75, RULE #CBD5DC
  - Centered title & metadata, blue H2 headings, navy-headed grid tables,
    Slide-ready summary, AI disclosure, bulleted Sources, simple Page N footer.

Deterministic build (invariant=1). Run from anywhere:
    python3 docs/final-exam/submission/sources/build_reports.py
"""

from __future__ import annotations

import html
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

OUT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/yerassyl-clou/SmartCampus"

# Exact FINAL-15 palette from build_documents.py
NAVY = colors.HexColor("#18324B")
BLUE = colors.HexColor("#275D7A")
PALE = colors.HexColor("#EAF1F5")
INK = colors.HexColor("#202B35")
MUTED = colors.HexColor("#5E6B75")
RULE = colors.HexColor("#CBD5DC")

BODY_W = A4[0] - 34 * mm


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


ST = make_styles()


def esc(text: str) -> str:
    return html.escape(text, quote=False)


def link(label: str, url: str) -> str:
    return f'<link href="{url}" color="#275D7A">{esc(label)}</link>'


def code(text: str) -> str:
    return f'<font name="Courier">{esc(text)}</font>'


def P(text: str, style: str = "BodyCustom") -> Paragraph:
    return Paragraph(text, ST[style])


def H2(text: str) -> Paragraph:
    return Paragraph(esc(text), ST["H2Custom"])


def B(text: str) -> Paragraph:
    return Paragraph(f"- {text}", ST["BulletCustom"])


def T(rows: list[list[str]], widths: list[float], pad_v: float = 4.2) -> Table:
    converted = []
    for ri, row in enumerate(rows):
        st = ST["TableHeadCustom"] if ri == 0 else ST["TableCellCustom"]
        converted.append([Paragraph(str(cell), st) for cell in row])
    table = Table(converted, colWidths=widths, repeatRows=1, hAlign="LEFT")
    cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
        ("GRID", (0, 0), (-1, -1), 0.35, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), pad_v),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad_v),
    ]
    table.setStyle(TableStyle(cmds))
    return table


class Final14PDF(BaseDocTemplate):
    def __init__(self, filename: Path, title: str):
        super().__init__(
            str(filename),
            pagesize=A4,
            invariant=1,
            rightMargin=17 * mm,
            leftMargin=17 * mm,
            topMargin=19 * mm,
            bottomMargin=17 * mm,
            title=title,
            author="SmartCampus FINAL-14",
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
        canvas.drawString(
            17 * mm,
            8.5 * mm,
            "SmartCampus | FINAL-14 — Testing Report and Risk Register | Owner submission · review pending",
        )
        canvas.drawRightString(A4[0] - 17 * mm, 8.5 * mm, f"Page {doc.page}")
        canvas.restoreState()


def build_06():
    story = [
        P("SmartCampus Student Workspace: Testing Report", "DocTitle"),
        P(
            "<b>Document 06 · Owner: Ratislav · Evidence cut: 20 December 2026, Asia/Almaty</b>",
            "MetaCustom",
        ),
        P(
            "<b>Status: Owner submission · independent review and acceptance pending</b>",
            "MetaCustom",
        ),
        H2("Executive summary"),
        P(
            "This report documents how the SmartCampus student workspace was tested across 16 "
            "end-to-end acceptance cases (T01-T16), what automated checks passed, which defects were "
            "found and fixed, and what remains open before any public launch. Testing separates "
            "the working offline guest prototype, local synthetic backend and browser suites, and "
            "hosted production gates so every result reflects an actually observed run."
        ),
        P(
            "On the FINAL-14 stack (PR #58), <b>210 backend tests</b> and <b>19 metrics parity "
            "checks</b> pass locally, and exact-head GitHub Actions runs pass on PR #56, PR #57 "
            "and PR #58. Across the 16 required acceptance cases, the current count is "
            "<b>1 PASS*</b> (offline guest demonstration, T01), <b>9 PARTIAL</b> (local/synthetic "
            "behavior verified; hosted or integrated gates open), and <b>6 BLOCKED</b> (no accepted "
            "hosted execution yet). Consistent with Files 01 and 03, public workspace release and "
            "participant recruitment remain on <b>HOLD</b> until hosted authorization, storage, "
            "provider metering, and defense-device checks are signed off."
        ),
        H2("Test plan and verification boundaries"),
        P(
            "SmartCampus combines an interactive classroom prototype with an API backend and planned "
            "hosted services. Tests are grouped into three layers so a passing fixture check is "
            "never mistaken for a live student deployment:"
        ),
        T(
            [
                ["Verification layer", "Environment and tools", "What it confirms", "What it does not confirm"],
                [
                    "Offline guest demo",
                    "Authored Design Research sample on public ASGI route; Chromium replay in EN, RU and KK",
                    "Guest course view, prepared deadline card, exact source excerpt drawer and clear demo labeling (T01)",
                    "Google sign-in, private file uploads, cloud persistence or live AI answers",
                ],
                [
                    "Local synthetic stack",
                    "Python 3.12 pytest (210 tests), check_metrics.py (19 checks), Node 22 build, Playwright Chromium",
                    "API v2.1.0 contracts, versioned consent rollover, two-owner isolation, chunk lookup, deadline confirmation and legacy DB migration",
                    "Hosted Supabase RLS/Storage, TUS resume, distributed Groq billing or remote cleanup",
                ],
                [
                    "Hosted stage and defense device",
                    "Approved cloud staging target and physical defense laptop without internet",
                    "External OAuth, 10,000,000-byte uploads, real Groq quotas, admin SQL parity, rollback and offline backup MP4 playback",
                    "Not yet qualified on FINAL-14 PR #58; gates public release and pilot recruitment",
                ],
            ],
            [30 * mm, 48 * mm, 52 * mm, 46 * mm],
        ),
        Spacer(1, 5),
        P(
            "<b>Grading rules.</b> <b>PASS*</b> means the full scenario passed in its stated mode "
            "(T01 offline guest demo). <b>PARTIAL</b> means core logic or synthetic paths pass, "
            "while hosted or integrated conditions remain open. <b>BLOCKED</b> means no qualifying "
            "execution exists for the required acceptance path."
        ),
        PageBreak(),
        H2("Execution evidence and CI runs"),
        P(
            "Historical baselines are separated from December remediation runs and from the "
            "upstream release-candidate merge on main (PR #78, 20 December 2026):"
        ),
        T(
            [
                ["Evidence set", "Branch / revision", "Observed result", "CI / source", "Scope boundary"],
                [
                    "30 Nov baselines",
                    f"{code('a24ea7c')}; {code('6c328b2')} (main)",
                    "142 backend pytest passed; 85 Chromium cases passed (20.4 s)",
                    "Historical baseline",
                    "Predates 16-20 Dec fixes across PRs #55-#58",
                ],
                [
                    "Danaya and stage replays",
                    "#54 + #60 with #57; #62 / " + code("3b20c2a"),
                    "25 service + 104 Playwright (#60); 34 scoped Chromium (#62)",
                    "Local synthetic",
                    "Non-additive runs; excludes hosted upload/AI",
                ],
                [
                    "PR #55 (FINAL-04)",
                    f"codex/final-04-api-ci ({code('364cfb3')})",
                    "191 passed, 1 skipped, 1 warning; 19/19 check_metrics.py locally",
                    f"Local ({link('hist. 46461559463', f'{REPO}/actions/runs/46461559463')})",
                    "No Actions run triggered on 364cfb3 yet",
                ],
                [
                    "PR #56 (FINAL-08)",
                    f"codex/final-08-workspace-api ({code('3900952')})",
                    "194 passed, 1 skipped locally; exact-head CI passed (20 Dec)",
                    link("CI 50606724533", f"{REPO}/actions/runs/50606724533"),
                    "Fixture store; hosted adapter fail-closed (503)",
                ],
                [
                    "PR #57 (FINAL-11)",
                    f"codex/final-11-chat-extraction-api ({code('dd36e06')})",
                    "208 passed, 1 skipped locally; exact-head CI passed (20 Dec)",
                    link("CI 50606708016", f"{REPO}/actions/runs/50606708016"),
                    "Client chunk_id updates pending (#54/#60)",
                ],
                [
                    "PR #58 (FINAL-14)",
                    f"codex/final-14-release-qa ({code('607ff64')})",
                    "210 passed, 1 skipped, 1 warning; 19/19 metrics; CI passed",
                    link("CI 50506177489", f"{REPO}/actions/runs/50506177489"),
                    "This PDF refresh needs a new run after push",
                ],
                [
                    "Upstream main (PR #78)",
                    f"main ({code('063c9e3')}, 20 Dec)",
                    "Draft-originated integration merge passed CI (separate branch)",
                    link("CI 50589183206", f"{REPO}/actions/runs/50589183206"),
                    "Separate from #58; not rescored in cases.csv",
                ],
            ],
            [29 * mm, 41 * mm, 40 * mm, 29 * mm, 37 * mm],
            pad_v=2.1,
        ),
        Spacer(1, 4),
        P(
            "Intermediate 19 Dec CI runs remain traceable: PR #55 "
            f"{code('9df9119')} had no run (workflow rename conflict), PR #56 "
            f"{code('dc5b47f')} passed 50471923705, PR #57 {code('f9d44ae')} passed 50471944409, "
            f"and PR #58 {code('c04ea9d')} passed 50471076231. Earlier PR #58 {code('137bc7e')} "
            f"passed 49789613919 after resolving a consent assertion failure on {code('1cc3766')} "
            "(49778967069)."
        ),
        H2("Defects identified, improvements made, and retests"),
        P(
            "The table below records concrete defects caught during automated testing and peer "
            "review, the code or documentation fix applied, and the retest outcome:"
        ),
        T(
            [
                ["Issue ID", "Identified problem", "Improvement / fix applied", "Retest result", "State"],
                [
                    "F04-CONTRACT-01",
                    "API v2 examples and fixtures drifted from frontend decoders (consent_state, decline code, stale notice case, Week 8 chunk ID reuse).",
                    "Reconciled API_V2.md and api-v2-fixtures.json: accepted/missing/declined/stale states, decline 200, stale 422 and distinct Week 8 chunk_id (...0006).",
                    "Round-trip test verifies distinct chunk lookup in test_v2_contracts.py (191 passed locally).",
                    "Fixed local",
                ],
                [
                    "F13-CONSENT-01",
                    "Consent was not keyed by (owner, notice_version), risking silent bypass after a privacy notice update.",
                    "Added versioned consent storage with explicit decline and stale rollover enforcement on workspace_api.",
                    "Decline, restart and rollover tests pass (PR #56 CI 50606724533).",
                    "Fixed local",
                ],
                [
                    "F11-SOURCE-01",
                    "Opening a chat citation could display the first section of a syllabus instead of the cited excerpt.",
                    "Added optional chunk_id lookup on GET /documents/{id}/source under owner/consent checks; posted client handoffs on FINAL-10 and FINAL-12.",
                    "Two-section lookup passes (PR #57 CI 50606708016); client #54/#60 pending.",
                    "Partial",
                ],
                [
                    "PR #55 CI conflict",
                    "Rename conflict between pull-request.yml and final-ci.yml prevented CI from triggering on 9df9119.",
                    "Merged main into PR #55 (364cfb3), kept pull-request.yml with requirements.txt (pypdf, python-docx), PostgreSQL tests and Node 22 checks.",
                    "Local pytest passes; exact-head Actions run on 364cfb3 still pending.",
                    "Partial",
                ],
                [
                    "Session route collision",
                    "After merging #74, two routers claimed GET/DELETE /api/v2/session, breaking the 404 auth-disabled contract.",
                    "Kept #74 session_router as single owner of GET/DELETE /api/v2/session (404 + no-store when auth off); workspace_api serves /session/consent and CRUD.",
                    "Boundary checks pass on PR #56 (50606724533) and PR #58 (50506177489).",
                    "Fixed local",
                ],
                [
                    "Legacy deadlines.origin",
                    "Existing SQLite databases predating PR #57 lacked the origin column separating manual vs extracted dates.",
                    "Added idempotent PRAGMA table_info check and ALTER TABLE deadlines ADD COLUMN origin DEFAULT 'manual' in workspace.py.",
                    "Upgrade test preserves manual rows and confirms extracted date once on retry (PR #57 CI 50606708016).",
                    "Fixed local",
                ],
                [
                    "T16 CSV quoting",
                    "Unquoted commas in cases.csv row T16 parsed as 10 fields instead of 8, breaking automated checks.",
                    "Quoted observation text and verified 16 rows x 8 fields with unchanged 1/9/6 tally.",
                    "Programmatic CSV check passed on PR #58 (607ff64).",
                    "Fixed local",
                ],
                [
                    "Upload cap mismatch",
                    "Historical PR #43 mixed 10 MiB (10,485,760 B) with the 10,000,000-byte contract.",
                    "Reconciled offline in PR #69 (96f682c) on main; historical discrepancy left labeled in reports.",
                    "Local 10,000,000 B cap accepted; hosted Storage/TUS cleanup open.",
                    "Partial",
                ],
                [
                    "F08-STORE-01 / F11-PROVIDER-01",
                    "Hosted database persistence and Groq quota ledger are not wired on PRs #55-#58.",
                    "Left both boundaries fail-closed (HTTP 503) instead of substituting silent mocks.",
                    "Unauthenticated/disabled routes fail safely with no-store headers.",
                    "Blocked",
                ],
            ],
            [27 * mm, 39 * mm, 49 * mm, 41 * mm, 20 * mm],
            pad_v=1.9,
        ),
        PageBreak(),
        H2("Sixteen-case acceptance results (T01-T16)"),
        P(
            f"Exported from {code('docs/final-exam/quality/cases.csv')} (16 rows x 8 fields). "
            "Summary: <b>1 PASS*</b>, <b>9 PARTIAL</b>, <b>6 BLOCKED</b>. No case was promoted "
            "from fixture-only code."
        ),
        T(
            [
                ["Case", "Status", "Expected outcome", "Observed evidence and remaining gap"],
                [
                    "T01 Guest journey",
                    "PASS*",
                    "Anonymous demo course, labeled AI replay, deadline and citation; no personal route.",
                    "Labeled guest course, deadline and EN/RU/KK citation replay verified on public ASGI entrypoint; sign-in held.",
                ],
                [
                    "T02 External registration",
                    "BLOCKED",
                    "Non-team Google login persists, signs out, returns; cancel/expired denied; clean logs.",
                    "Held auth and cancellation UX exercised locally only. No approved external registration run inside FINAL-14.",
                ],
                [
                    "T03 Isolation",
                    "PARTIAL",
                    "Two accounts and guest isolated across courses, docs, chats, deadlines and Storage.",
                    "Two synthetic identities separated; versioned consent rollover and chunk ownership verified in fixture. Direct cloud RLS unqualified.",
                ],
                [
                    "T04 Course lifecycle",
                    "PARTIAL",
                    "Owned create/rename/delete courses, 10-course cap and durable reload.",
                    "Fixture CRUD, created_at, document_count, course_limit=10 and v2.1.0 decoder parity pass. Hosted store held (F08-STORE-01).",
                ],
                [
                    "T05 Private upload",
                    "BLOCKED",
                    "10 MB PDF/DOCX upload to private Storage with cross-owner denial.",
                    "Upload held fail-closed (F08-STORE-01); no accepted private Storage upload or hosted locator on this stack.",
                ],
                [
                    "T06 Parser / recovery",
                    "BLOCKED",
                    "Reject corrupt, scanned, unsupported and oversize files; release reservations truthfully.",
                    "PR #69 verified the 10,000,000-byte cap offline (superseding historical #43 10 MiB); hosted Storage/TUS cleanup remains open.",
                ],
                [
                    "T07 Quota / duplicate / TUS",
                    "BLOCKED",
                    "Duplicate detection, lease retry, global caps and interrupted TUS resume.",
                    "Storage reservation/cleanup and quota RPCs await approved FINAL-05/07 integration.",
                ],
                [
                    "T08 Revocation / deletion",
                    "PARTIAL",
                    "Delete course/doc locks source, cleans Storage/chunks and blocks late retry.",
                    "Fixture course deletion cascades deadlines, threads and source access. Cloud Storage object cleanup unverified.",
                ],
                [
                    "T09 Grounded chat",
                    "PARTIAL",
                    "Answers cite owned passages in EN/RU/KK; refuses unsupported claims.",
                    "EN/RU/KK guest replay, two-section chunk_id lookup and assistant role parity checked. Real Groq and hosted retrieval held.",
                ],
                [
                    "T10 Chat history",
                    "PARTIAL",
                    "Create/list/reopen threads after logout and reload; pagination cap.",
                    "Synthetic Q/A persisted across fixture readback/retry; foreign owner gets 404. Hosted identity and pagination open.",
                ],
                [
                    "T11 Provider / idempotency",
                    "PARTIAL",
                    "Concurrent identical request hits AI at most once; safe 429/timeout handling.",
                    "Single mock-Groq call verified on replay and uncertain timeout. Distributed G09 quota ledger remains held (F11-PROVIDER-01).",
                ],
                [
                    "T12 Dates / deadlines",
                    "PARTIAL",
                    "Explicit date confirmed once with source; Week 8 undated; manual CRUD.",
                    "Fresh/local fixture passes extraction, undated 422, chunk binding and legacy deadlines.origin upgrade (PR #57 CI 50606708016). Hosted provenance open.",
                ],
                [
                    "T13 Account deletion",
                    "BLOCKED",
                    "Revoke session/RLS and remove rows/files before final confirmation.",
                    "No accepted hosted account-deletion adapter on PR #58 stack. Separate PR #78 rehearsed T13 on disposable PostgreSQL.",
                ],
                [
                    "T14 UI / localization",
                    "PARTIAL",
                    "Mobile/desktop layout, keyboard/zoom, light/dark, EN/RU/KK error strings.",
                    "375/1440 px, EN/RU/KK, themes and keyboard drawer passed in prior Playwright runs. Integrated FINAL-10/12 CI pending.",
                ],
                [
                    "T15 Analytics / parity",
                    "PARTIAL",
                    "Protected dashboard; SQL = API = UI/CSV parity; staff/guest excluded.",
                    "Student denied (403); #70 v2.7.0 slice (2/4/5 of 6; midnight null/0/0; unavailable null/null) passes locally + 19/19 checks. Hosted parity pending.",
                ],
                [
                    "T16 Release / rollback",
                    "BLOCKED",
                    "Signed manifest, $0 plan, rollback proof and offline defense-laptop check.",
                    "No signed stage/prod manifest, rollback proof or physical defense-laptop MP4 check (F20-ACCESS-01); HOLD maintained.",
                ],
            ],
            [29 * mm, 17 * mm, 50 * mm, 80 * mm],
            pad_v=3.2,
        ),
        Spacer(1, 3),
        P(
            "*PASS is limited to the offline, authored guest demonstration (T01). It is not a "
            "hosted deployment, live user adoption, or paid AI pass."
        ),
        PageBreak(),
        H2("Upstream PR #78 context (20 December 2026)"),
        P(
            f"After PR #58 was frozen on 19 December, {link('PR #78 (063c9e3)', f'{REPO}/pull/78')} "
            f"merged into main on 20 December 2026 ({link('CI 50589183206', f'{REPO}/actions/runs/50589183206')}, "
            "passed). That merge combines PRs #77, #79, #80 and #81, adding verified JWT claim "
            "checks under managed Auth RLS, Supabase pooler TLS CA verification, a 52-student "
            "synthetic cohort test, excluded-demo metric checks and a disposable-PostgreSQL "
            "rehearsal of T13. As stated in PR #78, that candidate remains held for hosted "
            "verification and explicit approval; no production deployment or registration opening "
            "is claimed here, and T01-T16 are not silently rescored across different commits."
        ),
        H2("Decision and next verification"),
        P(
            "<b>Keep public workspace release on HOLD and present the verified offline prototype "
            "(File 05) plus backup video at the final exam defense.</b> Before opening to real "
            "students, three gates must close on one single release commit:"
        ),
        B(
            "<b>Hosted identity and storage (FINAL-05/07/08).</b> Bind one approved persistent "
            "store and unified Google OAuth + consent session flow, then pass two-account API, "
            "database RLS, private Storage and cleanup checks."
        ),
        B(
            "<b>Client citation and provider limits (FINAL-10/11/12).</b> Update Danaya's source "
            "clients (#54 ServiceCourseDocuments.jsx:65, #60 chatClient.js:79-81) to pass "
            f"{code('?chunk_id=')}, confirm US07 ownership wording and verify hard Groq quota "
            "reservation and receipt metering."
        ),
        B(
            "<b>Manifest, rollback and defense hardware (FINAL-13/17/20).</b> Sign one stage and "
            "rollback manifest and confirm offline backup MP4 playback plus examiner-equivalent "
            "access directly on the physical defense laptop (F20-ACCESS-01)."
        ),
        H2("Slide-ready summary"),
        P(
            "<b>Slide title:</b> Tested locally across 210 checks; public release stays gated on proof."
        ),
        P(
            "<b>On-slide claim:</b> SmartCampus passes its offline guest demo (T01) and 210 local "
            "backend checks, with key defects caught and fixed before freeze. Hosted storage, live "
            "AI metering and rollback checks remain open before public launch."
        ),
        P(
            "<b>Speaker notes:</b> Walk through the three-layer test model and highlight the "
            "concrete fixes made during QA: contract alignment, versioned consent rollover, "
            "section-level chunk lookup and legacy database migration. Explain clearly that T01 "
            "passes in offline demo mode, nine cases are partially verified locally and six await "
            "hosted integration. Keeping public release on HOLD follows the same standard as Files "
            "01 and 03 rather than overclaiming an unverified production launch."
        ),
        P(
            "<b>AI disclosure:</b> Prepared with AI assistance (Codex on 30 Nov; Antigravity on "
            "16-20 Dec) for test execution, remediation drafting, arithmetic checks and PDF "
            "formatting. Planned owner estimate: 135 min; actual human minutes are unknown "
            "(not tracked). Independent reviewer acceptance remains pending."
        ),
        H2("Sources"),
        B(
            f"FINAL-14 casebook and plan: {link('cases.csv', f'{REPO}/blob/codex/final-14-release-qa/docs/final-exam/quality/cases.csv')} "
            f"(16 rows x 8 fields) and {link('TEST_PLAN.md', f'{REPO}/blob/codex/final-14-release-qa/docs/final-exam/quality/TEST_PLAN.md')}."
        ),
        B(
            f"Reproducibility: {code('python -m pytest backend/tests -q')} (210 passed, 1 skipped, "
            f"1 warning on Python 3.12.16) and {code('python docs/final-exam/pilot/check_metrics.py')} "
            f"(19/19). PDF generator: {link('build_reports.py', f'{REPO}/blob/codex/final-14-release-qa/docs/final-exam/submission/sources/build_reports.py')} "
            f"({code('invariant=1')}, double-run SHA-256 verified)."
        ),
        B(
            f"Pull requests: {link('#55 (FINAL-04)', f'{REPO}/pull/55')} · "
            f"{link('#56 (FINAL-08)', f'{REPO}/pull/56')} · "
            f"{link('#57 (FINAL-11)', f'{REPO}/pull/57')} · "
            f"{link('#58 (FINAL-14)', f'{REPO}/pull/58')} · "
            f"{link('#78 (main)', f'{REPO}/pull/78')}."
        ),
        B(
            f"Verified Actions runs: {link('#56: 50606724533', f'{REPO}/actions/runs/50606724533')} · "
            f"{link('#57: 50606708016', f'{REPO}/actions/runs/50606708016')} · "
            f"{link('#58: 50506177489', f'{REPO}/actions/runs/50506177489')} · "
            f"{link('main #78: 50589183206', f'{REPO}/actions/runs/50589183206')}."
        ),
    ]
    Final14PDF(OUT / "06-testing-report.pdf", "SmartCampus Testing Report").build(story)


def build_07():
    story = [
        P("SmartCampus Student Workspace: Risk and Issue Register", "DocTitle"),
        P(
            "<b>Document 07 · Owners: Ratislav (QA) and Gleb (FINAL-15) · Evidence cut: 20 December 2026, Asia/Almaty</b>",
            "MetaCustom",
        ),
        P(
            "<b>Status: Owner submission · independent review and acceptance pending</b>",
            "MetaCustom",
        ),
        H2("Executive summary"),
        P(
            "This register consolidates the active risks, observed issues, technical debt items and "
            "change decisions for the SmartCampus student workspace. It preserves the eight approved "
            "canonical risk IDs from FINAL-15 (PR #72, RSK-V2-01 to RSK-V2-08) alongside the QA "
            "tracking entries (R-01 to R-09) and open release issues (R14-01 to R14-04)."
        ),
        P(
            "Local engineering work lowered exposure on specific failure modes — including consent "
            "rollover, section-level citation lookup, legacy database upgrades and the offline "
            "10,000,000-byte upload limit — but risks involving real student privacy, hosted "
            "storage, AI cost ceilings and defense readiness stay <b>Open</b> until verified on "
            "their target environments. Consistent with Files 01, 03 and 06, public workspace "
            "release remains on <b>HOLD</b>."
        ),
        H2("Cross-reference rule and canonical #72 crosswalk"),
        P(
            "Story references follow V2-US01..US12 and T01..T16. Per FINAL-15 "
            f"({link('PR #72', f'{REPO}/pull/72')}, {code('4dd1bc0')}), <b>US07</b> covers "
            "personal-data control (review privacy notice, sign out, request account deletion; "
            "planned T13), not chat. Danaya's final sign-off is pending, so US07 stays marked "
            "unresolved. QA items R14-01..R14-04 are release issues, not replacement risk IDs."
        ),
        T(
            [
                ["Canonical #72 ID", "Baseline rating", "Accountable owner(s)", "Package / issue map", "20 Dec posture"],
                [
                    "RSK-V2-01 Privacy / legal",
                    "High x Critical",
                    "Yerassyl",
                    "R-01, R-07; R14-03",
                    "Open / HOLD; no authorized public release ID",
                ],
                [
                    "RSK-V2-02 Google OAuth / identity",
                    "Medium x High",
                    "Yerassyl, Ratislav",
                    "R-01; R14-01",
                    "Open; #74 merged on Preview; full external flow unverified in #58",
                ],
                [
                    "RSK-V2-03 Tenant leak / bypass",
                    "Medium x Critical",
                    "Gleb, Ratislav",
                    "R-02; R14-01",
                    "Open; local/#75 lab proofs only; PR #78 separate from #58",
                ],
                [
                    "RSK-V2-04 Upload / TUS / cap",
                    "High x High",
                    "Gleb, Danaya, Yerassyl",
                    "R-03; R14-02",
                    "Open hosted; #69 reconciled 10,000,000 B cap offline",
                ],
                [
                    "RSK-V2-05 Groq quota / cost",
                    "High x High",
                    "Ratislav, Gleb",
                    "R-04, R-09; R14-01",
                    "Open; F11-PROVIDER-01 fail-closed; actual spend unknown",
                ],
                [
                    "RSK-V2-06 Capacity / LMS cutoff",
                    "High x High",
                    "Yerassyl",
                    "R-07; R14-03",
                    "Open; 20 Dec exact cutoff hour and human effort unconfirmed",
                ],
                [
                    "RSK-V2-07 Weak pilot response",
                    "Medium x Medium",
                    "Danaya, Yerassyl",
                    "R-06 context",
                    "Unmeasured; recruitment stays paused during HOLD",
                ],
                [
                    "RSK-V2-08 Bad citation / date",
                    "Medium x High",
                    "Ratislav, Gleb",
                    "R-04, R-05; R14-01",
                    "Open hosted; F11-SOURCE-01 fixed on PR #57; UI wiring pending",
                ],
            ],
            [40 * mm, 24 * mm, 30 * mm, 27 * mm, 55 * mm],
            pad_v=3.8,
        ),
        PageBreak(),
        H2("Active risk register (R-01 to R-09)"),
        P(
            "Ratings follow the approved Task Index and #72 RISK_REGISTER.md rather than lowering "
            "severity based on local fixture passes. Missing observations (pilot response, actual "
            "Groq spend) are recorded explicitly as unmeasured or unknown."
        ),
        T(
            [
                ["ID / risk", "Likelihood x impact", "Trigger / current evidence", "Refs", "Owner / response", "State"],
                [
                    "R-01 Hosted sign-in, consent config or durable data unqualified; fixtures risk misreading.",
                    "High x Critical",
                    "Consent rollover fixed locally (PR #56 CI 50606724533); store stays fail-closed 503 (F08-STORE-01).",
                    "US02-03; T02-04, T10",
                    "Yerassyl, Ratislav, Gleb: bind approved store and unified OAuth + consent session; retest fresh account.",
                    "Open",
                ],
                [
                    "R-02 Cross-account exposure or incomplete deletion leaks student material or history.",
                    "Medium x Critical",
                    "Two-owner and chunk_id checks pass locally; hosted RLS/Storage and cleanup unqualified on #58.",
                    "US02-05, US07; T03, T08, T13",
                    "Gleb, Ratislav: run direct two-account API/DB/Storage checks, deletion cascade and late-retry verification.",
                    "Open",
                ],
                [
                    "R-03 Intake, parser or cleanup accepts unsafe content or strands reserved quota/objects.",
                    "High x High",
                    "Historical #43 10 MiB mismatch fixed offline by #69 (10,000,000 B); hosted Storage/TUS cleanup open.",
                    "US04; T05-T08",
                    "Gleb, Ratislav: integrate #69/#70 contracts and approved #75 delivery; test resume and cleanup.",
                    "Open",
                ],
                [
                    "R-04 AI chat cites wrong section chunks or triggers duplicate/unmetered provider calls.",
                    "Medium x Critical",
                    "F11-SOURCE-01 fixed on PR #57 (CI 50606708016); selector remains 503 (F11-PROVIDER-01) pending G09 ledger.",
                    "US05; T09-T11",
                    "Ratislav, Gleb: keep real provider off until transactional quota reservation and client chunk_id land.",
                    "Open",
                ],
                [
                    "R-05 Dates lose section provenance or confuse explicit vs relative dates on real uploads.",
                    "Medium x High",
                    "Explicit date confirmed once; Week 8 undated (422); legacy deadlines.origin upgrade verified (PR #57).",
                    "US06; T12",
                    "Danaya, Ratislav: verify file/page/section confirmation on hosted uploaded PDF/DOCX bytes.",
                    "Open",
                ],
                [
                    "R-06 Analytics overstate usage or diverge across SQL, API, UI and CSV exports.",
                    "Medium x High",
                    "Student 403 and #70 v2.7.0 JSON/CSV slice pass locally (19/19 checks); hosted aggregate unrun on #58.",
                    "US09; T15",
                    "Yerassyl, Gleb, Ratislav: verify stage parity on one approved Almaty window/cohort; keep missing values null.",
                    "Open",
                ],
                [
                    "R-07 Missing deployment manifest, rollback proof or defense-laptop check disrupts exam.",
                    "Medium x Critical",
                    "R14-03 open: no signed target/rollback; F20-ACCESS-01 offline MP4 check unrun on defense hardware.",
                    "US02, US09, US12; T16",
                    "Yerassyl + team: retain HOLD; test backup MP4 and examiner link access directly on defense device.",
                    "Open",
                ],
                [
                    "R-08 File 02/07 mismatch persists if US07 reconciliation remains unsigned.",
                    "Medium x Medium",
                    "#72 defines US07 as personal-data control (planned T13), not chat; Danaya confirmation pending.",
                    "US07; T13",
                    "Danaya, Gleb: confirm US07 mapping in File 02 before freezing final cross-references.",
                    "Open",
                ],
                [
                    "R-09 Provider billing/receipt uncertainty or exhausted quota causes surprise spend.",
                    "Medium x High",
                    "#43 flagged quota exhaustion and missing billing records; actual spend remains unknown.",
                    "US05, US09; T11, T15",
                    "Gleb, Yerassyl: keep paid provider disabled until hard cap, receipts and $0 policy sign-off exist.",
                    "Open",
                ],
            ],
            [37 * mm, 21 * mm, 37 * mm, 20 * mm, 48 * mm, 13 * mm],
            pad_v=3.8,
        ),
        PageBreak(),
        H2("Issue log and incident response"),
        P(
            "Concrete problems and unexpected situations encountered during delivery, their impact, "
            "and how the team actually handled each one:"
        ),
        T(
            [
                ["ID", "Problem / unexpected situation", "Impact", "How the team handled it", "Owner / state"],
                [
                    "I-01 (R14-01)",
                    "Hosted persistence (#52) and edge downloads (#75) were incomplete when PRs #55-#58 needed qualification.",
                    "Real CRUD, private downloads and provider metering could not run on hosted URLs.",
                    "Kept F08-STORE-01 and F11-PROVIDER-01 fail-closed (HTTP 503); separated paused-lab proof (#75) from UI claims. Yerassyl merged PR #78 separately on 20 Dec.",
                    "Yerassyl, Gleb, Ratislav / Open",
                ],
                [
                    "I-02 (R14-02)",
                    "Historical PR #43 used a 10 MiB cap while the contract specified 10,000,000 bytes.",
                    "Boundary uploads between 10.00 MB and 10.48 MB behaved inconsistently across docs and code.",
                    "Standardized on 10,000,000 bytes offline in PR #69 (96f682c) and preserved the historical #43 discrepancy note; hosted Storage/TUS cleanup remains to verify.",
                    "Gleb, Yerassyl, Ratislav / Open",
                ],
                [
                    "I-03 (R14-03)",
                    "No signed rollback manifest or physical defense-laptop check of the backup MP4 yet.",
                    "Live internet failure during the 7+5 min defense could disrupt the demo.",
                    "Verified existing MP4 and File 05 ZIP checksums independently; kept F20-ACCESS-01 open until tested on the actual defense laptop without internet.",
                    "Yerassyl, Ratislav / Open",
                ],
                [
                    "I-04 (R14-04)",
                    "Combined #54/#60 frontend runs were local only; both clients still omit chunk_id on source requests.",
                    "Clicking a non-first syllabus citation in the UI can fall back to the first section or mismatch.",
                    "Fixed backend lookup in PR #57 (CI 50606708016) and posted exact line handoffs on FINAL-10 (line 65) and FINAL-12 (chatClient.js:79-81).",
                    "Danaya, Ratislav, Yerassyl / Open",
                ],
                [
                    "I-05",
                    "PR #55 workflow rename conflict silently skipped CI on 9df9119; PR #56 collided with #74 on /api/v2/session.",
                    "No CI visibility on #55 and a 404-vs-401 contract mismatch on #56.",
                    "Resolved rename conflict in 364cfb3 (kept pull-request.yml + PostgreSQL checks) and preserved #74 session_router as single owner. #56/#57/#58 CI green; #55 364cfb3 pending.",
                    "Ratislav / Pending #55 CI",
                ],
                [
                    "I-06",
                    "Doc conflict on US07 wording (#72 vs older summary) and missing actual human-hour / billing logs.",
                    "Risk of mislabeling user stories or fabricating effort/spend data in exam files.",
                    "Marked US07 pending Danaya sign-off; kept actual_minutes and Groq spend explicitly unknown rather than inventing estimates.",
                    "Danaya, Gleb, Team / Open",
                ],
                [
                    "I-07",
                    "Two npm ci dependency advisories and one Starlette TestClient deprecation warning on Python 3.12.",
                    "Potential future dependency breakage during upgrades.",
                    "Tracked separately from functional test passes so maintenance upgrades can be scheduled and retested on the same PR head.",
                    "Team / Open debt",
                ],
            ],
            [17 * mm, 41 * mm, 30 * mm, 62 * mm, 26 * mm],
            pad_v=3.8,
        ),
        H2("Technical debt list"),
        T(
            [
                ["Debt item", "Reason it exists", "Priority", "Trigger to resolve"],
                [
                    "Replace SQLite fixture store (F08-STORE-01)",
                    "Enables safe offline API testing without exposing live Supabase credentials.",
                    "High",
                    "Before hosted workspace launch; prove persistence across two independent sessions.",
                ],
                [
                    "Transactional AI quota ledger (F11-PROVIDER-01)",
                    "Prevents duplicate or unbounded Groq spend on retries and ambiguous timeouts.",
                    "High",
                    "Before live AI enablement; reserve capacity before outbound calls (G09).",
                ],
                [
                    "npm ci advisories and Starlette TestClient warning",
                    "Observed during dependency install and Python 3.12 pytest runs.",
                    "Medium",
                    "Scheduled maintenance PR after exam freeze; rerun full CI on same head.",
                ],
                [
                    "Python 3.10+ PEP 604 type-union floor",
                    "FastAPI v2 routes use X | None unions incompatible with macOS default Python 3.9.6.",
                    "Low",
                    "Documented Python 3.12 runtime in CI workflow and .python-version.",
                ],
            ],
            [45 * mm, 50 * mm, 16 * mm, 65 * mm],
            pad_v=3.8,
        ),
        PageBreak(),
        H2("Change management log"),
        P(
            "Requirement, limit and workflow adjustments were controlled through pull requests, "
            "targeted review checklists and dated updates. No unreviewed scope change lifted the "
            "public HOLD decision."
        ),
        T(
            [
                ["Date", "Change / decision", "Origin / driver", "Approval and status"],
                [
                    "30 Nov 2026",
                    "Placed public release on HOLD after fixture-only qualification (142 backend + 85 UI tests).",
                    "No authorized hosted database, OAuth or rollback manifest.",
                    "Recorded in PR #58 (fdb250e); remains active.",
                ],
                [
                    "16-18 Dec",
                    "Aligned upload cap to 10,000,000 B (#69), data contract to DATA_OPS_V2 v2.7.0 (#70) and canonical risk IDs RSK-V2-01..08 (#72).",
                    "Peer review caught cap drift, outdated analytics contract and duplicate risk IDs.",
                    "#69 and #70 merged on main (5b96728); #72 draft docs.",
                ],
                [
                    "18 Dec",
                    "Kept Preview Google OAuth (#74) owner-only and classified #75 Edge Function as paused-lab direct proof only.",
                    "Avoid exposing unverified student routes or overstating lab checks.",
                    "#74 merged to main; #75 draft pending hosted review.",
                ],
                [
                    "19 Dec",
                    "Fixed #55 workflow rename (pull-request.yml), kept #74 single session_router on #56, added legacy deadlines.origin upgrade (#57), quoted T16 (#58).",
                    "19 Dec targeted review checklists on PRs #55-#58.",
                    "PR #56/#57/#58 exact-head CI green; #55 364cfb3 run pending.",
                ],
                [
                    "20 Dec",
                    "Documented upstream PR #78 merge on main (063c9e3, CI 50589183206) separately without rescoring FINAL-14.",
                    "Preserve honest per-commit traceability during exam packaging.",
                    "Recorded here; unified re-run required before lifting HOLD.",
                ],
            ],
            [20 * mm, 66 * mm, 46 * mm, 44 * mm],
            pad_v=3.8,
        ),
        H2("Monitoring and escalation rules"),
        T(
            [
                ["Trigger / event", "Immediate action", "Decision owner"],
                [
                    "Cross-owner data exposure or missing RLS denial",
                    "Stop affected API/grant immediately, capture redacted log and retest two-account suite before re-enabling.",
                    "Gleb + Yerassyl",
                ],
                [
                    "Consent bypass after notice version update",
                    "Block personal routes (fail-closed) until stale/declined states enforce re-consent.",
                    "Ratislav + Yerassyl",
                ],
                [
                    "Source excerpt leaked after course/doc deletion",
                    "Revoke signed links, inspect Storage cleanup job and block late-retry recreation.",
                    "Gleb + Ratislav",
                ],
                [
                    "Unmetered AI call, 429 burst or target mismatch",
                    "Keep real provider selector off (503) and hold public mode until exact quota ledger/manifest matches.",
                    "Ratislav + Yerassyl",
                ],
            ],
            [56 * mm, 88 * mm, 32 * mm],
            pad_v=3.8,
        ),
        Spacer(1, 4),
        P(
            "<b>Review cadence:</b> Re-check this register when PR #55 (364cfb3) runs CI, Danaya "
            "updates #54/#60 or signs off US07, draft #75 moves beyond lab proof, or the team "
            "selects one unified commit from PR #78 for hosted qualification."
        ),
        H2("Slide-ready summary"),
        P(
            "<b>Slide title:</b> Manage risk openly; close privacy, storage and cost gates before launch."
        ),
        P(
            "<b>On-slide claim:</b> Nine active risks and seven tracked incidents are documented "
            "with named owners, fail-closed mitigations and a full change log. Public launch stays "
            "gated until hosted checks pass."
        ),
        P(
            "<b>Speaker notes:</b> Show how the team handled real surprises rather than hiding "
            "them: keeping the database and AI routes fail-closed at 503 when credentials or quota "
            "ledgers were missing, reconciling the 10 MiB vs 10,000,000-byte upload cap offline, "
            "resolving the PR #55 CI rename conflict and keeping US07 wording open until Danaya "
            "confirms it."
        ),
        P(
            "<b>AI disclosure:</b> Prepared with AI assistance (Codex on 30 Nov; Antigravity on "
            "16-20 Dec) for formatting, cross-reference checks and PDF generation. Risk ratings "
            "follow approved Task Index / #72 baselines; actual human hours and Groq spend remain "
            "unknown. Independent reviewer acceptance remains pending."
        ),
        H2("Sources"),
        B(
            f"FINAL-14 logs: {link('ISSUE_LOG.md', f'{REPO}/blob/codex/final-14-release-qa/docs/final-exam/risk/ISSUE_LOG.md')} "
            f"and {link('TECHNICAL_DEBT_LIST.md', f'{REPO}/blob/codex/final-14-release-qa/docs/final-exam/risk/TECHNICAL_DEBT_LIST.md')}."
        ),
        B(
            f"FINAL-15 canonical baseline: {link('RISK_REGISTER.md (PR #72)', f'{REPO}/blob/feature/FINAL-15-deliver-docs/docs/final-exam/risk/RISK_REGISTER.md')} "
            f"and {link('CHANGE_REGISTER.md', f'{REPO}/blob/feature/FINAL-15-deliver-docs/docs/final-exam/risk/CHANGE_REGISTER.md')}."
        ),
        B(
            f"Companion QA files: {link('06-testing-report.pdf', f'{REPO}/blob/codex/final-14-release-qa/docs/final-exam/submission/06-testing-report.pdf')} "
            f"and {link('build_reports.py', f'{REPO}/blob/codex/final-14-release-qa/docs/final-exam/submission/sources/build_reports.py')} "
            f"({code('invariant=1')}, double-run SHA-256 verified)."
        ),
        B(
            f"Verified Actions runs: {link('#56: 50606724533', f'{REPO}/actions/runs/50606724533')} · "
            f"{link('#57: 50606708016', f'{REPO}/actions/runs/50606708016')} · "
            f"{link('#58: 50506177489', f'{REPO}/actions/runs/50506177489')} · "
            f"{link('main #78: 50589183206', f'{REPO}/actions/runs/50589183206')}."
        ),
    ]
    Final14PDF(
        OUT / "07-risk-and-issue-register.pdf",
        "SmartCampus Risk and Issue Register",
    ).build(story)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    build_06()
    build_07()
    print("Built 06-testing-report.pdf and 07-risk-and-issue-register.pdf")


if __name__ == "__main__":
    main()
