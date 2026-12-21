# FINAL-15 · Business Case and Product Roadmap

**Owner:** Gleb · **Formal reviewer:** Yerassyl Babayev
**Updated:** 18 December 2026, Asia/Almaty
**Current branch:** `feature/FINAL-15-deliver-docs`
**State:** Corrected producer-side review packet; independent acceptance pending.

## Scope and outputs

Prepared English deliverables for the SmartCampus academic V2 project:

- `business/BUSINESS_CASE.md` and `submission/01-business-case.pdf`
- `planning/ROADMAP.md` and `submission/03-product-roadmap.pdf`
- `finance/FORECAST.csv` and `finance/RESOURCE_PLAN.md`
- `requirements/USER_STORIES.md` and `requirements/PRODUCT_BACKLOG.md`
- `planning/SPRINT_BACKLOG.md`, `risk/RISK_REGISTER.md`,
  `risk/CHANGE_REGISTER.md` and `handoffs/FINAL-15.md`
- `activity/FINAL-15.csv` and `contributions/FINAL-15.json`

The documentation corrects duplicate annual finance rows, restores the
canonical 12 V2 story mapping (including US02/05/07), and separates historical
projection, planning estimates, observed local evidence and unknown actuals.
No application code, live service, private workbook or user data was changed
or used.

## Historical source review and decisions (original draft)

1. Read the supplied FINAL-15 guide, local V2 contract, source register,
   rubric, evidence schemas, FINAL-03/07 QA/handoffs and FINAL-18 live
   analytics status.
2. Used the current repository evidence cut of 18 December 2026. Recorded
   the November/December schedule as historical baseline, not completed
   events.
3. Preserved historical annual arithmetic:
   28 x $200 - 12 x $160 - 28 x $30 - $800 = $2,040 projected.
   The annual contribution threshold is 16 department-months; it is not
   calendar M16. M10 remains an unverified historical claim because SRC-03's
   monthly source schedule was unavailable.
4. Replaced the duplicated M1/M2 annual rows with M1-M12 rows whose monthly
   allocation is blank/unknown, one annual base total, and two distinct
   downside totals: 12 units = -$680 and 14 units = -$340. Startup appears
   once in the annual total.
5. Used V2 quota scenario estimates only as planning assumptions; actual
   account usage, headroom, invoices and human effort remain unknown.
6. Kept all 12 approved stories and marked tests as planned unless the
   exact-mode evidence exists. No hosted acceptance, user outcome or release
   is claimed.
7. Added a dated sprint backlog using the approved Task Index dates,
   dependencies and estimates; planning values are not actual effort or
   completion evidence.
8. Replaced unapproved candidate risk notes with canonical RSK-V2-01…08,
   preserving the Task Index ratings, owners and triggers. Linked FINAL-14
   issues as related evidence only, not as replacement risk IDs.
9. Requested the permissioned SRC-03 12-Month Forecast extract or a scoped
   coordinator disposition from Yerassyl in FINAL-15 ClickUp comment
   `1100310000326425`. No source was recorded in that draft; the check below supersedes its monthly-source limitation.

## Editorial correction at the prior revision

