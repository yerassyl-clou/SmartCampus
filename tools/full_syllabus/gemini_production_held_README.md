# Gemini 3.1 synthetic production candidate (held)

This exact #121-baseline candidate builds a dormant standalone factory
for Gemini 3.1 Flash-Lite on `POST /v1/interactions`. No server boot,
release resolver, singleton production assistant, or HTTP handler calls the
factory. The environment option alone has no effect. The existing signed
`ordinary-v1` Cloudflare/OpenRouter boot path is unchanged. This does not
certify Free capacity, a provider contract, a live fixture or a deployment.

- Any future additive selector must verify separate issue/revoke capsules
  (not a new signing authority), a canonical independently signed attestation
  of schema `synthetic-gemini-interactions-v1`, the exact verified host/actor,
  and `SMARTCAMPUS_ASSISTANT_PRODUCTION_GEMINI_GATE=signed-synthetic-interactions-v1`.
  The proof schema is closed in `production_gemini.py`; no service URL or
  credential is read from the request. There is one exact adult QA actor,
  immutable reviewed synthetic original/text/count/document and one fixed
  question. Fresh native DB consent, lease, source/recipient, declared
  syllabus, rollout, and exact release sequence are required. No context,
  history or tasks reach Google. No ordinary user sees Gemini or goes there.
- A separate, explicitly reviewed cohort is required. Do not replace the
  active Cloudflare issue attestation to enable this hold. This isolated
  implementation does not give a mixed-route entitlement. Its held SQL
  requires the global legacy `allowlist` setting, while public Cloudflare
  needs `all`. Do not switch that singleton. An additive selector needs a
  separately signed synthetic cohort and isolated scope which independently
  coexists with ordinary `all`; no Gemini path may receive the ordinary cohort.
- Native operator prerequisite (do **not** apply automatically):
  `tools/full_syllabus/gemini_synthetic_quota.sql`, then
  `gemini_synthetic_runtime.sql`, then
  `database/supabase/operations/assistant_gemini_synthetic_held.sql`.
  Tables and audience/provider/source/expiry evidence are empty by default.
  They need the exact app-attestation actor/document/project/key digest,
  effective provider/model quota and independently verified no-billing
  account/Free eligibility, and exclusive or enforceably bounded outside usage.
  Bind the active synthetic-only provider policy `gemini.flash-lite.v1qa`
  and actual native notice/consent; never configure an existing student course.
- Vendor and native personal/operation marks commit in one transaction. A
  short write lease closes before the LA rollover; no redirects/retry/fallback,
  and no reading the key until acknowledged commit and live approval. The
  connection/pool/TLS/write deadlines use the current lease remainder. Direct
  TLS writes check the live approval/deadline before credentials or payload
  bytes; the exact immutable payload is separately fenced before async body
  yield. A lease lost after transport entry freezes rather than retries.
  These are local wire boundaries, not proof of arrival at the provider.
  The immutable byte-sealed envelope has `store:false`, no tools/citations supplied by the app, standard
  tier and `cache_control.mode=off` (which is not a ZDR claim; observed
  caching still blocks). It requires fully reconciled input+answer+thought
  tokens, originally observed provider spend, and current existing exact
  quote validation before publishing through the existing workspace history
  transaction. A missing/ambiguous/out-of-policy spend freezes that project.
  An interrupted settlement remains armed, also fail-closed. Provider
  clock/receipt uncertainty around an actual Pacific rollover needs review.
  Native consent/source are locked at the committed mark and rechecked at
  publication. A future active cohort must also review its post-commit
  consent-revocation semantics before enabling real egress; no immediate
  distributed consent-revocation guarantee is inferred from a local lease.
- This branch uses #121's existing v1 workspace personal quota/operation
  mark; do not enable it in a combined runtime requiring the new common
  Assistant/ordinary/feedback meter until that meter also receives its exact
  operation/attempt mark in the same transaction. No production credentials,
  provider calls, auth changes or billing were used to build the candidate.

Offline reproducibility (local project test interpreter):

```
python -m pytest -q -p no:cacheprovider backend/tests/test_assistant_production_gemini.py backend/tests/test_assistant_production_binding.py backend/tests/test_assistant_production_runtime.py backend/tests/test_assistant_gemini.py
python tools/full_syllabus/check_gemini_production_postgres.py [PG_BIN]
python tools/full_syllabus/check_gemini_synthetic_quota_postgres.py [PG_BIN]
```

The Python tests use HTTPX MockTransport and mocked service database
boundaries for orchestration, plus real httpcore HTTP/1.1 framing over a
fake TCP/TLS socket (zero late credential or payload bytes). Consent/role, SQL locks,
known/unknown accounting and concurrency are independently tested on a
disposable real PostgreSQL 16 cluster. These are not live provider calls,
a signed deployment proof, public user QA, or changes to PR #121.
