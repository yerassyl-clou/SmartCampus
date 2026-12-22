# Full Syllabus Assistant routing v2: offline integration boundary

This changes neither the active Preview nor production. No deploy composition
opts in to v2. A key's existence alone cannot register a server route. The
legacy v1 path, provider prices/account proofs, immutable source/citation
requirements, existing database ledger and ordinary chat remain unchanged.

To test a future mount, provide explicitly reviewed, time-bound synthetic
route evidence and the existing exact recipient policy from the isolated
Preview DB. Require the durable v2 migration before claiming an operation.
The backend requires a synthetic allowlist and manifest-verified source; the
hold/dispatch functions independently require the exact synthetic document
digest and the live exact consent. The hard bound is two distinct marked
attempts per operation; no second after a send unless the first has a settled,
known pre-generation quota rejection and the operation was originally created
with fallback allowed. No model/router/account discovery during a student request.

Ordering is Cloudflare → Z.AI → AxForge → OpenRouter, with only the existing
Cloudflare and pinned Decart paths eligible for local synthetic integration.
Z.AI and AxForge entries describe research candidates, not secret, endpoint,
enablement or SQL permissions. A mixed failure does not promise a reset.
The additive version columns default to v1, including on existing rows.
Old app + new DB still uses v1, and new v2 creation + old DB stops before
claim. Do not run a destructive down migration.

Before mounting additional routes:

1. Confirm exact hosted account/entitlement, hard zero-cost edge (including
   exhausted grant), pinned model/operator, data use and execution boundaries.
2. Integrate independently tested transport and require an exact destination,
   payload, request budget, non-redirect, and usage validation in the shared
   validator, disabled by default. Keep existing diagnostic telemetry bounded.
3. Extend the policy/attempt/usage and message metadata constraints, consent
   recipient bound as appropriate, SQL quota-frame/hold/mark/settle/release
   and backoff gates and typed quarantine/replay. Account-wide budgeting for
   a non-calendar grant needs an authoritative start/end/reset, external spend
   deduction and conservative handling of active/unsettled reservations. Do
   not adapt Cloudflare daily accounting or Groq limits by renaming a provider.
4. Re-run fresh/upgraded/race/rollback tests, dual synthetic long-syllabus
   protected Preview checks with exact serving SHA, and independent review.
   This does not approve a true-data recipient, main merge, or production mount.

Offline reference check, no actual network test:
`SMARTCAMPUS_LOCAL_POSTGRES_BIN=... python tools/full_syllabus/check_routing_v2_postgres.py`.
