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
| Concurrent parent/child lifecycle | Dependent inserts lock active parents in the same course → document/thread order used by soft deletion; no active dependent remains after concurrent parent deletion |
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
| Concurrent lifecycle | `F03-LIFECYCLE-CONCURRENCY-01`, in `test_v2_schema_on_disposable_postgres` | Concurrent course deletion against deadline/thread/message writes, and document deletion against extracted-deadline writes, leave no active child after parent deletion; both interleavings pass |
| Existing behavior and file integrity | Full backend suite, JSON/CSV parsing, newline/trailing-whitespace checks | Passed |

## Tested revision and migration checksums

| Item | Value |
|---|---|
| Tested implementation revision | `44b85273aef9987e5ce55f05469ceeee1eee9d52` |
| `001_workspace.sql` SHA-256 | `028981919706a47d62fab2ce7a79e07e799771db8ea00c4820d40cec1ec529c9` |
| `002_grants.sql` SHA-256 | `5d4164198bcb575143b18a59ee240e423ee77bdbabbbdbe83b40b393d4bf0d19` |
| Pull-request CI integration step | `.github/workflows/pull-request.yml`, PostgreSQL/PostgREST/recovery integration |
| Prior exact-head CI | [Run 49514084972](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49514084972), passed for reviewed head `5ccb340`; it does not include revision `44b85273aef9987e5ce55f05469ceeee1eee9d52` |
| Subsequent CI startup failure | [Run 49538213681](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49538213681) failed during disposable PostgreSQL setup, before schema assertions: socket-based `pg_isready` could succeed against the image's temporary initialization server, which exits before the regular server starts. The readiness probe now checks TCP, which that temporary server does not listen on; local integration passes, but the hosted rerun is still pending. |

Hosted Supabase migration, Supabase-issued JWT behavior, hosted backup/restore,
and release authorization remain blocked until FINAL-05 approves an isolated
project. Local PostgREST and restore evidence are not hosted acceptance. The
implementation revision and migration checksums are also recorded in the
[FINAL-03 consumer handoff](../handoffs/FINAL-03.md).

## Targeted lifecycle correction verification

The corrected code pin is `44b85273aef9987e5ce55f05469ceeee1eee9d52`. On that
code, `backend/.venv/bin/python -m pytest backend/tests -q` passed with 135
passed and 1 expected opt-in skip. The disposable PostgreSQL command
`SMARTCAMPUS_POSTGRES_TEST=1 backend/.venv/bin/python -m pytest backend/tests/test_v2_schema.py backend/tests/test_v2_schema_postgres.py -q`
passed all 7 checks. The integration was repeated separately for the concurrent
lifecycle regression and passed. After CI run `49538213681` exposed the
socket-readiness race, the test was changed to poll the server over TCP. With
that fix, the same disposable integration command again passed all 7 checks,
and the full backend suite passed with 135 passed and 1 expected opt-in skip.
Python compilation and `git diff --check` passed. This is local evidence only;
exact-head hosted CI remains outstanding.
