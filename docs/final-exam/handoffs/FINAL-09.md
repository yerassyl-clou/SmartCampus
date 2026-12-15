# FINAL-09 handoff

| Item | Value |
|---|---|
| State | implemented locally; pending independent review and exact-head CI |
| Branch | `feature/FINAL-09-implement-retrieval` |
| Code revision | `6b822dcf748bef76587ca872c7d52f7c59bf5396` |
| FINAL-07 source | `25dc13e67c1a9014c30e99a4e9d9d54f666cd81e`, ported as `c497d4dd88531c18e4e9203875781c46ae2e8952` |
| Contracts | `contracts/DATA_OPS_V2.md` v2.2.0; `contracts/INGEST_V2.md` v2.2.0 and `contracts/INGEST_V2_FIXTURES.json` |
| Migrations | `003_uploads.sql` SHA-256 `49243eaef28ef7b1b598f310c2a1318925f99c7f85da139d97be5493c7fdcf9d`; `004_usage_search_cleanup.sql` SHA-256 `24f194cac902ac448ccbf24579bc7f0a60b30bb1553f42bde1f1811bcf587d2a` |
| Python adapters | `backend/app/data/rpc.py`, `search.py`, `usage.py`, `cleanup.py` |
| Tests | `backend/tests/test_v2_data_ops.py`, `backend/tests/test_v2_schema_postgres.py` |
| QA records | `docs/final-exam/quality/DATA_OPS_QA.md`, `docs/final-exam/quality/INGESTION_QA.md` |
| FINAL-09 consumer receipt | Local port and disposable PostgreSQL verification complete; no hosted consumer receipt or acceptance |
| Hosted environment | not configured or tested; requires FINAL-05 authorization |
| Downstream | V2 API/provider wiring and operational monitoring |

## Consumer actions

1. Review and pin code revision `6b822dcf748bef76587ca872c7d52f7c59bf5396`;
   apply migrations 001–004 in order. This is local evidence, not an accepted
   or hosted revision.
2. Keep `owner_key` sourced only from verified Auth context. Do not expose
   service-role RPC credentials or ledger/cleanup tables to clients.
3. Before any AI provider call, require a newly created reservation and a
   successful send-once transition. Settle known outcomes; preserve uncertain
   token charges after ambiguous provider failures.
4. Implement production `RpcClient`, private Storage cleanup and Auth Admin
   adapters in the approved FINAL-05 environment. Treat remote dependency
   failure as retryable; never finalize deletion without verified object
   absence.
5. Exercise two-account retrieval isolation, concurrent quota contention,
   actual Storage/Auth cleanup and provider failure handling in an authorized
   disposable hosted environment before release.
6. Use the named arguments, result fields and SQLSTATE/message fixtures in
   `contracts/INGEST_V2_FIXTURES.json` for the FINAL-09 upload adapter. A
   successful local port does not replace a downstream receipt or hosted test.

This branch does not contain API routes or concrete provider clients. Local
PostgreSQL and fake-adapter results do not establish hosted policy, provider,
cleanup or release acceptance.
