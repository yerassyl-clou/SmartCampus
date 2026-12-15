# FINAL-09 handoff

| Item | Value |
|---|---|
| State | implemented locally; pending independent review |
| Branch | `feature/FINAL-09-implement-retrieval` |
| Contract | `contracts/DATA_OPS_V2.md` v2.1.0 |
| Migration | `database/supabase/migrations/004_usage_search_cleanup.sql` |
| Python adapters | `backend/app/data/rpc.py`, `search.py`, `usage.py`, `cleanup.py` |
| Tests | `backend/tests/test_v2_data_ops.py`, `backend/tests/test_v2_schema_postgres.py` |
| QA record | `docs/final-exam/quality/DATA_OPS_QA.md` |
| Hosted environment | not configured or tested; requires FINAL-05 authorization |
| Downstream | V2 API/provider wiring and operational monitoring |

## Consumer actions

1. Review and pin the accepted revision; apply migrations 001–004 in order.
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

This branch does not contain API routes or concrete provider clients. Local
PostgreSQL and fake-adapter results do not establish hosted policy, provider,
cleanup or release acceptance.
