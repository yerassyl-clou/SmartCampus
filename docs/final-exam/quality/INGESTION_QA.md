# FINAL-07 ingestion QA

## Scope and safety

Tests use generated PDF/DOCX documents, synthetic UUID owners, an in-memory
object-store fixture and a disposable local PostgreSQL database with minimal
`auth`/`storage` schema stubs. No hosted project, real account, credential,
personal document or production Storage object was used.

## Required behavior

| Case | Expected |
|---|---|
| Empty PostgreSQL, apply and replay migrations 001–003 | Success, no duplicate policies or metadata |
| Reservation | Authenticated active owner only; same-owner course/document; idempotent operation; mismatched reuse denied |
| Capacity reservation | Every in-flight upload charges 10,000,000 bytes; serialized per-owner (40,000,000) and shared (700,000,000) limits reject concurrent overcommit |
| Byte and bucket limits | Greater than 10,000,000 denied; bucket cap is exactly 10,000,000 |
| Storage isolation | Private bucket; unreserved/cross-owner access denied; unique key disallows overwrite; resumable update allowed only before processing claim; unrelated buckets retain their own policies |
| Finalize lease | A live lease excludes another worker; wrong and expired leases cannot fail; an expired processing lease can be reclaimed |
| Parser | PDF page and DOCX paragraph/table locators; actual stored bytes and hash persisted; malformed, encrypted, mismatched and textless files rejected |
| Limits | Actual file bytes, PDF pages, DOCX archive expansion, extracted characters and chunk count are bounded |
| Completion/retry | Completion and retry return persisted READY with null lease; retry does not replace chunks; failure requires the current live lease |
| Cleanup | Failed and expired reservations remain charged while the exact object exists; the charge is released only after object deletion and verified absence |
| Parent lifecycle | Corrected FINAL-03 locks serialize inserts; ordinary linked edits do not acquire parent locks after child-row locks; unsupported parent-link changes are rejected |
| Chunk lifecycle | Service-role chunk insertion is guarded by active course/document locks and is covered against document deletion in both transaction orders |

## Automated evidence

