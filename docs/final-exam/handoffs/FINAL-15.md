# FINAL-15 Handoff Envelope

**Owner:** Gleb · **Evidence cut:** 18 December 2026, Asia/Almaty
**Current branch:** `feature/FINAL-15-deliver-docs`
**State:** Owner-prepared artifacts submitted for independent review; no
recipient or reviewer acceptance is inferred.

## Artifact manifest

| Artifact | Path | Purpose / classification | Verification state |
|---|---|---|---|
| 01 Business Case PDF | `docs/final-exam/submission/01-business-case.pdf` | English review draft; evidence, hypotheses and financial boundaries | Rendered from editable source; checksum recorded in this file after build |
| 01 editable source | `docs/final-exam/business/BUSINESS_CASE.md` | Human-editable narrative and citations | Includes historical M10 limitation and no live-use claim |
| 03 Product Roadmap PDF | `docs/final-exam/submission/03-product-roadmap.pdf` | English dated stage plan, gates, priorities and current status | Rendered from editable source; checksum recorded in this file after build |
| 03 editable source | `docs/final-exam/planning/ROADMAP.md` | Human-editable roadmap and slide notes | Dates are labeled historical baseline; gaps remain explicit |
| PDF builder | `docs/final-exam/submission/sources/build_documents.py` | Rebuild PDFs from the Markdown sources using ReportLab 4.4.9 | Command: `python3 docs/final-exam/submission/sources/build_documents.py` |
| Forecast | `docs/final-exam/finance/FORECAST.csv` | 12 monthly periods left unallocated; annual base and downside rows shown once | Arithmetic independently recalculated; SRC-03 monthly original unavailable |
| Resource plan | `docs/final-exam/finance/RESOURCE_PLAN.md` | Historical forecast vs $0 budget cap, scenario quota planning and unknown actuals | Provider account usage/billing unverified |
| Story crosswalk | `docs/final-exam/requirements/USER_STORIES.md` | Canonical US01-US12 mapping for Danaya | Pending recipient verification; test plan IDs are not pass results |
| Backlog | `docs/final-exam/requirements/PRODUCT_BACKLOG.md` | Ordered V2 priority and evidence state | Pending review |
| Change note | `docs/final-exam/risk/CHANGE_REGISTER.md` | Documentation correction only; no scope change approved | Pending review |

### PDF checksums

| File | SHA-256 |
|---|---|
| `01-business-case.pdf` | `1d4107a9cdbef839fb67b6cb58c19630497e70abcc1011a3642ccc50c195d8a0` |
| `03-product-roadmap.pdf` | `808f84088126d133033e09b904fa1afce03134fe0aca8c7cd962b6ce699df082` |

Checksums were computed with `shasum -a 256` from the generated files in this
working tree. Recompute after any PDF rebuild or content change.

## Recipient handoffs

