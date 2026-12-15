# FINAL-07 handoff

| Item | Value |
|---|---|
| State | implemented locally; pending independent review and exact-head CI |
| Branch | `feature/FINAL-07-document-ingestion` |
| Code revision | `25dc13e67c1a9014c30e99a4e9d9d54f666cd81e` |
| FINAL-03 schema pin | Candidate `44b85273aef9987e5ce55f05469ceeee1eee9d52`; migration 001 SHA-256 `028981919706a47d62fab2ce7a79e07e799771db8ea00c4820d40cec1ec529c9`; local concurrent lifecycle integration passed on this branch |
| Contract | `contracts/INGEST_V2.md` v2.2.0; named RPC fixtures in `contracts/INGEST_V2_FIXTURES.json` |
| Migration | `database/supabase/migrations/003_uploads.sql`; SHA-256 `49243eaef28ef7b1b598f310c2a1318925f99c7f85da139d97be5493c7fdcf9d` |
| Python modules | `backend/app/data/upload_repository.py`, `backend/app/services/document_ingestion.py` |
| Verification | 151 backend tests passed, one expected opt-in test skipped; disposable PostgreSQL schema/upload/lifecycle integration passed (7 checks); exact-head CI for this propagated pin remains pending |
| Hosted environment | not configured or tested; requires FINAL-05 authorization |
| FINAL-09 consumer receipt | Local port at `c497d4dd88531c18e4e9203875781c46ae2e8952`, integrated with migration 004 at `6b822dcf748bef76587ca872c7d52f7c59bf5396`; 159 backend tests and 7 disposable PostgreSQL checks passed. Hosted receipt/acceptance is outstanding. |
| Downstream | FINAL-09 API/provider adapter; FINAL-10/11/13/14 consume stable statuses, errors and locators |

### Consumer actions

1. Review code revision `25dc13e67c1a9014c30e99a4e9d9d54f666cd81e` together
   with FINAL-03 schema pin `44b85273aef9987e5ce55f05469ceeee1eee9d52`.
   The latter is a tested local candidate, not an accepted or hosted revision.
2. Verify FINAL-05's approved project, Auth subject mapping, private bucket and
   TUS support before creating a hosted bucket or testing provider behavior.
3. Implement `UploadRepository` and `PrivateObjectStore` adapters in the
   authorized API/worker. Keep file bytes out of application request bodies;
   user uploads directly to Storage over TUS using the reservation key.
4. Run two-account policy tests and real 10,000,000-byte TUS tests only in an
   authorized disposable environment. Do not treat synthetic PostgreSQL proof
   as hosted acceptance.
5. Cleanup must delete the exact private object before
   `release_expired_document_upload` can release an expired reservation.
   Reservations charge 10,000,000 bytes until completion reconciles them to
   actual storage or absence is verified. Per-owner and shared capacity limits
   are 40,000,000 and 700,000,000 bytes respectively. Deduplication is scoped
   to operation idempotency and one live intent per document, not file content.
   Course and account deletion still require a separately verified blob-cleanup
   receipt from the downstream cleanup owner.

This branch does not contain provider secrets, project identifiers, an API
route, or a concrete hosted adapter. It makes no claim that TUS interruption,
resume, hosted Storage policies, or Vercel deployment were verified.
