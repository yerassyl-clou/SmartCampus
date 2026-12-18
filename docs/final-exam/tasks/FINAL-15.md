# FINAL-15 · Business Case and Product Roadmap

**Owner:** Gleb · **Formal reviewer:** Yerassyl Babayev
**Updated:** 18 December 2026, Asia/Almaty
**Current branch:** `feature/FINAL-15-deliver-docs`
**State:** Owner-prepared review packet; independent acceptance pending.

## Scope and outputs

Prepared English deliverables for the SmartCampus academic V2 project:

- `business/BUSINESS_CASE.md` and `submission/01-business-case.pdf`
- `planning/ROADMAP.md` and `submission/03-product-roadmap.pdf`
- `finance/FORECAST.csv` and `finance/RESOURCE_PLAN.md`
- `requirements/USER_STORIES.md` and `requirements/PRODUCT_BACKLOG.md`
- `risk/CHANGE_REGISTER.md` and `handoffs/FINAL-15.md`
- `activity/FINAL-15.csv` and `contributions/FINAL-15.json`

The documentation corrects duplicate annual finance rows, restores the
canonical 12 V2 story mapping (including US02/05/07), and separates historical
projection, planning estimates, observed local evidence and unknown actuals.
No application code, live service, private workbook or user data was changed
or used.

## Source review and decisions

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

## Verification performed

| Check | Expected | Observed |
|---|---|---|
| Financial base arithmetic | $5,600 revenue; $1,920 fixed; $840 variable; $800 startup once; $2,040 projected net | Recalculated and encoded once in annual row |
| Downside arithmetic | 12 units = -$680; exactly 14 = -$340 | Recalculated and encoded separately |
| Annual break-even threshold | $2,720 / $170 = 16 department-months | Shown as volume threshold, not month |
| Calendar break-even | Needs monthly source schedule and cumulative series | Not calculated; M10 left unverified |
| Story inventory | US01-US12 with 9/1/1/1 priorities | Crosswalk includes all IDs, owners and planned T-cases |
| PDF generation | PDFs generated from current Markdown sources by documented script | Both PDFs built with ReportLab 4.4.9; pypdf text extraction confirms required content and non-empty pages |
| PDF shape | Files open, pages readable and all required sections present | 01: 4 pages; 03: 4 pages; source cross-check and PDF checksums recorded in handoff |
| Independent review / recipient receipts | Exact committed revision and consumer decision | Pending; no external reviewer or consumer decision is claimed |

The PDF checks above are producer-side checks only. They are not independent
review, acceptance of the business assumptions, or instructor-view access.

## Commands run

- `python3 docs/final-exam/submission/sources/build_documents.py` — generated
  both PDFs from the editable Markdown sources.
- `python3 -m py_compile docs/final-exam/submission/sources/build_documents.py`
  — passed.
- `python3 -m json.tool docs/final-exam/contributions/FINAL-15.json` — passed.
- Forecast CSV validation — confirmed 12 M1-M12 rows are unallocated, annual
  base/downside calculations equal $2,040 / -$680 / -$340, and startup is
  charged once in the annual base.
- PDF text extraction with pypdf 5.9.0 — verified both files have 4
  non-empty pages, expected business-case statements, and US01-US12 in the
  roadmap; no independent visual review was performed.
- `shasum -a 256 docs/final-exam/submission/01-business-case.pdf
  docs/final-exam/submission/03-product-roadmap.pdf` — hashes recorded in
  `handoffs/FINAL-15.md`.
- `git diff --check` — passed.

## Limitations and open gates

- SRC-03 original Excel workbook/monthly schedule is unavailable; no M1-M12
  allocation or calendar break-even can be verified.
- No current billing receipt, account quota snapshot or verified spend/time
  ledger was available; actual charges and labor are unknown.
- FINAL-18 reports no authorized workspace release ID, observation window,
  live dashboard or pilot result as of 14 December 2026.
- FINAL-03/07 evidence is local/disposable and does not prove hosted
  Supabase, live TUS, OAuth, release or production cleanup.
- The recipient's FINAL-02 and FINAL-14 content has not been independently
  accepted. Proposed risk IDs/ratings are not canonical.
- This branch is not the branch name stated in the historical instruction.
  Do not claim PR #43 was updated or that this revision is published unless
  the owner does so and records the exact SHA.

## Handoff and next review

See `handoffs/FINAL-15.md` for source paths, consumer actions, proposed risk
inputs and status. Reviewer should verify the exact commit, rebuild both
PDFs, read them outside the source editor, check the CSV totals and 12-story
crosswalk, then record acceptance or concrete rework. Danaya, Ratislav,
FINAL-19 and FINAL-21 recipients must independently acknowledge their
respective inputs before these are marked accepted.

## Slide-ready English summary

**Business case:** SmartCampus is designed to combine course-scoped,
source-backed answers and sourced deadlines. The value is a hypothesis; the
historical $2,040 is a projection, and calendar M10 is unverified.

**Roadmap:** Deliver in dependency-gated stages. Local synthetic evidence
exists for parts of the design, schema and ingestion; the hosted workspace
and live pilot remain unverified/HOLD.

**Visual:** Use a simple stage-gate diagram from the roadmap and the annual
forecast table beside an explicit “projection, not actual” label. Do not use
synthetic screenshots as live-user evidence.

**Speaker notes:** State that the annual arithmetic reconciles but its
monthly allocation does not. Explain that 16 department-months is an
annual cost-coverage threshold, not the claimed M10 date. The exam budget is
a $0 cap, not verified zero spend. Distinguish planned T-cases from tests
actually run.

**AI disclosure:** AI assistance was used for source synthesis, drafting,
arithmetic validation and document generation. Human source-owner
verification and independent reviewer acceptance remain pending.
