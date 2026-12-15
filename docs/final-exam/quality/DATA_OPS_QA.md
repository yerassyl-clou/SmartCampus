# FINAL-09 data operations QA

## Scope and safety

The PostgreSQL integration test replays migrations 001–004 in a disposable
PostgreSQL 16 Docker container with synthetic Auth and Storage schemas. Python
unit tests use fake RPC, Storage and Auth adapters. No hosted Supabase project,
real account, provider credential, personal document or production Storage
object is used.

## Required behavior

| Area | Verification |
|---|---|
| Retrieval | Ready, non-deleted chunks are owner/course scoped, ranked, bounded to four, and preserve source locators |
| AI ledger | Idempotent reservations, one provider-send transition, settlement and uncertain-charge retention |
| Concurrency | Competing quota reservations serialize; rejected requests do not oversubscribe per-subject or global limits |
| Signup | Identity/operation replay is idempotent and admission caps are enforced |
| Upload capacity | Per-user starts/bytes, global bytes and daily/active processing limits are enforced |
| Metrics | Half-open windows, live registered traffic, separate non-live classes and explicit operator ACL |
| Cleanup | Tombstone/access revocation precedes leased work; exact Storage deletion is verified before completion; dependency failures remain retryable |
| Python adapters | RPC errors are surfaced; normalized search, idempotency, exact object keys and failure paths are tested |

## Automated evidence

| Check | Command | Observed result |
|---|---|---|
| Adapter unit tests | `backend/.venv/bin/python -m pytest backend/tests/test_v2_data_ops.py -q` | 8 passed |
| Schema and data-operations PostgreSQL integration | `SMARTCAMPUS_POSTGRES_TEST=1 backend/.venv/bin/python -m pytest backend/tests/test_v2_schema.py backend/tests/test_v2_schema_postgres.py -q` | 7 passed, including migration replay and account cleanup |
| Python compilation | `backend/.venv/bin/python -m compileall -q backend/app/data/rpc.py backend/app/data/search.py backend/app/data/usage.py backend/app/data/cleanup.py backend/tests/test_v2_data_ops.py backend/tests/test_v2_schema_postgres.py` | Passed |
| Backend regression | `backend/.venv/bin/python -m pytest backend/tests -q` | 158 passed, 1 opt-in PostgreSQL test skipped; separately run above |
| Diff whitespace validation | `git diff --check` | Passed |

The PostgreSQL integration is opt-in locally and has a dedicated CI step in
`.github/workflows/pull-request.yml`. The opt-in job ran explicitly above; the
skip in the default full-suite command is expected and is not used as
PostgreSQL evidence.

## Release gates and limitations

No hosted Supabase/PostgREST, Storage deletion, Auth Admin deletion, provider
dispatch, API route, or V2 end-to-end behavior is verified by this work.
FINAL-05 environment authorization and concrete route/provider adapters are
prerequisites. Synthetic PostgreSQL and fake adapters do not substitute for
two-account hosted RLS, remote cleanup receipts, or production quota
monitoring.
