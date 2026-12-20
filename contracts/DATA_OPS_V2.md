# DATA_OPS_V2

Version: v2.7.0 · FINAL-09 retrieval, quotas, metrics and cleanup contract

## Trust and access

`owner_key` is the verified Supabase Auth subject established by FINAL-03.
Clients do not provide an authoritative owner identifier. `read_context` and
cleanup requests run under the caller's authenticated identity; accounting,
signup admission, event writes and cleanup workers use explicitly granted
`service_role` RPCs. The usage ledger, signup admission rows, quota locks,
processing-attempt rows and cleanup queue are not directly accessible to
application roles.

Fresh disposable installations use the accepted main migrations 001–005 in
order (uploads 003, workspace session 004, workspace RLS 005), followed by
`007_usage_search_cleanup.sql` and `008_final09_review_fixes.sql`.
FINAL-09 does not own version 006. For the recorded #74 staging shape
(001/002/004/005), 003 is a prerequisite before 007/008; do not assume that a
higher recorded version includes uploads. The staging-shaped rehearsal uses
synthetic data only and does not authorize a hosted migration or history repair.
A database containing the older draft FINAL-09 versions at 004/005 needs a
separately reviewed reconciliation, not a rename or a blind replay. Existing
frozen snapshots and their results are not rewritten.

On a protected workspace the authenticated cleanup RPC (including a retry)
and both operator reporting RPCs require the active #74 workspace session in
addition to their existing owner or operator checks. A denied or revoked
session returns SQLSTATE 42501 (`active_workspace_session_required`). The
service-role worker permissions are unchanged.

## Owner-scoped retrieval

`read_context(course_id, query, limit)` returns at most four chunks from ready,
non-deleted documents owned by the authenticated subject and selected course.
It uses PostgreSQL `simple` text search with a bounded keyword fallback and
returns the original source locator with each excerpt. The Python
`SearchRepository` normalizes query text with Unicode NFKC, rejects empty or
over-600-character queries, and rejects limits outside 1–4. This contract
provides retrieval only; it does not dispatch an AI provider request.

## AI accounting

An application creates a durable reservation with a unique `operation_id`
before dispatch. `begin_ai_send` permits only the first provider dispatch for
that operation. The dispatch transition rechecks the applicable Almaty-day,
rolling-minute, token and in-flight limits under the same serialized quota
locks used at admission. Settlement records consumed tokens and outcome; a timeout
whose provider outcome is unknown retains the reserved-token charge in the
`uncertain` state. Replays return the stored operation state and cannot create
a second provider send. The application must never call the provider unless
the reservation was newly created and the send-once transition succeeds.

| Limit | Registered | Demo | Ops |
|---|---:|---:|---:|
| Requests per subject per day | 6 | 2 | 5 |
| Requests per actor class per day | 90 | 15 | 5 |

Additional shared limits are 110 requests/day, 4 requests/minute, 6,000
reserved tokens/minute, 165,000 charged/reserved tokens/day and 1,500 reserved
tokens per request. Demo subjects are additionally limited to one request/hour.
Quota checks use transactionally locked rows so concurrent reservations or
dispatches cannot oversubscribe a quota. A reservation that was valid at
admission but exceeds a limit by dispatch is not sent.
Daily admission accounting follows the persisted dispatch Almaty day for sent
operations; an unsent reservation remains charged to its admission day.

Signup admission is idempotent by operation and identity, capped at 60/day and
5/minute. Rejected requests return a retry interval when one can be computed.

## Upload capacity and processing limits

Migration 007 extends FINAL-07 upload reservations. Each new intent reserves
the worst-case 10,000,000 bytes against both the 40,000,000-byte per-owner and
700,000,000-byte shared stored-plus-reserved ceilings, independent of the
client's requested maximum. Global and owner locks serialize concurrent
reservations. Ready uploads reconcile their reservation to actual source bytes;
failed uploads remain charged, and expired intents remain charged until the
exact object is confirmed absent. Deduplication is by owner-scoped operation
idempotency and one live intent per document.

