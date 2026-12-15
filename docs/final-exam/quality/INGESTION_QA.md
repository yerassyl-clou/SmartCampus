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
| Byte and bucket limits | Exact 10,000,000 accepted at reservation boundary; greater value denied; bucket cap is exactly 10,000,000 |
| Storage isolation | Private bucket; unreserved/cross-owner access denied; unique key disallows overwrite; resumable update allowed only before processing claim |
| Finalize lease | A live lease excludes another worker; stale lease can be reclaimed; writes freeze once processing starts |
| Parser | PDF page and DOCX paragraph/table locators; actual stored bytes and hash persisted; malformed, encrypted, mismatched and textless files rejected |
| Limits | Actual file bytes, PDF pages, DOCX archive expansion, extracted characters and chunk count are bounded |
| Completion/retry | Chunks and source metadata commit atomically; ready finalize is idempotent; failure records stable code |
| Cleanup | Expired reservation is released only after the exact object is absent |

## Automated evidence

| Check | Command | Expected result |
|---|---|---|
| Parser, contract and repository tests | `backend/.venv/bin/python -m pytest backend/tests/test_v2_ingestion.py -q` | All pass |
| Schema + upload PostgreSQL integration | `SMARTCAMPUS_POSTGRES_TEST=1 backend/.venv/bin/python -m pytest backend/tests/test_v2_schema.py backend/tests/test_v2_schema_postgres.py -q` | Disposable PostgreSQL tests pass |
| Backend regression | `backend/.venv/bin/python -m pytest backend/tests -q` | Existing tests remain green |

Observed on 2026-12-15:

| Check | Result |
|---|---|
| Parser, contract and repository tests | 15 passed |
| Schema + upload PostgreSQL integration, including migration replay | 7 passed |
| Full backend suite | 150 passed, 1 opt-in PostgreSQL test skipped; that PostgreSQL test was separately run and passed |
| Python compilation and `git diff --check` | Passed |

Hosted Supabase/PostgREST, native TUS interruption/resume, actual 10 MB network
transfer, provider Auth, Vercel body limits and production cleanup are not
verified. FINAL-05 authorization and FINAL-09 API/provider adapter are
prerequisites. Synthetic PostgreSQL RLS does not substitute for hosted Storage
policy acceptance.
