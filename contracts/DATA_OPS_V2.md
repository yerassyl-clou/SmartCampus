# DATA_OPS_V2

Version: v2.3.0 · FINAL-09 retrieval, quotas, metrics and cleanup contract

## Trust and access

`owner_key` is the verified Supabase Auth subject established by FINAL-03.
Clients do not provide an authoritative owner identifier. `read_context` and
cleanup requests run under the caller's authenticated identity; accounting,
signup admission, event writes and cleanup workers use explicitly granted
`service_role` RPCs. The usage ledger, signup admission rows, quota locks,
processing-attempt rows and cleanup queue are not directly accessible to
application roles.

Apply migrations `001_workspace.sql`, `002_grants.sql`, `003_uploads.sql`, then
`004_usage_search_cleanup.sql`.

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
that operation. Settlement records consumed tokens and outcome; a timeout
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
Quota checks use transactionally locked rows so concurrent reservations
cannot oversubscribe a quota.

Signup admission is idempotent by operation and identity, capped at 60/day and
5/minute. Rejected requests return a retry interval when one can be computed.

## Upload capacity and processing limits

Migration 004 extends FINAL-07 upload reservations. Each new intent reserves
the worst-case 10,000,000 bytes against both the 40,000,000-byte per-owner and
700,000,000-byte shared stored-plus-reserved ceilings, independent of the
client's requested maximum. Global and owner locks serialize concurrent
reservations. Ready uploads reconcile their reservation to actual source bytes;
failed uploads remain charged, and expired intents remain charged until the
exact object is confirmed absent. Deduplication is by owner-scoped operation
idempotency and one live intent per document, not by content hash.

A user may start at most five uploads per Almaty day. Processing is limited to
40 attempts/day, one active attempt per user and two active platform-wide
attempts. Daily start and processing limits remain in force alongside the
worst-case storage reservation accounting.

## Events and metrics

`append_event` accepts only enumerated event and actor types. Events carry a stable operation identifier, optional release, mode and bounded
outcome code; registered owner identity is stored only when applicable.
Registered events require an active verified account with the current consent
version. Meaningful-activity eligibility is snapshotted only after the
database verifies the owned document, grounded same-course citation or saved
deadline. Owner-linked identifiers and activity locators are anonymized or
cleared as part of account cleanup.

`summarize(p_from, p_until, p_release_id)` uses a half-open time window.
Registered production metrics require `mode='live'`; demo, preview, test and
ops traffic are excluded from those aggregates. Demo and ops rows are separate.
Day-based summaries use Asia/Almaty. Access requires an active, unexpired
operator ACL entry and a confirmed active admin account. Coverage is keyed by
the exact metric, release, mode and time window; unavailable values and
denominators are `null`, never an observed zero. Partial coverage is labeled
and carries its as-of time, source version and limitation.

The current release-scoped mapping is:

| Event | Producer evidence | Metric treatment |
|---|---|---|
| `course_created` | Owned active course verified by the RPC | Live course-creation count; not meaningful activity by itself |
| `document_ready` | Ready owned document, source object metadata present | Eligible meaningful activity, after event-time consent validation |
| `grounded_chat` | Saved assistant message with a valid same-owner, same-course citation to a ready document | Eligible meaningful activity |
| `deadline_saved` | Active owned deadline linked to an active course | Eligible meaningful activity |
| `ai_admitted` | Durable, non-rejected AI ledger reservation | Denominator for admitted AI attempts |
| `operation_error` | Must match a persisted `ai_admitted` event on operation, owner, release and mode | AI provider error count over admitted AI attempts |
| `rate_limited` | Server-confirmed rejected request | Separate count; excluded from admitted-attempt denominator |
| `delete_completed` | Completed cleanup job | Anonymized ops aggregate |
| `signup_admitted`, `ai_settled` | Durable admission/settlement state | Operational event only; not a meaningful-activity metric |

`release_id` is part of event deduplication. Replaying the same operation and
event for the same release is idempotent; attempting to reuse it with different
attributes raises `idempotency_conflict`. The metrics RPC is an aggregate
projection only; API, UI and CSV consumers must preserve its values,
denominators, coverage and as-of fields without substituting zero for null.

## Frozen RPC interface

The named SQL arguments below are the PostgREST argument keys. Function return
shapes and stable SQLSTATE/message errors are defined by migration 004; they
are not positional JSON contracts.

| RPC | Named arguments | Result / key errors |
|---|---|---|
| `reserve_ai` | `p_operation_id`, `p_actor_class`, `p_subject_key`, `p_reserved_tokens` | One row: `operation_id`, `state`, `reserved_tokens`, `charged_tokens`, `created`; quota errors include `ai_quota_reached` and `ai_in_flight_limit_reached` |
| `begin_ai_send` | `p_operation_id` | Boolean send-once transition; `false` means no provider send |
| `settle_ai` | `p_operation_id`, `p_consumed_tokens`, `p_outcome_code`, `p_uncertain` | One row: `operation_id`, `state`, `charged_tokens`, `overage_tokens`, `overage_status`; errors include `ai_reservation_not_found` and `ai_send_not_started` |
| `append_event` | `p_operation_id`, `p_event_type`, `p_owner_key`, `p_actor_class`, `p_release_id`, `p_mode`, `p_outcome_code`, `p_activity_id` | Event UUID; rejects unverified activity/admission and conflicting replay |
| `record_metric_coverage` | `p_metric`, `p_release_id`, `p_mode`, `p_window_from`, `p_window_until`, `p_coverage_status`, `p_coverage_percent`, `p_source_version`, `p_limitation`, `p_as_of` | `void`; invalid or inconsistent coverage raises `invalid_metric_coverage` |
| `summarize` | `p_from`, `p_until`, `p_release_id` | Rows include metric/window/timezone/as-of/classification/release/mode/value/denominator/coverage/source/limitation; requires operator authorization |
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
retries even after parent mappings are removed. A failed worker transition
requires the matching live lease. Document cleanup deletes linked citations
and chunks, not unrelated course chats. Dependency failures are recorded and
remain retryable. A delete request is not a deletion receipt.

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
