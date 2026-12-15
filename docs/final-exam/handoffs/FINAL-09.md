# FINAL-09 handoff

| Item | Value |
|---|---|
| State | Local review corrections implemented and tested; not committed or pushed; independent review and exact-head CI remain pending |
| Branch | `feature/FINAL-09-implement-retrieval` |
| Tested base revision | `552ffd22e8b0ecda7d25e3fb132ddf8dcfd23239` |
| Tested source state | Base revision plus the working-tree changes listed in the [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md); this is not a commit or CI candidate |
| Local FINAL-03 branch tip | `5ccb340`; local branch reference only, not a confirmed accepted PR pin |
| Local FINAL-07 branch tip | `8ca1ab6`; local branch reference only, not a confirmed accepted PR pin |
| Producer review gates | [FINAL-03 PR #68](https://github.com/yerassyl-clou/SmartCampus/pull/68) and [FINAL-07 PR #69](https://github.com/yerassyl-clou/SmartCampus/pull/69) were pending at the last status check; acceptance and refreshed pins are outstanding |
| Contracts | [DATA_OPS_V2.md](../../../contracts/DATA_OPS_V2.md) v2.3.0; [DATA_OPS_V2_FIXTURES.json](../../../contracts/DATA_OPS_V2_FIXTURES.json); [INGEST_V2.md](../../../contracts/INGEST_V2.md) v2.2.0 |
| Ordered migrations | 001–004; exact SHA-256 values are recorded in [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md) |
| Evidence | Full backend 161 passed / 1 expected skip; disposable PostgreSQL integration 1 passed; evidence IDs in [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md) |
| Consumer receipt | Local adapter and disposable PostgreSQL evidence only; no hosted consumer receipt or acceptance |
| Hosted environment | Not configured or tested; requires FINAL-05 authorization |
| English presentation | The slide summary and speaker notes were not present in the workspace; attachment discovery for the [FINAL-09 ClickUp task](https://app.clickup.com/t/z8q7hby8dr) was blocked by the previously reported daily API limit |

## Consumer actions

1. Recheck acceptance and pin the corrected FINAL-03 and FINAL-07 producer
   revisions before rebasing this branch. The current local branch tips are
   not evidence of producer acceptance.
2. Commit this tested working tree and rerun CI on the exact commit before
   submitting it for review. The current test results do not describe an
   immutable commit or hosted acceptance.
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

This branch does not contain API routes or concrete provider clients. Local
PostgreSQL and fake-adapter results do not establish hosted policy, provider,
cleanup or release acceptance.
