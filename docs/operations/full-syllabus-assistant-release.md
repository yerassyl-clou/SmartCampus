# Full-syllabus assistant: release gates

This branch is not cleared for merge or production. Existing chat remains
available while the new endpoint is disabled. A draft pull request is allowed
for CI; do not activate a hosted provider based only on mocked results.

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
5. Require independent protected Preview receipts for both complete
   full-document profiles (12K and 23K) from each provider included in the
   signed production approval. One fully verified provider is sufficient;
   approve a second only after it independently clears the same gates.
   If only Cloudflare is approved, do not read OpenRouter credentials, disclose
   it as a recipient, or fall back to it. If the sole verified provider runs
   out of capacity, explain that limit without converting it into a personal
   quota or switching providers; ordinary grounded chat remains available.
   Groq is not a long-document fallback: its existing app ceiling is 1,500
   total reserved tokens per send.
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

## Controlled Preview checklist

1. Confirm both project protections, the exact candidate revision, and the
   rolling deployment budget. Candidate branch suppression does not guarantee
   zero canceled records. Do not reuse a public alias or share a bypass URL.
2. Bind this branch to the isolated Preview tenant and a limited API login that
   can assume the existing workspace API database role. Use independently
   provisioned, branch-scoped values. Do not reveal or copy credentials from
   the current integration deployment or use production credentials for QA.
   Use the read-only `assistant_preview_preflight.sql` to check the restricted
   role, membership options and QA cohort; separately verify the tenant
   identity, authorization, ownership and TLS from the control planes. Do not
   let a matching set of database tables stand in for that isolation check.
3. Verify the anticipated frontend branch alias and exact OAuth callback for
   this tenant, then pin the frontend to the immutable Preview API deployment
   built from the same revision. Do not move existing Preview or production
   aliases. Verify the API and frontend live revision and no unauthenticated
   access before sending a fixture.
4. Apply only candidate-specific additive migrations to Preview with rollout
   off. Verify old sign-in, uploads, chat, and aggregate reporting before
   allowlisting one previously authorized and already excluded QA actor.
5. In Preview, an enabled provider needs a time-limited review record backed
   by a confirmed free account, matching model and recipient, a conservative
   bound for the fully framed request, and authorization for synthetic data.
   Never add payment, reuse a paid runner, or convert an unknown limit into a
   claim of capacity. Authorization for synthetic data does not authorize
   normal students' data.
   A separately pinned `SMARTCAMPUS_ASSISTANT_PREVIEW_REVOKE_GATE` preserves
   the QA-only withdrawal path on that protected branch after issuance expires
   or is disabled. Validate post-restart revoke before accepting any QA consent.
6. Verify the approved fixture's extracted text and final immutable citation
   before sending. Exercise both full profiles, count successful requests and
   token usage separately by provider, and verify cleanup and consent reversal.
   Do not rewrite organic metrics or clear historical cost/quota events.

### Two-build Preview handoff

- Keep automatic deployments disabled for the candidate branch. After exact
  CI and sufficient rolling quota, create the backend Preview from the
  reviewed Git revision in the existing backend project. Verify its returned
  project, deployment ID, branch, Git SHA, READY state, generated immutable
  hostname and team-only protection from the Vercel deployment record. Never
  manufacture Vercel system environment values.
- Only then set the candidate frontend branch's proxy origin to that exact
  backend address and create the matching frontend Preview once. Use the
  frontend's real protected branch alias and the precise callback on that
  alias. Inspect the deployed Vercel record and verify the frontend reports
  the same API SHA through its own proxy. Missing or inconsistent binding is
  a failed check, not grounds to turn off protection or expose a bypass URL.
- Both projects use ordinary Vercel Authentication for same-team protected
  requests. The new frontend origin has separate cookies/PKCE state from the
  old Preview. Sign in normally in a dedicated QA tab with an existing
  authorized synthetic student; do not extract, copy or revoke the owner's
  existing access tokens. The Google provider continues returning to the
  isolated Supabase project; only the exact app callback may be added to
  that project's allowed app redirects if absent and approved.
- Save the prior deployment IDs, immutable URLs and live alias mapping before
  any later routing change. For Preview rollback leave previous aliases alone,
  set only the candidate's separate AI rollout off, and remove its temporary
  access when no longer needed. Never revoke a shared owner's session or
  discard exam/course data as part of QA cleanup.

