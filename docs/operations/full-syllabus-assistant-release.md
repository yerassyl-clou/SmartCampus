# Full-syllabus assistant: release gates

This branch is not cleared for deployment. Existing chat remains authoritative
while the new endpoint is disabled. Do not publish this branch or enable a
provider based only on mocked results.

## Verified starting point

- Base and live frontend: `03defa7de892935b0d1d0bc779d2e82bf0f69772`.
- Live API: `f61693fc816c5be88b8fd129ea96bcda76e2b745`; intentional
  frontend-only updates between it and the base.
- Keep the active Vercel project, Supabase bindings, authorization, previous
  chat and upload capacity, Admin CSV, Grafana and public Web Analytics.
- Local data and provider responses are synthetic. Provider account availability,
  actual no-charge usage, model and recipients require independent evidence.

## Prove separately before deploying

1. No runtime provider until a real service binds the API: verify active
   session, base consent, current separate consent, approved recipient and
   full-source fingerprint under the same admission transaction as durable
   quota/attempt reservation. Close DB before the single network dispatch.
2. On response, settle expense once, even if consent changed or document
   vanished. Then validate quotes and recheck ownership, version, consent,
   policy and active lease before writing the pair and original metrics
   atomically. Handle uncertain delivery without sending again.
3. Complete Postgres concurrency, upgrade/compatibility, rollback, two-account
   isolation, history and metrics tests before pushing. Verify required checks
   on the exact revision and independent QA; do not mute failing baseline tests.
4. Protected Preview first. Only scoped secrets on the backend for that branch.
   Fixed order OpenRouter Free, Gemini Free, Cloudflare Workers AI Free, Groq
   GPT‑OSS 120B. Skip an ineligible route before transfer; don't retry after an
   ambiguous send, moderation refusal or invalid output. Gemini is synthetic-only
   until its data/audience rules are established. No paid models or plan upgrades.
5. For the two full-document profiles, require independent Preview receipts
   from a verified OpenRouter free endpoint and a verified long-capacity
   reserve (Cloudflare if Gemini disallowed). Groq is not a long-document
   fallback: the existing app ceiling is 1,500 total reserved tokens per send.
6. Validate auth and exact API origin without exposing secrets. The actual
   application pages and metrics must remain covered with the new route off;
   preserve the previous deployment identifiers for both projects. Before
   rollout, verify a designated test actor is excluded from organic product
   cohorts; never alter an ordinary account's classification just for testing.
7. Only after all release gates: one compatible schema change, one intended
   API build and one intended frontend build, with default-off rollout.
   Enable one approved QA actor, check both sizes and citations on the exact
   domain, reconcile denominators and technical/provider usage separately.
   Enable opt-in after all gates, not before. Stop or roll back on regression.

## Credentials (names only)

Add Preview-only server values on the backend deployment for this branch; do
not copy or expose existing Production secrets. `OPENROUTER_API_KEY`,
`CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` are required for the two
release providers; `GEMINI_API_KEY` is optional for separately eligible
synthetic testing. `GROQ_API_KEY` remains unchanged. None belong in a
client-facing variable, a fixture, a chat message, PostgreSQL or Git.

## Read-only baseline notes

Database-backed Admin snapshots are immutable; use the same cutoff/snapshot
for comparisons. Grafana is a live view, with Almaty calendar days and
re-evaluation of eligible current membership. Compare the same
`sc_analytics.daily` date key on production Supabase and Grafana, not two
different time windows. The complete 21 Dec Almaty day is 20 Dec 19:00 UTC
through 21 Dec 19:00 UTC; the latest retained 21 Dec Admin snapshot was
earlier, not at midnight. Verified matching Grafana/Supabase closed-day
figures: daily active 1, rolling monthly active 2, 1 registration, 2 user
questions and 2 answers, 1 upload and 1 ready file. Ordinary reports and
synthetic provider spending are separate. Before production smoke, confirm
the existing QA participant has a non-null run ID and is not in either
ordinary cohort. Do not create or recategorize a real user to achieve parity.

The local test environment reports two parsed CA certificates instead of one
in `test_workspace_tls.py::test_pooler_ca_is_bundled_and_valid`, on the
unchanged base and on the candidate. Keep this test and TLS policy unchanged.
The eventual exact-head hosted CI must pass independently.
