# Post-core ordinary Groq: one production writer (held)

This is a separate release. Do not add it to the core assistant PR, arm a
live policy from a cron job, change billing, or use Groq for full syllabi.
Preview and local app builds use local extraction even if a Groq key was
accidentally configured. Keep their Groq key unset. Existing deployments
are immutable; before arming, prove all old build URLs, old mode runtimes,
scheduled jobs and enabled keys cannot spend on this organization. Do not
infer zero from an empty or sampled dashboard.

## Activation conditions

1. Apply the reviewed additive migration and verify fresh/upgrade and
   stale/missing-proof rollback. It adds no active proof. Verify the exact
   production backend deployment ID, Git SHA, live and different preview
   Supabase tenants, Free organization/default project for the exact
   openai/gpt-oss-20b credential, as well as billing with no paid
   continuation/top-up and applicable ZDR/ordinary-purpose consent.
   Provider sees the question, language and short verified excerpts with
   request-local source aliases, never persisted chunk IDs or the full file.
2. Before issuing any live capability, verify all four provider quotas from
   the exact authenticated organization (and cap any split input/output
   limits independently or conservatively use their minimum as combined
   TPM). Include a defensible bound for every outside mark seen in the
   trailing 24h/60s plus 20s of dispatch headroom. For one measured diagnostic (one call, known bound
   <=1500 total), conservative outside bounds are 1 request and 1500
   tokens in each still-overlapping window. Only clear a bound after the
   full applicable horizon plus that headroom since the last possible
   outside dispatch and backlog are known. Do not use remaining RPD/TPM headers as this proof. If
   outside callers, ambiguity or probe upper cannot be bounded, stay local.
3. An authorized operator uses the existing secure provisioning path to
   bind SHA-256 of the exact version of the backend key, non-secret tag,
   deployment/tenant/code, Free and ordinary privacy outcomes, all four
   limits and external bounds, evidence hash, verified_at and valid_until.
   Reissue evidence only after fresh explicit review (max 24h; never auto-
   renew). Never read a key from a Vercel log, paste it or put it in SQL.
   Leave OPENAI_LOG unset or not DEBUG, and ensure the effective
   openai._base_client logger is not DEBUG (including parent loggers).
   The SDK's DEBUG output can contain the question and excerpts. Ordinary
   Groq uses direct, bounded HTTP with no SDK, and this additional preflight
   declines unsafe settings before loading a key, reserving or sending.
   The route rechecks around the native commit and at dispatch.
   Only the selected build sets production environment
   SMARTCAMPUS_ORDINARY_GROQ_FREE_GATE=prod-shared-personal-v1 and the existing
   mode/account variables. Old/alternate deployments with wrong binding
   cannot mark against this policy. Guard separately against legacy tenants.
4. Start with consented synthetic ordinary questions and real browser at
   the exact live domain/API version. Verify results, citation/reload,
   idempotent retry, local extractive fallback, withdraw/rollback, privacy,
   usage and external billing before wider use. Production-only quota:
   up to 15 external sends/student per Almaty day and 5 per rolling minute;
   provider cap of 4 RPM and other shared Free caps may bind earlier. Local syllabus answers
   do not consume the external allowance. App usage is personal accounting,
   not provider availability or a capacity guarantee. These counts apply only
   to ordinary Groq. Cross-provider per-student budgets and single-charge
   fallback require the separately reviewed person/operation ledger.
   The combined Groq adapter refuses to reserve until both production
   canonical wrappers ordinary_begin_with_personal(uuid) and
   ordinary_settle_with_personal(uuid,text) exist. No legacy/unmetered
   route and no trial wrapper can unlock this build. Begin must atomically
   mark the Groq send and verified person under the stable ordinary operation
   as attempt ordinal 1, with no fallback. It must return newly_marked and a
   current launch lease. Canonical terminal settlement is in the same
   transaction as vendor settlement; unknown delivery remains uncertain.
   The Groq ledger remains the sole authoritative writer for Groq quota units.
   Until all external surfaces for the selected cohort share the same visible
   personal ledger after a drained cutover, leave the separate Groq gate off.

## Outage and rollback

The first marked unknown delivery, provider 429, protocol rejection or lost
settlement conservatively stops subsequent Groq sends account-wide. This
reuses the durable ledger; a sending row also prevents concurrent starts
before an upstream 429 can be settled. 429, timeout and post-mark results
are never retried/fallen back; later turns may use local extraction,
independent of the protected Full Syllabus Assistant. The frozen window is
24h plus dispatch headroom; do not delete ledger rows or reset a breaker
to force another send. The server anchors a five-second monotonic lease
before marking and only arms it after commit. Recheck before entering HTTP
and again before yielding the request body after connect/TLS. Tighten
connect/write/pool timeouts to the lease remainder. Provider accounting uses
80 seconds and 24h+20s marker lookbacks, not a guarantee of its exact receipt
time. A stale mark retains the conservative hold and is not retried.
An unacknowledged database commit is a separate pending state: close the
connection, do not send, settle, fall back or overwrite the original receipt.
Same-idempotency-key replay reports pending; inspection/reconciliation may
determine later whether the two matching marks actually committed.
Unlisted source aliases and duplicate JSON keys are protocol rejections,
not valid no-answer selections. A rejection with exact pinned-model usage
settles those actual tokens but still freezes Groq; unknown retains gross.
The read-only aggregate keeps deployment proof versus circuit states separate
and shows unknown rolling headroom when blocked. It cannot attest that
runtime is using the matching key/project.

Rollback: revoke the DB proof or remove the pinned writer fields before
changing aliases/old deployment; already marked sends cannot be recalled.
Disable the production writer env and remove the account key from old
deployments when approved. Check ordinary local answers, full assistant,
history and metrics. Never down-migrate or restore the 110/90/6 external
budget. No deployment, hosted DB change, provider request, key access or
quota activation is made by this patch.
