# Exact #121 (2989410) mixed boundary integration rehearsal

Replaces R2 as a cumulative trial patch. Native-only; no changes to production
or Preview code paths, provider credentials, vendor caps, runtime authorization,
release or #121. Two new private SQL wrappers exercise the actual existing
vendor mark (not parallel synthetic copies) inside their original transaction.

- Assistant: `smartcampus_private.assistant_mark_with_personal_trial` calls the
  existing actor/consent/source-locked provider mark, then binds original
  `assistant_operations.id`, provider attempt/model and ordinal. Only exact
  existing v2 `rate_limit` positive rejection (marked, with null usage,
  *and* already validated by the v2 routing mark) can open its allowed one
  fallback. v1 multi-provider fallback is not enabled in this candidate;
  the original single Cloudflare path is compatible. Provider counters
  remain authoritative. The same savepoint ensures a refused/unknown
  central commit cannot return the old provider's successful marker.
- Ordinary: `smartcampus_private.ordinary_begin_with_personal_trial` calls the
  existing actor-scoped begin only if its vendor reserve/own invariant holds,
  then verifies existing strict Groq policy and binds the same stable operation
  UUID. In `pg_chat.admit` it must run instead of `begin_ai_send` **inside**
  the current reserve savepoint, before the existing strict policy recheck
  and shared `db.commit()`. On denial throw inside the savepoint (the wrapper
  already undoes the provider mark; the application savepoint discards the
  earlier unmarked reserve). Preserve local fallback only for the positively
  known prewire denial, never for unknown commit. Keep Sol release's existing
  Groq fence and use the lesser common/vendor deadline, not a second send.
- Status: `personal_usage_trial()` obtains verified actor from the trusted
  current workspace scope. Obtain no authority from status. Initial ledger
  can show >15 used if prior mixed legacy use exceeded it; block additional
  sends until rollover, do not manufacture credits.

## Cutover and transport acceptance still required

The trial wrapper grants are local and opt-in. The old functions intentionally
remain intact to establish compatibility and exercise historical data. Before
any hosted activation, enumerate and switch **all** writers in the trust
domain or disable them fail-closed (legacy endpoint, all Assistant variants,
optional/Gemini and feedback). Do not publish old bypasses alongside an
enabled central meter; another vendor on an unmounted/unmetered path stays
disabled. Promote only a separately reviewed migration and exact runtime;
raw trial SQL refuses non-disposable/TCP environments. The disposable marker
is a defense in depth, not a hosted switch or authority.

Quiescent cutover rehearsal locks legacy dispatch tables, fails if pending or
sending rows remain, and imports first retained Assistant mark and each
registered Groq mark in the active day or previous overlapping rolling
minute. Preserve the established Groq exclusion of legacy settled zero-token
local/skipped answers via `ai_counted`, and historical uncertain marked holds.
Do not backfill unmarked holds or collapse genuinely independent
cross-origin submissions. Once all old writers are positively drained and
blocked, switch the status source and all marks atomically; reconcile DB rows
against the current exact release and race the legacy endpoints for bypasses.
No real usage or production readiness is claimed from the synthetic trial.

In `assistant_runtime_pg.ExternalRuntime.mark` use the wrapper under the
same locked proof/consent/approval transaction. Capture a monotonic fence
before entering it, arm only after a good committed `newly_marked` receipt,
and require it at the final real transport boundary alongside stricter global,
provider, consent and source checks. The unwired helper
`personal_launch_fence_trial.LaunchFence` covers one-time acknowledgement,
absolute marker expiry, monotonic bound and no replay. Ordinary merges at
`_GroqWireFence` (Sol release follow-up); never dispatch from a newly
created raw HTTP path, async queue or hidden retry. If the launch cannot be
certified, no I/O; after a committed mark settle uncertain/retain both holds
without second transport. Wire tests must cover process/commit timeout,
last-second fence expiry, second route only after the same prior receipt,
local search, retry, cancellation, and old call path disabled.

Use the previous trial's documented private-cluster setup, with either the
current OS owner or `PGUSER=postgres` plus `initdb -U postgres`. In a *fresh*
disposable cluster run:

```sh
python -I -B tools/full_syllabus/check_personal_boundary_postgres.py "$tmp/socket"
python -B -m pytest -p no:cacheprovider -q \
  backend/tests/test_assistant_personal_launch_fence_trial.py \
  backend/tests/test_assistant_personal_capacity_trial.py \
  backend/tests/test_assistant_capacity_reporting.py backend/tests/test_assistant_quota_replay.py
```

The native integration harness replays the exact migration chain and original
barrier fixture. It exercises two physical Assistant attempts for one unit,
qualified ordinary debit against the same actor, refusal and rollback at both
true provider boundaries, scope ACLs, and a mixed idle legacy import with
idempotent readback. This remains a local no-HTTP rehearsal.

## Production route switch (not implemented in this rehearsal)

Build one rollover/fence release for all enabled egress, carrying current
Cloudflare proof without broadening model/operator/notice. Keep Groq's
organization writer and privacy/budget checks unchanged. A production
switch needs explicit route identities tied to the exact signed deployment,
not arbitrary booleans, a description in the UI, an environment alone,
or the test setting. After verifying all authorization independently, permit
only routes present in a private operator-approved allowlist with an exact
build pin, validated scope, effective time/expiry and reviewed free-privacy
evidence. Disabled/unavailable routes remain local-only and debit neither
personal nor vendor quotas. The shared identity, existing scope and
transactional mark receipt do not get overridden by provider configuration.
For old-runtime or any unsigned/unreviewed route, the new switch fails closed.

Do not stage this patch as a production promotion today: no migration or
active binding is provided. Release the previously qualified exact #121 if
its independent gates pass, rather than substituting this rehearsal. Confirm
real combined Preview, migration/role/bypass cutover from actual deployed
schema, independently reconciled current-day receipts, actual 5s transport
enforcement, exact SHA CI, and new own signed production admission first.
