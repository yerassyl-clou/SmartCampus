# FINAL-09 data operations QA

## Scope and safety

The integration test replays migrations 001–004 in a disposable PostgreSQL 16
Docker container with synthetic Auth and Storage schemas. Python unit tests use
fake RPC, Storage and Auth adapters. No hosted Supabase project, real account,
provider credential, personal document or production Storage object is used.

The tested source is committed on branch
`feature/FINAL-09-implement-retrieval` at
[`aba518c4ba23cff87440807b099e1a648c84bf9d`](https://github.com/yerassyl-clou/SmartCampus/commit/aba518c4ba23cff87440807b099e1a648c84bf9d),
which merges current `main`
[`96f682c82864184012dab4e3e62f0e0e2e51e89b`](https://github.com/yerassyl-clou/SmartCampus/commit/96f682c82864184012dab4e3e62f0e0e2e51e89b).
The consumer revision carries the accepted FINAL-07 producer
[`3cd3edde35fc4966ffc506d25172b37e61625f0b`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b),
whose [producer CI 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566)
passed on merge candidate `96cfe4c0`. The older FINAL-07 pin
`d3368fa573ce217c5fa2636f41197a8978d464ba` is historical only. Migration
003 matches the accepted producer digest below. The legacy-expired-intent
regression settles verified absence without changing a successor upload or
document; its admission receipts are isolated from the daily-quota fixture.
The disposable regression invokes the actual `complete_document_upload` RPC
concurrently with document deletion in both controlled transaction orders.

On 2026-12-18, the full backend suite passed with 161 passed and 1 expected
opt-in skip. The disposable PostgreSQL/PostgREST/recovery integration passed
all 7 checks. A first local attempt encountered a transient PostgREST startup
disconnect; the isolated retry passed. These are local/disposable results,
not hosted acceptance. The tested candidate is not yet published; the remote
PR branch remains at `4c9a46e0fe3c57b5b4ea8b61aec3ca57f652cbb6` because push
authorization was unavailable. Exact-head project GitHub Actions and
independent review remain pending.

Source fingerprints for the tested implementation and tests:

| File | SHA-256 |
|---|---|
| `backend/app/data/cleanup.py` | `5faf7f62434234dd609c25bab38c2aa3d6203af2189ad936d1ab52e7f6d32c08` |
| `backend/app/data/usage.py` | `2de12c31ecddfd74ac7291f12b7bd469d6d0438083ef5191a9ba0bb8f56be597` |
| `backend/tests/test_v2_data_ops.py` | `d5030b02361b8a8d7e18d04d0fe3b75c1a5c22d28ca5e3c256274e9ca6e7f842` |
| `backend/tests/test_v2_schema_postgres.py` | `0cdd4ed48ff450cfbd26003b737690410b72aa77011de6c9c53eb38d4ace6f7d` |
| `database/supabase/migrations/001_workspace.sql` | `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887` |
| `database/supabase/migrations/003_uploads.sql` | `e7308b0987cc3b5ef79a3b9c2f86f6c270bb96dda68d4d2c9188d0649af69e1c` |
| `database/supabase/migrations/004_usage_search_cleanup.sql` | `2c9102dc3a58a606af7f00a155ebc8b17bc1212a289e4b6651092fd92e45e3d4` |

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
| Metrics denominators | `operation_error` requires a matching persisted AI admission and uses admitted attempts as denominator; `rate_limited` is a separate count |
| Metrics completeness | Release-scoped event deduplication; exact window/release/mode coverage and as-of; unavailable values and denominators remain null |
| Cleanup | Durable exact-key snapshots survive retries; Storage absence is verified before Auth removal/completion; failed transitions need the live matching lease |
| Upload cleanup compatibility | A pre-existing `expired` intent without an absence receipt records verified absence and settles only its own charge without changing the successor upload or document; retry is a no-op |
| Upload cleanup retry | Released intents are terminal no-ops on retry; an old failed intent cannot overwrite a newer upload state or change its capacity accounting |
| Retention | Document cleanup removes linked citations/chunks without deleting unrelated course chats; account cleanup anonymizes owner/activity identifiers |
| Python adapters | RPC errors are surfaced; normalized search, idempotency, exact object keys and dependency failure paths are tested |

## Automated evidence

| Check | Command | Observed result |
|---|---|---|
| Full backend suite (consumer `aba518c`) | `backend/.venv/bin/python -m pytest backend/tests -q` | 161 passed, 1 expected opt-in PostgreSQL test skipped |
| Disposable PostgreSQL integration (consumer `aba518c`, base `96f682c`) | `SMARTCAMPUS_POSTGRES_TEST=1 backend/.venv/bin/python -m pytest backend/tests/test_v2_schema.py backend/tests/test_v2_schema_postgres.py -q` | 7 passed; ordered migrations 001–004 replayed twice, local PostgREST and recovery included |
| Python compilation | `backend/.venv/bin/python -m compileall -q backend/app/data backend/tests/test_v2_data_ops.py backend/tests/test_v2_schema_postgres.py` | Passed |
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
| F09-INGESTION-LEASE-PG-01 | Wrong/expired failure leases are rejected; a reclaimed live lease succeeds |
| F09-INGESTION-RETRY-PG-01 | Completion and retry return persisted READY/null lease and preserve the original chunk |
| F09-STORAGE-SCOPE-PG-01 | Other-bucket permissive policy remains effective for insert/select/update/delete |
| F09-RETRIEVAL-LOCALE-PG-01 | English fallback returns at most four chunks; Russian and Kazakh queries match; cross-course, inactive and deleted sources are excluded |
| F09-CLEANUP-KEYS-PG-01 | Exact Storage-key snapshot persists across retries; Auth deletion/completion waits for verified object absence |
| F09-CLEANUP-LEASE-PG-01 | Failure with a wrong or expired lease is rejected; current lease remains retryable |
| F07-CLEANUP-02-PG-01 | A released failed intent cannot change a newer upload or capacity accounting; a terminal cleanup retry is an unchanged `false` no-op |
| F07-LEGACY-EXPIRED-CLEANUP-PG-01 | A pre-existing expired intent without an absence receipt records verified absence and settles its own capacity charge without changing the successor upload or document; retry leaves both intents, document state and active accounting unchanged |
| F09-CLEANUP-RETENTION-PG-01 | Document cleanup preserves unrelated course chats and clears linked source citations |
| F09-METRICS-EVENT-PG-01 | Event-time consent and server-confirmed activity gate live metrics; release replay is idempotent |
| F09-METRICS-DENOM-PG-01 | Admitted AI error is reported over its matching admission; a request without admission is rejected |
| F09-METRICS-RATELIMIT-PG-01 | Rate-limited request is counted separately and excluded from admitted-attempt denominator |
| F09-METRICS-COVERAGE-PG-01 | Active operator receives exact-window coverage/as-of fields; unknown coverage is null rather than zero |
| F03-LIFECYCLE-ORDER-PG-01 | FINAL-03 deadline/thread/message and extracted-deadline/chunk inserts are tested in deterministic writer-first and delete-first order; no active dependent remains |
| F03-LIFECYCLE-EDIT-DELETE-PG-01 | Ordinary deadline edits, thread renames, and deadline deletion race course deletion in both controlled orders without parent/child lock cycles |
| F07-FINALIZE-ORDER-PG-01 | Actual `complete_document_upload` runs against document deletion in both controlled orders; writer-first completes before tombstoning, delete-first rejects with `active_source_document_required`, and neither leaves an active chunk |

## Targeted review revalidation — 2026-12-18

The FINAL-09 consumer candidate above was rechecked locally against the
metrics, quota and cleanup areas identified in the
[previous targeted review](https://github.com/yerassyl-clou/SmartCampus/pull/70#pullrequestreview-6350652033).
The passing disposable suite exercises the matching metric-admission
denominator, rate-limit separation, event-time eligibility, coverage/as-of
handling, serialized Almaty quota receipts, AI send-once and overage behavior,
exact-key cleanup, lease validation and source-retention cases listed above.
This records local scenario results only; it does not mark review findings
independently accepted or establish hosted provider/Storage/Auth behavior.

The English presentation's 10/20/30-user and 100-user stress figures are
planning estimates only. No load or resource measurement for those cohorts
was run in this work.

## Migration hashes and pins

| Ordered migration | SHA-256 |
|---|---|
| `001_workspace.sql` | `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887` |
| `002_grants.sql` | `5d4164198bcb575143b18a59ee240e423ee77bdbabbbdbe83b40b393d4bf0d19` |
| `003_uploads.sql` | `e7308b0987cc3b5ef79a3b9c2f86f6c270bb96dda68d4d2c9188d0649af69e1c` |
| `004_usage_search_cleanup.sql` | `2c9102dc3a58a606af7f00a155ebc8b17bc1212a289e4b6651092fd92e45e3d4` |

The FINAL-09 code/test pin is
[`aba518c4ba23cff87440807b099e1a648c84bf9d`](https://github.com/yerassyl-clou/SmartCampus/commit/aba518c4ba23cff87440807b099e1a648c84bf9d);
full backend regression passed with 161 passed and 1 expected opt-in skip,
and disposable integration passed all 7 checks, including
`F07-FINALIZE-ORDER-PG-01` and
`F07-CLEANUP-02-PG-01`, plus
`F07-LEGACY-EXPIRED-CLEANUP-PG-01`. These are local test results, not GitHub CI
or hosted acceptance. The tested
FINAL-03 schema/code pin is `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`;
accepted producer correction CI
[49543122254](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49543122254)
passed on `c4df5cce9629b1fdef1e621eba3254998eccdfbb`, and producer candidate CI
[49794045688](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49794045688)
passed on `c9c58328fb772366cc66ba5dc35019c2050ae958`. FINAL-07's local tested
code is `d3368fa573ce217c5fa2636f41197a8978d464ba`; its updated QA pin is
`1b62bdcb74dd4810d2d562dfc6364a13d3ea93a4` are historical FINAL-07 pins.
The accepted FINAL-07 producer is
[`3cd3edde35fc4966ffc506d25172b37e61625f0b`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b),
with [CI 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566)
on candidate `96cfe4c0`, merged into current main `96f682c`. These producer
runs do not constitute consumer CI. Exact-head project Actions for the
unpublished FINAL-09 consumer candidate and hosted Storage/Auth/provider
acceptance remain pending.

The existing [English slide summary and speaker notes](../contributions/FINAL-09.json#L27-L28)
are linked from the handoff; they were not recreated.
