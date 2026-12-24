# Cloudflare fair-share v1 candidate R2 (held, owner-reviewed)

**Scope:** source and native local tests only. Installs dormant; no existing
ledger, release capsule, validity, consent, quota, or production/Preview
configuration changes when this patch is prepared. This is a manual guarded
forward operation, not an ordinary Supabase migration or a provider enablement.
It matches the original production native reserve function by SHA-256 of
`pg_proc.prosrc` and preserves its ABI/ACL; no match means stop. A managed
Postgres role cannot attest its own project from a session string; exact
connector/database target and production issuer must be independently checked.

## Accounting contract

- Exact live Cloudflare GLM route only, capped by the lesser of the verified
  policy, 7,000 internal neurons, and this UTC window's low-water cap. Existing
  global request, rolling minute, input TPM, day neurons, dispatch, consent,
  attested release, and shared 15 logical-operation anti-spam gates stay
  authoritative. No pricing calculation, policy limit, or physical dispatch
  is added or changed. [Cloudflare pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)
  publishes a 10K free daily allowance; that is not the app's authenticated
  account balance or permission to increase its native cap.
- Cohort uses independently verified production workspace membership plus
  admitted signup receipt, active registered non-admin account, confirmed
  Google identity, no revoked/deleted/banned account, and existing staff/fixture
  exclusions. The additional owner-managed exclusion table is for individually
  verified QA identities not marked in the current canonical metadata. No
  names, email, identity, cohort count, or provider credentials in application
  responses. Before enabling, privately verify this actual cohort instead of
  inferring it from DAU, sessions, recent chat, or test usernames.
- Within the same native UTC interval (reset at 05:00 Almaty), first
  activation/usage and first authorized status GET persist the actual verified
  ceiling and unique eligible student count before showing any balance. Every
  membership insert and later authorized status/attempt observes high-water
  under the existing quota lock. A stale/unsealed current count is not a
  positive share. Future reservations never increase shares on a deletion; no previously accepted hold or usage is removed. Percentage
  split is snapshotted for that window: default 90% base, 10% operational
  reserve, both **inside** the cap. With B=7,000:

  | Eligible students | Direct split | Default base |
  |---:|---:|---:|
  | 10 | 700 | 630 |
  | 20 | 350 | 315 |
  | 21 | 333 | 300 |
  | 50 | 140 | 126 |
  | 100 | 70 | 63 |

  These are internal units, not counts or guarantees of availability.
- Reserve atomically using original native bucket and attempt write plus the
  personal check in one unlocked-to-network transaction. Existing advisory
  (11706031,1), owned operation, original quota rows, new daily high-water.
  Native denial rolls back all provisional resource increments/attempt. A
  bounded request-local native marker allows committing only the monotonic
  observation on an exact known prewire denial; unknown/legacy routes still
  roll back. Tightened cap changes also seal their low-water under the existing
  lock (policy mutation aborts if a competing transaction owns that lock). Only
  successfully reserved attempts may progress to the existing signed
  dispatch marker. No second ledger or separate balance writes. Existing
  single per-actor active-operation guard remains responsible for concurrency.
- Known terminal usage (including an invalid output) and unresolved reservation
  are mutually exclusive in derived balance. A confirmed pre-dispatch
  abandonment is the only exclusion from native reserve. Erased/unattributed
  gross is conservatively charged to the operational pool; global accumulated
  reservation and historical usage are unchanged. A known settled cost can
  release personal excess only, never erase the native cumulative upper bound.
  No implicit retry or refund on uncertainty.
- At most one beyond-base reservation per student/UTC day (unless that exact
  hold was definitively reversed before dispatch). Prospectively require its
  overage to fit remaining shared pool; earlier held/spent overages, all
  operational/QA usage, and unattributed gross reduce availability. Ordinary
  base requests remain behind the hard global cap. Explicitly excluded QA/
  operators do not get a share but may use available operational room; an
  unverified nonstudent without a separate operator/QA classification is not
  silently given a budget. Other providers stay on their independent quotas.

## Compatibility and safe control

- `GET /api/v2/assistant/status` can carry `budget` only when the verified sole
  Cloudflare production route, personal meter and optional SQL read are
  present. DTO v1: provider `cloudflare`, resource `neurons`, state
  `available|limited|unavailable`, integer base-percent/entitlement/spent/held
  (null when unavailable), bounded same-day shared-burst availability, UTC
  reset. Base percentage is floored; does **not** grant egress. A known global
  day/minute/TPM exhaustion or technical daily/rolling request limit reports limited.
  Keep historical `used`, `daily_limit`, `resets_at` at their original
  request-count/Almaty-calendar semantics. Dormant/missing SQL omits the new
  field. After consent changes, a fresh status GET loads the optional meter.
- `assistant_personal_budget_limit` is pre-dispatch 429 with same-key terminal
  receipt/readback; no alternate provider or repeated HTTP request. Existing
  local-only recovery is allowed when the original operation was
  definitively not dispatched. Old backend builds may display the generic
  unavailable message until updated, so leave dormant during mixed versions.
- Never apply with an unverified scope or while another release owner is
  performing deployment/renewal. Before acceptance: selected exact source
  CI/native fixture, protected non-egress mixed-version and frontend checks,
  current live Free account/fingerprint/carry guard/signed release and cohort
  evidence, verify current native function preimage, reviewer hashes, and
  quiesce/drain active attempts. Do not run protected/provider calls just to
  manufacture fair-share data. This operation is production-bound to prevent
  pointing the real admission logic at synthetic Preview. Its production
  parity must be tested in disposable SQL fixtures and reviewed before any
  live enablement; protected Preview support needs a separately scoped
  synthetic lane rather than rewriting the project guard.
- To enable in a **separately reviewed** owner transaction, take existing
  (11706031,1) advisory lock; ensure the verified current native activation,
  same installed schema and scope; require no pending/sending native CF or
  unknown installation action, snapshot current cap/cohort and reviewed QA
  exclusions, then change only the singleton enabled flag. Revoke/no-traffic
  remains the existing signed release mechanism, not this flag. Rollback of
  the new allocation rule: set that flag OFF under the same lock; leave every
  attempt, old meter, daily window, idempotency receipt and personal ledger.
  Never replace the admission signature, scope, or daily proof by this flag.

## Local verification

Run `tools/full_syllabus/check_cf_fair_share_postgres.py <pg16 bin path>` with
an existing local PostgreSQL/psycopg environment. It starts a disposable
Unix-only cluster with real migrations, production-schema synthetic subjects,
scope/ACL checks, replica current policy and fake fixture release, actual
native reserve/mark/settle/reversal, deadline and concurrency. It does not
send any provider request or connect to Supabase. Native test and Python
contract should run before protected acceptance; they are not release proof.
