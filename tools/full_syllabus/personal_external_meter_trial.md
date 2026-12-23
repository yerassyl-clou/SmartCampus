# Central personal external-operation trial (exact #121 (2989410))

Source baseline: `298941076429c49710d3e89a5bc5950e5d9c5dbb`. No runtime imports,
release approvals, production or Preview configuration, migration history,
provider accounts, outbound requests or #121 changes. These trial files are
not a deployment or production migration. They prove the PostgreSQL design
and an offline display function, not live provider or browser acceptance.

## Semantics

- A logical user submission uses one stable server-owned `(actor, origin,
  operation_id)` tied to the already authorized, immutable request receipt.
  `actor` is the same verified central auth-profile UUID in every provider
  path; `origin` is the originating surface, NOT the current provider or
  fallback surface. A UI transport retry reuses the same operation; two
  separate real submissions do not. One metering authority per app trust
  domain; Preview fixtures never mutate or borrow Production usage records.
- Atomically when the first physical dispatch is marked, the personal total
  advances once (15 in Asia/Almaty day, 5 in the preceding minute). No
  charges for route selection, a refused/rolled-back prewire hold, or a
  local-only response. Every committed physical attempt has its own ordinal,
  immutable receipt and provider/model. The existing specific provider
  writer must still reserve/account every attempt using its own units and
  window. This trial does not decrement or model vendor token or neuron use.
- An explicit second attempt is possible only on an immutable server-
  authorized fallback plan after a terminal, positively known pre-generation
  rejection from the exact transport and after current authorization checks
  for the target. Timeout, lost/ambiguous ACK, bare 429/503 without the
  reviewed provider-specific evidence, content/validation failure, consent
  change or an unsettled attempt is *not* that proof. Unknown marked
  attempts hold the personal unit and the existing provider reservation;
  no automated retry/refund. The second mark does not charge another
  personal unit, even if sent after midnight while the same lease holds.
- The five-second handoff allowance requires a monotonic absolute start
  deadline measured before the mark transaction, acknowledged commit, an
  unexpired DB marker and the stricter provider/safety/consent deadlines,
  checked at the actual transport boundary. If timing cannot be guaranteed,
  no send and no refund after committed mark. No silent async queue,
  retry, redirect, or reuse of the marker. The conservative 65-second
  lookback/near-midnight fence assumes that max handoff and a healthy DB
  clock. This protects the rolling minute under bounded dispatch jitter;
  the display may briefly show rate limit beyond 60s.
- Display projection accepts only currently enabled exact-workload,
  audience/privacy/actor-eligible, verified-free routes. Consume all
  relevant canonical bucket headroom (including project/account parent
  buckets and uncertain holds) for a bounded full request. Independent
  pools can contribute additional equivalent reservations; never add
  unlike raw units, model aliases, accounts with unknown independence, or
  different workloads. Counts describe current-window headroom only,
  neither daily/monthly throughput nor guaranteed sends. Unknown differs
  from known zero. Provider periods remain separately displayed elsewhere.

## Integration that remains (must be independently reviewed before use)

1. Implement narrow server-only wrappers in the existing private SQL mark
   routines (regular/versioned Assistant, optional preview, future model
   runtimes, authenticated ordinary Groq, and any student-facing feedback
   egress that shares this feature). Derive actor and stable immutable
   receipt from trusted locked rows; do not let PostgREST or clients call
   these primitives or pass authorization flags. Existing source proof,
   consent/recipient policy, exact build, account pins, per-provider
   budget/locks and egress controls stay authoritative. The existing v1
   reserve temporarily writes `first_sent_at` before restoring it, so it
   must **not** be used as an insert/update trigger for the personal unit.
   Integrate where `assistant_attempts.dispatch_marked_at` is committed
   (see `backend/app/data/assistant_runtime_pg.py:mark` and each versioned
   equivalent), not when a provider is selected or reserved.
