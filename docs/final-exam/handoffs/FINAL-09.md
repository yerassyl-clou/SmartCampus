# FINAL-09 handoff

| Item | Value |
|---|---|
| State | Accepted FINAL-03 lifecycle/chunk schema pin propagated. Corrected FINAL-07 migration 003 cleanup behavior is carried forward, with a legacy-expired-intent replay regression. Full backend and disposable PostgreSQL integration pass locally; exact-head GitHub CI remains pending. |
| Branch | `feature/FINAL-09-implement-retrieval` |
| Tested code/test revision | `10a6969e16379db100085b223beebb48efae3781` |
| FINAL-09 QA revision | `e3b7bf54bbcedc14f4dd5dabed09bdcdfc01d25a` |
| FINAL-03 schema pin | Tested code `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`; accepted producer correction CI `49543122254` on `c4df5cce9629b1fdef1e621eba3254998eccdfbb`; migration 001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`; lifecycle and chunk lock cases passed |
| FINAL-07 ingestion pin | Tested code `d3368fa573ce217c5fa2636f41197a8978d464ba`; QA `1b62bdcb74dd4810d2d562dfc6364a13d3ea93a4`; actual upload completion/document-delete lock ordering passed locally |
| FINAL-03 candidate verification | [CI run 49794045688](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49794045688) passed on `c9c58328fb772366cc66ba5dc35019c2050ae958`: 135 backend, 1 expected skip, 7 disposable PostgreSQL/PostgREST/recovery, 19 offline metrics, frontend build and 85 browser tests. This verifies the producer candidate, not exact-head CI for this branch. |
| Contracts | [DATA_OPS_V2.md](../../../contracts/DATA_OPS_V2.md) v2.3.0; [DATA_OPS_V2_FIXTURES.json](../../../contracts/DATA_OPS_V2_FIXTURES.json); [INGEST_V2.md](../../../contracts/INGEST_V2.md) v2.2.0 |
| Ordered migrations | 001–004; exact SHA-256 values are recorded in [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md) |
| Revalidated branch tip | `10a6969e16379db100085b223beebb48efae3781`; full backend 161 passed / 1 expected opt-in skip; disposable PostgreSQL/PostgREST/recovery integration 7 passed, including legacy expired-intent absence settlement, successor state/accounting preservation on cleanup and retry, terminal cleanup retry/newer-upload ownership, and actual upload completion racing document deletion in both controlled orders |
| Evidence | Local results and evidence IDs in [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md); exact-head GitHub CI remains pending |
| Consumer receipt | Local adapter and disposable PostgreSQL evidence only; no hosted consumer receipt or acceptance |
| Hosted environment | Not configured or tested; requires FINAL-05 authorization |
| English presentation | The slide summary and speaker notes were not present in the workspace; attachment discovery for the [FINAL-09 ClickUp task](https://app.clickup.com/t/z8q7hby8dr) was blocked by the previously reported daily API limit |

## Consumer actions

1. Use schema pin `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0` with migration
   001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`.
   The FINAL-03 producer CI is recorded above; its accepted disposable schema
   evidence is not hosted acceptance.
2. The FINAL-09 code was revalidated locally at code/test revision
   `10a6969e16379db100085b223beebb48efae3781`: 161 backend tests passed with
   one expected opt-in skip, and all 7 disposable PostgreSQL/PostgREST/recovery
   checks passed, including upload finalization lock ordering, the carried
   terminal-cleanup regression and legacy expired-intent compatibility. Exact-head
   GitHub CI remains pending; these local checks are not hosted acceptance.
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
7. Link the English slide summary and speaker notes from the ClickUp task
   record, and identify the 10/20/30-user and 100-user resource figures as
   estimates rather than observed measurements.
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
