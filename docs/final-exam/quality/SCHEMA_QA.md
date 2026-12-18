# FINAL-03 schema QA

## Scope and safety

The verification uses synthetic UUID accounts and a disposable local
PostgreSQL 16 database. It creates no hosted project, real user, Storage
bucket, or personal data. Supabase-specific `auth.users`, `auth.uid()`, and
API roles are stubbed only inside the disposable test database.

The opt-in integration also starts a disposable local PostgREST container with
synthetic HS256 JWTs for two test subjects, then performs a custom-format
`pg_dump` and restores it into a separate disposable database. This verifies
local API/RLS and backup/restore paths only; no hosted Supabase project,
production backup, or real user token is involved.

## Required checks

| Case | Expected result |
|---|---|
| Migration order 001 then 002 on empty DB | Both succeed; rerun succeeds without duplicate policies/triggers |
| Auth user inserted | Exactly one default, non-admin, unconsented profile is provisioned |
| Anonymous access | Cannot read or write personal tables or call mutation RPCs |
| Authenticated without consent | Profile readable; personal data reads and writes denied |
| Notice rotation | Previously accepted version becomes invalid in the shared authorization predicate and locked create RPCs; only renewed consent restores access |
| Owner A after accepting consent | Own course/document operations succeed |
| Owner B or forged owner/parent ID | Cross-owner read, update, and composite parent links denied |
| Profile protected fields | Authenticated update/insert of `is_admin`, consent, status denied |
| Course quota | 10 active courses succeed; 11th fails with `course_cap_reached`; tombstone frees capacity |
| Document quota | 5 active documents in a course succeed; 6th fails with `document_cap_reached`; tombstone frees capacity |
| Concurrent quota requests | Serialized transaction/RPC never commits above either cap |
| Logical deletion | Document/course descendants are tombstoned atomically and hidden from ordinary reads |
| Source and active-parent lifecycle | Cross-course extracted source and inactive linked parents are rejected; manual deadlines and course-less threads are supported |
| Concurrent parent/child lifecycle | New linked inserts lock parents in course → document/thread order. Ordinary updates that preserve links validate active parents without taking parent locks; parent-link changes are rejected. Soft deletion uses course → document order. |
| Chunk lifecycle | Service-role chunk inserts lock the active course then document; a concurrent document/course deletion either waits for the insert and tombstones the chunk or completes first and causes the insert to fail |
| Grants | No schema-wide revokes; service role has column-scoped INSERT only on chunks/messages and no reads |

## Observed results

Environment: Docker 29.3.1, disposable `postgres:16-alpine` and
`postgrest/postgrest:v12.2.3`, synthetic `auth.users` and `auth.uid()` stubs,
and two synthetic HS256 JWT subjects. No hosted project or personal data.