The coordinator requested a one-time assisted correction on 18 December. This is not an independent acceptance or a claim that Gleb personally performed this edit. Reviewed parent: `bdbc380e55a3dbc3e39726ea68e5c1d49121b4f9` ([PR #72](https://github.com/yerassyl-clou/SmartCampus/pull/72)). See the [current artifact and consumer manifest](../handoffs/FINAL-15.md) for the exact PDF SHA-256, changed source blobs and build command.

- File 01 now identifies the local UX shell QA as FINAL-06, using FINAL-02 design input. No hosted result is inferred.
- File 03 now distinguishes FINAL-19's historical 2 Dec **12:00–12:20 review** and **12:20–12:45 rework** in the approved Task Index. Dates are not completion claims.
- Corrected the File 07 risk-transfer link and distinguished the historical R14-02 issue from the accepted local 10,000,000-byte ingestion cap. Hosted Storage/TUS resume and isolation remain unverified.
- Both revised PDFs were rebuilt twice identically, rendered and visually checked on all nine pages (4 + 5). All 8 + 10 HTTPS annotations match their source links; all 13 distinct pinned repository targets were read. CSV base/downside totals, blank monthly rows, 12-story priorities and eight baseline risk IDs passed. No independent reviewer/consumer decision is claimed.
- FINAL-19 baseline use was **reported for the prior forecast**, not formally accepted. The new forecast requires its own exact consumer receipt.

## Current verified SRC-03 revision

Exact parent: `c421fe4c189f7cfa2e381142b070be83730b936e`. With coordinator-authorized access, the original
SRC-03 workbook was verified on 18 December 2026. The cell map and SHA-256
in [the resource plan](../finance/RESOURCE_PLAN.md#controlled-source-and-reconciliation)
identify the checked source; the raw workbook remains out of the repository.

- The historical M0-M12 series reproduces all 12 workbook cumulative values.
  The $800 startup charge occurs once before M1. M9 cumulative -$30 and
  M10 +$490 establish M10 as the first projected break-even month.
- Annual: 28 units, $5,600 revenue, $1,920 fixed plus $840 variable costs,
  $800 startup, and +$2,040 net. The annual row rolls up the same cash flow.
- Per-month half/floor yields 12 units and -$680; a distinct annual 14-unit
  sensitivity yields -$340. These are projections only, not current actuals.
- Rebuilt the two English PDFs and checked all ten pages and 18 HTTPS
  annotations. See the [handoff](../handoffs/FINAL-15.md) for exact
  hashes, build command, evidence cut and replacement consumer artifacts.
- Source verification does not approve the PR or close recipient/exam gates.
  Actual spend, usage, labor and live metrics are not established.

## Historical producer verification at the parent revision

| Check | Expected | Observed |
|---|---|---|
| Financial base arithmetic | $5,600 revenue; $1,920 fixed; $840 variable; $800 startup once; $2,040 projected net | Recalculated and encoded once in annual row |
| Downside arithmetic | 12 units = -$680; exactly 14 = -$340 | Recalculated and encoded separately |
| Annual break-even threshold | $2,720 / $170 = 16 department-months | Shown as volume threshold, not month |
| Calendar break-even | Needs monthly source schedule and cumulative series | Not calculated; M10 left unverified |
| Story inventory | US01-US12 with 9/1/1/1 priorities | Crosswalk includes all IDs, owners and planned T-cases |
| PDF generation | PDFs generated from current Markdown sources by documented script | Rebuilt 18 Dec at 19:48:40 +05:00; 01 has 4 pages and 03 has 5; exact SHA-256 values recorded in handoff |
| Standalone PDF use | Approved source pointers are readable outside the repository; no relative repository links | Completed later in this producer record (4/5 pages and 8/10 links); not an instructor-access check |
| Sprint/risk handoff | Dated estimates, dependencies, evidence gates and canonical risks link to approved source | 21 planned task rows and all 8 canonical risks present; source dates/ratings retained; recipient confirmation pending |
| Recipient route | Danaya receives File 02 through FINAL-12; Ratislav confirms risk transfer through FINAL-14 | Correct routes recorded; no recipient receipt/acceptance is yet recorded |
| Forecast shape | Monthly rows only from a permissioned source; annual math reconciles | 12 monthly rows blank; annual $2,040 / -$680 / -$340 and one $800 startup per scenario verified |
| PDF visual check | Files open outside the source editor without broken layout | macOS Quick Look rendered both first-page previews; first page of each inspected; remaining pages validated by PDF extraction, not full-page visual review |
| Independent review / recipient receipts | Exact committed revision and consumer decision | Pending; no external reviewer or consumer decision is claimed |

The PDF checks above are producer-side checks only. They are not independent
review, acceptance of the business assumptions, or instructor-view access.

## Historical producer commands run

- `python3 docs/final-exam/submission/sources/build_documents.py` — rebuilt
  both PDFs from the editable Markdown sources.
- `python3 -m py_compile docs/final-exam/submission/sources/build_documents.py`
  — passed.
- `python3 -m json.tool docs/final-exam/contributions/FINAL-15.json` — passed.
- Final validation at `2026-12-18T19:49:24+05:00` — verified 12 monthly rows
  stay blank; base/downside calculations equal $2,040 / -$680 / -$340; startup
  appears once in each scenario; 12 stories, 21 sprint rows and 8 canonical
  risks are present; JSON is valid; Python compilation and text-file
  `git diff --check` passed.
- pypdf 5.9.0 at `2026-12-18T19:49:24+05:00` — 01: 4 pages, 8 absolute
  HTTPS links; 03: 5 pages, 10 absolute HTTPS links; required text present in
  both. No relative link annotations found.
- `qlmanage -t -s 1200 -o /tmp/final15-pdf-check ...` — rendered both
  first-page previews; they opened and were visually inspected. This was not
  a full-page independent visual review.
- `shasum -a 256` — final PDF, forecast, sprint backlog and risk-register
  hashes are listed below and in `handoffs/FINAL-15.md`.
- `git diff --check -- '*.md' '*.csv' '*.json' '*.py'` — passed. Binary PDF
  streams are excluded from this whitespace check.

## Evidence register

Evidence IDs identify owner-produced artifacts or observed process records;
they do not imply independent review or recipient acceptance. Modes and
classifications distinguish generated documents from source confirmation.

| Evidence ID | Event timestamp (Asia/Almaty) | Mode / classification / role | Command or source | Expected → observed | Exact SHA-256 / safe pointer |
|---|---|---|---|---|---|
| EV-FINAL-15-01 | 2026-12-18T19:48:40+05:00 (PDF metadata creation time); text/link validation 19:49:24+05:00 | Local build; owner submission artifact; Gleb producer | `python3 docs/final-exam/submission/sources/build_documents.py`; pypdf/Quick Look check | English business case with user need, evidence and projection limits → 4 pages, required text present, 8 absolute HTTPS links | `4866a444fbf9bf1ef22afa29f12790f87519eb3987f6daf1506f2ae02bed06b5`; `submission/01-business-case.pdf` |
| EV-FINAL-15-02 | 2026-12-18T19:48:40+05:00 (PDF metadata creation time); text/link validation 19:49:24+05:00 | Local build; owner submission artifact; Gleb producer | Same build; pypdf link/text check; Quick Look thumbnail | Dated stages, priorities, goals/dependencies, HOLD/release overlay and source pointers → 5 pages, required text present, 10 absolute HTTPS links | `9fcee9952385d4c0b9f9adca27f930c32fa262e8dcb941b9e3176418de31033d`; `submission/03-product-roadmap.pdf` |
| EV-FINAL-15-03 | 2026-12-18T19:49:24+05:00 | Local arithmetic check; historical projection with monthly values explicitly unknown; Gleb owner | Python CSV validation; `shasum -a 256` | 12 M1–M12 values blank until source; annual totals and startup reconcile → 12 blank rows, $2,040 / -$680 / -$340, one $800 startup per scenario | `dafcfdb793c86e5e702ca2083469b94e04a5adb98ca83f17c5c66cc87975dd07`; `finance/FORECAST.csv` |
| EV-FINAL-15-04 | 2026-12-18T19:49:24+05:00 | Source cross-check; historical plan/estimates, not actual work; Gleb owner | Compared against pinned Task Index `96f682c…`; row-count check; `shasum -a 256` | Dated owners, estimates, dependencies and evidence gates → 21 baseline task rows; completion/actual effort not inferred | `13c0133aa2d1bbf24af8f2e3c04037dbff0da7d7bc95b9c07440a3a189084619`; `planning/SPRINT_BACKLOG.md` |
| EV-FINAL-15-05 | 2026-12-18T19:49:24+05:00 | Source cross-check; approved baseline risk input, recipient confirmation pending; Gleb owner | Compared against pinned Task Index and FINAL-14 issue log SHA `137bc7e…`; ID-count check; `shasum -a 256` | Preserve approved IDs/ratings/owners/triggers and distinguish related issues → 8 canonical RSK-V2 risks; Ratislav receipt pending | `5336e528723a200a192b51e73c6e5436548b698240a488d9f8144a175f9981ad`; `risk/RISK_REGISTER.md` |
| EV-FINAL-15-06 | 2026-12-18T19:43:28.238+05:00 | ClickUp task comment; source-access request metadata, not workbook data; Gleb requester | Comment retrieved from [FINAL-15](https://app.clickup.com/t/z8q7hby8dy#comment-1100310000326425) | Request permissioned SRC-03 extract or scoped disposition → comment posted; no source or owner decision received as of evidence cut | SHA-256 of retrieved comment text `c5ae6c956579aa5c935d164c51c25d0eef324d32a28f92b01d97bc12b98345d8`; exact ClickUp comment pointer above |

## Limitations and open gates

- SRC-03 verification establishes the historical model, not invoice,
  collected demand or exam-window actuals. Original access remains restricted.
- No current billing receipt, account quota snapshot or verified spend/time
  ledger was available; actual charges and labor are unknown.
- FINAL-18 reports no authorized workspace release ID, observation window,
  live dashboard or pilot result as of 14 December 2026.
- FINAL-03/07 evidence is local/disposable and does not prove hosted
  Supabase, live TUS, OAuth, release or production cleanup.
- Danaya has not confirmed the US01–US12 handoff through FINAL-12, and
  Ratislav acknowledged the older risk input on 19 Dec. See the [22 Dec delivery table](../handoffs/FINAL-15.md) for the exact four-page exports and File 08 consumption. Independent acceptance remains pending.
- Current branch is `feature/FINAL-15-deliver-docs`, reviewed through PR #72.
  Record the exact updated head after publication; do not claim independent
  acceptance or Done.

## Handoff and next review

See `handoffs/FINAL-15.md` for source paths, consumer actions, canonical risk
inputs and status. Reviewer should verify the exact commit, rebuild both
PDFs, read them outside the source editor, inspect absolute-link references,
check CSV totals and the 12-story crosswalk, then record acceptance or
concrete rework. Danaya, Ratislav, FINAL-19 and FINAL-21 recipients must
independently acknowledge their respective inputs before these are marked
accepted.

## Slide-ready English summary

**Business case:** SmartCampus is designed to combine course-scoped,
source-backed answers and sourced deadlines. The value is a hypothesis; the
historical $2,040 is a projection; M10 is the projected break-even month.

**Roadmap:** Deliver in dependency-gated stages. Local synthetic evidence
exists for parts of the design, schema and ingestion; the hosted workspace
and live pilot remain unverified/HOLD.

**Visual:** Use a simple stage-gate diagram from the roadmap and the annual
forecast table beside an explicit “projection, not actual” label. Do not use
synthetic screenshots as live-user evidence.

**Speaker notes:** State that the full historical forecast reconciles;
cumulative moves from -$30 in M9 to +$490 in M10. The separate annual
16 department-month threshold is a volume, not the M10 date. The exam budget is
a $0 cap, not verified zero spend. Distinguish planned T-cases from tests
actually run.

**AI disclosure:** AI assistance was used for source synthesis, drafting,
arithmetic validation and document generation. Controlled source verification is recorded above; independent reviewer
acceptance remains pending.
