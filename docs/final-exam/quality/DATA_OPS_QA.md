# FINAL-09 data operations QA

## Scope and safety

The integration test replays migrations 001–004 in a disposable PostgreSQL 16
Docker container with synthetic Auth and Storage schemas. Python unit tests use
fake RPC, Storage and Auth adapters. No hosted Supabase project, real account,
provider credential, personal document or production Storage object is used.

The prior local consumer receipt is pinned to
[`aba518c4ba23cff87440807b099e1a648c84bf9d`](https://github.com/yerassyl-clou/SmartCampus/commit/aba518c4ba23cff87440807b099e1a648c84bf9d),
which merges current `main`
[`96f682c82864184012dab4e3e62f0e0e2e51e89b`](https://github.com/yerassyl-clou/SmartCampus/commit/96f682c82864184012dab4e3e62f0e0e2e51e89b).
It differs from PR #70 head `5c157e31ae6d101a356136ad5249b3b358e82bc2`
only in the two receipt documents. For that exact PR head/base, [Project
Actions run 50240836069](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50240836069)
passed on merge candidate `6bfc8709` (backend, disposable
PostgreSQL/PostgREST and recovery, offline metrics checker, frontend build and
Chromium). This Actions result predates the local fixes recorded below.

The current worktree contains targeted fixes atop PR head `5c157e31`; it has
not been committed or run in GitHub Actions. Local validation below replays
all four migrations on disposable PostgreSQL and includes direct SQL parity
checks for the FINAL-18 fixtures. It is local evidence only, not hosted
acceptance.

The consumer revision carries the accepted FINAL-07 producer
[`3cd3edde35fc4966ffc506d25172b37e61625f0b`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b),
whose [producer CI 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566)
passed on merge candidate `96cfe4c0`. The older FINAL-07 pin
`d3368fa573ce217c5fa2636f41197a8978d464ba` is historical only. Migration
003 on the accepted FINAL-07 producer pin had the accepted digest; the current
consumer migration adds the durable terminal upload receipt fields and
authoritative replay behavior. The legacy-expired-intent
regression settles verified absence without changing a successor upload or
document; its admission receipts are isolated from the daily-quota fixture.
The disposable regression invokes the actual `complete_document_upload` RPC
concurrently with document deletion in both controlled transaction orders.

The prior 2026-12-18 receipt on `aba518c` passed the full backend suite with
161 passed / 1 expected opt-in skip and 7 disposable PostgreSQL/PostgREST/
recovery checks. A first prior attempt had a transient PostgREST startup
disconnect; its retry passed. The current targeted patch separately passed
the PostgreSQL integration harness and 10 focused data-ops unit tests. The
full current-patch suite result is recorded after that run below. Neither
local receipt establishes hosted acceptance.

Source fingerprints for the tested implementation and tests:

| File | SHA-256 |
|---|---|
| `backend/app/data/cleanup.py` | `5faf7f62434234dd609c25bab38c2aa3d6203af2189ad936d1ab52e7f6d32c08` |
| `backend/app/data/usage.py` | `2de12c31ecddfd74ac7291f12b7bd469d6d0438083ef5191a9ba0bb8f56be597` |
| `backend/tests/test_v2_data_ops.py` | `d5030b02361b8a8d7e18d04d0fe3b75c1a5c22d28ca5e3c256274e9ca6e7f842` |
| `backend/tests/test_v2_schema_postgres.py` | `d63172d10e5e2695f2ff014df67af42cac379cb15309c7a73ef9301c0fff78e8` |
| `database/supabase/migrations/001_workspace.sql` | `de05aff9e5454e3e5c9f57804c33425a8cde084ea1cdc52037879c8183619be1` |
| `database/supabase/migrations/003_uploads.sql` | `0aad1278709af48313473e65fdd5a6d071d933fe53079875287d62cf71c82956` |
| `database/supabase/migrations/004_usage_search_cleanup.sql` | `91a0e301c0cda59e91dfba167bd6bea761810fd36ac765141cf978074cd05ff7` |

## Required behavior

| Area | Verification |
|---|---|
| Retrieval | Owner/course scope, 1–4 limit, English fallback, Russian and Kazakh matches, source locators, and exclusion of same-owner cross-course, inactive and deleted documents |
| AI ledger | Idempotent reservations, one provider-send transition, settlement, uncertain-charge retention, stale reservation expiry, two in-flight limit and explicit overage reconciliation |
| Upload quota | Durable daily admission receipts remain after upload-intent cleanup; time is captured after serialized lock acquisition across Almaty day boundaries |
| Upload capacity | Each in-flight upload charges a worst-case 10,000,000 bytes against serialized 40,000,000 per-owner and 700,000,000 shared limits |
| Upload reconciliation | Completed objects reconcile to actual bytes; failed and expired objects remain charged until exact-object absence is verified |
| Upload leases | Failure requires the matching live lease; completed retries return persisted READY with no lease and do not rewrite chunks |
| Metrics eligibility | Verified account, current consent at event time and server-verified meaningful activity; same-course grounded citations; operator ACL is active and unexpired |
| Metrics denominators | Admission/settlement/signup/delete counts require matching durable source rows; provider errors use the same release-scoped admission cohort as the denominator; rate limits remain separate |
| Metrics completeness | Explicit release scope and one statement cutoff; unavailable numerators remain null while the independently verified eligible denominator is retained; partial coverage is not zero |
| Cleanup | Affected cited content is sanitized while unrelated messages remain; exact keys survive retries and are erased only after verified Storage absence; completed receipts expire after 30 days |
| Upload cleanup compatibility | A pre-existing `expired` intent without an absence receipt records verified absence and settles only its own charge without changing the successor upload or document; retry is a no-op |
| Upload cleanup retry | Released intents are terminal no-ops on retry; an old failed intent cannot overwrite a newer upload state or change its capacity accounting |
| Retention | Document cleanup removes linked citations/chunks without deleting unrelated course chats; account cleanup anonymizes owner/activity identifiers |
| Python adapters | RPC errors are surfaced; normalized search, idempotency, exact object keys and dependency failure paths are tested |

## Automated evidence

| Check | Command | Observed result |
|---|---|---|
| Full backend suite (current worktree atop `5c157e31`) | `backend/.venv/bin/python -m pytest backend/tests -q` | 161 passed, 1 expected opt-in PostgreSQL test skipped |
| Disposable PostgreSQL integration (current worktree atop `5c157e31`) | `SMARTCAMPUS_POSTGRES_TEST=1 backend/.venv/bin/python -m pytest backend/tests/test_v2_schema_postgres.py -q` | 1 integration harness passed in 40.40s; ordered migrations, PostgreSQL regressions, local PostgREST and recovery included |
| Focused data-ops unit tests | `backend/.venv/bin/python -m pytest backend/tests/test_v2_data_ops.py -q` | 10 passed |
| Python compilation | `backend/.venv/bin/python -m py_compile backend/tests/test_v2_schema_postgres.py` | Passed |
| JSON contract fixture | `backend/.venv/bin/python -m json.tool contracts/DATA_OPS_V2_FIXTURES.json` | Passed |
| Diff whitespace validation | `git diff --check` | Passed |

## Evidence IDs

| Evidence ID | Observed result |
|---|---|
| F09-CAPACITY-MERGE-PG-01 | Migration 004 daily-upload and processing limits coexist with FINAL-07 capacity accounting; 003–004 replay succeeds |
| F09-CAPACITY-OWNER-PG-01 | Concurrent near-limit reservations cannot exceed the 40 MB owner cap |
| F09-CAPACITY-GLOBAL-PG-01 | Concurrent requests from distinct owners cannot exceed the 700 MB shared cap |
| F09-QUOTA-RECEIPT-PG-01 | Verified cleanup does not erase the independent daily upload admission receipt |
| F09-QUOTA-ROLLING-PG-01 | Serialized admission and processing quotas use the post-lock Almaty time across date boundaries |
| F09-QUOTA-DISPATCH-PG-01 | Dispatch rechecks daily subject limits and the rolling minute cohort; provider send remains blocked on rejection |
| F09-QUOTA-TERMINAL-REPLAY-PG-01 | A removed terminal upload operation is rejected from its durable admission receipt and cannot create a successor intent |
| F09-INGESTION-LEASE-PG-01 | Wrong/expired failure leases are rejected; a reclaimed live lease succeeds |
| F09-INGESTION-RETRY-PG-01 | Completion and retry return persisted READY/null lease and preserve the original chunk |
| F09-STORAGE-SCOPE-PG-01 | Other-bucket permissive policy remains effective for insert/select/update/delete |
| F09-RETRIEVAL-LOCALE-PG-01 | English fallback returns at most four chunks; Russian and Kazakh queries match; cross-course, inactive and deleted sources are excluded |
| F09-CLEANUP-KEYS-PG-01 | Exact Storage-key snapshot persists across retries; account receipts lose owner/source identifiers at request time but retain exact keys until verified absence, then keys and bucket identifiers are scrubbed; Auth deletion/completion waits for verified object absence |
| F09-CLEANUP-LEASE-PG-01 | Failure with a wrong or expired lease is rejected; current lease remains retryable |
| F07-CLEANUP-02-PG-01 | A released failed intent cannot change a newer upload or capacity accounting; a terminal cleanup retry is an unchanged `false` no-op |
| F07-LEGACY-EXPIRED-CLEANUP-PG-01 | A pre-existing expired intent without an absence receipt records verified absence and settles its own capacity charge without changing the successor upload or document; retry leaves both intents, document state and active accounting unchanged |
| F09-CLEANUP-RETENTION-PG-01 | Document cleanup replaces affected cited content, deletes its citation, preserves unrelated messages, scrubs receipt keys, and prunes the anonymized job after 30 days; account cleanup also scrubs owner-prefixed upload receipt keys and source identifiers after Storage verification |
| F09-METRICS-EVENT-PG-01 | Event-time consent and server-confirmed activity gate live metrics; release replay is idempotent |
| F09-METRICS-DENOM-PG-01 | Admitted AI error is reported over its matching admission; a request without admission is rejected |
| F09-METRICS-RATELIMIT-PG-01 | Rate-limited request is counted separately and excluded from admitted-attempt denominator |
| F09-METRICS-COVERAGE-PG-01 | Active operator receives exact-window coverage/as-of fields; unknown coverage is null rather than zero |
| F09-METRICS-SOURCE-PG-01 | Admission, settlement, signup and deletion summaries require matching durable ledger/admission/job evidence; mismatched actor ownership is rejected |
| F09-METRICS-FINAL18-PG-01 | Disposable SQL parity: normal cutoff DAU 2/6 and rolling MAU 4/6; midnight DAU null/6 unavailable and rolling MAU 0/6 partial, using explicit release scope |
| F03-LIFECYCLE-ORDER-PG-01 | FINAL-03 deadline/thread/message and extracted-deadline/chunk inserts are tested in deterministic writer-first and delete-first order; no active dependent remains |
| F03-LIFECYCLE-EDIT-DELETE-PG-01 | Ordinary deadline edits, thread renames, and deadline deletion race course deletion in both controlled orders without parent/child lock cycles |
| F07-FINALIZE-ORDER-PG-01 | Actual `complete_document_upload` runs against document deletion in both controlled orders; writer-first completes before tombstoning, delete-first rejects with `active_source_document_required`, and neither leaves an active chunk |

## Targeted review revalidation — 2026-12-18

PR #70 was re-reviewed at head `5c157e31ae6d101a356136ad5249b3b358e82bc2`
against current base `96f682c`. Its exact-revision/base Actions run is
[50240836069](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50240836069)
on candidate `6bfc8709`; it passed but does not include this local patch. The
current worktree atop that PR head passed all local checks listed above.

| Finding | Implemented behavior | Tested-revision evidence |
|---|---|---|
| F09-METRICS-01 | Durable evidence joins and fixed statement cutoff; explicit release; errors use the matching admitted-attempt cohort; unavailable numerator and independently known denominator remain distinct | `F09-METRICS-SOURCE-PG-01`, `F09-METRICS-FINAL18-PG-01`; disposable SQL output is asserted against both FINAL-18 CSV references |
| F09-QUOTA-01 | `begin_ai_send` rechecks Almaty-day subject and rolling-minute limits under admission/dispatch locks; send-once, expiry, uncertain charges and overage remain | `F09-QUOTA-DISPATCH-PG-01`, existing send-once/overage integration cases |
| F09-QUOTA-01 terminal replay | Upload receipt is the authority after intent removal; replay fails closed and cannot reserve a second intent | `F09-QUOTA-TERMINAL-REPLAY-PG-01` |
| F09-CLEANUP-01 | Citation-linked message content is replaced before citation removal; unrelated messages remain; exact keys are erased only after verified Storage absence; account receipts are sanitized after verification; completed receipts are retained for 30 days then pruned | `F09-CLEANUP-RETENTION-PG-01`, `F09-CLEANUP-KEYS-PG-01`; Auth removal remains after Storage verification |
| F09-HANDOFF-01 | Dated local receipt and distinct PR Actions result recorded; contract/fixtures cover dispatch, settlement/overage, signup and retrieval; FINAL-03 retains accepted standalone evidence and release/recruitment HOLD | This handoff and [FINAL-09 handoff](../handoffs/FINAL-09.md); fixtures parse and are used by the local SQL assertions |

These are local results for the current uncommitted worktree, not a new
published commit or Actions run. They do not establish hosted
provider/Storage/Auth behavior or release acceptance.

The English presentation's 10/20/30-user and 100-user stress figures are
planning estimates only. No load or resource measurement for those cohorts
was run in this work.

## Migration hashes and pins

| Ordered migration | SHA-256 |
|---|---|
| `001_workspace.sql` | `de05aff9e5454e3e5c9f57804c33425a8cde084ea1cdc52037879c8183619be1` |
| `002_grants.sql` | `5d4164198bcb575143b18a59ee240e423ee77bdbabbbdbe83b40b393d4bf0d19` |
| `003_uploads.sql` | `0aad1278709af48313473e65fdd5a6d071d933fe53079875287d62cf71c82956` |
| `004_usage_search_cleanup.sql` | `00add691ee0cc6cb0db807c215a0b52796801f5e6e388faca68aedb557325b18` |

The prior FINAL-09 code/test pin is
[`aba518c4ba23cff87440807b099e1a648c84bf9d`](https://github.com/yerassyl-clou/SmartCampus/commit/aba518c4ba23cff87440807b099e1a648c84bf9d);
it passed full backend regression (161 passed, 1 expected opt-in skip) and
7 disposable integration checks, including
`F07-FINALIZE-ORDER-PG-01` and
`F07-CLEANUP-02-PG-01`, plus
`F07-LEGACY-EXPIRED-CLEANUP-PG-01`. These are local test results, not GitHub CI
or hosted acceptance. The tested
FINAL-03 schema/code pin is `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`;
accepted producer correction CI
[49543122254](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49543122254)
passed on `c4df5cce9629b1fdef1e621eba3254998eccdfbb`, and producer candidate CI
[49794045688](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49794045688)
passed on `c9c58328fb772366cc66ba5dc35019c2050ae958`. The prior FINAL-07
receipt pins (`d3368fa573ce217c5fa2636f41197a8978d464ba` code and
`1b62bdcb74dd4810d2d562dfc6364a13d3ea93a4` QA) are historical.
The accepted FINAL-07 producer is
[`3cd3edde35fc4966ffc506d25172b37e61625f0b`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b),
with [CI 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566)
on candidate `96cfe4c0`, merged into current main `96f682c`. Project Actions
run 50240836069 separately passed for PR #70's exact prior head/base. Neither
producer nor PR Actions run includes the current uncommitted patch; hosted
Storage/Auth/provider acceptance remains untested.

The existing [English slide summary and speaker notes](../contributions/FINAL-09.json#L27-L28)
are linked from the handoff; they were not recreated.
