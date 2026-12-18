# FINAL-09 handoff

| Item | Value |
|---|---|
| State | Current PR head is `615685f55e7655395981274b54fcc64ee9dc86c` on base `96f682c82864184012dab4e3e62f0e0e2e51e89b`. Actions [50292486976](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50292486976) failed disposable integration (`signup_admitted`: 0 observed, 1 expected); backend unit tests and frontend checks passed. The local patch makes the synthetic admission timestamp deterministic and adds same-cutoff unavailable-eligibility coverage; local checks pass, but no Actions run covers this patch yet. Hosted acceptance is not claimed. |
| Branch | `feature/FINAL-09-implement-retrieval` |
| Prior consumer code/test pin | [`aba518c4ba23cff87440807b099e1a648c84bf9d`](https://github.com/yerassyl-clou/SmartCampus/commit/aba518c4ba23cff87440807b099e1a648c84bf9d); historical dated local consumer receipt, not the current patch revision |
| FINAL-09 QA record | [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md); dated consumer receipt below |
| FINAL-03 schema pin | Accepted standalone scope and evidence remain in [FINAL-03 handoff](./FINAL-03.md): tested code `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`; producer correction CI `49543122254` on `c4df5cce9629b1fdef1e621eba3254998eccdfbb`; migration 001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`; lifecycle/chunk lock cases passed. Public release and recruitment remain HOLD pending FINAL-05 authorization/hosted evidence. |
| FINAL-07 ingestion pin | Accepted producer [`3cd3edde35fc4966ffc506d25172b37e61625f0b`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b); [producer CI 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566) passed on merge candidate `96cfe4c0`; closeout is in current `main` at [`96f682c`](https://github.com/yerassyl-clou/SmartCampus/commit/96f682c82864184012dab4e3e62f0e0e2e51e89b). Historical pin `d3368fa573ce217c5fa2636f41197a8978d464ba` is superseded. |
| FINAL-03 candidate verification | [CI run 49794045688](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49794045688) passed on `c9c58328fb772366cc66ba5dc35019c2050ae958`: 135 backend, 1 expected skip, 7 disposable PostgreSQL/PostgREST/recovery, 19 offline metrics, frontend build and 85 browser tests. This verifies the producer candidate, not exact-head CI for this branch. |
| Contracts | [DATA_OPS_V2.md](../../../contracts/DATA_OPS_V2.md) v2.6.0; [DATA_OPS_V2_FIXTURES.json](../../../contracts/DATA_OPS_V2_FIXTURES.json); [INGEST_V2.md](../../../contracts/INGEST_V2.md) v2.2.0 |
| Ordered migrations | Accepted 001–003, then 004–005; exact hashes and upgrade evidence are recorded in [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md) |
| Prior local consumer receipt | 2026-12-18: tested consumer [`aba518c4ba23cff87440807b099e1a648c84bf9d`](https://github.com/yerassyl-clou/SmartCampus/commit/aba518c4ba23cff87440807b099e1a648c84bf9d), tested base [`96f682c82864184012dab4e3e62f0e0e2e51e89b`](https://github.com/yerassyl-clou/SmartCampus/commit/96f682c82864184012dab4e3e62f0e0e2e51e89b); 161 backend passed / 1 expected opt-in skip and 7 disposable PostgreSQL/PostgREST/recovery checks passed. This receipt predates the targeted re-review fixes below. |
| Historical PR revision/base Actions | [Project Actions run 50249650780](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50249650780) passed on candidate `3eb29386` for the earlier head `c482f2ac` and base `96f682c`; it is historical and does not verify later revisions. [Run 50274379456](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50274379456) on candidate `a3fafe1` for head `4142f673` is also historical. |
| Last green PR revision/base Actions | [Project Actions run 50283082645](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50283082645) tested merge candidate `a27f764` for head `505ddd013b54581e08733b4ce2f8f9a97cc71dfb` and base `96f682c82864184012dab4e3e62f0e0e2e51e89b`: 162 backend passed, 1 expected skip, 7 disposable schema/integration checks, 19 offline fixture checks, frontend build and 85 browser tests. Historical; it does not include the current head or patch. |
| Current local patch receipt | Worktree changes atop current PR head `615685f55e7655395981274b54fcc64ee9dc86c`; accepted migrations 001–003 and forward migrations 004–005 are unchanged. The local patch is limited to disposable regression fixtures and these handoff/QA receipts. Full local backend, exact disposable integration, offline fixtures and frontend checks pass; exact-head Actions and merge candidate are pending after push. Exact hashes and expected/observed details are in [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md). |
| Hosted environment | Not configured or tested; requires FINAL-05 authorization |
| English presentation | Existing [slide summary and speaker notes](../contributions/FINAL-09.json#L27-L28); the 10/20/30-user and 100-user resource figures remain estimates, not measured load results. |

## Consumer actions

1. Use schema pin `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0` with migration
   001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`.
   The FINAL-03 producer CI is recorded above; its accepted disposable schema
   evidence is not hosted acceptance.
2. The dated prior FINAL-09 consumer receipt is pinned to
   `aba518c4ba23cff87440807b099e1a648c84bf9d` on base
   `96f682c82864184012dab4e3e62f0e0e2e51e89b`. The last green PR candidate
   is Actions [50283082645](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50283082645)
   for head `505ddd0` / base `96f682c`, candidate `a27f764`; it is historical.
   Current head `615685f` was checked by failed Actions
   [50292486976](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50292486976);
   the local fixture correction has not yet been pushed or tested by Actions.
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

| Checklist item | Test/evidence → expected | Observed on local worktree | Remaining limitation |
|---|---|---|---|
| 1. Metrics/coverage | `F09-METRICS-FINAL18-PG-01` → normal 2/4/5 and midnight null/0/0, denominator 6; missing dated eligibility → total_registered null/null/unavailable and DAU 2/null/complete | Same-release SQL checks passed for all three rows, effective intervals, cutoffs, coverage and denominator; frozen normal/midnight snapshots read back unchanged | Exact local integration is green; Actions for this patch is pending. No hosted acceptance |
| 2. Provider-error cohort | `F09-METRICS-COHORT-BOUNDARY-PG-01` → same admission cohort for denominator and errors; confirmed failure counts once, out-of-cohort failure does not, success excluded | Disposable SQL checks passed for both sides of the reporting boundary and success exclusion | Synthetic disposable data only; exact-head Actions pending |
| 3. Quota, completion, privacy | `F09-QUOTA-DISPATCH-PG-01`, `F09-QUOTA-DEMO-HOUR-PG-01`, `F09-CLEANUP-RETENTION-PG-01`, `F09-METRICS-PRUNE-PG-01` → matching admission/dispatch accounting, terminal replay protection, privacy after completion and stable counts after pruning | Existing disposable assertions passed for minute/day/hour limits, terminal upload replay, account/document receipts and Storage-before-Auth ordering | No scheduled prune or retention maximum is claimed; hosted Storage/Auth behavior is untested |
| 4. Wire contract and handoff | `F09-UPGRADE-FROZEN-RPC-PG-01`, `F09-WIRE-SQL-PG-01` → frozen RPC permissions and actual retrieval result match fixtures; dated receipts distinguish local, historical CI and hosted gates | Upgrade/replay, retrieval SQL fixture, dispatch, signup, overage and unverified-release fixture assertions passed; FINAL-03/07 scope and release/recruitment HOLD remain unchanged | Current worktree has no tested merge SHA or Actions URL; attach exact result after push and CI |

The current local worktree passed the full backend suite, exact disposable
PostgreSQL/PostgREST/recovery harness, offline checker and frontend build and
browser tests; detailed commands and migration hashes are in
[DATA_OPS_QA.md](../quality/DATA_OPS_QA.md). Current PR head
`615685f55e7655395981274b54fcc64ee9dc86c` on base
`96f682c82864184012dab4e3e62f0e0e2e51e89b` failed
[Actions 50292486976](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50292486976)
at the signup assertion; this local patch corrects the synthetic fixture but
has not run in Actions. The last green run 50283082645 is historical and does
not cover this patch. Push and test the exact revision before returning to
Review. Hosted acceptance remains separate and is not claimed.
