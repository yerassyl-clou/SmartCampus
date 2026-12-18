# FINAL-09 handoff

| Item | Value |
|---|---|
| State | In Progress. Synchronized with current `main` at `96f682c82864184012dab4e3e62f0e0e2e51e89b`; local merge candidate `aba518c4ba23cff87440807b099e1a648c84bf9d` passed the full backend suite and disposable PostgreSQL integration. Exact-head GitHub Actions and independent review remain pending. Hosted acceptance is not claimed. |
| Branch | `feature/FINAL-09-implement-retrieval` |
| Tested code/test revision | [`aba518c4ba23cff87440807b099e1a648c84bf9d`](https://github.com/yerassyl-clou/SmartCampus/commit/aba518c4ba23cff87440807b099e1a648c84bf9d) |
| FINAL-09 QA record | [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md); dated consumer receipt below |
| FINAL-03 schema pin | Tested code `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`; accepted producer correction CI `49543122254` on `c4df5cce9629b1fdef1e621eba3254998eccdfbb`; migration 001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`; lifecycle and chunk lock cases passed |
| FINAL-07 ingestion pin | Accepted producer [`3cd3edde35fc4966ffc506d25172b37e61625f0b`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b); [producer CI 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566) passed on merge candidate `96cfe4c0`; closeout is in current `main` at [`96f682c`](https://github.com/yerassyl-clou/SmartCampus/commit/96f682c82864184012dab4e3e62f0e0e2e51e89b). Historical pin `d3368fa573ce217c5fa2636f41197a8978d464ba` is superseded. |
| FINAL-03 candidate verification | [CI run 49794045688](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49794045688) passed on `c9c58328fb772366cc66ba5dc35019c2050ae958`: 135 backend, 1 expected skip, 7 disposable PostgreSQL/PostgREST/recovery, 19 offline metrics, frontend build and 85 browser tests. This verifies the producer candidate, not exact-head CI for this branch. |
| Contracts | [DATA_OPS_V2.md](../../../contracts/DATA_OPS_V2.md) v2.3.0; [DATA_OPS_V2_FIXTURES.json](../../../contracts/DATA_OPS_V2_FIXTURES.json); [INGEST_V2.md](../../../contracts/INGEST_V2.md) v2.2.0 |
| Ordered migrations | 001–004; exact SHA-256 values are recorded in [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md) |
| Revalidated branch tip | `aba518c4ba23cff87440807b099e1a648c84bf9d`; full backend 161 passed / 1 expected opt-in skip; disposable PostgreSQL/PostgREST/recovery integration 7 passed. This run includes the legacy expired-intent replay, quota and metrics fixtures, cleanup retry/lease cases, and upload completion racing document deletion in both controlled orders. |
| Evidence | Local run on the exact merge candidate above; recorded in [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md). The candidate is not yet published: the remote PR branch remains at `4c9a46e0fe3c57b5b4ea8b61aec3ca57f652cbb6` because push authorization was unavailable. Project GitHub Actions have not run for this candidate; Vercel checks are not substituted for them. |
| Consumer receipt | 2026-12-18 local/disposable receipt: tested consumer `aba518c4ba23cff87440807b099e1a648c84bf9d`, tested base `96f682c82864184012dab4e3e62f0e0e2e51e89b`; 161 backend passed / 1 expected opt-in skip and 7 disposable PostgreSQL checks passed. This is local evidence only. No exact-head consumer Actions, hosted consumer receipt or acceptance is verified. |
| Hosted environment | Not configured or tested; requires FINAL-05 authorization |
| English presentation | Existing [slide summary and speaker notes](../contributions/FINAL-09.json#L27-L28); the 10/20/30-user and 100-user resource figures remain estimates, not measured load results. |

## Consumer actions

1. Use schema pin `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0` with migration
   001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`.
   The FINAL-03 producer CI is recorded above; its accepted disposable schema
   evidence is not hosted acceptance.
2. The FINAL-09 code/test revision
   `aba518c4ba23cff87440807b099e1a648c84bf9d` includes current `main`
   `96f682c82864184012dab4e3e62f0e0e2e51e89b`; 161 backend tests passed with
   one expected opt-in skip, and all 7 disposable PostgreSQL/PostgREST/recovery
   checks passed. The local receipt is not hosted acceptance or a substitute
   for the pending project GitHub Actions result.
3. Apply migrations 001–004 in order. The exact ordered migration hashes are
   recorded in the QA handoff.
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