A user may start at most 15 uploads per Almaty day. The workspace also resumes matching unfinished transfers by owner, course, name, MIME type, length and digest. Processing is limited to
up to 150 attempts/day subject to the rolling CPU allowance, one active attempt per user and two active platform-wide
attempts. Daily start and processing limits remain in force alongside the
worst-case storage reservation accounting.

## Workspace chat

New questions share a rolling four-per-minute guard. The six daily AI requests per
registered student are charged at Groq dispatch after retrieval and prompt checks.
The server returns used, daily_limit, resets_at and server_time at GET /api/v2/chat/usage.
A settled zero-token skipped selection is excluded. Uncertain sends retain their full
token reservation. Idempotency keys remain scoped to the verified owner.

## Events and metrics

`append_event` accepts only enumerated event and actor types. Events carry a
stable operation identifier, required workspace release, mode and bounded
outcome code; registered owner identity is stored only when applicable.
Registered events require an active verified account with the current consent
version. Meaningful-activity eligibility is snapshotted only after the
database verifies the owned document, grounded same-course citation or saved
deadline. Admission, settlement, signup and deletion events are accepted only
when their operation, actor/owner, mode, release and terminal state match the
durable source row.

**Producer attribution.** Capture the release when the source record is written,
not when analytics first consumes it. On a multi-workspace producer, use the
verified issuer's `app_metadata.smartcampus_release_id`. A producer instance
dedicated to one verified release can instead be explicitly bound with the
service-only `configure_producer_instance_release` RPC. Leave that binding
unset for shared instances. Membership or an analytics caller's selected
release is not independent evidence. Missing or disagreeing producer context
leaves the source unattributed; analytics must not invent a release. A
document, deadline or assistant message also requires matching course
workspace evidence. Release-labeled AI admission, settlement, provider-error
and signup events also need matching producer ledger/admission evidence.
A fixture event with a matching registered release label and no workspace
binding can contribute only to the separate `demo_events` (demo mode) or
`rate_limited` (demo or ops mode) counts, subject to mode, cutoff, effective
interval and coverage checks. It is neither verified workspace evidence nor
an input to live metrics.
This code does not provision or verify a hosted JWT issuer or authorize a
hosted deployment.

