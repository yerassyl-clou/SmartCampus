# Native PDF upload proof for the protected phase2 canary

This ingestion-only gate is dormant unless explicitly enabled on the exact
protected workspace Preview. It does not enable AxForge or another provider,
does not mutate student production, and never inserts a source proof from a
configuration row. The previous protected source-proof branches and generic
uploads are unchanged.

1. For the reviewed **single combined Preview**, use the protected
   `integration/smartcampus-assistant-phase2` branch and its isolated existing
   Preview Supabase only. Set
   `SMARTCAMPUS_PHASE2_PREVIEW_NATIVE_PDF_GATE=phase2-preview-native-pdf-upload-v1`
   on that Preview if this QA is requested. No capabilities are granted by the
   env setting alone. Verify actual Vercel deployment protection and its exact
   team/project, backend hostname, deployment ID, git SHA, workspace, and role.
   The Vercel signature verifies platform identity, not its protection policy;
   an independent reviewer signs the latter evidence with the exact other pins.
2. In the separately approved **Preview** owner transaction only, install
   `database/supabase/operations/phase2_native_pdf_upload_bootstrap.sql`
   with the protected Preview ref in `smartcampus.phase2_preview_install_ref`.
   The supported native-source completion function and restricted workspace
   role are prerequisites. This only adds an initially empty approval store
   and one actor-scoped, read-only/locking RPC. No source, provider or account
   rows are written. The workspace role cannot modify the approval store.
3. Use the dedicated authorized QA actor and synthetic course. Reserve a fresh
   syllabus upload through existing authenticated API with the designed file,
   `backend/tests/fixtures/phase2-native-river-qa.pdf` (2,339 bytes,
   original SHA-256 `44ec2ec6f690d35cfbadec9f094ffaba645e8adce89db207c281ca27e36edb74`).
   Retain the returned document UUID. Do not finalize yet; this is the only
   document the reviewer can approve. Use the existing resumable upload and
   quota; no raw student material. If the exact SHA deduplicates to old Ready,
   the old record stays unchanged; do not backfill it, delete it, or bypass
   deduplication. A separate reviewed ingestion artifact would be needed.
4. After the deployment and reserved document IDs exist, sign the short
   separate `smartcampus-preview-native-pdf+jwt` capsule with the existing
   **Preview** scoped authority. Use issuer
   `smartcampus-phase2-preview-native-pdf-authority`, audience
   `urn:smartcampus:phase2:preview:native-pdf:upload` and scope
   `phase2-preview-native-pdf-upload-v1`; signed subject is the exact
   verified QA actor UUID. All claim names/constraints are in
   `phase2_native_source_proof.py`. Include the exact course/document,
   original hash, confirmed private protection evidence SHA and Vercel
   identifiers/host/build/branch/tenant. Shorten to at most 15 minutes.
   The ordinary AxForge egress permit (type/issuer/audience/schema) and
   production signing registry are rejected. The owner stages only this
   capsule + exact scoped identifiers in the empty row (disabled until
   checked); scope is read dynamically so no second deployment is required
   to know IDs. Never accept capsule or provenance from request content.
5. Finalize the existing complete TUS upload under the exact authorized
   protected path with its Vercel platform identity. This is checked before
   the upload lease and again in the background before parse and before
   completion. The real native extractor must produce one native-text page,
   one chunk at `page:1`, and extracted SHA-256
   `015bdc913fec883fc1bee94c420c2a6a3c944863a319525958f401bbe0ddb464`
   **as verified by the code and fixture evidence**. A selected fixture
   that loses approval, misses the restricted writer, or produces different
   evidence is not completed by the legacy route; don't retry a mismatch.
   Read back the actual persisted exact manifest/pages/bytes and expire or
   disable the upload authorization. No inference has happened. The
   AxForge canary remains a separate newly approved one-shot (current
   Free proof, owner consent, source/actor scope, separate egress capsule,
   unchanged nonrenewing cap; no retry or other provider fallback).
