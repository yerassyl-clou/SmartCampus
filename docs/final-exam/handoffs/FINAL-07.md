# FINAL-07 handoff

| Item | Value |
|---|---|
| State | FINAL-03 lifecycle/chunk correction propagated and scoped tests rerun locally; exact-head CI and independent review pending |
| Branch | `feature/FINAL-07-document-ingestion` |
| Code revision | `d3368fa573ce217c5fa2636f41197a8978d464ba` |
| FINAL-07 QA revision | `66bcc9cafa26f19285c7e22f2635edb99d2f0c2e` |
| FINAL-03 schema pin | `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`; migration 001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`; deterministic insert/delete orderings, chunk lifecycle, edit/delete race tests passed locally |
| Contract | `contracts/INGEST_V2.md` v2.2.0; named RPC fixtures in `contracts/INGEST_V2_FIXTURES.json` |
| Migration | `database/supabase/migrations/003_uploads.sql`; SHA-256 `49243eaef28ef7b1b598f310c2a1318925f99c7f85da139d97be5493c7fdcf9d` |
| Python modules | `backend/app/data/upload_repository.py`, `backend/app/services/document_ingestion.py` |
| Verification | 151 backend tests passed, 1 expected opt-in PostgreSQL test skipped; disposable PostgreSQL schema/upload/lifecycle integration passed (7 checks), including actual `complete_document_upload` against document deletion in both lock orders; exact-head CI remains pending |
| Hosted environment | not configured or tested; requires FINAL-05 authorization |
| FINAL-09 consumer receipt | Local tested code `7aae268fb342a28d14a9cf04f18497b37b522ec2`; handoff `bd41af51b7a6f71f1a76b2a8ab4e029be14a1e5a`; QA `4b75f0b44ea424590cc9cfd227be4744b1809148`. After FINAL-03 lifecycle/chunk propagation, 161 backend tests and 7 disposable PostgreSQL/PostgREST/recovery checks passed locally. Exact-head CI and hosted receipt/acceptance remain outstanding. |
| Downstream | FINAL-09 API/provider adapter; FINAL-10/11/13/14 consume stable statuses, errors and locators |

### Consumer actions

1. Review code revision `222f049dd249c3d43291ff741f14f957b7723661` together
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
