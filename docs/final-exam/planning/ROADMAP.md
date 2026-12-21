# SmartCampus Student Workspace: Product Roadmap

**Document 03 · Owner: Gleb · Evidence cut: 18 December 2026, Asia/Almaty**
**Status: Owner submission · independent review and acceptance pending**

## Vision and planning rules

Deliver a bounded course workspace that lets a student organize authorized
course material, ask evidence-backed questions, inspect the source and manage
sourced deadlines. The academic prototype prioritizes privacy, source
traceability and a safe synthetic fallback over integrations or broad launch.

Dates below are the approved historical baseline in Asia/Almaty. They are
not evidence that an event occurred. Status is based on dated repository
artifacts available on 18 December 2026. A missing receipt is marked
unknown/pending, never inferred as a pass. No actual capacity or owner-hours
are claimed; confirmed capacity is unknown.

**Owner update, 21 December 2026:** the owner reports that the academic
prototype has launched. No deployment URL, release ID or live-use evidence
was supplied with this update; the report therefore does not establish a
public production or personal-workspace release. Historical stage statuses
below remain dated to the 18 December evidence cut.

## Dated stage plan and evidence

| Stage / baseline window | Goal and priority | Accountable owner(s) | Dependency | Evidence and status at 18 Dec 2026 | Gate / delay action |
|---|---|---|---|---|---|
| 1. Baseline and reversible contracts · V2 baseline 24 Nov; FINAL-01 — baseline/contracts due 25 Nov 10:00; FINAL-05 — environment/release gate verified configuration due 26 Nov 15:00 | Freeze V2 scope, source register, ownership and permission boundaries before implementation. Must: stories and contract clarity. | Yerassyl (coordinator); Gleb (business/finance) | Approved V2 contract and accessible source register | V2 contract is mirrored in `AGENT_PLAYBOOK.md`; baseline/source pins recorded. Independent access to private originals remains limited. **Documented; some source access pending.** | Do not infer access or approval from a pointer. Use pinned public sources and mark private evidence unavailable. |
| 2. Schema and ownership · FINAL-03 — schema/ownership due 26 Nov 10:15; review 10:30-10:55; FINAL-05 — environment/release gate hosted configuration due 26 Nov 15:00 | Enforce owner-scoped records, consent and bounded quotas. Must: US03, US06, US07; supporting US02. | Gleb, with Ratislav API integration | FINAL-03 — schema/ownership contract; FINAL-05 — environment/release gate for hosted checks | FINAL-03 — schema/ownership records local/disposable PostgreSQL evidence; hosted apply and consumer exact-head acceptance are not established by that evidence. **Local evidence available; hosted acceptance pending.** | Keep hosted writes closed; retain isolated fixtures and require exact revision/CI plus authorization. |
| 3. Private upload and ingestion · FINAL-07 — upload/ingestion due 27 Nov 12:00; review 12:30-12:55; acceptance target 13:45 | Accept bounded PDF/DOCX uploads, safe processing states, provenance and deletion. Must: US04; enables US05/US06. | Gleb | Accepted schema, private Storage policy, FINAL-05 — environment/release gate authorization | FINAL-07 — upload/ingestion records parser and disposable DB tests; tested implementation `3cd3edde...` and PR #69 are documented. Hosted Storage, real TUS transfer/resume and production cleanup are unverified. **Local evidence; hosted gate open.** | Do not enable live upload. Use synthetic fixtures; block on FINAL-05 — environment/release gate and exact consumer review. |
| 4. Retrieval, quotas and cleanup · FINAL-09 — retrieval/quotas due 28 Nov 11:30; review 12:00-12:25; acceptance target 13:00 | Keep answers in one course, cite exact sources, bound usage and delete safely. Must: US05, US06; Should US10 remains optional. | Ratislav (API/LLM); Gleb (data/quotas); Danaya (UX) | FINAL-03 — schema/ownership / FINAL-07 — upload/ingestion contracts; provider limits and authorized environment | Current repository evidence does not establish a current integrated, hosted release or live quota snapshot. **Integrated outcome / acceptance unknown; hosted gate open.** | Keep chat and uploads off in live mode; use permitted authored synthetic replay. Do not relax ownership or quota checks to meet a date. |
| 5. UI integration and smoke proof · FINAL-12 — chat/UI integration due 29 Nov 10:15; FINAL-13 — cloud candidate/rollback due 13:30; FINAL-14 — candidate qualification/risks due 18:00; FINAL-17 — release mode due 30 Nov 12:15 with review/rework through 13:20 | Deliver an accessible course flow and verify selected release profile. Must: US01, US08; other Must cases remain release-blocking. | Danaya (UI); Ratislav (API); Yerassyl (release) | Accepted design/API/schema and FINAL-05 — environment/release gate decision | FINAL-06 — local UI shell checks records local Chromium checks using the FINAL-02 — trilingual workspace design. They do not prove integrated runtime, live OAuth, hosted UI or student behavior. **Design evidence available; product smoke / hosted result unknown.** | The owner reports the academic prototype launched on 21 Dec; do not infer a public synthetic or personal-workspace release without its own authorization and checks. |
| 6. Pilot observation and actuals · FINAL-18 — pilot metrics due 2 Dec 10:30; FINAL-19 — actuals/finance due 11:45; planned observation cutoff 10:00 | If authorized, observe 10 exploratory / 20 target / 30 stretch participants and record privacy-safe outcomes. No recruitment without release approval. | Yerassyl (release/authorization); Danaya (pilot UX); Gleb (actuals); all owners support | Authorized workspace release, consent/privacy, quotas, instrumented events | FINAL-18 — pilot metrics dated 14 Dec says there was no authorized release ID, observation window or verified live snapshot; metrics and pilot target are unavailable. **Not evidenced; do not report zero or success.** | The reported prototype launch does not authorize recruitment or personal-workspace use. Without those approvals, report only synthetic/demo observations separately. |
| 7. Evidence close and portfolio freeze · FINAL-19 — actuals/finance on 2 Dec: review 12:00-12:20, rework 12:20-12:45; FINAL-21 — portfolio integration due 16:30, review through 17:00, acceptance target 18:30 | Reconcile actuals, freeze accepted sources and prepare reviewable submission artifacts. | Gleb (finance and 01/03); Yerassyl (final package); each owner for own artifact | Accepted source pins, exact test evidence, reviewer decisions, actuals from FINAL-19 — actuals/finance | The historical freeze targets elapsed; actual freeze/submission evidence is not present. Live results and independent portfolio acceptance are still unverified. **Not verified.** | Submit a scoped review package now; retain unknowns and late status. Do not backdate acceptance or claim the portfolio was frozen. |
| 8. FINAL-15 — owner packet · 18 Dec 2026 | Supply 01/03 PDFs and editable sources, normalized forecast, 12-story traceability and recipient handoffs. | Gleb | This repository state; source contract and verified SRC-03 historical finance | PR #72 contains the English artifacts. SRC-03 monthly projections reconcile to $2,040 with projected break-even in M10. Independent review and recipient receipts remain pending. **Not accepted.** | Request scoped independent review on the exact PR head. Record the recipient/reviewer decisions before completion; do not treat projections as actuals. |
| 9. After exam | Consider maintenance, OCR, Teams/Graph or broader deployment only if separately authorized and resourced. | No owner or date committed | Post-exam sponsor, consent/legal review, operator capacity, provider and cost approval | No post-exam service commitment or approved dates are evidenced. **Deferred / unplanned.** | No automatic continuation. Create a separately reviewed scope and resource decision first. |