2. Ordinary Groq has a distinct existing debit contract in
   `backend/app/routes/v2/pg_chat.py:admit/before_send`, based on
   `smartcampus_private.reserve_ai/begin_ai_send`. Bind the same verified
   profile UUID, origin ordinary, stable ordinary request ID, single pinned
   model receipt and no fallback. All central and provider mutations for
   an eligible mark occur in one transaction, with the central actor lock
   after existing provider locks and row checks. No provider acquisitions
   after it, no committed partially rejected marker, and no cross-DB
   split-brain reservation. If a central limit is returned, roll back
   provider mark too, and use the existing proof-of-unmarked abandon path
   for a previously committed vendor hold. Map time/429/replay errors and
   validate savepoints, unknown commits and transport deadlines end to end.
3. Pair known rejection state with the existing trusted classifier and
   confirmed provider settlement. Never accept an arbitrary client outcome
   as “known.” The actual provider ledger marker and the canonical
   physical attempt should have a durable one-to-one receipt reference,
   while the provider ledger remains the only writer of provider units.
4. Ensure upgrade and rollback preserve mixed traffic. Quiesce **all**
   old writers, reconcile/backfill current Almaty-day and rolling-window
   dispatch receipts from both ledgers, or cut over after a verified reset
   and quiet rolling-window barrier. Do not backfill never-marked reservations;
   ambiguous marked records remain charged. Check abuse controls and actor
   identity under every link (legacy/direct route, new browser app, concurrent
   requests); switch every egress writer together so old paths cannot
   bypass the shared counter. Define bounded retention/erasure tied to
   verified loss of authorization and historical idempotency. Keep a
   rolled-back runtime fail-closed until the authority is consistent.
5. Point status/UI to central **personal** usage only through the existing
   authenticated actor-scoped private path; local abuse limiting stays separate.
   Remove redundant old *app-wide* fixed limits only after verifying the
   new path and compatibility; do not remove provider limits or the
   central ordinary Groq organization cap. Existing 110/90 normal-mode
   fallback is not authority for hosted spent traffic: `_strict_chat_budget`
   already rejects that legacy path. For display populate the projection
   from admitted routes and authentic reconciled evidence; never roll up
   raw debug counts, cached “free” flags, or internal account identifiers.
6. Native trial ACL is deny-by-default, owner-only; reviewed private
   wrappers are a later step. Test actual role/claim handoffs and Supabase
   exposed-schema settings with real local deployment-compatible schema,
   Preview browser and exact production gates. No claim of those checks here.

## Reproduce in a disposable Unix-only native PostgreSQL cluster

Do not point this trial at any existing cluster (not even a development
cluster). For a Homebrew PostgreSQL 16 installation (UTF-8 DB; `psycopg`
already installed in the app venv):

```sh
umask 077
pg=/opt/homebrew/opt/postgresql@16/bin
tmp=$(mktemp -d /tmp/sc-meter-pg.XXXXXXXX)
mkdir "$tmp/socket"
trap '"$pg/pg_ctl" -D "$tmp/data" -m fast stop >/dev/null 2>&1 || true' EXIT
"$pg/initdb" -D "$tmp/data" --auth-local=trust --auth-host=reject --locale=C --encoding=UTF8
"$pg/pg_ctl" -D "$tmp/data" -l "$tmp/postgres.log" \
  -o "-c listen_addresses= -c unix_socket_directories=$tmp/socket -c unix_socket_permissions=0700 -c smartcampus.personal_meter_trial=disposable_local_only" start
python -I -B tools/full_syllabus/check_personal_external_meter_postgres.py "$tmp/socket"
python -B -m pytest -p no:cacheprovider -q backend/tests/test_assistant_personal_capacity_trial.py \
  backend/tests/test_assistant_capacity_reporting.py backend/tests/test_assistant_quota_replay.py
```

The daily-limit race test seeds earlier rows, so run after 00:04 Almaty
and not in its last 5 seconds before midnight. It does not use any live
AI provider or actual student document.