`create_metric_report_snapshot` captures one server-validated cutoff
(`statement_timestamp()` by default; an authorized operator may request a
bounded past cutoff for reproducible reporting), verified workspace/release
membership and the eligible-account denominator at that same cutoff.
`summarize(p_snapshot_id)` returns those frozen values; its `as_of` field is
the recorded cutoff. `window_from` and `window_until` are the requested report
envelope; `effective_from` and `effective_until` are the bounds actually used
for that row. Intervals are half-open (`from <= t < until`); live
`total_registered` is a stock measured at one instant, with both effective
bounds equal to the cutoff. A snapshot created before these columns existed
returns null for those bounds; do not reconstruct them in a client. Live
events require a verified release and owner membership in that workspace. `mode='live'` alone is not evidence
that a workspace/release was verified. Registered production
metrics require `mode='live'`; demo, preview,
test and ops traffic are excluded from those aggregates. Demo and ops rows are
separate. Day-based summaries use Asia/Almaty. Access requires an active, unexpired
operator ACL entry and a confirmed active admin account. Coverage is keyed by
the exact metric, release, mode and time window; an unavailable metric value
is `null`, never an observed zero. Activity, registration and eligible
denominators use the same release-scoped account cohort and stored cutoff.
Snapshot rows include `active_accounts` (Almaty-day DAU),
`rolling_30_day_mau` and `eligible_active`; observation start clips each count
window. Each interval metric uses coverage for its own metric, release, mode
and effective interval, recorded at or before cutoff. This also applies to
demo and ops rows; coverage stored for a larger interval or after cutoff is
not coverage for that snapshot. An unavailable source or empty interval
produces a null count with a limitation rather than an observed zero.
A separately verified denominator remains available where the metric
defines one. Non-live provider-error rows use an admitted-attempt denominator
only when the matching mode and interval has admission coverage. Rate-limit
and deletion rows have no denominator. `total_registered` uses its own
eligibility evidence at cutoff instead of interval coverage. A historical
cutoff requires dated eligibility evidence;
without it eligibility is unavailable rather than inferred from present-day
profile state. A historical `new_registered` value also requires a dated,
non-identifying registration count for the same workspace, release, effective
window, cutoff and coverage source version. Do not reconstruct it from today's
Auth records. If that receipt is missing, the value is null/unavailable; the
independently known eligible denominator, if any, remains available. Live
`rate_limited` counts only its effective interval and has no denominator. A
confirmed live denial is recorded by the trusted limiter before asynchronous
analytics delivery, even if a rejected reservation left no ledger row. Use
`UsageRepository.record_live_rate_limit_source` at that producer boundary,
then use the same operation, owner and outcome in the event. The receipt uses
the producer's server-recorded timestamp and release, not the later event
delivery time or a release supplied by the caller.
Partial coverage is labeled and carries its as-of time, source version and
limitation.
Admitted, settled, signup and delete counts are
recomputed from their durable ledger, admission or completed-cleanup evidence.
Non-identifying cleanup completion receipts preserve completion timestamps if
their cleanup job is later pruned. A legacy deletion without matching release
and operation proof is not counted again in a new snapshot. If such a record
affects an otherwise covered window, show partial coverage and the limitation;
previously frozen values are not recalculated. Provider errors must match a settled or
uncertain ledger outcome, exclude success outcomes, and use the same
release-scoped admission-time cohort as their denominator. Settlement may
occur outside the reporting interval; it is included only when recorded by
the snapshot cutoff.

The current release-scoped mapping is:

| Event | Producer evidence | Metric treatment |
|---|---|---|
| `course_created` | Owned active course verified by the RPC | Live course-creation count; not meaningful activity by itself |
| `document_ready` | Ready owned document, source object metadata present | Eligible meaningful activity, after event-time consent validation |
| `grounded_chat` | Saved assistant message with a valid same-owner, same-course citation to a ready document | Eligible meaningful activity |
| `deadline_saved` | Active owned deadline linked to an active course | Eligible meaningful activity |
| `ai_admitted` | Durable, non-rejected AI ledger reservation matching operation, actor, owner and mode | Denominator for admitted AI attempts |
| `ai_settled` | Durable ledger row in `settled` or `uncertain` state | Settled/uncertain operations, reported separately by mode |
| `signup_admitted` | Durable admitted signup identity row | Operational admission count |
| `operation_error` | Must match a non-success settled/uncertain ledger outcome and persisted admission cohort on operation, owner, release and mode | AI provider error count over admitted AI attempts; dispatch denials from `begin_ai_send` are not provider errors |
| `rate_limited` | Live: matching trusted-limiter receipt for operation, owner, outcome and release. A demo fixture remains separate. | Independent count; excluded from admitted-attempt denominator |
| `delete_completed` | Only actor `automated`; requires a completion receipt bound to the job, its recorded release and its operation proof; no account or target identifier | Anonymized ops aggregate dated by actual completion |
| `signup_admitted`, `ai_settled` | Durable admission/settlement state | Operational event only; not a meaningful-activity metric |

`release_id` is part of event deduplication. Replaying the same operation and
event for the same release is idempotent; attempting to reuse it with different
attributes raises `idempotency_conflict`. The metrics RPC is an aggregate
projection only; API, UI and CSV consumers must preserve its values,
denominators, effective bounds, coverage and as-of fields without substituting zero for null.

## Frozen RPC interface

