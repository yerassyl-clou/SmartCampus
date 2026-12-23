# Ordinary production native PDF extraction evidence

This is a local source metadata enhancement, not provider admission, a public
material label, privacy consent or an egress permission. No new endpoints,
service-role/table grants, migrations, signer or AI credentials are needed.

The ordinary verified workspace finalization route captures exact production
Vercel deployment/SHA/branch and distinct production/Preview tenants. Its
normal owner-scoped transaction verifies current auth, consent and tenant.
Only the actual background task for that exact owned PDF attempts existing
all-native proof extraction. It derives the original digest from the actual
consumed upload bytes (even if the optional client digest is absent), then
checks the exact owner/course/document/processing lease, original MIME/size/
expected SHA and unchanged deployment scope in the completion transaction.
The existing parser's independent reader agreement and complete page evidence
are unchanged. Single native page and eligible all-native multi-page PDFs
can gain proof; mixed, scanned, blank/opaque visual, DOCX and legacy Ready
documents cannot acquire it by this path. New parser option does not change
legacy chunks, media validation, CPU metering or upload handling.

Existing typed completion RPC enforces restricted workspace API role, active
owner/consent, live processing lease, exact PDF/source hash/locator chronology
and stored manifest hash. A Ready replay cannot backfill missing proof; the
source-changing triggers still invalidate it. Missing optional RPC support
preserves legacy Ready without proof. A rejected typed write is **never**
retried through the weaker RPC. An expired or changed job is left to the
existing sweep. Existing signed protected Preview source-proof flow remains
separate and unchanged.

## Activation and limitations

No extra production provider switch. The deployed authenticated workspace
metadata must already match its real target and existing workspace release
configuration. Before a real release, check in the confirmed production
database that the already-migrated function exists and the permission is
restricted to the existing API role. The following query reads metadata only:

```sql
WITH f AS (
  SELECT to_regprocedure(
    'smartcampus_private.complete_document_upload_with_source_proof(uuid,uuid,bigint,text,text,integer,jsonb,jsonb)'
  ) AS proc
)
SELECT proc IS NOT NULL AS installed,
       coalesce(has_function_privilege('smartcampus_workspace_api',proc,'EXECUTE'),false) AS workspace_execute,
       coalesce(has_function_privilege('authenticated',proc,'EXECUTE'),false) AS authenticated_execute,
       coalesce(has_function_privilege('anon',proc,'EXECUTE'),false) AS anon_execute,
       coalesce(has_function_privilege('service_role',proc,'EXECUTE'),false) AS service_execute,
       has_table_privilege('smartcampus_workspace_api',
         'smartcampus_private.document_text_manifests','UPDATE') AS workspace_direct_update
FROM f;
```

Require installed/workspace_execute true, the four other access checks false,
and verify exact existing native migration and current release lineage. If
unavailable, keep old legacy ingestion; do not backfill or expand grants.
Actual protected Preview should still prove its separate signed synthetic
scope. Production local upload from a new permitted **synthetic** PDF should
be verified after exact app release using actual finalization and owner
manifest readback, not arbitrary user data or a manually manufactured receipt.
No provider transmission is necessary to verify this change. The ordinary optional
proof reuses the same PDFium layout already read for ordinary extraction,
rather than calling the reader twice. The proof-only object walk abandons
metadata on a one-second cumulative extra inspection budget, a 45-second
worker elapsed cutoff, or >4,096 objects on one page. These are cooperative
checks between native calls, not preemption of a stuck C library; the existing
process limits still apply. No parser retry and no partial proof. The separate
strict signed Preview mode has no optional-production proof budget.

A public AxForge edition is a separate admission with independently reviewed
rights-cleared nonpersonal public academic material, exact source/edition/
section digest, current authenticated owned course, provider-specific named
recipient consent, free/no-paid signed quota/authority and native ledger.
A local proof, an upload marked syllabus, a public-looking title or a source
with publicly visible words never establishes any of these authorizations.
The existing strict synthetic reader still requires its independently
approved synthetic source. No change to any provider routing or flags.

## Reproduce offline
Run the new `backend/tests/test_production_native_pdf_source.py` suite with the
project's pinned dependencies, then existing strict Preview and source proof
tests. The exact fixture scanner/mixed/blank tests require the existing
`tesserocr==2.13.0` package. A stripped local laptop missing it can confirm
the legacy and opted-in paths both fail with the same typed processing error;
that is not successful OCR validation. The ordinary CI includes the binding
and prior OCR tests; successful unchanged OCR is required there.

Run from the repository root:
`SMARTCAMPUS_LOCAL_POSTGRES_BIN="$(pg_config --bindir)" python -B tools/full_syllabus/check_document_source_proof_postgres.py`.
This uses disposable single-user PostgreSQL, no database sockets or hosted
project. Exact original synthetic PDF bytes are staged and consumed through the
native upload path, verified against the real parser output and persisted
native page+manifest proof. It checks the proof does not grant synthetic
reader admission, no staged bytes remain, and fresh+upgraded schemas retain
role/owner/lease/source/locator denials and unchanged pre-existing Ready rows.
