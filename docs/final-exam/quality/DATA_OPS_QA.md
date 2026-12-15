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
| Upload capacity | Daily start limits remain; each in-flight upload charges a worst-case 10,000,000 bytes against serialized 40,000,000 per-owner and 700,000,000 shared limits |
| Upload reconciliation | Completed objects reconcile to actual bytes; failed and expired objects remain charged until exact-object absence is verified |
| Upload leases | Failure requires the matching live lease; completed retries return persisted READY with no lease and do not rewrite chunks |
| Metrics | Half-open windows, live registered traffic, separate non-live classes and explicit operator ACL |
| Cleanup | Tombstone/access revocation precedes leased work; exact Storage deletion is verified before completion; dependency failures remain retryable |
| Python adapters | RPC errors are surfaced; normalized search, idempotency, exact object keys and failure paths are tested |

## Automated evidence

| Check | Command | Observed result |
|---|---|---|
| Adapter unit tests | `backend/.venv/bin/python -m pytest backend/tests/test_v2_data_ops.py -q` | 8 passed |
| Schema and data-operations PostgreSQL integration | `SMARTCAMPUS_POSTGRES_TEST=1 backend/.venv/bin/python -m pytest backend/tests/test_v2_schema.py backend/tests/test_v2_schema_postgres.py -q` | 7 passed, including migration replay and account cleanup |
| Python compilation | `backend/.venv/bin/python -m compileall -q backend/app/data/rpc.py backend/app/data/search.py backend/app/data/usage.py backend/app/data/cleanup.py backend/tests/test_v2_data_ops.py backend/tests/test_v2_schema_postgres.py` | Passed |
| Backend regression | `backend/.venv/bin/python -m pytest backend/tests -q` | 159 passed, 1 opt-in PostgreSQL test skipped; separately run above |
| Diff whitespace validation | `git diff --check` | Passed |

FINAL-09 local port revision: `6b822dcf748bef76587ca872c7d52f7c59bf5396`.
The shared upload migration originated at FINAL-07 revision
`25dc13e67c1a9014c30e99a4e9d9d54f666cd81e` and its local FINAL-09 port is
`c497d4dd88531c18e4e9203875781c46ae2e8952`. Migration checksums:

| Migration | SHA-256 |
|---|---|
| `003_uploads.sql` | `49243eaef28ef7b1b598f310c2a1318925f99c7f85da139d97be5493c7fdcf9d` |
| `004_usage_search_cleanup.sql` | `24f194cac902ac448ccbf24579bc7f0a60b30bb1553f42bde1f1811bcf587d2a` |

Additional evidence for the FINAL-09 port:

| Evidence ID | Observed result |
|---|---|
| F09-CAPACITY-MERGE-PG-01 | Migration 004's daily-upload and processing limits coexist with FINAL-07 worst-case capacity accounting; 003–004 replay succeeds |
| F09-CAPACITY-OWNER-PG-01 | Concurrent near-limit reservations in the shared test harness cannot exceed the 40 MB owner cap |
| F09-CAPACITY-GLOBAL-PG-01 | Concurrent requests from distinct owners cannot exceed the 700 MB shared cap |
| F09-INGESTION-LEASE-PG-01 | Wrong/expired failure leases are rejected; a reclaimed live lease succeeds |
| F09-INGESTION-RETRY-PG-01 | Completion and retry return persisted READY/null lease and preserve the original chunk |
| F09-STORAGE-SCOPE-PG-01 | Other-bucket permissive policy remains effective for insert/select/update/delete |

Observed for FINAL-09 revision `6b822dcf748bef76587ca872c7d52f7c59bf5396`:

| Check | Result |
|---|---|
| Full backend suite | 159 passed, 1 opt-in PostgreSQL test skipped |
| Schema + disposable PostgreSQL integration | 7 passed, including migrations 001–004 replay |
| JSON fixture parse, Python compilation and `git diff --check` | Passed |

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
monitoring. The FINAL-09 local consumer port is complete; hosted consumer
receipt and acceptance remain outstanding.