The named SQL arguments below are the PostgREST argument keys. Function return
shapes and stable SQLSTATE/message errors are defined by migrations 007–008;
they are not positional JSON contracts.

| RPC | Named arguments | Result / key errors |
|---|---|---|
| `reserve_ai` | `p_operation_id`, `p_actor_class`, `p_subject_key`, `p_reserved_tokens` | One row: `operation_id`, `state`, `reserved_tokens`, `charged_tokens`, `created`; quota error includes `ai_quota_reached` |
| `begin_ai_send` | `p_operation_id` | Boolean send-once transition; `false` means no provider send; dispatch errors include `ai_quota_reached`, `demo_hourly_quota_reached` and `ai_in_flight_limit_reached` |
| `settle_ai` | `p_operation_id`, `p_consumed_tokens`, `p_outcome_code`, `p_uncertain` | One row: `operation_id`, `state`, `charged_tokens`, `overage_tokens`, `overage_status`; errors include `ai_reservation_not_found` and `ai_send_not_started` |
| `reconcile_ai_overage` | `p_operation_id`, `p_reconciliation_code` | One row: `operation_id`, `overage_tokens`, `overage_status`; reconciles a persisted overage |
| `reserve_signup` | `p_operation_id`, `p_identity_key` | One row: `admitted`, `created`, `retry_after_seconds`; operation/identity mismatch raises `idempotency_conflict` |
| `read_context` | `p_course_id`, `p_query`, `p_limit` | Rows: `chunk_id`, `document_id`, `course_id`, `document_title`, `locator`, `excerpt`, `rank`; authenticated owner/course scope |
| `append_event` | `p_operation_id`, `p_event_type`, `p_owner_key`, `p_actor_class`, `p_release_id`, `p_mode`, `p_outcome_code`, `p_activity_id` | Event UUID; rejects unverified activity/admission and conflicting replay. `operation_error` requires a matching settled/uncertain ledger outcome; dispatch denials from `begin_ai_send` are not provider errors |
| `record_live_rate_limit_source` | `p_operation_id`, `p_owner_key`, `p_outcome_code` | `void`; service-only. Resolves release from verified producer context; identical replay keeps the original receipt, changed attributes raise `23505/idempotency_conflict`. |
| `record_metric_coverage` | `p_metric`, `p_release_id`, `p_mode`, `p_window_from`, `p_window_until`, `p_coverage_status`, `p_coverage_percent`, `p_source_version`, `p_limitation`, `p_as_of` | `void`; invalid or inconsistent coverage raises `22023/invalid_metric_coverage`; an unverified release raises `22023/unverified_workspace_release` |
| `register_workspace_release` | `p_workspace_id`, `p_release_id`, `p_verification_ref`, `p_source_version` | `void`; service-only verified scope registration |
| `configure_producer_instance_release` | `p_release_id`, `p_verification_ref` | `void`; service-only explicit binding for a dedicated producer. Register the release first. A null release and nonempty verification reference clear the binding for subsequent writes. |
| `record_workspace_release_account` | `p_workspace_id`, `p_owner_key`, `p_evidence_ref` | `void`; service-only membership evidence for the frozen eligible denominator |
| `record_workspace_registration_count` | `p_workspace_id`, `p_release_id`, `p_window_from`, `p_window_until`, `p_cutoff`, `p_count`, `p_source_version` | `void`; service-only aggregate evidence. Identical replay is a no-op; a changed count or version for the same slice raises `23505/registration_count_conflict`. |
| `create_metric_report_snapshot` | `p_workspace_id`, `p_release_id`, `p_from`, `p_until`, `p_observed_from`, `p_eligibility_coverage_status`, `p_eligibility_source_version`, `p_eligibility_limitation`, `p_cutoff` | Snapshot UUID; `p_cutoff` defaults to server time and may be a validated past cutoff; rejects an unverified workspace/release or invalid eligibility basis |
| `summarize` | `p_snapshot_id` | Frozen rows include snapshot/workspace/requested window/`as_of` cutoff/release/mode/value/denominator/coverage/source/limitation, followed by nullable `effective_from`, `effective_until`; requires operator authorization |
| `request_cleanup` | `p_target_type`, `p_target_id`, `p_operation_id` | One row: `job_id`, `state`, `created`; idempotency mismatch raises `idempotency_conflict` |
| `claim_cleanup` | `p_job_id`, `p_lease_token`, `p_lease_seconds` | One row with state and exact `objects` snapshot; active competing lease raises `cleanup_in_progress` |
| `verify_cleanup_storage` | `p_job_id`, `p_lease_token` | Boolean; `true` only after all snapshotted exact keys are absent |
| `complete_cleanup` | `p_job_id`, `p_lease_token` | Text state; rejects stale lease, unverified Storage or pending Auth deletion |
| `fail_cleanup` | `p_job_id`, `p_lease_token`, `p_error_code` | `void`; only the matching unexpired lease may fail the job |

