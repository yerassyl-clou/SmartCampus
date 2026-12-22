# Held Preview v2: exact synthetic fixture gate (not an activation)

Nothing mounts this gate by default. It is separate from the 1807187 Preview
and production v1 canary question list. The existing DB synthetic-fixture row
pins the original under the operator-approved owner's document; the upload
trigger computes the document text manifest digest and chunk count.
The new held gate reassembles the already-authorized source fingerprint with
the independent pack's original and text digests, checking the exact stored
spans and their order. Missing or mismatched proof gives no selection or
egress. No migration or additional privileges are needed for this gate.

The dense input fixture tests throughput/document completeness, not complete
OCR accuracy. Exact local extraction retains nine pages, all 303 row markers
and six decisive anchors. Nine synthetic appendix rows had OCR drift. A
fresh Vercel extraction can differ because of PDFium, Tesseract, language
data or decoder version. A different hosted hash is a HOLD before provider
egress. Independently compare pages, anchors, exact extracted corpus and
decoder build privately; do not dynamically bless whatever emerges.
No original documents or student material for diagnostics.

An authorized later guarded mount must:

1. Verify deployment protection from actual anonymous and authorized
   browser experiences; equality of environment labels does not establish
   SSO. Confirm exact backend commit, paired frontend API, isolated Supabase
   and the current approved QA student's server-side actor UUID.
2. Use only branch Preview config for SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE
   (protected-synthetic-v2), SMARTCAMPUS_ASSISTANT_PREVIEW_V2_OWNER (the one
   approved QA actor), SMARTCAMPUS_ASSISTANT_PREVIEW_V2_SHA (reviewed Git
   commit) and SMARTCAMPUS_ASSISTANT_PREVIEW_V2_UNTIL (Unix seconds, at
   most three hours). Verify VERCEL_TARGET_ENV=preview and Git SHA. Leave
   v1 issuance off on this candidate: the new gate refuses simultaneous
   v1+v2 issuance. Preserve the prior protected deployment and the separate
   Preview revocation path.
3. Verify both Ready docs are declared syllabi and scoped to this actor and
   intended course. Only after independently checking text digest and chunk
   counts, use the existing DB fixture grants with the source binary digest.
   DB fixture, actor and provider evidence must expire no later than the gate.
4. In a separately reviewed v2-only bootstrap, call
   held_preview_v2_fixture_guard(env); if absent use disabled/revoke-only.
   Bind SynchronousAssistant with synthetic_routing_v2=True,
   guard.wrap_catalog(verified_server_catalog), and
   hooks_factory=guard.wrap_runtime(ExternalRuntime); expose only
   HeldPreviewV2Assistant(guard, composed_assistant, revoke_only). The
   catalog must have v2 exact recipient/account/cost/quota proof. Do not
   pass legacy route mappings. The base runtime retains existing consent,
   hold/mark/settlement and source checks before and after provider inference.
5. Start with one permitted route, no fallback, no recent context or tasks.
   Run the fixed English six-fact question on the two pinned docs. Record
   real provider usage and verify citations and reload. No automatic renewal
   or re-admission after a failed probe. Leave ordinary chat unchanged.

This module owns fixture source/actor/question/host admission only. Provider
eligibility, TLS, verified limits, deploy authority, active consent and
rollback are separate. Neither importing the module nor setting its flag
does anything operational without a separately reviewed explicit bootstrap.
