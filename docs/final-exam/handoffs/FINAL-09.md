# FINAL-09 handoff

| Item | Value |
|---|---|
| State | Targeted FINAL-09 re-review fixes are implemented in the local worktree atop PR #70 head `c482f2ac551ca7d5799c5228a96abe4f83bbe81f`. The tested PR head/base Actions result is linked separately below; the current local patch still needs its own commit and Actions run before resubmission. Hosted acceptance is not claimed. |
| Branch | `feature/FINAL-09-implement-retrieval` |
| Prior consumer code/test pin | [`aba518c4ba23cff87440807b099e1a648c84bf9d`](https://github.com/yerassyl-clou/SmartCampus/commit/aba518c4ba23cff87440807b099e1a648c84bf9d); this is the dated local consumer receipt, not the current patch revision |
| FINAL-09 QA record | [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md); dated consumer receipt below |
| FINAL-03 schema pin | Tested code `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`; accepted producer correction CI `49543122254` on `c4df5cce9629b1fdef1e621eba3254998eccdfbb`; migration 001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`; lifecycle and chunk lock cases passed |
| FINAL-07 ingestion pin | Accepted producer [`3cd3edde35fc4966ffc506d25172b37e61625f0b`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b); [producer CI 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566) passed on merge candidate `96cfe4c0`; closeout is in current `main` at [`96f682c`](https://github.com/yerassyl-clou/SmartCampus/commit/96f682c82864184012dab4e3e62f0e0e2e51e89b). Historical pin `d3368fa573ce217c5fa2636f41197a8978d464ba` is superseded. |
| FINAL-03 candidate verification | [CI run 49794045688](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49794045688) passed on `c9c58328fb772366cc66ba5dc35019c2050ae958`: 135 backend, 1 expected skip, 7 disposable PostgreSQL/PostgREST/recovery, 19 offline metrics, frontend build and 85 browser tests. This verifies the producer candidate, not exact-head CI for this branch. |
| Contracts | [DATA_OPS_V2.md](../../../contracts/DATA_OPS_V2.md) v2.5.0; [DATA_OPS_V2_FIXTURES.json](../../../contracts/DATA_OPS_V2_FIXTURES.json); [INGEST_V2.md](../../../contracts/INGEST_V2.md) v2.2.0 |
| Ordered migrations | Accepted 001–003, then 004–005; exact hashes and upgrade evidence are recorded in [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md) |
| Prior local consumer receipt | 2026-12-18: tested consumer [`aba518c4ba23cff87440807b099e1a648c84bf9d`](https://github.com/yerassyl-clou/SmartCampus/commit/aba518c4ba23cff87440807b099e1a648c84bf9d), tested base [`96f682c82864184012dab4e3e62f0e0e2e51e89b`](https://github.com/yerassyl-clou/SmartCampus/commit/96f682c82864184012dab4e3e62f0e0e2e51e89b); 161 backend passed / 1 expected opt-in skip and 7 disposable PostgreSQL/PostgREST/recovery checks passed. This receipt predates the targeted re-review fixes below. |
| PR revision/base Actions | [Project Actions run 50249650780](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50249650780) passed on merge candidate `3eb29386` for PR head `c482f2ac` and base `96f682c`. It covers 161 backend tests, 7 disposable PostgreSQL/PostgREST/recovery checks, 19 offline metrics fixtures, frontend build and 85 browser tests. This run predates the current local patch. |
| Current local patch receipt | Worktree changes atop PR head `c482f2ac551ca7d5799c5228a96abe4f83bbe81f`; local upgrade tests replay accepted 001–003 then apply only 004–005. Exact completed checks and source hashes are in [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md). Local evidence is not hosted acceptance or a new Actions result. |
| Hosted environment | Not configured or tested; requires FINAL-05 authorization |
| English presentation | Existing [slide summary and speaker notes](../contributions/FINAL-09.json#L27-L28); the 10/20/30-user and 100-user resource figures remain estimates, not measured load results. |

## Consumer actions

1. Use schema pin `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0` with migration
   001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`.
   The FINAL-03 producer CI is recorded above; its accepted disposable schema
   evidence is not hosted acceptance.
2. The dated prior FINAL-09 consumer receipt is pinned to
   `aba518c4ba23cff87440807b099e1a648c84bf9d` on base
   `96f682c82864184012dab4e3e62f0e0e2e51e89b`; the PR-revision Actions
   [50249650780](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50249650780)
   separately passed for head `c482f2ac` / base `96f682c` on candidate
   `3eb29386`. Neither includes this worktree patch.
3. Apply accepted migrations 001–003, then forward migrations 004–005. The
   disposable upgrade receipt and exact hashes are recorded in the QA handoff.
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
cleanup or release acceptance.

## Targeted review receipt — 2026-12-18

| Finding | Current fix | Verification on the current local worktree |
|---|---|---|
| F09-METRICS-01 | Source-backed admission/settlement/signup/delete counts, admission-cohort provider errors, one cutoff, required release scope and preserved unavailable-vs-zero semantics | `F09-METRICS-SOURCE-PG-01`, `F09-METRICS-FINAL18-PG-01` in [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md); SQL assertions match FINAL-18 normal and Almaty-midnight references |
| F09-QUOTA-01 | Dispatch repeats day/rolling/token limits under serialized locks; durable upload receipt prevents terminal replay from creating another intent | `F09-QUOTA-DISPATCH-PG-01`, `F09-QUOTA-TERMINAL-REPLAY-PG-01` |
| F09-CLEANUP-01 | Affected cited message content is sanitized, unrelated messages are preserved, exact keys are removed only after verified absence, account target identifiers are cleared at completion, and deletion-event proof survives job pruning | `F09-CLEANUP-RETENTION-PG-01`, `F09-CLEANUP-KEYS-PG-01`; 180-day pruning eligibility is not a guaranteed maximum or scheduled job; Storage-before-Auth ordering remains covered |
| F09-HANDOFF-01 | Contracts and fixtures cover dispatch, settlement/overage, signup, retrieval and frozen metrics; accepted FINAL-03 standalone scope and HOLD remain explicit; dated local receipt is distinct from PR-revision Actions | This receipt, [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md), [DATA_OPS_V2.md](../../../contracts/DATA_OPS_V2.md), and [DATA_OPS_V2_FIXTURES.json](../../../contracts/DATA_OPS_V2_FIXTURES.json) |

The current local worktree passed the full backend suite, focused data-ops
tests, and the disposable PostgreSQL upgrade harness. The PR Actions result
[50249650780](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50249650780)
passed for the prior PR head/base, not this uncommitted patch. Return to Review
only after the current changes are committed and a new Actions run verifies
that exact revision. Hosted acceptance remains separate and is not claimed.