Service-role RPCs are not client-callable. Keep exact response fixtures and
error mappings in [DATA_OPS_V2_FIXTURES.json](./DATA_OPS_V2_FIXTURES.json) and
downstream adapter tests; schema replay alone does not verify consumer
compatibility.

## Cleanup lifecycle

The authenticated owner submits an idempotent `request_cleanup` for a
document, course or account. The request revokes normal access/tombstones
records before asynchronous deletion. A service worker claims a leased job,
deletes only the exact private Storage object keys returned by the database,
and for account deletion invokes the Auth Admin adapter. It then calls
`complete_cleanup`; the database verifies that Storage objects are absent
before finalizing deletion. The exact-key snapshot remains durable across
retries even after parent mappings are removed, then is erased immediately
after successful completion. Account cleanup removes receipt ownership and
source identifiers as soon as cleanup is requested, but retains each exact
owner-prefixed key until Storage absence is verified. It then scrubs the key
and bucket from the completed receipt. Messages citing a removed document are
retained with their content replaced by `[Source removed]`; their citation
rows are deleted. Unrelated messages remain unchanged. Completed cleanup
jobs become eligible for pruning after 180 days.
`prune_completed_cleanup_receipts` is also invoked by cleanup request/claim
paths; this migration does not configure a scheduled job or guarantee a maximum
retention period. The completion receipt retains actual completion time and
operation proof without the account or target ID. Pruning the job does not
invalidate that receipt. `delete_completed` can be repeated with matching
operation and outcome; conflicting operation/outcome is an idempotency error.
A different release is not a new completion. Older receipts lacking independent
release or operation proof cannot establish new verified attribution. A failed worker transition requires the
matching live lease. Dependency failures are recorded and remain retryable. A
delete request is not a deletion receipt.

Upload admission receipts are authoritative when an upload intent is terminal
or has been removed. Replaying a terminal operation returns its persisted
terminal response when still available, or fails closed as expired; it never
creates another intent. The receipt retains exact Storage keys only while the
object lifecycle requires retries. Successful cleanup scrubs those keys and
the source identifiers from the receipt.

The Python `CleanupRepository` uses `PrivateStorageCleanup` and
`AuthIdentityCleanup` protocols. Production adapters must make object deletion
idempotent and surface unavailable/failed dependencies as
`CleanupDependencyError`; they must not report success before remote deletion
has completed.

## Integration boundary

This revision supplies the PostgreSQL contract, RPC adapters, and synthetic
tests. It does not include V2 HTTP routes, a concrete Supabase/PostgREST client,
AI provider dispatch, Auth Admin or Storage provider adapters, or hosted
deployment configuration. FINAL-05 authorization and the approved environment
are prerequisites for wiring and hosted verification. Synthetic PostgreSQL
tests do not establish hosted RLS, Storage, Auth, provider or operational
acceptance.