| Handoff | To | State | Content / next action |
|---|---|---|---|
| H-F15-DANAYA-01 | Danaya / FINAL-02, [ClickUp task](https://app.clickup.com/t/z8q7hby8dg) | Ready for recipient verification; not accepted | Verify `requirements/USER_STORIES.md` IDs/priorities and US02/US05/US07 mapping against her file 02; confirm relevant risk/issue references and exact version. All T-case IDs are planned unless a specific run is separately cited. |
| H-F15-RATISLAV-01 | Ratislav / FINAL-14, [ClickUp task](https://app.clickup.com/t/z8q7hby8dx) | Preliminary risk input; IDs/severity not approved | Verify the proposed risk rows below; assign canonical IDs, validate likelihood/impact/owners and link accepted issues/evidence before use in file 07. |
| H-F15-FINAL19-01 | Gleb / FINAL-19, [ClickUp task](https://app.clickup.com/t/z8q7hby8e2) | Ready as planning baseline; actuals unknown | Use `finance/FORECAST.csv` and `finance/RESOURCE_PLAN.md` as forecast assumptions only. Obtain permissioned SRC-03 monthly workbook and actual invoices/usage/time evidence before recording actuals. |
| H-F15-FINAL21-01 | Yerassyl / FINAL-21, [ClickUp task](https://app.clickup.com/t/z8q7hby8e4) | Owner packet prepared; reviewer/consumer acceptance pending | Include the two PDFs and editable sources only after exact checksums and scoped review are recorded. Current live-release and pilot metrics remain unavailable. |

### Candidate risk input for Ratislav (not an approved register)

The following are proposed transfer notes, not canonical IDs or final risk
ratings. Ratislav must confirm IDs, severity, likelihood, owners and
disposition before copying them into file 07.

| Proposed reference (unapproved) | Category / risk | Likelihood | Impact / severity | Trigger | Proposed owner | Response / current status | Evidence / related decision |
|---|---|---|---|---|---|---|---|
| F15-CANDIDATE-01 | Environment / hosted Auth, Storage or release authorization unavailable or misconfigured | Unknown pending owner review | High if personal workspace is exposed without authorization; severity to confirm | FINAL-05 approval absent, release ID missing, readiness or ownership checks fail | Yerassyl (proposed) | Keep personal workspace, recruitment and hosted writes on HOLD; use only separately approved synthetic fallback. Open pending verification. | FINAL-07 handoff and FINAL-18 report hosted release HOLD / no authorized release ID; no linked issue ID verified |
| F15-CANDIDATE-02 | Capacity / provider quota exhaustion or unexpected account limits | Unknown; account headers and usage not verified | High for availability; financial impact unknown | Provider 429, quota reserve threshold, DB/storage/egress guard, unknown invoice | Ratislav (provider/API) and Gleb (data), proposed | Verify account-specific headroom; reserve before use; stop/defer at guard; expose safe quota state; do not assume public limits are account entitlements. Open. | V2 quota contract and resource scenarios; live account snapshot and invoice unavailable |
| F15-CANDIDATE-03 | Privacy/security / cross-owner data or source disclosure | Probability unknown without hosted two-account checks | High / critical potential impact; final rating to confirm | Any cross-owner API, RLS, Storage, citation, or deletion regression | Gleb (data) and Ratislav (API), proposed | Keep release blocked until exact candidate passes two-account/API/Storage checks; minimize logs and revoke access on deletion. Open for hosted verification. | FINAL-03/07 local evidence is not hosted acceptance; no current hosted two-account receipt verified |
| F15-CANDIDATE-04 | Finance / $0 budget cap mistaken for verified zero billing or unpaid effort | Unknown | Medium/high academic and budget reporting impact; final rating to confirm | Claim of $0 actual spend without invoice/usage evidence; owner hours recorded as zero without time source | Gleb (forecast) and Yerassyl (account evidence), proposed | Report actual charges and labor as unknown until evidence is received; keep projections separate; FINAL-19 owns actuals. Open. | SRC-03 historical forecast; no billing receipt / account usage snapshot; FINAL-19 handoff |

## Exact source and scope notes

- Historical finance: SRC-03 projection inputs are 28 department-months,
  $200 revenue/unit, $160 fixed/month, $30 variable/unit, $800 one-time
  startup and projected $2,040 annual net. Monthly schedule is unavailable;
  M10 is explicitly unverified.
- V2 stories: 9 Must / 1 Should / 1 Could / 1 Won't; Danaya's independent
  confirmation has not been received.
- Review baseline in the supplied guide: PR #43 at
  `90d412440b31710298aa1e2bb22361007c4825cb`. This working branch is
  `feature/FINAL-15-deliver-docs`; its exact producer commit must be recorded
  after edits are committed. This handoff does not claim that PR #43 was
  updated, pushed or accepted.
- No evidence file is fabricated. Existing local/disposable test records are
  referenced at their stated modes; live launch, usage, charges, actual
  effort, M10 schedule, recipient acceptance and final review remain unknown
  or pending.

**Next actor:** Independent reviewer verifies the committed head, rebuilds
both PDFs, checks arithmetic/story mapping and records a decision. Each
recipient records a dated acceptance or a specific gap; no one else's
acceptance is assumed.
