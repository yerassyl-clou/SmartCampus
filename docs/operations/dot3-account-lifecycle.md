# Account lifecycle: held release candidate

This handoff is for the owner/integrator. It does not authorize a deployment,
a production deletion test, use of an administrator secret, or changes to a
live Supabase project. Base: `0cc5117c3eb0d4cd5f3e3321055e7989d0994ed8`
(PR #138); separate branch `integration/dot3-account-lifecycle`.

## Existing components and intended boundaries

| Component | Existing implementation reused |
|---|---|
| Auth/verification | Google OAuth PKCE, verified JWT and live Auth session, owner-scoped workspace transaction |
| Logout | `DELETE /api/v2/session` (current session only), local Supabase sign-out and protected workspace reset |
| Account request | `DELETE /api/v2/account`, strict `{confirm:true}` + UUID idempotency key, 202 pending receipt |
| Data operations | `request_cleanup`, owner/profile transaction, `claim_cleanup`, `verify_cleanup_storage`, `fail_cleanup`, `complete_cleanup` |
| Worker | Existing leased `CleanupRepository`: verify Storage absence before Auth removal, then complete/scrub receipt |
| User controls | Settings, independent AI/privacy consent controls, adult privacy request path; multilingual strings |
| Meter/retention | Native metering and global provider financial/usage records, non-identifying cleanup completion receipts and aggregate reports |

Deletion is not logout. Signing out of one session does not revoke an
already-issued token by itself; the workspace checks the actual Auth session
for sensitive operations. Deletion requires a new verified Google OAuth
session for the same owner within five minutes and a separate explicit final
confirmation. The native API independently checks the signed current session ID
and server-owned session creation timestamp (recent authentication); it does not
require a separate server-issued two-session challenge. The frontend enforces a
different SID for its explicit reauthentication flow. OAuth return never
authorizes deletion by itself. A 202 is
acceptance of a pending cleanup job, **not** proof that data or Auth identity
has already been removed. A lost acknowledgement is not permission to submit
a second destructive operation. The browser preserves an opaque per-owner
unknown-attempt marker and asks for operator verification; previously read
local view content may remain until revalidation/logout, while an accepted
request has already fenced all future workspace access on the server.

The route may return a fixed error for stale reauthentication (403), an
unfinished operation or unresolved accounting (409), other idempotency
conflict (409), or unavailable cleanup capability (503). Do not translate
those errors to a success or silently retry. Account identity is derived from
server-verified claims, not a requested owner ID. After admission of a
deletion, local content is cleared; sessions and consent/access must be
revoked before processing physical cleanup.

## Safety and policy boundaries

- API key/token values, owner identifiers, document content, questions and
  raw provider responses are not operational log fields. No browser
  administrator/service-role key.
- Existing owner-specific Storage removal is based on verified registered
  keys, not arbitrary user-supplied paths. Only exact owner-prefixed canonical PDF/DOCX keys in the non-public
  registered text-upload bucket, with matching storage owner and no competing
  foreign document, are admitted. Legacy/orphan/mismatched paths fail closed.
  Storage metadata deletion alone does not remove stored bytes; verify actual
  absence before removing Auth.
- Deleting an Auth user may cascade profile, course and personal-meter rows.
  Unsettled/in-flight activity blocks admission before the tombstone. For
  known settled usage, the accepted job retains a finite job-only
  `not_before` cutoff at least 48 hours after the latest relevant personal
  usage/admission timestamp, or now if already elapsed. Revoke access
  immediately but defer hard Auth deletion until that cutoff, covering the
  known minute/day windows without a permanent email/Google-ID tombstone.
  The worker checks scope and unresolved holds again. This is an engineering
  safety window, not a legal retention rule; hosted same-Google identity
  continuity and all currently deployed meter preimages require review.
  Never refund shared provider gross, discard uncertain receipts or clear
  account allowance to allow a second mark.
- Scrub owner-linked personal projections including per-account report
  rows, separate from approved anonymous aggregate snapshots and required
  accounting/cleanup evidence. Existing cleanup receipts become
  prune-eligible at 180 days; the repo does not assert that a scheduled prune
  exists or that this is a guaranteed hosted upper retention bound.
- A deleting account must not regain workspace access or start new
  inference; the ledger/holds remain authoritative until known settlement.
  Deletion cannot undo already-dispatched third-party processing or
  instantly purge restricted provider backups/logs; comply with the
  current processing notice and separately reviewed retention schedule.

Primary references used to check the contract:
[Supabase user management](https://supabase.com/docs/guides/auth/managing-user-data),
[Supabase sign-out scope](https://supabase.com/docs/reference/javascript/auth-signout),
[Supabase sessions](https://supabase.com/docs/guides/auth/sessions),
[SmartCampus data-operations QA](../final-exam/quality/DATA_OPS_QA.md),
[SmartCampus metrics runbook](../final-exam/pilot/METRICS_RUNBOOK.md).
The current app disclosure is in `frontend/src/i18n/copy.js` and
`frontend/src/app/Shell.jsx`. No new legal or archival retention period is
asserted here.

## Native operation and migration consequences

The additive file `database/supabase/operations/account_lifecycle_held.sql`
is an explicitly installed *held operation*, not an automatically applied
migration. It starts its gate closed, introduces a private job marker/defer
timestamp and private preflight/freshness checks, replaces only the existing
account branch of `request_cleanup` using guarded exact anchors, and adds
service-only leased scope/readiness checks. It does not widen workspace roles
to Auth administration or mutate provider quotas/limits. The app preserves
the explicit hosted cleanup hold. It does not authorize older canary/Preview
preimages with unreviewed actor-linked records. Native catalog rejects known
protected Preview tables or an old partial Groq permit table without the validated
actor-to-profile cascade; worker scope repeats that fence.

Existing records are not deleted by installing the candidate. Existing
non-account cleanup must keep working; preexisting account jobs without the
new acceptance marker must not be upgraded silently to Auth deletion.
Operations on an accepted account remove current sessions, user-linked
data and reports, retain independent aggregate values and financial
evidence; after physical completion the prior cleanup receipts are scrubbed.
Any operator-supplied worker must respect the native lease/positive scope,
Storage-before-Auth order, cutoff, and verification after lost responses.

No hosted concrete Storage/Auth administrator transport or scheduler is
included: the local evidence uses real disposable PostgreSQL state and
test-only Storage/Auth adapters, and `CleanupRepository.process(job_id)`.
The integrator must not enable hosted deletion until the separately
approved project-bound worker, managed Auth/session/refresh cascade,
storage provenance, retention and account re-enrollment checks are verified.

## Release/rollback gates (owner only; not executed)

1. Obtain independent code and exact combined-tree CI review. Confirm
   ordinary student, admin/operator, consent-withdrawn and expired session
   behavior on a disposable, isolated fixture.
2. Review native installer/ACL/trigger preimages, all existing lane
   accounting and retention, all owner-linked tables/Storage paths, and
   allowed project binding. Confirm no fresh-account quota reset; reject or
   defer unsafe requests rather than weakening a runtime guard.
3. A separately authorized, least-privilege worker must be available,
   independently authenticated to the exact project, process only durable
   leased jobs and not accept arbitrary owner or storage identifiers.
   Verify lease expiry/takeover, dependency failure/unknown outcomes and
   Storage-before-Auth on synthetic users before enabling any live capability.
4. Keep the current production/Preview account-cleanup capability disabled
   until these checks plus owner review of actual privacy/retention and
   worker scheduling are complete. Do not change unrelated provider flags,
   account quotas or existing migrations.
5. Rollback: disable the account-cleanup capability first (keep logout
   available), prohibit new cleanup admissions, inventory pending or
   ambiguous jobs read-only, retain leases/receipts/accounting and preserve
   the deleting access fence. Drain/reconcile previously accepted requests
   with the reviewed worker and owner policy. Revert application code only
   after compatibility review. Never roll a deleting account back to active
   merely to resume old HTTP paths, remove retained financial receipts, or
   restore a deleted identity/content from backup without separate explicit
   authorization. Physical deletion is irreversible, not a rollback action.

## Evidence

Local synthetic evidence (PG17.12, no hosted URLs or provider credentials):

- 83 targeted backend tests passed, including T13 account lifecycle, existing
  data operations and session tests. The independent full overlay check
  (CF R3, Gemini V4, Groq R4/R5, Ax V3/bridge) passed closed-by-default
  installer, native busy/not_before lookups and actual synthetic Ax marked
  and uncertain holds with 1396 gross retained. It does not prove all
  possible provider preimages or hosted identity behavior.
- Frontend: 10 focused Node tests, all 93 frontend Node tests, Vite build
  passed. 9 documents-suite browser tests discovered (1 existing, 8
  lifecycle); local Chromium process startup stopped before assertions due
  to Unix socket restrictions. GitHub's browser job must actually pass the
  updated assertions on the exact draft commit; do not call the local
  browser run a PASS.
- Native integration exercises a registered own Storage object, adapter
  outage, repeated same receipt, Auth acknowledgement lost after commit,
  all-session revocation, a new session on a deleting identity denied,
  known recent usage deferral and another account unchanged. No real user
  or provider/hosted data was accessed.

Exact draft diff and CI run are separately linked in the PR handoff. No
live API, real user, hosted Storage or database mutation was exercised.