## Current submission overlay (not a change to the historical baseline)

The following are current coordination targets, added on top of the November
delivery baseline. They are not historical completion dates or an official
exam cutoff:

| Date (Asia/Almaty) | Goal / owner | Dependency and evidence | Gate / fallback |
|---|---|---|---|
| 19 Dec 2026 · internal packaging target (no hour specified) | Assemble the reviewed ten-file package; each file owner supplies their own English artifact. Gleb supplies FINAL-15 — owner packet files 01/03 and sources; Yerassyl coordinates the package. | Exact PR heads, file checksums, independent review dispositions, source pointers and recipient receipts. Completion is not yet evidenced. | If any owner artifact or receipt is missing, record the gap and do not label the full package accepted. |
| 20 Dec 2026 · individual Teams submission day (official hour not confirmed) | Each of the four students submits the same ten separate English files individually. | Coordinator to confirm the official upload cutoff and Teams location. No submission receipt is available in this evidence cut. | Do not invent a cutoff time. Confirm with the coordinator; retain a local verified copy and upload receipt per person. |

## Priorities and story-to-stage coverage

The V2 priorities are **9 Must, 1 Should, 1 Could and 1 Won't this cycle**.
Criteria and planned test IDs are in the [USER_STORIES.md — V2 stories, priorities and planned tests](https://github.com/yerassyl-clou/SmartCampus/blob/feature/FINAL-15-deliver-docs/docs/final-exam/requirements/USER_STORIES.md). A named test means a test is
planned/contracted, not that it passed in a release.

| ID | Priority | Roadmap placement | Delivery boundary |
|---|---|---|---|
| US01 | Must | Stage 5; synthetic guest fallback | Guest can only see labeled synthetic content; no personal writes |
| US02 | Must | Stage 2 / release gate | External Google sign-in and session return require authorized provider/runtime checks |
| US03 | Must | Stage 2 | Owned course CRUD and isolation; cap 10 |
| US04 | Must | Stage 3 | Private PDF/DOCX flow, limits, statuses, source and deletion |
| US05 | Must | Stage 4 | Course-scoped answer, exact citation, history, safe errors and quotas |
| US06 | Must | Stages 2-4 | Sourced deadlines; extracted dates require user confirmation |
| US07 | Must | Stage 2 / release gate | Privacy notice, sign-out, deletion and access revocation |
| US08 | Must | Stage 5 | Accessible responsive EN/RU/KK UI, themes and complete states |
| US09 | Must | Stages 6-7, only after authorized real release | Protected real-use aggregates; guests/tests excluded; live result currently unavailable |
| US10 | Should | Later optional increment | Cross-course search only if same-owner controls and capacity permit |
| US11 | Could | Later optional increment | Feedback/general answers are not base mode; never fabricate citations |
| US12 | Won't this cycle | Post-exam option only | Teams/Graph, OCR, partnership and other integrations are not promised |

## Capacity, dependencies and change control

The native project estimate of 5-8 remaining owner hours (including review
and rework) was recorded with capacity explicitly unconfirmed. It is not
actual effort, remaining effort verified on this branch, or a timesheet.
Actual owner minutes are left unknown in the activity and contribution
records. The current review must verify capacity before assigning further
work.

Critical dependency chain: approved scope and permissioned sources ->
schema/ownership -> private ingestion -> grounded retrieval and quota
controls -> integrated UI -> release authorization -> observations ->
evidence freeze. The synthetic guest/demo route is a bounded fallback, not
evidence that the private workspace or pilot ran.

**Freeze entry criteria:** exact source/code revisions pinned; all Must
acceptance cases have an observed result or explicit blocked/unknown state;
no unresolved privacy or ownership failure; scenario arithmetic reconciled;
PDFs render and open; owners provide exact checksums; independent reviewer
and consumers can access the referenced artifacts.

**Release criteria:** FINAL-05 — environment/release gate authorization and exact environment verified;
applicable T01-T16 checks completed on the candidate; no failed Must or
cross-owner access defect; quotas and billing status observed; release mode
is explicit; operator rollback/hold plan is available. If any gate is
missing, do not enable personal-workspace access or recruitment; use only a
separately verified synthetic fallback while the required checks are completed.

No automatic scope changes are approved here. Use the existing change
register for proposed/approved decisions; Teams and OCR remain out of cycle.

## Slide-ready summary

**Slide title:** Build in evidence-gated stages; release only on proof.

**On-slide:** Scope baseline -> owner-scoped data -> private ingestion ->
grounded retrieval -> UI -> authorized observations -> evidence freeze.
Current state: the owner reports the academic prototype launched on
21 December; hosted production release and live pilot are not verified.

**Speaker notes:** The November dates are the historical baseline, not
completion claims. FINAL-07 — upload/ingestion documents local evidence but no hosted
Storage/TUS acceptance. FINAL-18 — pilot metrics reports no authorized workspace release or
live metrics as of 14 December. The later owner-reported prototype launch does
not itself establish a hosted/personal-workspace release; verify current
authorization and exact proof before real-user use. US12 is
deferred. No actual capacity or post-exam support commitment is asserted.

**AI disclosure:** Prepared with AI assistance for source synthesis,
crosswalk drafting and PDF formatting. Owners and the independent reviewer
must verify the exact revision, dates and acceptance states.

## Sources

- [AGENT_PLAYBOOK.md — approved V2 scope, team roles, dates, gates, quotas and story acceptance](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/AGENT_PLAYBOOK.md).
- [ARTIFACT_SCHEMAS.md — delivery schemas](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/ARTIFACT_SCHEMAS.md) and [RUBRIC_MATRIX.md — rubric matrix](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/RUBRIC_MATRIX.md).
- [TASK_INDEX.md — exact native task delivery/review windows](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/TASK_INDEX.md); all source dates use Asia/Almaty.
- [USER_STORIES.md — V2 user stories, priorities and planned tests](https://github.com/yerassyl-clou/SmartCampus/blob/feature/FINAL-15-deliver-docs/docs/final-exam/requirements/USER_STORIES.md).
- **FINAL-01 — baseline and contracts:** [task record](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/tasks/FINAL-01.md).
- **FINAL-02 — design input:** [task record](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/tasks/FINAL-02.md), [design handoff](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/handoffs/FINAL-02.md) and [evidence index](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/evidence/FINAL-02/captures.json).
- **FINAL-03 — schema and ownership:** [task record](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/tasks/FINAL-03.md), [handoff](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/handoffs/FINAL-03.md) and [schema QA report](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/quality/SCHEMA_QA.md).
- **FINAL-05 — environment and release gate:** [official task page](https://app.clickup.com/t/z8q7hby8dm).
- **FINAL-06 — local UI shell checks:** [task record](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/tasks/FINAL-06.md), [handoff](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/handoffs/FINAL-06.md) and [UI shell QA report](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/quality/UX_SHELL_QA.md).
- **FINAL-07 — ingestion verification:** [task record](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/tasks/FINAL-07.md), [handoff](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/handoffs/FINAL-07.md) and [ingestion QA report](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/quality/INGESTION_QA.md).
- **FINAL-09 — retrieval, quotas and cleanup:** [official task page](https://app.clickup.com/t/z8q7hby8dr).
- **FINAL-12 — chat and UI integration:** [official task page](https://app.clickup.com/t/z8q7hby8dv).
- **FINAL-13 — cloud candidate and rollback:** [official task page](https://app.clickup.com/t/z8q7hby8dw).
- **FINAL-14 — candidate qualification and technical risks:** [official task page](https://app.clickup.com/t/z8q7hby8dx).
- **FINAL-15 — owner packet:** [task record](https://github.com/yerassyl-clou/SmartCampus/blob/feature/FINAL-15-deliver-docs/docs/final-exam/tasks/FINAL-15.md).
- **FINAL-17 — verified release mode:** [official task page](https://app.clickup.com/t/z8q7hby8e0).
- **FINAL-18 — pilot metrics and live status:** [task record](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/tasks/FINAL-18.md) and [handoff](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/handoffs/FINAL-18.md), dated 14 December 2026; live analytics unavailable and workspace release authorization had not been granted as of that date.
- **FINAL-19 — actual performance and finance:** [official task page](https://app.clickup.com/t/z8q7hby8e2).
- **FINAL-21 — portfolio and presentation:** [official task page](https://app.clickup.com/t/z8q7hby8e4).
- **SRC-03:** the [source register and controlled-source request route](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/SOURCE_REGISTER.md). Controlled workbook checked 18 December 2026; M1-M12 projections reconcile, with the first nonnegative cumulative figure in M10. The workbook stays outside the repository.
