# FINAL-03 schema QA

## Scope and safety

The verification uses synthetic UUID accounts and a disposable local
PostgreSQL 16 database. It creates no hosted project, real user, Storage
bucket, or personal data. Supabase-specific `auth.users`, `auth.uid()`, and
API roles are stubbed only inside the disposable test database.

## Required checks

| Case | Expected result |
|---|---|
| Migration order 001 then 002 on empty DB | Both succeed; rerun succeeds without duplicate policies/triggers |
| Auth user inserted | Exactly one default, non-admin, unconsented profile is provisioned |
| Anonymous access | Cannot read or write personal tables or call mutation RPCs |
| Authenticated without consent | Profile readable; personal data reads and writes denied |
| Owner A after accepting consent | Own course/document operations succeed |
| Owner B or forged owner/parent ID | Cross-owner read, update, and composite parent links denied |
| Profile protected fields | Authenticated update/insert of `is_admin`, consent, status denied |
| Course quota | 10 active courses succeed; 11th fails with `course_cap_reached`; tombstone frees capacity |
| Document quota | 5 active documents in a course succeed; 6th fails with `document_cap_reached`; tombstone frees capacity |
| Concurrent quota requests | Serialized transaction/RPC never commits above either cap |
| Logical deletion | Document/course descendants are tombstoned atomically and hidden from ordinary reads |
| Grants | No schema-wide revokes; service role has column-scoped INSERT on chunks/messages and no reads |

## Observed results

Environment: Docker 29.3.1, disposable `postgres:16-alpine`, synthetic
`auth.users` and `auth.uid()` stubs. The database is not a hosted Supabase
project; this does not verify Supabase Auth, PostgREST, or hosted policies.

| Check | Command / evidence | Result |
|---|---|---|
| Schema and repository unit tests | `backend/.venv/bin/python -m pytest backend/tests/test_v2_schema.py -q` | 6 passed |
| Disposable PostgreSQL integration | `SMARTCAMPUS_POSTGRES_TEST=1 backend/.venv/bin/python -m pytest backend/tests/test_v2_schema.py backend/tests/test_v2_schema_postgres.py -q` | 7 passed |
| Full backend regression | `backend/.venv/bin/python -m pytest backend/tests -q` | 135 passed, 1 opt-in PostgreSQL test skipped |
| Migration replay | Integration test applies 001/002 to an empty DB, then reapplies both | Passed |
| Auth, profile, and consent | Synthetic signup provisions a default profile; stale consent, unconsented mutation, and client admin-field update are denied | Passed |
| Ownership | Two synthetic actors; cross-owner reads are empty, forged RPC parent is rejected, and composite FK rejects a cross-owner document/course link | Passed |
| Quotas | 10th course and 5th document succeed; next inserts fail; two concurrent requests at each boundary commit only one row | Passed |
| Lifecycle and roles | Course/document/deadline tombstones; descendants become unavailable; anon denied; message writes work only through service role, which has no read grant | Passed |
| Existing behavior and file integrity | Full backend suite, JSON/CSV parsing, newline/trailing-whitespace checks | Passed |

Hosted Supabase migration, actual PostgREST behavior, hosted backup/restore,
and release authorization remain blocked until FINAL-05 approves an isolated
project. The checked-out branch has no committed revision SHA yet; consumers
must wait for the reviewed commit before integrating.
