# FINAL-09 data operations QA

## Scope and safety

The upgrade test reads migrations 001–003 from the checkout and verifies their
SHA-256 pins against the accepted FINAL-07 producer `3cd3edde` before applying
them. It then applies pending migrations 004–005 in a disposable PostgreSQL 16
Docker container with synthetic Auth and Storage schemas. This avoids relying
on `git show` for a path absent from the `96f682c` base tree and works with
shallow CI checkouts. The test replays 004–005 to check idempotence. Python
unit tests use fake RPC, Storage and Auth adapters. No hosted Supabase project,
real account, provider credential, personal document or production Storage
object is used.

The prior local consumer receipt is pinned to
[`aba518c4ba23cff87440807b099e1a648c84bf9d`](https://github.com/yerassyl-clou/SmartCampus/commit/aba518c4ba23cff87440807b099e1a648c84bf9d),
which merges current `main`
[`96f682c82864184012dab4e3e62f0e0e2e51e89b`](https://github.com/yerassyl-clou/SmartCampus/commit/96f682c82864184012dab4e3e62f0e0e2e51e89b).
It is the dated local consumer receipt, not the current patch. The latest
published PR Actions run is
[50274379456](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50274379456)
for PR #70 head `4142f673628f73c71a5373bfaa30dc435ca34ee6`, base
`96f682c82864184012dab4e3e62f0e0e2e51e89b`, and merge candidate `a3fafe1`.
It covered 162 backend tests, 7 disposable schema/integration checks, 19
offline metrics fixtures, frontend build and 85 browser tests. It predates the
current local patch. Earlier run 50249650780 is historical for head
`c482f2ac` and candidate `3eb29386`.

The current worktree contains targeted fixes atop PR source HEAD
`4142f673628f73c71a5373bfaa30dc435ca34ee6`; it has not been committed or run
in GitHub Actions. Local validation starts from the accepted 001–003 files
and applies only 004–005, including direct SQL parity checks for the FINAL-18
references and supported migration replay. This is local evidence only, not
hosted acceptance.

The tested base carries the accepted FINAL-07 producer
[`3cd3edde35fc4966ffc506d25172b37e61625f0b`](https://github.com/yerassyl-clou/SmartCampus/commit/3cd3edde35fc4966ffc506d25172b37e61625f0b),
whose [producer CI 49817191566](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49817191566)
passed on merge candidate `96cfe4c0`. The older FINAL-07 pin
`d3368fa573ce217c5fa2636f41197a8978d464ba` is historical only. Migration
003 remains byte-for-byte at the accepted producer digest. Consumer migrations
004–005 add durable terminal upload receipts and authoritative replay behavior.
The legacy-expired-intent
regression settles verified absence without changing a successor upload or
document; its admission receipts are isolated from the daily-quota fixture.
The disposable regression invokes the actual `complete_document_upload` RPC
concurrently with document deletion in both controlled transaction orders.

The prior 2026-12-18 local receipt on `aba518c` passed the full backend suite
with 161 passed / 1 expected opt-in skip and 7 disposable integration checks.
The current local worktree passed the full backend suite (162 passed / 1
expected opt-in skip), the disposable upgrade harness, and 11 focused data-ops
unit tests. Neither local receipt establishes hosted acceptance.

Source fingerprints for the tested implementation and tests:

| File | SHA-256 |
|---|---|
| `backend/app/data/cleanup.py` | `5faf7f62434234dd609c25bab38c2aa3d6203af2189ad936d1ab52e7f6d32c08` |
| `backend/app/data/usage.py` | `b13d6a05a235858636e6968056de2c13f7dd1594a091afd78070ff74e23ea45e` |
| `backend/tests/test_v2_data_ops.py` | `f962d2c159f0e5067c2c8587357b7fbac378817a891d430b3a4e31d0d70adc7f` |
| `backend/tests/test_v2_schema_postgres.py` | `3be3b156bd94665d93115a6cf383540851f842492d367ccfda94c6b2ec8deac0` |
| `contracts/DATA_OPS_V2.md` | `3cfa1d8482d45639ad89b04033b195fe0eb4083d49dd6f9fa846ec2e0f494dd3` |
| `contracts/DATA_OPS_V2_FIXTURES.json` | `be0a4e3fce7b4f9f48ede7e4ce7ac849a51d57932ec198814fa9da5390975ef3` |
| `database/supabase/migrations/001_workspace.sql` | `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887` |
| `database/supabase/migrations/003_uploads.sql` | `e7308b0987cc3b5ef79a3b9c2f86f6c270bb96dda68d4d2c9188d0649af69e1c` |
| `database/supabase/migrations/004_usage_search_cleanup.sql` | `c535c2eb2bebf39df79ce82fb464268664d9dda1549c65b9dce3270a3a87351c` |
| `database/supabase/migrations/005_final09_review_fixes.sql` | `cc25befc68affb08308477767391e725b58d136596007a798d98c8682a0c5aaf` |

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
| Metrics completeness | Verified workspace/release and eligibility membership share one server cutoff; frozen snapshots preserve exact FINAL-18 normal/midnight semantics; unavailable numerators remain null and denominators are independent |
| Cleanup | Affected cited content is sanitized while unrelated messages remain; exact keys survive retries and are erased only after verified Storage absence; account identifiers are cleared at completion |
| Cleanup retention and metrics proof | Cleanup jobs become prune-eligible after 180 days; the migration configures no scheduled job or guaranteed maximum. Validated non-identifying `delete_completed` events preserve counts after job pruning |
| Upload cleanup compatibility | A pre-existing `expired` intent without an absence receipt records verified absence and settles only its own charge without changing the successor upload or document; retry is a no-op |
| Upload cleanup retry | Released intents are terminal no-ops on retry; an old failed intent cannot overwrite a newer upload state or change its capacity accounting |
| Retention | Document cleanup removes linked citations/chunks without deleting unrelated course chats; account cleanup anonymizes owner/activity identifiers |
| Python adapters | RPC errors are surfaced; normalized search, idempotency, exact object keys and dependency failure paths are tested |

## Automated evidence

| Check | Command | Observed result |
|---|---|---|
| Full backend suite (worktree atop `4142f673`) | `backend/.venv/bin/python -m pytest backend/tests -q` | 162 passed, 1 expected opt-in PostgreSQL test skipped |
| Disposable PostgreSQL upgrade integration (worktree atop `4142f673`) | `SMARTCAMPUS_POSTGRES_TEST=1 backend/.venv/bin/python -m pytest backend/tests/test_v2_schema_postgres.py -q` | 1 harness passed in 44.37s; accepted 001–003 hash pins, 004–005 upgrade/replay, PostgreSQL regressions, local PostgREST and recovery included |
| Focused data-ops unit tests | `backend/.venv/bin/python -m pytest backend/tests/test_v2_data_ops.py -q` | 11 passed |
| Python compilation | `backend/.venv/bin/python -m py_compile backend/app/data/usage.py backend/tests/test_v2_data_ops.py backend/tests/test_v2_schema_postgres.py` | Passed |
| JSON contract fixture | `backend/.venv/bin/python -m json.tool contracts/DATA_OPS_V2_FIXTURES.json` | Passed |
| Diff whitespace validation | `git diff --check` | Passed |

## Evidence IDs

| Evidence ID | Observed result |
|---|---|
| F09-UPGRADE-PG-01 | Upgrade starts from accepted 001–003 at pinned hashes and applies only 004–005; pending pair replays successfully |
| F09-CAPACITY-MERGE-PG-01 | Migration 004 daily-upload and processing limits coexist with FINAL-07 capacity accounting; 004–005 replay succeeds |
| F09-CAPACITY-OWNER-PG-01 | Concurrent near-limit reservations cannot exceed the 40 MB owner cap |
| F09-CAPACITY-GLOBAL-PG-01 | Concurrent requests from distinct owners cannot exceed the 700 MB shared cap |
| F09-QUOTA-RECEIPT-PG-01 | Verified cleanup does not erase the independent daily upload admission receipt |
| F09-QUOTA-ROLLING-PG-01 | Serialized admission and processing quotas use the post-lock Almaty time across date boundaries |
| F09-QUOTA-DISPATCH-PG-01 | Dispatch rechecks daily subject limits and the rolling minute cohort; provider send remains blocked on rejection |
| F09-QUOTA-TERMINAL-REPLAY-PG-01 | A removed terminal upload operation is rejected from its durable admission receipt and cannot create a successor intent |
| F09-INGESTION-LEASE-PG-01 | Wrong/expired failure leases are rejected; a reclaimed live lease succeeds |
| F09-INGESTION-RETRY-PG-01 | Completion and retry return persisted READY/null lease and preserve the original chunk |
| F09-STORAGE-SCOPE-PG-01 | Other-bucket permissive policy remains effective for insert/select/update/delete |
| F09-RETRIEVAL-LOCALE-PG-01 | English fallback returns at most four chunks; Russian and Kazakh queries match; cross-course, inactive and deleted sources are excluded; the `read_context` SQL row matches the frozen fixture columns and locator |
| F09-CLEANUP-KEYS-PG-01 | Exact Storage-key snapshot persists across retries; account receipts lose owner/source identifiers at request time but retain exact keys until verified absence, then keys and bucket identifiers are scrubbed; Auth deletion/completion waits for verified object absence |
| F09-CLEANUP-LEASE-PG-01 | Failure with a wrong or expired lease is rejected; current lease remains retryable |
| F07-CLEANUP-02-PG-01 | A released failed intent cannot change a newer upload or capacity accounting; a terminal cleanup retry is an unchanged `false` no-op |
| F07-LEGACY-EXPIRED-CLEANUP-PG-01 | A pre-existing expired intent without an absence receipt records verified absence and settles its own capacity charge without changing the successor upload or document; retry leaves both intents, document state and active accounting unchanged |
| F09-CLEANUP-RETENTION-PG-01 | Document cleanup replaces affected cited content, deletes its citation, preserves unrelated messages, and scrubs receipt keys; account cleanup clears the completed target UUID and owner-prefixed upload keys after Storage verification |
| F09-METRICS-EVENT-PG-01 | Event-time consent and server-confirmed activity gate live metrics; release replay is idempotent |
| F09-METRICS-DENOM-PG-01 | Admitted AI error is reported over its matching admission; a request without admission is rejected |
| F09-METRICS-RATELIMIT-PG-01 | Rate-limited request is counted separately and excluded from admitted-attempt denominator |
| F09-METRICS-COVERAGE-PG-01 | Active operator receives exact-window coverage/as-of fields; unknown coverage is null rather than zero |
| F09-METRICS-SOURCE-PG-01 | Admission, settlement, signup and deletion summaries require matching durable ledger/admission/job evidence; mismatched actor ownership is rejected |
| F09-METRICS-FINAL18-PG-01 | Disposable SQL parity on `fixture-release-a`: normal DAU 2/6 and rolling MAU 4/6; midnight DAU null/6 unavailable and rolling MAU 0/6 partial, with observed interval and cutoff asserted |
| F09-METRICS-PRUNE-PG-01 | A validated non-identifying delete event keeps the observed count at 1 in a new snapshot after its completed cleanup job is pruned |
| F03-LIFECYCLE-ORDER-PG-01 | FINAL-03 deadline/thread/message and extracted-deadline/chunk inserts are tested in deterministic writer-first and delete-first order; no active dependent remains |
| F03-LIFECYCLE-EDIT-DELETE-PG-01 | Ordinary deadline edits, thread renames, and deadline deletion race course deletion in both controlled orders without parent/child lock cycles |
| F07-FINALIZE-ORDER-PG-01 | Actual `complete_document_upload` runs against document deletion in both controlled orders; writer-first completes before tombstoning, delete-first rejects with `active_source_document_required`, and neither leaves an active chunk |

## Targeted review revalidation — 2026-12-18

The latest published PR #70 exact-head/base Actions run is
[50274379456](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50274379456)
for head `4142f673628f73c71a5373bfaa30dc435ca34ee6`, base `96f682c`, and
candidate `a3fafe1`. It passed, but does not include this local patch. Earlier
run [50249650780](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50249650780)
on candidate `3eb29386` is historical for the older head `c482f2ac`. The
current worktree atop `4142f673` passed the local checks listed above.

| Finding | Implemented behavior | Tested-revision evidence |
|---|---|---|
| F09-METRICS-01 | Verified workspace/release and eligibility denominator share a server cutoff; errors use the matching settled admission cohort; unavailable numerator and independently known denominator remain distinct | `F09-METRICS-SOURCE-PG-01`, `F09-METRICS-FINAL18-PG-01`, `F09-METRICS-PRUNE-PG-01`; same-release SQL comparisons include normal/midnight intervals, the boundary event, and post-prune deletion proof |
| F09-QUOTA-01 | `begin_ai_send` books against dispatch-day accounting and rechecks daily/rolling limits under serialized locks; send-once, expiry, uncertain charges and overage remain | `F09-QUOTA-DISPATCH-PG-01`, existing send-once/overage integration cases |
| F09-QUOTA-01 terminal replay | Upload receipt is the authority after intent removal; replay fails closed and cannot reserve a second intent | `F09-QUOTA-TERMINAL-REPLAY-PG-01` |
| F09-CLEANUP-01 | Citation-linked content is replaced before citation removal; unrelated messages remain; exact keys are erased only after verified Storage absence; account target UUID and owner-prefixed keys are cleared at completion; validated delete-event proof survives 180-day pruning | `F09-CLEANUP-RETENTION-PG-01`, `F09-CLEANUP-KEYS-PG-01`, `F09-METRICS-PRUNE-PG-01`; no 30-day maximum or scheduled prune is claimed; Auth removal remains after Storage verification |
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
| `001_workspace.sql` | `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887` |
| `002_grants.sql` | `5d4164198bcb575143b18a59ee240e423ee77bdbabbbdbe83b40b393d4bf0d19` |
| `003_uploads.sql` | `e7308b0987cc3b5ef79a3b9c2f86f6c270bb96dda68d4d2c9188d0649af69e1c` |
| `004_usage_search_cleanup.sql` | `91a0e301c0cda59e91dfba167bd6bea761810fd36ac765141cf978074cd05ff7` |
| `005_final09_review_fixes.sql` | `8c030676923ade1b52c463325502d65024bda4a419d4d0528e2832d484605014` |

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
run [50274379456](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50274379456)
passed separately for PR #70's exact head/base on candidate `a3fafe1`. The
older 50249650780 run is historical. Neither producer nor PR Actions run
includes the current uncommitted patch; hosted Storage/Auth/provider
acceptance remains untested.

The existing [English slide summary and speaker notes](../contributions/FINAL-09.json#L27-L28)
are linked from the handoff; they were not recreated.
