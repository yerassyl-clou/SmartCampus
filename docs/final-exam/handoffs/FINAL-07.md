# FINAL-07 handoff

| Item | Value |
|---|---|
| State | F07-CLEANUP-02 resolved in disposable scope. Published tested implementation is [`3cd3edde35fc4966ffc506d25172b37e61625f0b`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b); merge-candidate CI passed as linked below. FINAL-03 integration acceptance is unchanged. Hosted two-account Storage isolation and 10 MB TUS resume are unverified. No merge or Done in this pass. Public release and recruitment remain on HOLD. |
| Branch | `feature/FINAL-07-document-ingestion` |
| Published tested implementation | [`3cd3edde35fc4966ffc506d25172b37e61625f0b`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b) |
| CI receipt | [Run 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566) passed on merge candidate `96cfe4c0`. The prior [run 49811831990](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49811831990) on `5c156ac2782783c0a06b3181c837a1694c79272a` is historical and does not include the resolved compatibility correction. |
| Documentation review | [Run 49831736427](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49831736427) passed for the two-file docs-only delta at reviewed head `57f33dde94052aa40171bafa67216a4d85c9420d`. This follow-up wording correction is after that CI run. |
| QA record | [INGESTION_QA.md](../quality/INGESTION_QA.md). Historical QA revision SHA: `acc86bfb778dd03789e24606f19d7d7047e7a262` (superseded). |
| FINAL-03 schema pin | Tested code `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`; accepted lifecycle correction CI `49543122254` on `c4df5cce9629b1fdef1e621eba3254998eccdfbb`; migration 001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`. Deterministic parent and chunk lifecycle cases passed in disposable PostgreSQL. |
| Contract | `contracts/INGEST_V2.md` v2.2.0; named RPC fixtures in `contracts/INGEST_V2_FIXTURES.json` |
| Migration | `database/supabase/migrations/003_uploads.sql`; current SHA-256 `e7308b0987cc3b5ef79a3b9c2f86f6c270bb96dda68d4d2c9188d0649af69e1c`. Prior digest `891d39c4481ba3bec947d077ef47960c07e4ca0f43888d5dc163faf3c66b7076` is historical. |
| Python modules | `backend/app/data/upload_repository.py`, `backend/app/services/document_ingestion.py` |
| Verification | Disposable-scope replay confirms a legacy `expired` intent records verified absence and settles its own accounting without changing the successor upload or document state; replay preserves the successor state and charge. Exact CI receipt: [49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566) on merge candidate `96cfe4c0`. No same-test rerun was performed for this documentation update. FINAL-03 integration acceptance is unchanged. |
| F07-CLEANUP-02 | Resolved in disposable scope; no further FINAL-07 cleanup code changes required. |
| Hosted environment | not configured or tested; requires FINAL-05 authorization |
| Pull request | [FINAL-07 #69](https://github.com/yerassyl-clou/SmartCampus/pull/69); this pass does not merge or mark Done. |
| Offline-only fallback | Coordinator-approved fallback for this closeout: use the published immutable pin, generated fixtures and disposable PostgreSQL only. Keep hosted two-account Storage isolation and 10 MB TUS resume unverified and on HOLD; no hosted or release claim without FINAL-05 authorization and captured evidence. |

### Dated recipient receipts — 2026-12-16 (Asia/Almaty)

Immutable tested pin for each recipient: [`3cd3edde35fc4966ffc506d25172b37e61625f0b`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b); source integration CI [49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566) passed on merge candidate `96cfe4c0`. No recipient acceptance is inferred from this producer CI.

| Date | Recipient / immutable tested pin | Receipt state | Next actor / action | Fallback if receipt or authorization is absent |
|---|---|---|---|---|
| 2026-12-16 | [FINAL-10](https://app.clickup.com/t/z8q7hby8dt) (D); [pin `3cd3edde`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b), [CI 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566) | Pending — no recipient receipt verified. | D: verify ingestion states and canonical source locators against the course/document workflow; record acceptance or incompatibility in the recipient handoff. | Continue with the local fixture/stub only; keep live upload controls guarded and make no hosted Storage claim. |
| 2026-12-16 | [FINAL-11](https://app.clickup.com/t/z8q7hby8du) (R); [pin `3cd3edde`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b), [CI 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566) | Pending — no recipient receipt verified. | R: verify parser outcomes, safe errors and citation/source locators against conversation and deadline-suggestion consumers; record the pinned version and result. | Use synthetic extracted-text fixtures only; do not claim grounded results from live user uploads. |
| 2026-12-16 | [FINAL-13](https://app.clickup.com/t/z8q7hby8dw) (Y); [pin `3cd3edde`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b), [CI 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566) | Blocked for hosted checks; no hosted receipt verified. | Y: after FINAL-05 authorization, verify two-account Storage isolation and 10 MB TUS resume with captured evidence; record mode and exact tested pin. | Use an isolated synthetic candidate only. Hosted Storage/TUS remains unverified and release stays on HOLD. |
| 2026-12-16 | [FINAL-14](https://app.clickup.com/t/z8q7hby8dx) (R); [pin `3cd3edde`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b), [CI 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566) | Pending — no recipient receipt verified; hosted qualification blocked. | R: qualify the integrated candidate against the pinned ingestion contract and record technical risks and evidence mode. | Perform offline fixture-only qualification; no hosted acceptance or release claim. |

This branch does not contain provider secrets, project identifiers, an API
route, or a concrete hosted adapter. It makes no claim that TUS interruption,
resume, hosted Storage policies, or Vercel deployment were verified.
