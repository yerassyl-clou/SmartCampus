# FINAL-09 handoff

| Item | Value |
|---|---|
| State | Baseline CI verified at `9f29645`; this is not acceptance of later corrections. A successor needs its own head/base/candidate and CI receipt in PR #70. Hosted acceptance, public release and recruitment remain on hold. |
| Branch | `feature/FINAL-09-implement-retrieval` |
| Prior consumer code/test pin | [`aba518c4ba23cff87440807b099e1a648c84bf9d`](https://github.com/yerassyl-clou/SmartCampus/commit/aba518c4ba23cff87440807b099e1a648c84bf9d); historical dated local consumer receipt, not the current patch revision |
| FINAL-09 QA record | [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md); dated consumer receipt below |
| FINAL-03 schema pin | Accepted standalone scope and evidence remain in [FINAL-03 handoff](./FINAL-03.md): tested code `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`; producer correction CI `49543122254` on `c4df5cce9629b1fdef1e621eba3254998eccdfbb`; migration 001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`; lifecycle/chunk lock cases passed. Public release and recruitment remain HOLD pending FINAL-05 authorization/hosted evidence. |
| FINAL-07 ingestion pin | Accepted producer [`3cd3edde35fc4966ffc506d25172b37e61625f0b`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b); [producer CI 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566) passed on merge candidate `96cfe4c0`; closeout is in current `main` at [`96f682c`](https://github.com/yerassyl-clou/SmartCampus/commit/96f682c82864184012dab4e3e62f0e0e2e51e89b). Historical pin `d3368fa573ce217c5fa2636f41197a8978d464ba` is superseded. |
| FINAL-03 candidate verification | [CI run 49794045688](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49794045688) passed on `c9c58328fb772366cc66ba5dc35019c2050ae958`: 135 backend, 1 expected skip, 7 disposable PostgreSQL/PostgREST/recovery, 19 offline metrics, frontend build and 85 browser tests. This verifies the producer candidate, not exact-head CI for this branch. |
| Contracts | [DATA_OPS_V2.md](../../../contracts/DATA_OPS_V2.md) v2.7.0; [DATA_OPS_V2_FIXTURES.json](../../../contracts/DATA_OPS_V2_FIXTURES.json); [INGEST_V2.md](../../../contracts/INGEST_V2.md) v2.2.0 |
| Ordered migrations | Main 001–005 remain immutable (004/005 are OAuth); FINAL-09 is now 007/008. The staging-shaped test supplies missing uploads 003 before 007/008; see [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md). |
| Prior local consumer receipt | 2026-12-18: tested consumer [`aba518c4ba23cff87440807b099e1a648c84bf9d`](https://github.com/yerassyl-clou/SmartCampus/commit/aba518c4ba23cff87440807b099e1a648c84bf9d), tested base [`96f682c82864184012dab4e3e62f0e0e2e51e89b`](https://github.com/yerassyl-clou/SmartCampus/commit/96f682c82864184012dab4e3e62f0e0e2e51e89b); 161 backend passed / 1 expected opt-in skip and 7 disposable PostgreSQL/PostgREST/recovery checks passed. This receipt predates the targeted re-review fixes below. |
| Historical PR revision/base Actions | [Project Actions run 50249650780](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50249650780) passed on candidate `3eb29386` for the earlier head `c482f2ac` and base `96f682c`; it is historical and does not verify later revisions. [Run 50274379456](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50274379456) on candidate `a3fafe1` for head `4142f673` is also historical. |
| Verified baseline CI (18 Dec) | [Actions 50295269070](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50295269070) tested head `9f29645359403cdc7ca8be1f23f88c91748028c3` on base `96f682c82864184012dab4e3e62f0e0e2e51e89b`, checking out `aaad6728de8a3402d9aede37afb22f7834a53e04`. Backend: 162 passed, one expected skip; separately enabled database/integration: 7 passed; offline fixtures: 19 passed. Frontend built and 85 Chromium tests passed. |
| Immediate predecessor | [Actions 50299901374](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50299901374) passed on the prior PR revision `5b2001d`. This does not verify the main sync or its session-policy integration. |
| Successor handoff | Attach the exact new head, base, checked-out merge candidate, run URL, test outcomes and limitations to the PR **after** its checks finish. Do not reuse baseline CI to claim a successor passed, or make a receipt-only commit solely to record its own SHA. |
| Hosted environment | Not configured or tested; requires FINAL-05 authorization |
| English presentation | Existing [slide summary and speaker notes](../contributions/FINAL-09.json#L27-L28); the 10/20/30-user and 100-user resource figures remain estimates, not measured load results. |

## Consumer actions

1. Use schema pin `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0` with migration
   001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`.
   The FINAL-03 producer CI is recorded above; its accepted disposable schema
   evidence is not hosted acceptance.
2. For the verified pre-correction baseline, use the exact `9f29645` CI receipt above.
   The older `615685f` run failed the signup fixture; the corrected fixture ran in
   CI at `9f29645`. A green synthetic run is not a hosted or independent acceptance.
3. In disposable tests use accepted main 001–005 followed by FINAL-09
   007/008. The #74 staging baseline lacked 003; see the separate
   [synthetic staging-order rehearsal](../quality/DATA_OPS_QA.md). Do not
   apply this to a hosted database without a reviewed plan and authorization.
4. Keep `owner_key` sourced only from verified Auth context. Do not expose
   service-role RPC credentials or ledger/cleanup tables to clients.
5. Before any AI provider call, require a newly created reservation and a
   successful send-once transition. Settle known outcomes; preserve uncertain
   token charges after ambiguous provider failures.
6. Implement production `RpcClient`, private Storage cleanup and Auth Admin
   adapters only in the approved FINAL-05 environment. Treat remote dependency
   failure as retryable; never finalize deletion without verified object
   absence.
7. Use the existing [English slide summary and speaker notes](../contributions/FINAL-09.json#L27-L28);
   do not recreate them. Identify the 10/20/30-user and 100-user resource
   figures as estimates rather than observed measurements.
8. Exercise two-account retrieval isolation, concurrent quota contention,
   actual Storage/Auth cleanup and provider failure handling in an authorized
   isolated environment before release.

The upload-finalization regression uses disposable PostgreSQL and the real
`complete_document_upload` RPC. Writer-first completes before document
tombstoning; delete-first rejects with `active_source_document_required`.
Both outcomes leave no active chunk. The FINAL-09 quota fixtures are isolated
from this lifecycle check after their own daily-cap assertions; no quota guard
is bypassed. This does not verify a hosted Storage transfer or Auth/Storage
adapter.

This branch does not contain API routes or concrete provider clients. Local
PostgreSQL and fake-adapter results do not establish hosted policy, provider,
cleanup or release acceptance. Under FINAL-05, separately verify how the
producer receives trusted release context. Do not treat a database test as
proof that a hosted issuer provisions the signed metadata. The service
limiter must record a confirmed denial before analytics delivery; the
database contract is not proof that a hosted caller is already wired.

## Baseline checks at `9f29645` (18 December 2026)

| Checklist item | Test/evidence → expected | Observed in baseline tests | Remaining limitation |
|---|---|---|---|
| 1. Metrics/coverage | `F09-METRICS-FINAL18-PG-01` and missing-eligibility fixture | Normal DAU/MAU/eligible-active: 2/4/5; midnight: null/0/0. Known denominator: 6. Without dated eligibility: total_registered null/null/unavailable, but DAU 2/null/complete. | The baseline tests derived effective date bounds from the common envelope; these are not proof that the public RPC exported per-row bounds. |
| 2. Provider-error cohort | `F09-METRICS-COHORT-BOUNDARY-PG-01` | Both sides of the admission-window boundary and exclusion of successful operations passed. | Synthetic disposable data; no provider calls. |
| 3. Quota, completion, privacy | `F09-QUOTA-DISPATCH-PG-01`, `F09-QUOTA-DEMO-HOUR-PG-01`, `F09-CLEANUP-RETENTION-PG-01`, `F09-METRICS-PRUNE-PG-01` → matching admission/dispatch accounting, terminal replay protection, privacy after completion and stable counts after pruning | Existing disposable assertions passed for minute/day/hour limits, terminal upload replay, account/document receipts and Storage-before-Auth ordering | No scheduled prune or retention maximum is claimed; hosted Storage/Auth behavior is untested |
| 4. Wire contract | `F09-UPGRADE-FROZEN-RPC-PG-01` and `F09-WIRE-SQL-PG-01` | Upgrade/replay and retrieval fixture passed on the verified baseline. | Coverage of selected RPCs is not coverage of every error in the contract. |

These are baseline results only. See [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md)
for the test scope and historical receipts. For any later candidate, read the
head-specific PR receipt before consuming its contract.