| Check | Command / evidence | Result |
|---|---|---|
| Schema and repository unit tests | `backend/.venv/bin/python -m pytest backend/tests/test_v2_schema.py -q` | 6 passed |
| Consent rotation | `F03-LOCAL-CONSENT-01`, in `test_v2_schema_on_disposable_postgres` | Stale consent denies access and locked course creation; current-version renewal restores it |
| Source and lifecycle constraints | `F03-LOCAL-LIFECYCLE-01`, in `test_v2_schema_on_disposable_postgres` | Cross-course source and inactive parents rejected; manual deadlines and course-less threads covered |
| Two-account API/RLS | `F03-POSTGREST-2ACC-01`, disposable PostgREST and synthetic JWTs in `test_v2_schema_on_disposable_postgres` | Live local PostgREST queries return only the authenticated subject's active courses |
| Backup/recovery | `F03-RESTORE-01`, custom-format `pg_dump` restored by `pg_restore` into `recovery_check` | Restored profiles and current consent policy verified from the separate database |
| Disposable PostgreSQL integration | `SMARTCAMPUS_POSTGRES_TEST=1 backend/.venv/bin/python -m pytest backend/tests/test_v2_schema.py backend/tests/test_v2_schema_postgres.py -q` | 7 passed, including local PostgREST and recovery |
| Full backend regression | `backend/.venv/bin/python -m pytest backend/tests -q` | 135 passed, 1 opt-in PostgreSQL test skipped; integration run separately |
| Migration replay | Integration test applies 001/002 to an empty DB, then reapplies both | Passed |
| Auth, profile, and consent | Synthetic signup provisions a default profile; stale notice consent, unconsented mutation, and client admin-field update are denied | Passed |
| Ownership | Two synthetic actors; cross-owner reads are empty, forged RPC parent is rejected, and composite FK rejects a cross-owner document/course link | Passed |
| Quotas | 10th course and 5th document succeed; next inserts fail; two concurrent requests at each boundary commit only one row | Passed |
| Lifecycle and roles | Course/document/deadline tombstones; parent-linked writes are rejected after deletion; course-less threads and their messages remain; anon denied; message writes are service-role INSERT-only | Passed |
| Existing behavior and file integrity | Full backend suite, JSON/CSV parsing, newline/trailing-whitespace checks | Passed |
| FINAL-09 downstream regression | `feature/FINAL-09-implement-retrieval`, `backend/.venv/bin/python -m pytest backend/tests -q` | 158 passed, 1 opt-in PostgreSQL test skipped |
| FINAL-09 downstream integration | `SMARTCAMPUS_POSTGRES_TEST=1 backend/.venv/bin/python -m pytest backend/tests/test_v2_schema.py backend/tests/test_v2_schema_postgres.py -q` | 7 passed with FINAL-09 migrations and account-cleanup coverage |
| Deterministic lifecycle ordering | `F03-LIFECYCLE-CONCURRENCY-01`, in `test_v2_schema_on_disposable_postgres` | For course deadline/thread/message inserts and document extracted-deadline/chunk inserts, the test independently pauses the first transaction after it acquires locks, then starts the competing deletion/insertion. Writer-first commits are swept by deletion; delete-first commits cause the insert to reject the inactive parent. No active child remains |
| Ordinary edits and deletion | `F03-LIFECYCLE-EDIT-DELETE-01`, in `test_v2_schema_on_disposable_postgres` | Deadline edits, thread renames, and `delete_owned_deadline` race against course deletion in controlled writer-first and delete-first order; no parent/child lock cycle occurs, and no active child remains |
| Existing behavior and file integrity | Full backend suite, JSON/CSV parsing, newline/trailing-whitespace checks | Passed |
| FINAL-07 upload-finalization integration | Local FINAL-07 code `d3368fa573ce217c5fa2636f41197a8978d464ba`; `F07-FINALIZE-CHUNK-LIFECYCLE-PG-01` | 151 backend tests passed, 1 expected opt-in skip; 7 disposable PostgreSQL checks passed. The actual `complete_document_upload` RPC is tested against document deletion in both controlled lock orders; no active chunk remains |
| FINAL-09 upload-finalization integration | Local FINAL-09 code `40dffc4477b16354ec0fcc8c5f91bf7db13feb14`; `F07-FINALIZE-ORDER-PG-01` | 161 backend tests passed, 1 expected opt-in skip; 7 disposable PostgreSQL/PostgREST/recovery checks passed. The actual completion RPC completes before deletion or rejects after deletion; no active chunk remains |

## Tested revision and migration checksums

| Item | Value |
|---|---|
| Tested implementation revision | `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0` (`fix(schema): serialize lifecycle edits and chunk writes`) |
| PostgreSQL regression source SHA-256 | `8620fe1426b6e5145375d07aeaacd9e278bebe84af64a3ed5a196147221b199b` |
| `001_workspace.sql` SHA-256 | `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887` |
| `002_grants.sql` SHA-256 | `5d4164198bcb575143b18a59ee240e423ee77bdbabbbdbe83b40b393d4bf0d19` |
| Pull-request CI integration step | `.github/workflows/pull-request.yml`, PostgreSQL/PostgREST/recovery integration |
| Latest successful PR verification before this correction | [Run 49539190448](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49539190448) passed for head `a426e12073cee433cf205f05371a9febc913add0`: 135 backend passed, 1 opt-in skip, 7 PostgreSQL/PostgREST/recovery checks, frontend build and 85 browser tests. It predates revision `6093f80`. |
| Prior CI startup failure | [Run 49538213681](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49538213681) failed during disposable PostgreSQL setup before schema assertions. Its socket-readiness race was fixed by polling TCP and passed in the successful run above. |

Hosted Supabase migration, Supabase-issued JWT behavior, hosted backup/restore,
and release authorization remain blocked until FINAL-05 approves an isolated
project. Local PostgREST and restore evidence are not hosted acceptance. The
implementation revision and migration checksums are also recorded in the
[FINAL-03 consumer handoff](../handoffs/FINAL-03.md).

## Targeted lifecycle correction verification

The current corrected code pin is
`6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`. On that code,
`backend/.venv/bin/python -m pytest backend/tests -q` passed with 135 passed
and 1 expected opt-in skip. The disposable PostgreSQL command
`SMARTCAMPUS_POSTGRES_TEST=1 backend/.venv/bin/python -m pytest backend/tests/test_v2_schema.py backend/tests/test_v2_schema_postgres.py -q`
passed all 7 checks, including deterministic writer-first/delete-first
interleavings for all linked insert types, ordinary edits/deletes, and chunk
tombstoning. Python compilation and `git diff --check` passed. This is local
evidence only; exact-head hosted CI for
`6093f8084f1e4aa6689ac8770a33cea9b10c1bd0` remains outstanding.
