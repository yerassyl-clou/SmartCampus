# Native PDF extraction proof v1 (offline building block)

This is not a rollout or an assertion that arbitrary PDFs or scans are
complete. The optional decoder and private repackaging wrapper are not
mounted on the existing upload route. They require an explicit future
protected Preview composition.

- Existing `Ready` still means ordinary extraction finished. Only the new
  optional native layer may produce the stronger proof. Nothing is
  backfilled. Simple pages are accepted only when strict pypdf, PDFium and
  the emitted page text agree in non-whitespace codepoints in order, all
  rendered PDF objects on those pages are native text, and each page has a
  canonical persisted chunk locator. Images, paths/forms, annotations,
  blank pages, text disagreement and replacement characters conservatively
  have no proof. This still does not guarantee that the document author
  put a requested fact in the source or that model answers are accurate.
- Current OCR outputs and DOCX extraction do not certify full text. New
  `ocr_verified` or `blank_certified` labels require independently reviewed
  generation evidence and fixtures. No such labels can be written by this
  SQL writer. Do not treat high mean OCR confidence, a successful
  percentage cross-check, nonempty output or the first/last page alone as
  full-source evidence.
- Private manifest stores nullable `source_proof` JSON with version,
  format, original SHA-256 and page modes in original order, alongside
  existing exact chunk count/extracted-text digest. The private restricted
  RPC binds active consent, owned document/course, exact live upload lease,
  digest and text row sequence in a single transaction. Only the owner
  workspace-role RPC executes the write; no direct update grant. Changing
  source or chunks (including citation locator edits) invalidates the proof
  without removing ordinary `Ready` or history.
- For installs where the restricted API role is provisioned after
  migrations, the workspace provisioner must execute the included
  owner-only `configure_document_source_proof_grants()` after the existing
  private upload RPC and role exist. Missing capability causes optional
  writer to use legacy completion without creating proof. A typed proof
  rejection after invoking the new function is never retried through a
  weaker write path.
- Same-file reservation deduplication intentionally still returns the old
  Ready upload, and an old Ready lease replay cannot be used to retrofit a
  proof. Originals in the text-only path may no longer exist. Plan explicit,
  user-authorized reprocessing that requests the source bytes again and
  preserves previous history/citations and quotas, or use a separate
  authorized synthetic fixture. Don't backfill from stored chunks, disable
  deduplication, drop existing records, or automatically duplicate a
  student's upload just to make the assistant eligible.

Local smoke test (no hosted environment):
`SMARTCAMPUS_LOCAL_POSTGRES_BIN=... python tools/full_syllabus/check_document_source_proof_postgres.py`.

## Optional strict Preview wiring

Only a trusted boot caller can install `PreviewSourceProofRuntime`. It
receives an independently checked Vercel protected deployment and exact
commit, isolated Supabase project ref, and expiring exact synthetic
owner/course/original digest records. Verifying deployment protection and
its configuration is required before human authorization. This repo has
no default caller and no environment-only switch. Product/ordinary upload,
legacy synthetic Preview and production hosting are not switched by this
hook. The writer rechecks the same scope at enqueue, before parsing and
against the current upload row before completion; a scope expiry continues
ordinary Ready without the stronger proof.

The optional v2 assistant asks the scoped locked-source reader for proof.
A resume into v2 requires the private owner/consent/fixture lock function
and a complete ordered PDF proof. At queue claim, reserve, pre-dispatch
mark and publication, both content and the exact proof must still agree;
client JSON, header values, or a proof-shaped locator alone cannot enable
it. The new private helper has an owner-only late provisioning hook
`configure_locked_source_proof_grants()`. Old deployments without the
helper still keep ordinary Ready and historical history, but v2 returns
`text_incomplete` before reserving or invoking any provider.

For a new native QA fixture, choose an authorized synthetic-only course and
register that exact owner/course/original expected digest in the private
binding. Use a normal fresh TUS upload and wait for Ready; verify the actual
original/extracted digests plus proof before independently allowlisting it
for the assistant. When a legacy user upload deduplicates to a Ready intent,
neither this hook nor the completion RPC can upgrade its source proof.
Leave that document/history intact and use a future explicitly-authorized
reprocessing flow with freshly supplied bytes; for QA use a separate
authorized fixture and the normal caps. An authentic 23K OCR proof remains
unavailable with the current recognizer; do not relabel a DOCX or an OCR
partial as full coverage.

### Distinct held synthetic archive lane

An exact frozen synthetic Preview corpus is a different kind of evidence,
not a native/OCR proof for arbitrary documents. A separately reviewed
Preview-only composition can pass the concrete `PreviewV2FixtureGuard`
into `SynchronousAssistant(..., synthetic_routing_v2=True,
preview_fixture_guard=guard)`. At preparation the exact QA actor and pinned
question are checked before reading workspace data, then the original hash,
complete extracted manifest, ordered spans and existing synthetic approval
are rechecked on the locked source. Claim, reserve, mark, transport entry
and publication revalidate the same typed gate; no missing-source heuristic,
flag or customer input can select this lane. If expiry is detected
after the committed marker, no provider is contacted and its hold is
conservatively settled without retry.

Strict v2 without a fixture guard continues to require verified extraction
proof. The two lanes never silently substitute for each other; a bad,
expired or production-scoped fixture plan disables its composition. This
does not mount either lane on production or change the earlier v1 protected
Preview deployment. A successful archived OCR probe may be reported for the
exact fixture/serving build only, not as a general source certification.
