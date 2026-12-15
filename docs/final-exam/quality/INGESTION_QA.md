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

## Automated evidence

| Check | Command | Expected result |
|---|---|---|
| Parser, contract and repository tests | `backend/.venv/bin/python -m pytest backend/tests/test_v2_ingestion.py -q` | All pass |
| Schema + upload PostgreSQL integration | `SMARTCAMPUS_POSTGRES_TEST=1 backend/.venv/bin/python -m pytest backend/tests/test_v2_schema.py backend/tests/test_v2_schema_postgres.py -q` | Disposable PostgreSQL tests pass |
| Backend regression | `backend/.venv/bin/python -m pytest backend/tests -q` | Existing tests remain green |
| Migration checksum | `shasum -a 256 database/supabase/migrations/003_uploads.sql` | `49243eaef28ef7b1b598f310c2a1318925f99c7f85da139d97be5493c7fdcf9d` |

Code revision: `25dc13e67c1a9014c30e99a4e9d9d54f666cd81e`.

Evidence IDs for that revision:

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

Observed for this revision:

| Check | Result |
|---|---|
| Parser, contract and repository tests | 16 passed |
| Schema + upload PostgreSQL integration, including migration replay | 7 passed |
| Full backend suite | 151 passed, 1 opt-in PostgreSQL test skipped; the opt-in PostgreSQL test was separately run and passed |
| JSON fixture parse, Python compilation and `git diff --check` | Passed |
| Concurrent FINAL-03 lifecycle regression on FINAL-07 | 7 disposable PostgreSQL checks passed with corrected migration 001; concurrent course/document deletion leaves no active dependent rows |

Hosted Supabase/PostgREST, native TUS interruption/resume, actual 10 MB network
transfer, provider Auth, Vercel body limits and production cleanup are not
verified. FINAL-05 authorization and FINAL-09 API/provider adapter are
prerequisites. FINAL-09 port commit
`c497d4dd88531c18e4e9203875781c46ae2e8952`, including migration 004 alignment
at `6b822dcf748bef76587ca872c7d52f7c59bf5396`, was separately verified with
159 backend tests and 7 disposable PostgreSQL integration checks. The local
consumer port is recorded; no hosted consumer receipt or acceptance exists.
Synthetic PostgreSQL RLS does not substitute for hosted Storage policy
acceptance.

The FINAL-03 lifecycle-concurrency correction is carried on this branch at
`babcde4cecd42e4ea7a96509392c2da6f59b143f`. Its FINAL-03 source candidate is
`44b85273aef9987e5ce55f05469ceeee1eee9d52`, with migration 001 SHA-256
`028981919706a47d62fab2ce7a79e07e799771db8ea00c4820d40cec1ec529c9`.
This is local disposable PostgreSQL evidence only; exact-head CI and producer
acceptance remain outstanding.
