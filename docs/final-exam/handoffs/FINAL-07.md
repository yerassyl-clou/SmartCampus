# FINAL-07 handoff

| Item | Value |
|---|---|
| State | FINAL-03 integration acceptance unchanged. The exact-head CI evidence below is for the verified base; the migration-compatibility correction and disposable PostgreSQL replay regression are local changes not covered by that CI. Hosted Storage/TUS acceptance is not claimed. No merge. Public release and recruitment remain on HOLD. |
| Branch | `feature/FINAL-07-document-ingestion` |
| CI-verified base revision | `5c156ac2782783c0a06b3181c837a1694c79272a` |
| Local migration-compatibility correction | Working-tree changes to `database/supabase/migrations/003_uploads.sql` and `backend/tests/test_v2_schema_postgres.py`; not yet committed or included in the CI run below. |
| FINAL-07 QA revision | `acc86bfb778dd03789e24606f19d7d7047e7a262` |
| FINAL-03 schema pin | Tested code `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`; accepted lifecycle correction CI `49543122254` on `c4df5cce9629b1fdef1e621eba3254998eccdfbb`; migration 001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`. Deterministic parent and chunk lifecycle cases passed in disposable PostgreSQL. |
| Contract | `contracts/INGEST_V2.md` v2.2.0; named RPC fixtures in `contracts/INGEST_V2_FIXTURES.json` |
| Migration | `database/supabase/migrations/003_uploads.sql`; current working-tree SHA-256 `e7308b0987cc3b5ef79a3b9c2f86f6c270bb96dda68d4d2c9188d0649af69e1c` |
| Python modules | `backend/app/data/upload_repository.py`, `backend/app/services/document_ingestion.py` |
| Latest completed CI | [Run 49811831990](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49811831990) passed on exact head `5c156ac2782783c0a06b3181c837a1694c79272a`. Confirms the prior terminal-retry and late-cleanup lifecycle correction; it does not cover the new legacy-expired-intent compatibility correction in the working tree. |
| Verification | `SMARTCAMPUS_POSTGRES_TEST=1 python3 -m pytest backend/tests/test_v2_schema_postgres.py -q` — passed (1 test, 31.75s) on the local uncommitted changes. The test replays migrations and proves first cleanup of a pre-existing `expired` intent without an absence receipt records absence and releases only its charge; the newer intent and `uploading` document remain unchanged; retry is a no-op. `python3 -m pytest backend/tests/test_v2_schema.py -q` — 6 passed. A prior PostgreSQL run hit a transient isolated PostgREST connection reset; the rerun passed. The ingestion test module could not be collected because `python-docx` is not installed. FINAL-03 integration acceptance is unchanged. |
| F07-CLEANUP-02 | Migration-compatibility gap addressed locally: previously `expired` intents now record verified absence and settle only their own accounting without writing document state. Regression passed locally; new changes remain uncommitted and require CI on their resulting revision. |
| Hosted environment | not configured or tested; requires FINAL-05 authorization |
| FINAL-09 consumer receipt | Local tested code `40dffc4477b16354ec0fcc8c5f91bf7db13feb14`; QA `e3bc97f82cdb16113262ffd3c02496e57efe978a`; handoff `1cfd44e896eaebb541715f94285410a5f48d1312`. Revalidated locally: 161 backend passed, 1 expected opt-in skip; 7 disposable PostgreSQL/PostgREST/recovery checks passed, including the actual `complete_document_upload` RPC racing document deletion in both controlled orders. Exact-head GitHub CI and hosted acceptance remain pending. |
| Downstream | FINAL-09 API/provider adapter; FINAL-10/11/13/14 consume stable statuses, errors and locators |

### Consumer actions

1. Treat `5c156ac2782783c0a06b3181c837a1694c79272a` as the exact CI-verified
   base only. Review the uncommitted migration-compatibility change and its
   disposable PostgreSQL regression separately; neither is covered by that CI.
   The FINAL-03 schema pin is `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`.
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
