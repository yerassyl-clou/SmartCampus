# FINAL-07 handoff

| Item | Value |
|---|---|
| State | F07-CLEANUP-02 resolved in disposable scope. Published tested implementation is `3cd3edde35fc4966ffc506d25172b37e61625f0b`; merge-candidate CI passed as linked below. FINAL-03 integration acceptance is unchanged. Hosted Storage/TUS acceptance is not claimed. No merge or Done in this pass. Public release and recruitment remain on HOLD. |
| Branch | `feature/FINAL-07-document-ingestion` |
| Published tested implementation | `3cd3edde35fc4966ffc506d25172b37e61625f0b` |
| CI receipt | [Run 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566) passed on merge candidate `96cfe4c0`. The prior [run 49811831990](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49811831990) on `5c156ac2782783c0a06b3181c837a1694c79272a` is historical and does not include the resolved compatibility correction. |
| FINAL-07 QA revision | `acc86bfb778dd03789e24606f19d7d7047e7a262` |
| FINAL-03 schema pin | Tested code `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`; accepted lifecycle correction CI `49543122254` on `c4df5cce9629b1fdef1e621eba3254998eccdfbb`; migration 001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`. Deterministic parent and chunk lifecycle cases passed in disposable PostgreSQL. |
| Contract | `contracts/INGEST_V2.md` v2.2.0; named RPC fixtures in `contracts/INGEST_V2_FIXTURES.json` |
| Migration | `database/supabase/migrations/003_uploads.sql`; current SHA-256 `e7308b0987cc3b5ef79a3b9c2f86f6c270bb96dda68d4d2c9188d0649af69e1c`. Prior digest `891d39c4481ba3bec947d077ef47960c07e4ca0f43888d5dc163faf3c66b7076` is historical. |
| Python modules | `backend/app/data/upload_repository.py`, `backend/app/services/document_ingestion.py` |
| Verification | Disposable-scope replay confirms a legacy `expired` intent records verified absence and settles its own accounting without changing the successor upload or document state; replay preserves the successor state and charge. Exact CI receipt: [49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566) on merge candidate `96cfe4c0`. No same-test rerun was performed for this documentation update. FINAL-03 integration acceptance is unchanged. |
| F07-CLEANUP-02 | Resolved in disposable scope; no further FINAL-07 cleanup code changes required. |
| Hosted environment | not configured or tested; requires FINAL-05 authorization |
| FINAL-09 consumer receipt | Live FINAL-09 head `524b260` still contains the previous migration 003. Carry the corrected migration forward independently; record its FINAL-09 PR and exact CI receipt separately. FINAL-07 #70 need not merge first. Hosted acceptance remains pending. Earlier local tested code `40dffc4477b16354ec0fcc8c5f91bf7db13feb14`, QA `e3bc97f82cdb16113262ffd3c02496e57efe978a`, and handoff `1cfd44e896eaebb541715f94285410a5f48d1312` are historical consumer evidence, not a receipt for the corrected migration. |
| Downstream | FINAL-09 API/provider adapter; FINAL-10/11/13/14 consume stable statuses, errors and locators |

### Consumer actions

1. Use published tested implementation
   `3cd3edde35fc4966ffc506d25172b37e61625f0b` and its passing merge-candidate
   CI [49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566)
   (`96cfe4c0`). The FINAL-03 schema pin is
   `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`.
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
6. FINAL-09 must carry the corrected migration 003 onto live head `524b260`
   and record its own PR/CI receipt. This is independent of FINAL-07 #70 merging.

This branch does not contain provider secrets, project identifiers, an API
route, or a concrete hosted adapter. It makes no claim that TUS interruption,
resume, hosted Storage policies, or Vercel deployment were verified.
