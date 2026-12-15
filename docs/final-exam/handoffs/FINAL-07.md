# FINAL-07 handoff

| Item | Value |
|---|---|
| State | implemented locally; pending independent review |
| Branch | `feature/FINAL-07-document-ingestion` |
| Contract | `contracts/INGEST_V2.md` v2.1.0 |
| Migration | `database/supabase/migrations/003_uploads.sql` |
| Python modules | `backend/app/data/upload_repository.py`, `backend/app/services/document_ingestion.py` |
| Verification | synthetic parser/unit tests and disposable PostgreSQL; details in `quality/INGESTION_QA.md` |
| Hosted environment | not configured or tested; requires FINAL-05 authorization |
| Downstream | FINAL-09 API/provider adapter; FINAL-10/11/13/14 consume stable statuses, errors and locators |

### Consumer actions

1. Pin and review the exact accepted commit before integration.
2. Verify FINAL-05's approved project, Auth subject mapping, private bucket and
   TUS support before creating a hosted bucket or testing provider behavior.
3. Implement `UploadRepository` and `PrivateObjectStore` adapters in the
   authorized API/worker. Keep file bytes out of application request bodies;
   user uploads directly to Storage over TUS using the reservation key.
4. Run two-account policy tests and real 10,000,000-byte TUS tests only in an
   authorized disposable environment. Do not treat synthetic PostgreSQL proof
   as hosted acceptance.
5. Cleanup must delete the exact private object before
   `release_expired_document_upload` can release an expired reservation. Course
   and account deletion still require a separately verified blob-cleanup
   receipt from the downstream cleanup owner.

This branch does not contain provider secrets, project identifiers, an API
route, or a concrete hosted adapter. It makes no claim that TUS interruption,
resume, hosted Storage policies, or Vercel deployment were verified.
