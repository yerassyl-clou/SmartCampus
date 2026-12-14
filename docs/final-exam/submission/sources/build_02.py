"""Rebuild from repository root: python3 docs/final-exam/submission/sources/build_02.py

Requires ReportLab. Verified byte-identical with Python 3.12.1 and ReportLab 5.1.3;
the PDF is written next to the sources directory. Draft requires owner review.
"""
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor, white
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
output_path = str(Path(__file__).resolve().parent.parent / '02-product-backlog-and-user-stories.pdf')
pdf_canvas = canvas.Canvas(output_path, pagesize=A4, invariant=1)
page_width, page_height = A4
navy = HexColor('#174b7c')
dark = HexColor('#172332')
muted = HexColor('#526377')
pale = HexColor('#edf3f8')

def text(x, y, s, size=9, bold=False, color=dark):
    pdf_canvas.setFillColor(color)
    pdf_canvas.setFont('Helvetica-Bold' if bold else 'Helvetica', size)
    pdf_canvas.drawString(x, y, s)

def para(x, y, s, w=505, size=9, leading=13):
    for l in simpleSplit(s, 'Helvetica', size, w):
        text(x, y, l, size)
        y -= leading
    return y

def link(x, y, label, url):
    text(x, y, label, 8, color=navy)
    pdf_canvas.linkURL(url, (x, y - 2, x + stringWidth(label, 'Helvetica', 8), y + 9), relative=0)

def header(n, subtitle):
    pdf_canvas.setFillColor(navy)
    pdf_canvas.rect(0, page_height - 82, page_width, 82, fill=1, stroke=0)
    text(42, page_height - 38, 'SmartCampus product backlog', 19, True, white)
    text(42, page_height - 60, subtitle, 9, color=white)

def footer(n):
    pdf_canvas.setStrokeColor(HexColor('#cbd6e0'))
    pdf_canvas.line(42, 35, page_width - 42, 35)
    text(42, 22, 'DRAFT FOR REVIEW  |  14 Dec 2026  |  Danaya  |  exam deadline 20 Dec', 8, color=muted)
    text(page_width - 54, 22, str(n), 8, color=muted)

def story(y, id, title, priority, owners, story, ac, cases, evidence):
    pdf_canvas.setFillColor(pale)
    pdf_canvas.roundRect(42, y - 22, 511, 24, 4, fill=1, stroke=0)
    text(50, y - 15, id + '  ' + title, 10, True)
    text(420, y - 15, priority + '  |  ' + owners, 8, True, navy)
    y -= 38
    y = para(50, y, 'Story: ' + story, 495, 9, 12) - 3
    y = para(50, y, 'Acceptance: ' + ac, 495, 9, 12) - 3
    y = para(50, y, 'Cases: ' + cases + '  Evidence / limit: ' + evidence, 495, 8.5, 12) - 15
    return y