| Check | Command | Expected result |
|---|---|---|
| Parser, contract and repository tests | `backend/.venv/bin/python -m pytest backend/tests/test_v2_ingestion.py -q` | All pass |
| Schema + upload PostgreSQL integration | `SMARTCAMPUS_POSTGRES_TEST=1 backend/.venv/bin/python -m pytest backend/tests/test_v2_schema.py backend/tests/test_v2_schema_postgres.py -q` | Disposable PostgreSQL tests pass |
| Backend regression | `backend/.venv/bin/python -m pytest backend/tests -q` | Existing tests remain green |
| Migration checksums | `shasum -a 256 database/supabase/migrations/001_workspace.sql database/supabase/migrations/003_uploads.sql` | 001 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`; current 003 `e7308b0987cc3b5ef79a3b9c2f86f6c270bb96dda68d4d2c9188d0649af69e1c`. Prior 003 digest `891d39c4481ba3bec947d077ef47960c07e4ca0f43888d5dc163faf3c66b7076` is historical. |

Published tested implementation:
[`3cd3edde35fc4966ffc506d25172b37e61625f0b`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b).
Exact CI receipt: [Run 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566)
passed on merge candidate `96cfe4c0`. The earlier [run 49811831990](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49811831990)
on `5c156ac2782783c0a06b3181c837a1694c79272a` is historical and predates the
legacy-intent compatibility correction.

Documentation review: [Run 49831736427](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49831736427)
passed for the two-file docs-only delta at reviewed head
`57f33dde94052aa40171bafa67216a4d85c9420d`. The later recipient-row and
reference corrections are not covered by that run. No tests were rerun solely
for this documentation update.

Evidence IDs for the published tested implementation:

| Evidence ID | Observed result |
|---|---|
| F07-RPC-CONTRACT-01 | JSON fixture arguments match named SQL parameters; response types and stable SQLSTATE/message errors match migration definitions |
| F07-CAPACITY-OWNER-PG-01 | Two concurrent 1-byte requests at the per-owner boundary yield exactly one 10 MB reservation and one `user_storage_quota_reached` |
| F07-CAPACITY-GLOBAL-PG-01 | Two owners racing at the shared boundary yield exactly one reservation; charged bytes reach 700 MB, not above it |
| F07-IDEMPOTENCY-PG-01 | Repeating the same operation returns the same intent and does not add a reservation |
| F07-CLEANUP-PG-01 | Expired and failed objects remain charged until the exact object is removed and absence is verified; failed document state is retained |
| F07-LEASE-PG-01 | Wrong and expired lease failures are rejected; reclaiming with a live lease permits one failure transition |
| F07-READY-RETRY-PG-01 | First completion and retry return READY with null lease; retry leaves the original chunk unchanged |
| F07-STORAGE-SCOPE-PG-01 | Insert, select, update and delete on a second bucket continue to work under its independent permissive policy |
| F07-MIGRATION-REPLAY-PG-01 | Migrations 001–003 apply and replay successfully in disposable PostgreSQL, including recreation of the changed completion return type |
| F03-LIFECYCLE-ORDER-PG-01 | Deadline/thread/message and extracted-deadline/chunk inserts are independently exercised with writer-first and delete-first lock ordering; no active child remains |
| F03-LIFECYCLE-EDIT-DELETE-PG-01 | Deadline edits, thread renames, and deadline deletion race against course deletion in controlled order without a parent/child lock cycle |
| F07-FINALIZE-CHUNK-LIFECYCLE-PG-01 | `complete_document_upload` inserts chunks under the same course → document trigger locks; writer-first completion is swept by document deletion, while delete-first completion rejects the inactive parent; no active chunk remains |
| F07-CLEANUP-02-PG-01 | Disposable migration/replay acceptance: a pre-existing `expired` intent without an absence receipt records verified absence and settles only its own accounting without writing document state; the successor intent, document state, and successor charge remain unchanged on first cleanup and retry |

Previously recorded local test results for earlier revisions:

| Check | Result |
|---|---|
| Parser, contract and repository tests | 16 passed |
| Schema + upload PostgreSQL integration, including migration replay, deterministic lifecycle ordering, ordinary edits/deletes, direct chunk insertion, upload finalization races and terminal cleanup retry | 7 passed on earlier revision; not a new rerun for the current documentation update |
| Full backend suite | 151 passed, 1 opt-in PostgreSQL test skipped; the opt-in PostgreSQL test was separately run and passed |
| JSON fixture parse, Python compilation and `git diff --check` | Passed |
| Full backend suite on corrected FINAL-03 lifecycle/chunk pin | 151 passed, 1 opt-in PostgreSQL test skipped |

Hosted Supabase/PostgREST, native TUS interruption/resume, actual 10 MB network
transfer, provider Auth, Vercel body limits and production cleanup are not
verified. FINAL-05 authorization and downstream API/provider integration are
prerequisites. The passing [FINAL-07 run 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566)
is on merge candidate `96cfe4c0`; the published tested implementation is
`3cd3edde35fc4966ffc506d25172b37e61625f0b`. No tests were rerun solely to
update these documents. The local producer check most relevant to this consumer is
FINAL-03 CI [49543122254](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49543122254)
on accepted producer head `c4df5cce9629b1fdef1e621eba3254998eccdfbb`;
FINAL-03 candidate CI
[49794045688](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49794045688)
also passed on `c9c58328fb772366cc66ba5dc35019c2050ae958`. These runs verify the producer candidate, not this consumer head. The older
local FINAL-07 branch evidence below records historical test results; exact
consumer acceptance is represented by the linked run above, not by those older
local runs. Hosted consumer acceptance remains outstanding.
Synthetic PostgreSQL RLS does not substitute for hosted Storage policy
acceptance.
The exact two-account hosted Storage isolation and 10 MB TUS resume remain
unverified; both require FINAL-05 authorization and recorded evidence.

The FINAL-03 tested schema/code pin is
`6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`, with migration 001 SHA-256
`11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`.
Upload-finalization lock ordering is covered by `F07-FINALIZE-CHUNK-LIFECYCLE-PG-01`.
Historical FINAL-07 commit `6e07087c3a53764705c07478c8e13cd6ff2c1b18` updated
migration 003 and introduced cleanup lifecycle coverage. The full backend
suite passed with 151 passed and 1 expected opt-in skip; the disposable
PostgreSQL/PostgREST/recovery integration passed all 7 checks. The integration
test source SHA-256 is
`6f4529a6cf8246e4c3fa8cd9a789a013404e9d148be1ed8dd05db1521b5042ec`.
Those results are historical local evidence and are superseded for published
implementation identification by `3cd3edde35fc4966ffc506d25172b37e61625f0b`
and CI run 49817191566.

## Offline-only closeout and recipient fallback

Proposed offline-only fallback; coordinator approval pending. Use the published
immutable tested pin, generated fixtures and disposable PostgreSQL only. Keep
hosted two-account Storage isolation and 10 MB TUS resume unverified and on
HOLD until FINAL-05 authorizes the environment and evidence is collected.
Synthetic PostgreSQL/RLS evidence is not hosted acceptance. This fallback does
not authorize a merge, task completion or public release. This QA accompanies
[FINAL-07 PR #69](https://github.com/yerassyl-clou/SmartCampus/pull/69); this
pass does not merge it or mark the task Done.

As of 2026-12-16 (Asia/Almaty), recipient acceptance for FINAL-10, FINAL-11,
FINAL-13 and FINAL-14 has not been verified. See the dated receipt table in the
[FINAL-07 handoff](../handoffs/FINAL-07.md);
each recipient must record its own receipt against the pinned implementation.