References: [Vercel Git deployments](https://vercel.com/docs/git),
[Vercel deployment metadata](https://vercel.com/docs/rest-api/deployments/get-a-deployment-by-id-or-url),
[Protected rewrites](https://vercel.com/changelog/deployment-protection-now-supports-protected-rewrites).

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

The local runner preloaded an additional CA. The candidate test instead
checks the exact single certificate in the checked-in bundle, verifies its
pinned fingerprint, and checks that loading the file adds no other trust
anchor. Runtime TLS and its production connection policy are unchanged.

## Choosing the exact production deployment

Do not derive release permission from ordinary environment variables, an HTTP
Host header, a branch name, or a mutable alias. The reviewer must record the
exact Vercel team/project/deployment ID, Git revision, Git branch, deployed API
hostname, environment and bound tenants from the control planes. Prefer
Vercel's verified signed runtime identity when available. An unrecognized or
unspecified identity is not consent to activate.

The offline runtime-identity verifier expects the team-scoped Vercel issuer,
default team audience, exact project/deployment IDs and production subject.
Only a reviewed key map from that fixed issuer is trusted. Do not use token
header URLs or a user-supplied deployment record. The signed Vercel function
token does not attest the Git SHA or Supabase tenant; reconcile both against
the independently reviewed deployment record and the owner authorization.
Verify the actual issuer mode, key rotation path and an approved source for
the function token before mounting. Keep both new services disabled if any
of that evidence is absent. See the [Vercel OIDC claims reference](https://vercel.com/docs/oidc/reference).

The proposed production handoff uses two separately approved instructions:
`revoke` for a bounded period on a verified production deployment and a
short-lived `issue` instruction for the approved processors, that exact
deployment, and the exact reviewed token-bound implementations. The newest
instruction for a purpose is authoritative: disabled, expired, mismatched or
unverifiable must not fall back to an older authorization. Signing keys must
stay with the owner-approved release authority, never in this repository or
application Vercel environment. Only identities and public verification keys
can enter the reviewed configuration. These instructions are not ordinary
student consent, and authorization for providers is not authorization for
particular students to share text. Both conditions must be checked.

Hold the API and frontend default-off until that handoff is implemented and
reviewed. When testing a real rollout, demonstrate stale-consent revocation on
the exact deployment after a cold start with no provider authorization. Verify
that rollback also preserves a reachable revoke path; otherwise leave issue
off. On a quota or policy problem disable issuance without removing the
revocation route. Do not change Vercel protection or fall back to another
application, tenant, or provider to complete the tests.

For a production stop, turn the assistant rollout off first and commit it
before appending an issue-disable entry. Marker and successful publication
transactions lock the currently approved issue and revoke sequence under the
same authorization boundary. After obtaining both locks, the database checks
the earliest verified approval or provider-proof expiry against its own clock.
This prevents a later marker or publication
from using a superseded approval. It does not cancel network delivery that
was already marked and began before the stop; reconcile its receipt and
cost without retransmitting. Keep the independently approved revoke path.
### Optional follow-up focus, not conversation memory

The next assistant-specific notice describes a new scope: when the student both
accepts it and enables it for a particular question, the provider can receive at
most two inclusive line ranges in the exact full syllabus already being sent.
Only the latest visible turn can qualify, and only when it is a successfully
published, cited answer for that same owner, thread/course, document, notice,
consent epoch and manifest-verified full-text fingerprint. The server never
reads old turn contents for this path. The provider sees no previous question,
answer, task, source text outside the current syllabus, or account/message IDs.
The base SmartCampus privacy notice and ordinary-chat behavior are unchanged.

Each cited range is rebuilt from current authorized source offsets and checked
against its canonical citation hash. The exact in-memory selection is checked at
claim, quota admission, pre-HTTP dispatch mark, and publication. A race that
changes the scope closes that attempt rather than silently using new evidence.
Skipping the option, an intervening ordinary turn, unresolved or uncited prior
turn, earlier consent, or an unavailable source gives no follow-up hints. They
help resolve an ambiguous reference only; they do not guarantee that the model
understands it. Ask the user to restate the subject if needed. No new migration
or role grant is introduced; the pre-existing history/manifest grants are still
required. Promote the matching backend and UI together; the new UI hides the
follow-up option if the API does not declare support.
