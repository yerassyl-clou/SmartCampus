# AxForge production-shaped synthetic lane (default off)

This is a separate candidate built from the exact Cloudflare #121 base; it
does not grant consent, top up an account, seed any proof, enable AxForge for
students, or change the global Assistant rollout. Normal Cloudflare proof,
approval and generic transport remain independent. The production bootstrap opt-in is actor-scoped; the existing ordinary
resolver is passed through when the optional gate is off, the schema or slot
is absent, or the ordinary global rollout is `all`. Only a reviewed
synthetic canary under an already-closed allowlist may see the route. The only model and host
are `qwen3.8-27b` and `https://api.axforge.ai/v1/chat/completions`.
Generic and Preview send functions still cannot send the staged AxForge wire.

The independently signed canonical manifest has schema
`axforge-production-synthetic-v1`: one verified production deployment/SHA and
tenant; one exact synthetic actor, PDF source and disclosure notice; exact
30-day UTC seconds verified in the account, Free grant 3M, owner ceiling 2.7M;
conservative upper of every other use; exact same account key fingerprint;
zero prepaid and bonus balances, no automatic top-up and an exclusive or
coordinated account. It requires reviewed and time-limited proof (at most
15 minutes, with more than 30 seconds to the actual reset) and the separate
currently signed standard production issue/revoke release locks as a second
authority. Nothing in this patch sets or derives from the user's billing
screenshot, model SMOKE, the date displayed without time/timezone, or an
environment credential. For example 54,000 covered external tokens leave
2,646,000 internal budget units before any further reserved use.

It validates the exact real syllabus proof from the existing production
synthetic allowlist (PDF native text as supported by this base; this is not
a claim of DOCX/OCR or ordinary document support). It permits only the reviewed
fixed QA question, no task or prior-history context, no uploads to the vendor,
and no alternate endpoint or provider. Although AxForge promises no disk
storage/training, its RAM reuse is not equivalent to verified ZDR. Never
admit student or confidential information on this route.
[AxForge Free grant](https://dev.axforge.ai/docs/quickstart/),
[billing terms](https://axforge.ai/terms.html),
[provider DPA](https://axforge.ai/dpa/).

Apply `assistant_axforge_production_synthetic.sql` only after independent
operator approval in the dedicated production tenant, never Preview.
One physical hold and mark are committed together under the existing
operation lock, with the exact canonical serialized bytes hashed in the
operation's account hold. Positive no-mark denial rolls back that whole
transaction. The isolated HTTP/1.1 TLS transport rechecks current platform
identity and both signed release approvals, exact actor/consent/source/mark,
key identity, and the pre-mark monotonic and database launch deadline after
connecting, before each nonempty socket write (including Authorization) and
again before yielding the one-use body. Check time again after the live
read. Approval loss after TLS and prior to any write emits zero HTTP bytes;
a revocation after an already-authorized header still blocks the body. The
direct implementation refuses unreviewed HTTPX/HTTPCore versions (tested
0.28.1 / 1.0.9 with the normal certificate bundle), redirects, proxies and
retries. If commit acknowledgement is lost, there is no resend; a
successful canonical turn can be read using the same key.
On any untrustworthy reply, the gross charge remains parked pending explicit
reconciliation; no retry or fallback. Success uses the existing validated
turn/citation publication, exact witnessed metadata, and same-key canonical
replay without egress. A killed process conservatively leaves a hold. Never
use that event to create a replacement attempt.

The candidate is not an authorization to deploy. Real enablement requires a
separately approved signed AxForge proof and actor selection, validated
deployment and protected tests, vendor billing account/window/key
reconciliation, and independent review of common personal quota integration.
This path uses the existing #121 Assistant limits; it does not install the
separate future atomic common meter or change ordinary chat quotas. The
default application and enrolled student flow remain unmodified; do not
switch global rollout from `all` to `allowlist` merely to exercise this route.

Run with no network or real secrets:
`python -B tools/full_syllabus/check_axforge_production_synthetic.py <postgres-bin>`.
This rehearses the production-shaped SQL install fence on a local
closed-stage identity fixture and actual PostgreSQL/RLS plus an ephemeral
owner-signature fixture, a real one-mark transaction, fixed HTTP mock,
citation/history/replay and ambiguous-delivery accounting. It is not a real
production tenant, hosting identity or provider account run.
