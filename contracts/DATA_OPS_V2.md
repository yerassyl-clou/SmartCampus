# DATA_OPS_V2

Version: v2.1.0 · FINAL-09 retrieval, quotas, metrics and cleanup contract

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

Migration 004 extends FINAL-07 upload reservations. A user may start at most
five uploads per Almaty day and hold at most 40,000,000 bytes of stored plus
reserved content; the global ceiling is 700,000,000 bytes. Deletion-pending
objects remain charged until cleanup verifies their removal. Processing is
limited to 40 attempts/day, one active attempt per user and two active
platform-wide attempts. Database row locks serialize relevant capacity checks.

## Events and metrics

`append_event` accepts only enumerated event and actor types. Events carry a
stable operation identifier, optional release, mode and bounded outcome code;
registered owner identity is stored only when applicable. Owner-linked
identifiers are anonymized as part of account cleanup.

`summarize(from, until, release_id)` uses a half-open time window. Registered
production metrics require `mode='live'`; demo, preview, test and ops traffic
are excluded from those aggregates and reported separately where applicable.
Day-based summaries use Asia/Almaty. Access is restricted to the explicit
operator ACL. These are aggregate product counters, not a general analytics or
event-export interface.

## Cleanup lifecycle

The authenticated owner submits an idempotent `request_cleanup` for a
document, course or account. The request revokes normal access/tombstones
records before asynchronous deletion. A service worker claims a leased job,
deletes only the exact private Storage object keys returned by the database,
and for account deletion invokes the Auth Admin adapter. It then calls
`complete_cleanup`; the database verifies that Storage objects are absent
before finalizing deletion. Dependency failures are recorded and remain
retryable. A delete request is not a deletion receipt.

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
