# FINAL-09 handoff

| Item | Value |
|---|---|
| State | FINAL-09 corrections and propagated FINAL-03 lifecycle pin are committed locally; not pushed; independent review and exact-head CI remain pending |
| Branch | `feature/FINAL-09-implement-retrieval` |
| Tested revision | `bd20e996d1ee79a6e0eaf70ba9effeb07f61957e` |
| FINAL-03 schema pin | Candidate `44b85273aef9987e5ce55f05469ceeee1eee9d52`; migration 001 SHA-256 `028981919706a47d62fab2ce7a79e07e799771db8ea00c4820d40cec1ec529c9`; propagated with concurrent lifecycle regression coverage |
| Local FINAL-07 branch tip | `466fd01603404934e4d5eb04f736f7232dd83f38`; local branch reference only, not a confirmed accepted PR pin |
| Producer review gates | [FINAL-03 PR #68](https://github.com/yerassyl-clou/SmartCampus/pull/68) and [FINAL-07 PR #69](https://github.com/yerassyl-clou/SmartCampus/pull/69) were pending at the last status check; acceptance and refreshed pins are outstanding |
| Contracts | [DATA_OPS_V2.md](../../../contracts/DATA_OPS_V2.md) v2.3.0; [DATA_OPS_V2_FIXTURES.json](../../../contracts/DATA_OPS_V2_FIXTURES.json); [INGEST_V2.md](../../../contracts/INGEST_V2.md) v2.2.0 |
| Ordered migrations | 001–004; exact SHA-256 values are recorded in [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md) |
| Evidence | Full backend 161 passed / 1 expected opt-in skip; disposable PostgreSQL integration 7 passed; evidence IDs in [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md) |
| Consumer receipt | Local adapter and disposable PostgreSQL evidence only; no hosted consumer receipt or acceptance |
| Hosted environment | Not configured or tested; requires FINAL-05 authorization |
| English presentation | The slide summary and speaker notes were not present in the workspace; attachment discovery for the [FINAL-09 ClickUp task](https://app.clickup.com/t/z8q7hby8dr) was blocked by the previously reported daily API limit |

## Consumer actions

1. Recheck acceptance of the FINAL-03 candidate pin and FINAL-07 producer
   revision before treating downstream integration as accepted. Local branch
   refs and disposable tests are not evidence of producer acceptance.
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

This branch does not contain API routes or concrete provider clients. Local
PostgreSQL and fake-adapter results do not establish hosted policy, provider,
cleanup or release acceptance.
