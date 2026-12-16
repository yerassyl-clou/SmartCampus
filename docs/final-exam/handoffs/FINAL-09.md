# FINAL-09 handoff

| Item | Value |
|---|---|
| State | FINAL-03 lifecycle/chunk correction propagated; scoped local checks include upload finalization lock-order regression; exact-head CI and independent review pending |
| Branch | `feature/FINAL-09-implement-retrieval` |
| Tested revision | `40dffc4477b16354ec0fcc8c5f91bf7db13feb14` |
| FINAL-09 QA revision | `fdf5209643e47aafd523b01ecc978571769c3a14` |
| FINAL-03 schema pin | `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`; migration 001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`; deterministic lifecycle and chunk checks propagated |
| FINAL-07 consumer pin | Tested code `d3368fa573ce217c5fa2636f41197a8978d464ba`; handoff `70a7cf2cc9c10de789b3eb80d3766599e05c993e`; QA `66bcc9cafa26f19285c7e22f2635edb99d2f0c2e`; local scoped verification passed, including completion/delete lock-order cases |
| Producer review gates | [FINAL-03 PR #68](https://github.com/yerassyl-clou/SmartCampus/pull/68), [FINAL-07 PR #69](https://github.com/yerassyl-clou/SmartCampus/pull/69), and [FINAL-09 PR #70](https://github.com/yerassyl-clou/SmartCampus/pull/70) still require exact-head CI/review for these refreshed pins |
| Contracts | [DATA_OPS_V2.md](../../../contracts/DATA_OPS_V2.md) v2.3.0; [DATA_OPS_V2_FIXTURES.json](../../../contracts/DATA_OPS_V2_FIXTURES.json); [INGEST_V2.md](../../../contracts/INGEST_V2.md) v2.2.0 |
| Ordered migrations | 001–004; exact SHA-256 values are recorded in [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md) |
| Evidence | Full backend 161 passed / 1 expected opt-in skip; disposable PostgreSQL/PostgREST/recovery integration 7 passed, including actual upload completion racing document deletion in both controlled orders; evidence IDs in [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md) |
| Consumer receipt | Local adapter and disposable PostgreSQL evidence only; no hosted consumer receipt or acceptance |
| Hosted environment | Not configured or tested; requires FINAL-05 authorization |
| English presentation | The slide summary and speaker notes were not present in the workspace; attachment discovery for the [FINAL-09 ClickUp task](https://app.clickup.com/t/z8q7hby8dr) was blocked by the previously reported daily API limit |

## Consumer actions

1. Recheck acceptance of FINAL-03 schema pin
   `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0` and FINAL-07 handoff
   `07361820721b167e8462a46a519bb2550360efd3` before treating downstream
   integration as accepted. Local branch refs and disposable tests are not
   evidence of producer acceptance.
2. Push/review the current FINAL-09 revision and rerun CI on its exact head.
   The local test results do not establish hosted acceptance.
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
