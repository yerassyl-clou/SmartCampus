# FINAL-07 handoff

| Item | Value |
|---|---|
| State | Accepted FINAL-03 lifecycle/chunk schema pin propagated; upload finalization lock order verified locally. Exact-head GitHub CI remains pending. |
| Branch | `feature/FINAL-07-document-ingestion` |
| Code revision | `d3368fa573ce217c5fa2636f41197a8978d464ba` |
| FINAL-07 QA revision | `913a8d3b9175c8b3ff2dce67fedf683c78040ea9` |
| FINAL-03 schema pin | Tested code `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`; accepted lifecycle correction CI `49543122254` on `c4df5cce9629b1fdef1e621eba3254998eccdfbb`; migration 001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`. Deterministic parent and chunk lifecycle cases passed in disposable PostgreSQL. |
| Contract | `contracts/INGEST_V2.md` v2.2.0; named RPC fixtures in `contracts/INGEST_V2_FIXTURES.json` |
| Migration | `database/supabase/migrations/003_uploads.sql`; SHA-256 `49243eaef28ef7b1b598f310c2a1318925f99c7f85da139d97be5493c7fdcf9d` |
| Python modules | `backend/app/data/upload_repository.py`, `backend/app/services/document_ingestion.py` |
| Verification | Revalidated locally on this branch: 151 backend tests passed, 1 expected opt-in PostgreSQL test skipped; disposable PostgreSQL schema/upload/lifecycle integration passed (7 checks), including actual `complete_document_upload` against document deletion in both lock orders. Exact-head GitHub CI remains pending. |
| Hosted environment | not configured or tested; requires FINAL-05 authorization |
| FINAL-09 consumer receipt | Local tested code `40dffc4477b16354ec0fcc8c5f91bf7db13feb14`; latest handoff `17b63905a2cd865f5ba612214a34e677a010495e`; QA `fdf5209643e47aafd523b01ecc978571769c3a14`. Full backend: 161 passed, 1 expected opt-in skip; disposable PostgreSQL/PostgREST/recovery: 7 passed, including the actual `complete_document_upload` RPC racing document deletion in both controlled orders. These are local results; exact-head CI and hosted acceptance remain pending. |
| Downstream | FINAL-09 API/provider adapter; FINAL-10/11/13/14 consume stable statuses, errors and locators |

### Consumer actions

1. Review code revision `d3368fa573ce217c5fa2636f41197a8978d464ba` together
   with FINAL-03 schema pin `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`.
   Both are tested local candidates, not accepted or hosted revisions.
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