base = 'https://github.com/yerassyl-clou/SmartCampus/'
header(1, 'Priority, scope and the first three core stories')
y = page_height - 106
y = para(42, y, "Accepted V2 roster: 12 stories - 9 Must, 1 Should, 1 Could and 1 Won't this cycle. Must covers the safe core journey and accountable operation; lower priorities protect that journey from scope expansion.", 510, 9, 13) - 5
y = para(42, y, 'Review draft; owner approval is pending. Story class and T-case mapping follow the accepted playbook at main 6c328b2. D = Danaya, R = Ratislav, G = Gleb, Y = Yerassyl. Case outcomes and evidence are pinned on page 5.', 510, 9, 13) - 10
y = story(y, 'V2-US01', 'Explore as guest', 'Must', 'D/R', 'As a prospective student, I want a synthetic guest tour so I can assess the workspace before registering.', 'Open labeled synthetic course, syllabus, deadlines and demo chat; show registration CTA if enabled. No real-state read/write/upload. Budgeted live examples fall back to labeled replay.', 'T01.', 'Accepted guest design/shell and replay in #51/#53; not real-user access.')
y = story(y, 'V2-US02', 'Join and return', 'Must', 'D/R/Y', 'As an eligible student, I want Google registration and a returning session so I can use my workspace securely.', 'Verified external provider identity can register, reload/new-tab and log out; stale, invalid or unverified credentials are denied. No manual signup approval.', 'T02/T03.', 'Integration remains blocked; #54 fixture is not hosted identity proof.')
y = story(y, 'V2-US03', 'Organize courses', 'Must', 'D/R/G', 'As a student, I want to manage my courses so my materials stay organized across visits.', 'Create, open, rename and delete owned courses up to 10; persist between sessions and deny another account access or alteration.', 'T03/T04.', 'Local course CRUD passed at 375 and 1440 px. Durable hosting is pending.')
footer(1)
pdf_canvas.showPage()
header(2, 'Core workflow  |  materials, answers and deadlines')
y = page_height - 110
y = story(y, 'V2-US04', 'Bring materials', 'Must', 'D/G/R', 'As a student, I want to add course documents so answers can refer to my own material.', 'Accept PDF/DOCX up to 10,000,000 bytes; show pending/processing/ready/error, retry and duplicates; safely handle scanned/corrupt files. Ready files persist; citations open original/stable excerpt; deletion removes files, chunks and history evidence access.', 'T05-T08.', 'Fixture coverage is partial; real ingestion/storage and isolation remain blocked.')
y = story(y, 'V2-US05', 'Ask AI with sources', 'Must', 'R/G/D', 'As a student, I want course-grounded answers with sources so I can check claims against my materials.', 'Single-course Groq chat with bounded context with exact citations and validated claims; history survives logout/login and separate threads work. EN/RU/KK; show insufficient evidence, provider errors and rate limits without invented sources.', 'T09-T11.', 'Single-section citations verified. Multi-section F11-SOURCE-01 remains open; live provider qualification is pending.')
y = story(y, 'V2-US06', 'Plan deadlines', 'Must', 'R/G/D', 'As a student, I want to manage and confirm deadlines so I can act on reliable dates.', 'Create, edit, delete and complete dates; show today, upcoming, overdue and course. Extract exact explicit dates only with provenance; confirm/reject candidates before activation; relative Week 8 remains undated.', 'T12.', 'Seeded date confirmation, relative rejection and completion passed locally. Stored-file extraction is pending.')
footer(2)
pdf_canvas.showPage()
header(3, 'Core controls and usability')
y = page_height - 110
y = story(y, 'V2-US07', 'Control data', 'Must', 'R/G/D', 'As a student, I want privacy information and account deletion so I can control my data and access.', 'View privacy notice, sign out and request/complete account deletion; isolate data and revoke access. Self-service registration requires no operator approval.', 'T13.', 'Approved primary class is data control. Gleb #43 labels US07 chat: reconcile with Gleb; do not remap silently.')
y = story(y, 'V2-US08', 'Navigate in comfort', 'Must', 'D', 'As a student, I want a responsive, localized interface so I can navigate comfortably in my language and theme.', 'Original logo/favicon; responsive keyboard paths, light/dark and EN/RU/KK switch; loading, empty, error, success and denied states; preference persists locally.', 'T14.', '#51/#53 accepted guest design/shell; this does not prove all locales or states in production.')
y = story(y, 'V2-US09', 'Observe real use', 'Must', 'Y/G/R/D', 'As a project owner, I want protected aggregate usage so I can evaluate meaningful use without exposing individual content.', 'Filters, dates and definitions; separate real accounts/meaningful use from test and guest; clean CSV/cache and quotas; instructor sees sanitized, permissioned counts only.', 'T15/T16.', 'Production user metrics and permissioned dashboard proof remain pending.')
footer(3)
pdf_canvas.showPage()
header(4, 'Optional scope, evidence and open risks')
y = page_height - 110
y = story(y, 'V2-US10', 'Find across courses', 'Should', 'G/R', 'As a student, I want to search my owned courses together so I can find relevant material faster.', 'If staged, query only owned collections with the same access controls and limits; no cross-account results. Single-course search remains core.', 'No T case assigned in accepted roster; optional stage.', 'Not established by core fixture evidence.')
y = story(y, 'V2-US11', 'General answers and feedback', 'Could', 'R/D', 'As a student, I want a low-cost feedback route so I can report issues with the experience.', 'No general ungrounded mode in base. Use structured rating if inexpensive or an approved channel; any later general mode must be labeled and show no citation.', 'No T case assigned; optional.', 'Channel and later mode are not assumed delivered.')
y = story(y, 'V2-US12', 'Integrations and follow-up', "Won't", 'Deferred', 'As a student, I may later want external integrations and follow-up so the workspace connects to other tools.', 'Teams/Graph, partnership, calendar, notifications, OCR, paid API, complex admin, mobile, PWA and post-exam support are deferred; Teams needs separate permission.', 'No T case assigned; outside this cycle.', 'Roadmap only, not an active commitment.')
y = para(42, y, 'On 14 December the earlier local build passed 25 service tests and 104 Playwright cases. The owner later reported 110 Playwright cases on a revised build. These runs are separate from the pinned casebook. A separate normal-route run used #57 with synthetic sessions, temporary storage and seeded text. Earlier local TUS checks passed at 375/1440 px. Hosted readiness remains demo_only. Backend blockers #43/#55/#56/#57 and release HOLD #63 remain. Gleb #43 backlog inputs are incomplete; US07 conflicts with its draft mapping and awaits owner reconciliation.', 510, 8.3, 11) - 3
y = para(42, y, 'File 07 cross-references from #43 90d4124: Hosted credentials unavailable; Quota exhaustion; Cross-owner data access; No provider receipt (all open). Owner approval of these risk references is pending. Open issues: R14-01 through R14-04 in #58 fdb250e. Actual user metrics remain unavailable. AI assistance: Codex drafted and formatted this report from cited sources; Danaya must review and approve it.', 510, 8.3, 11) - 5
link(42, y, 'Accepted playbook', base + 'blob/6c328b24f77e54f4e4efc0d520d1ce973510ac78/docs/final-exam/AGENT_PLAYBOOK.md')
link(145, y, 'Gleb #43', base + 'pull/43')
link(205, y, '#51', base + 'pull/51')
link(232, y, '#53', base + 'pull/53')
link(259, y, '#54', base + 'pull/54')
link(286, y, '#55', base + 'pull/55')
link(313, y, '#56', base + 'pull/56')
link(340, y, '#57', base + 'pull/57')
link(367, y, '#63 HOLD', base + 'pull/63')
y -= 14
link(42, y, '94/94 test-input commit', base + 'commit/606ae52a674b57a4c387bd9baf92a902156ae439')
link(185, y, 'Historical issue log', base + 'blob/6c328b24f77e54f4e4efc0d520d1ce973510ac78/docs/sis1011/ISSUE_LOG.md')
link(305, y, 'Historical technical debt', base + 'blob/6c328b24f77e54f4e4efc0d520d1ce973510ac78/docs/sis1011/TECHNICAL_DEBT_LIST.md')
y -= 14
link(42, y, 'FINAL-10 course UI QA', base + 'blob/225f4d09098cc8a022e582d6ebc1a3e0b15fe142/docs/final-exam/quality/COURSE_UI_QA.md')
link(180, y, '104 and 110 case runs in PR 60', base + 'blob/a876b06a443270787c68f7a23c831897ecc8f493/docs/final-exam/quality/UX_INTEGRATION_QA.md')
link(350, y, 'Technical debt (#58)', base + 'blob/fdb250eddc958aa2911a12a9c5cc89cbcb731b33/docs/final-exam/risk/TECHNICAL_DEBT_LIST.md')
footer(4)
pdf_canvas.showPage()
header(5, 'Pinned observed test casebook | outcomes and evidence')
y = page_height - 106
y = para(42, y, 'Pinned casebook: docs/final-exam/quality/cases.csv at #58 fdb250eddc958aa2911a12a9c5cc89cbcb731b33. Tested revision: a24ea7cb8d0c234468a0858047fb29c52f15a385. These are local synthetic observations, not hosted acceptance. PASS, PARTIAL and BLOCKED retain the casebook classifications. Single-section source behavior is verified; multi-section F11-SOURCE-01 remains open.', 510, 8.2, 11) - 28
rows = [
('T01 / US01', 'PASS', 'Labeled guest course, deadline and citation replay in three locales; sign-in held.', 'v2-shell.spec.js'),
('T02 / US02', 'BLOCKED', 'Held auth and cancellation UX exercised; external registration approval absent.', 'v2-shell.spec.js'),
('T03 / US02, US03', 'PARTIAL', 'Two synthetic identities separated; direct cloud API/RLS/Storage unqualified.', 'test_v2_workspace.py'),
('T04 / US03', 'PARTIAL', 'Fixture create, rename and delete tested; production persistence unavailable.', 'test_v2_workspace.py'),
('T05 / US04', 'BLOCKED', 'No accepted private upload or hosted parser at this revision.', 'PR #43 and #52'),
('T06 / US04', 'BLOCKED', 'Parser/lease implementation remains on a separate unaccepted branch.', 'PR #43'),
('T07 / US04', 'BLOCKED', 'Storage reservation, cleanup and quota RPC integration pending.', 'PR #43'),
('T08 / US04', 'PARTIAL', 'Fixture course removal cascades manual deadlines; cloud file cleanup unverified.', 'test_v2_workspace.py'),
('T09 / US05', 'PARTIAL', 'Single-section exact excerpts verified; multi-section F11-SOURCE-01 remains open; live provider/retrieval held.', 'test_v2_chat.py'),
('T10 / US05', 'PARTIAL', 'Readback/retry persisted scoped Q/A; hosted logout/login unverified.', 'test_v2_chat.py'),
('T11 / US05', 'PARTIAL', 'Single invocation on replay and uncertain timeout; distributed quotas held.', 'test_v2_chat.py'),
('T12 / US06', 'PARTIAL', 'Explicit date confirmed; Week 8 undated; manual deadline CRUD verified.', 'test_v2_dates.py'),
('T13 / US07', 'BLOCKED', 'No accepted account deletion or remote file cleanup adapter.', 'PR #43'),
('T14 / US08', 'PARTIAL', 'Desktop/mobile locale/theme, keyboard citation and drawer checked.', 'v2-shell.spec.js'),
('T15 / US09', 'PARTIAL', 'Unsigned private paths and student admin denied; SQL/CSV reconciliation pending.', 'test_v2_admin.py'),
('T16 / US09', 'BLOCKED', 'No signed release manifest or rollback for this revision.', 'FINAL-13 / FINAL-17'),
]
for case, state, observed, evidence in rows:
    pdf_canvas.setFillColor(pale)
    pdf_canvas.roundRect(42, y - 4, 511, 33, 3, fill=1, stroke=0)
    text(48, y + 17, case, 7.6, True)
    text(150, y + 17, state, 7.6, True, navy)
    text(222, y + 17, evidence, 7.1, False, muted)
    para(48, y + 5, observed, 495, 7.2, 9)
    y -= 37
link(42, 76, 'Observed cases T01-T16', base + 'blob/fdb250eddc958aa2911a12a9c5cc89cbcb731b33/docs/final-exam/quality/cases.csv')
link(185, 76, 'Risk register (draft)', base + 'blob/90d412440b31710298aa1e2bb22361007c4825cb/docs/final-exam/risk/RISK_REGISTER.md')
link(305, 76, 'Issues R14-01 to R14-04', base + 'blob/fdb250eddc958aa2911a12a9c5cc89cbcb731b33/docs/final-exam/risk/ISSUE_LOG.md')
text(42, 54, 'UNVERIFIED: US10-US12 have no assigned case. The casebook provides no hosted qualification.', 8, color=muted)
footer(5)
pdf_canvas.save()
