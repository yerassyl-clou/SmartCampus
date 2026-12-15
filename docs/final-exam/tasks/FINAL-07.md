# FINAL-07 task record

## Scope and implementation

Implemented the upload reservation and bounded PDF/DOCX ingestion contract on
the `feature/FINAL-07-document-ingestion` branch. Migration
`database/supabase/migrations/003_uploads.sql` adds owner-bound intents,
idempotent reservation, processing leases, transactional finalization and
failure transitions, safe expiration release, document source metadata and
private Storage bucket policies. The direct Storage/TUS path is bound to the
verified owner, active consent and a live reservation; browser writes stop
after a worker claims finalization.

The Python ingestion service validates stored bytes, hashes the original file,
extracts bounded text and real PDF-page/DOCX-paragraph/table locators, and
provides explicit repository/object-store adapter protocols. It never trusts a
declared MIME type or length as proof of the stored content.

## Verification and release limits

See [INGESTION_QA.md](../quality/INGESTION_QA.md) for commands, synthetic test
results and remaining gates. No hosted Supabase project, real TUS transfer,
credentials or personal data were used. A concrete provider/API adapter and
hosted verification remain owned by FINAL-05/FINAL-09 integration.

## Handoff

See [FINAL-07 handoff](../handoffs/FINAL-07.md) and
[INGEST_V2.md](../../../contracts/INGEST_V2.md). Consumers must pin the exact
reviewed commit. FINAL-09 must implement the API/provider adapters and retry
UX against the stable statuses/errors; FINAL-05 must authorize the environment
before any hosted test.

## AI disclosure

This implementation, tests and documentation were prepared with AI assistance.
Human owner and reviewer acceptance remains separate.
