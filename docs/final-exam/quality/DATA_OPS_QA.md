# FINAL-09 data operations QA

## Scope and safety

The unit suite checks that numeric migration versions are unique and verifies
the byte-level pins for accepted main migrations 001–005. The opt-in suite
uses three synthetic databases: a historical multi-account data-operations
fixture (001/002/003 → 007/008 and replay; a test double for workspace-session
status), and two protected workspace fixtures with the real #74 gate. The
protected fixtures apply either 001/002/003/004/005 → 007/008 or the recorded
staging order 001/002/004/005 → missing prerequisite 003 → 007/008. Both
exercise the owner session, consent, storage, operator reports and cleanup
replay with active, revoked, and replacement sessions. These tests do not
access a hosted project. Exact-candidate CI is required for acceptance.

The older FINAL-09 file names (004/005) and hashes in dated receipts below
describe those earlier commits only. In this successor, 004/005 always refer
to the immutable main workspace-session migrations; the data-operations pair
is 007/008. The immediate predecessor
[`5b2001d` / Actions 50299901374](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50299901374)
passed before this integration and cannot verify the new base or guards.

### Reproducible CI baseline (18 December 2026)

[Actions 50295269070](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50295269070) tested PR #70 head
`9f29645359403cdc7ca8be1f23f88c91748028c3` against base
`96f682c82864184012dab4e3e62f0e0e2e51e89b`. Both jobs checked out the same
merge candidate, `aaad6728de8a3402d9aede37afb22f7834a53e04`.

| Job | Observed on that exact candidate |
|---|---|
| [backend job](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50295269070/job/155135303549) | 162 backend tests passed, one expected opt-in skip; 7 separately enabled PostgreSQL/PostgREST/recovery tests passed; the offline checker validated 19 synthetic cases. |
| [frontend job](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50295269070/job/155135303056) | Build passed; 85 Chromium tests passed. |

This is a baseline, not evidence for any later commit or for hosted services.
For a successor, record its exact head, base, merge candidate, run URL and job
results in the PR after CI finishes. The earlier [failed run on `615685f`](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50292486976)
observed zero signup admissions when the fixture expected one. The corrected
fixture ran on `9f29645`. Earlier green runs on `505ddd0` (50283082645),
`4142f673` (50274379456) and `c482f2ac` (50249650780) apply only to those revisions.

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

The prior 2026-12-18 local consumer receipt on `aba518c` passed the full
backend suite with 161 passed / 1 expected opt-in skip and 7 disposable
integration checks. Those local results are distinct from the later baseline CI above.
Neither establishes hosted acceptance.

Historical source fingerprints from the baseline receipt (not successor-file pins):

| File | SHA-256 |
|---|---|
| `backend/app/data/cleanup.py` | `5faf7f62434234dd609c25bab38c2aa3d6203af2189ad936d1ab52e7f6d32c08` |
| `backend/app/data/usage.py` | `b13d6a05a235858636e6968056de2c13f7dd1594a091afd78070ff74e23ea45e` |
| `backend/tests/test_v2_data_ops.py` | `f962d2c159f0e5067c2c8587357b7fbac378817a891d430b3a4e31d0d70adc7f` |
| `backend/tests/test_v2_schema_postgres.py` | `5af47aa1d88836da74bb8a3a7e06abbc584534c4bcfab59a79f65367298a442c` |
| `contracts/DATA_OPS_V2.md` | `0af4712c98ea68967e2d41842c080c676ec53d983353ef03460adc07fe3f1711` |
| `contracts/DATA_OPS_V2_FIXTURES.json` | `50ddd036b0e2077c8230998963613b7e872a3ad6732a5243805d527fdc611568` |
| `database/supabase/migrations/001_workspace.sql` | `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887` |
| `database/supabase/migrations/003_uploads.sql` | `e7308b0987cc3b5ef79a3b9c2f86f6c270bb96dda68d4d2c9188d0649af69e1c` |
| `database/supabase/migrations/004_usage_search_cleanup.sql` | `87806574fecad998dd7da6bc7a1908b8b5cbef1f7b3537cd4e073a325235c298` |
| `database/supabase/migrations/005_final09_review_fixes.sql` | `5059d2c7593b1e1533842ecb9162af55e76eccf788ed483035df54d5d13cdfa7` |

## Required behavior

| Area | Verification |
|---|---|
| Retrieval | Owner/course scope, 1–4 limit, English fallback, Russian and Kazakh matches, source locators, and exclusion of same-owner cross-course, inactive and deleted documents |
| AI ledger | Idempotent reservations, one provider-send transition, settlement, uncertain-charge retention, stale reservation expiry, two in-flight limit and explicit overage reconciliation |
| Upload quota | Durable daily admission receipts remain after upload-intent cleanup; time is captured after serialized lock acquisition across Almaty day boundaries; admission and dispatch share recent dispatched-operation accounting |
| Upload capacity | Each in-flight upload charges a worst-case 10,000,000 bytes against serialized 40,000,000 per-owner and 700,000,000 shared limits |
| Upload reconciliation | Completed objects reconcile to actual bytes; failed and expired objects remain charged until exact-object absence is verified |
| Upload leases | Failure requires the matching live lease; completed retries return persisted READY with no lease and do not rewrite chunks |
| Metrics eligibility | Verified account, current consent at event time and server-verified meaningful activity; same-course grounded citations; operator ACL is active and unexpired |
| Metrics denominators | Admission/settlement/signup/delete counts require matching durable source rows; provider errors use the same release-scoped admission cohort as the denominator; rate limits remain separate |
| Metrics completeness | Verified workspace/release and eligibility membership share one server cutoff; each metric's own coverage gates its count; historical eligibility without dated evidence is unavailable; frozen snapshots preserve all three FINAL-18 rows at normal/midnight cutoffs |
| Cleanup | Affected cited content is sanitized while unrelated messages remain; exact keys survive retries and are erased only after verified Storage absence; account identifiers are cleared at completion, including older completed document/course jobs |
| Cleanup retention and metrics proof | Cleanup jobs become prune-eligible after 180 days; the migration configures no scheduled job or guaranteed maximum. Non-identifying, release-scoped completion receipts and event evidence preserve account/document completion counts after job pruning |
| Upload cleanup compatibility | A pre-existing `expired` intent without an absence receipt records verified absence and settles only its own charge without changing the successor upload or document; retry is a no-op |
| Upload cleanup retry | Released intents are terminal no-ops on retry; an old failed intent cannot overwrite a newer upload state or change its capacity accounting |
| Retention | Document cleanup removes linked citations/chunks without deleting unrelated course chats; account cleanup anonymizes owner/activity identifiers |
| Python adapters | RPC errors are surfaced; normalized search, idempotency, exact object keys and dependency failure paths are tested |

## Historical local evidence for the baseline fixture correction

| Check | Command | Observed result |
|---|---|---|
| Full backend suite (local patch on `615685f`) | `backend/.venv/bin/python -m pytest backend/tests -q` | 162 passed, 1 expected opt-in PostgreSQL test skipped |
| Exact disposable PostgreSQL/PostgREST/recovery integration (local patch on `615685f`) | `SMARTCAMPUS_POSTGRES_TEST=1 backend/.venv/bin/python -m pytest backend/tests/test_v2_schema.py backend/tests/test_v2_schema_postgres.py -q` | 7 passed in 48.59s; accepted 001–003 hash pins, 004–005 upgrade/replay, and disposable regressions passed |
| Offline FINAL-18 fixture checker | `backend/.venv/bin/python docs/final-exam/pilot/check_metrics.py` | 19 passed |
| Frontend build and Chromium tests | `cd frontend && npm run build && npm test` | Build passed; 85 browser tests passed |
| Focused data-ops unit tests | `backend/.venv/bin/python -m pytest backend/tests/test_v2_data_ops.py -q` | 11 passed |
| Python compilation | `backend/.venv/bin/python -m py_compile backend/app/data/usage.py backend/tests/test_v2_data_ops.py backend/tests/test_v2_schema_postgres.py` | Passed |
| JSON contract fixture | `backend/.venv/bin/python -m json.tool contracts/DATA_OPS_V2_FIXTURES.json` | Passed |
| Diff whitespace validation | `git diff --check` | Passed |

## Evidence IDs from the historical baseline

| Evidence ID | Observed result |
|---|---|
| F09-UPGRADE-PG-01 | Upgrade starts from accepted 001–003 at pinned hashes and applies only 004–005; pending pair replays successfully |
| F09-CAPACITY-MERGE-PG-01 | Migration 004 daily-upload and processing limits coexist with FINAL-07 capacity accounting; 004–005 replay succeeds |
| F09-CAPACITY-OWNER-PG-01 | Concurrent near-limit reservations cannot exceed the 40 MB owner cap |
| F09-CAPACITY-GLOBAL-PG-01 | Concurrent requests from distinct owners cannot exceed the 700 MB shared cap |
| F09-QUOTA-RECEIPT-PG-01 | Verified cleanup does not erase the independent daily upload admission receipt |
| F09-QUOTA-ROLLING-PG-01 | Serialized admission and processing quotas use the post-lock Almaty time across date boundaries |
| F09-QUOTA-DISPATCH-PG-01 | Admission and dispatch both account for recent sends; dispatch rechecks Almaty-day subject limits and rolling-minute limits; failed send-once stays blocked |
| F09-QUOTA-DEMO-HOUR-PG-01 | Demo hourly limit rejects at both admission and dispatch; the fixture records the actual `demo_hourly_quota_reached` result |
| F09-QUOTA-TERMINAL-REPLAY-PG-01 | A removed terminal upload operation is rejected from its durable admission receipt and cannot create a successor intent |
| F09-INGESTION-LEASE-PG-01 | Wrong/expired failure leases are rejected; a reclaimed live lease succeeds |
| F09-INGESTION-RETRY-PG-01 | Completion and retry return persisted READY/null lease and preserve the original chunk |
| F09-STORAGE-SCOPE-PG-01 | Other-bucket permissive policy remains effective for insert/select/update/delete |
| F09-RETRIEVAL-LOCALE-PG-01 | English fallback returns at most four chunks; Russian and Kazakh queries match; cross-course, inactive and deleted sources are excluded; the `read_context` SQL row matches the frozen fixture columns and locator |
| F09-CLEANUP-KEYS-PG-01 | Exact Storage-key snapshot persists across retries; account receipts lose owner/source identifiers at request time but retain exact keys until verified absence, then keys and bucket identifiers are scrubbed; Auth deletion/completion waits for verified object absence |
| F09-CLEANUP-LEASE-PG-01 | Failure with a wrong or expired lease is rejected; current lease remains retryable |
| F07-CLEANUP-02-PG-01 | A released failed intent cannot change a newer upload or capacity accounting; a terminal cleanup retry is an unchanged `false` no-op |
| F07-LEGACY-EXPIRED-CLEANUP-PG-01 | A pre-existing expired intent without an absence receipt records verified absence and settles its own capacity charge without changing the successor upload or document; retry leaves both intents, document state and active accounting unchanged |
| F09-CLEANUP-RETENTION-PG-01 | Document cleanup replaces affected cited content, deletes its citation, preserves unrelated messages, and scrubs receipt keys; account cleanup clears target UUIDs and owner-prefixed keys while prior document/course completion receipts remain non-identifying |
| F09-METRICS-EVENT-PG-01 | Event-time consent and server-confirmed activity gate live metrics; release replay is idempotent |
| F09-METRICS-DENOM-PG-01 | Admitted AI error is reported over its matching admission; a request without admission is rejected |
| F09-METRICS-RATELIMIT-PG-01 | Rate-limited request is counted separately and excluded from admitted-attempt denominator |
| F09-METRICS-COVERAGE-PG-01 | Active operator receives exact-window coverage/as-of fields; unknown coverage is null rather than zero |
| F09-METRICS-SOURCE-PG-01 | Admissions and settlements require matching ledger/admission evidence; deletion counts use non-identifying completion evidence, not continued existence of a prunable job. |
| F09-METRICS-FINAL18-PG-01 | On the baseline, the fixture compared values and coverage at normal/midnight cutoffs. It derived effective intervals in the test rather than reading them directly from the public RPC. |
| F09-METRICS-ELIGIBILITY-UNAVAILABLE-PG-01 | With dated eligibility evidence absent at the normal reference cutoff, `total_registered` is null/null/unavailable while covered DAU remains 2/null/complete; dated evidence is restored for subsequent known-denominator cases |
| F09-METRICS-SIGNUP-CUTOFF-PG-01 | The signup admission and its source-linked event are placed within the same fixed report window and counted once |
| F09-METRICS-COHORT-BOUNDARY-PG-01 | A failure admitted inside but settled outside the window is counted; a failure admitted outside but settled inside is excluded; provider-success remains in the admitted denominator but not the error numerator |
| F09-METRICS-PRUNE-PG-01 | Non-identifying release-scoped completion evidence keeps account/document deletion counts unchanged after corresponding cleanup jobs are pruned |
| F09-UPGRADE-FROZEN-RPC-PG-01 | Accepted 001–003 plus 004–005 fresh upgrade and replay retain one frozen public summary RPC with the expected grants |
| F09-WIRE-SQL-PG-01 | `read_context` result columns and `page:3` locator match the fixture exactly; fixture query returns the asserted SQL row; signup, dispatch, overage and unverified-release RPC fixtures match |
| F03-LIFECYCLE-ORDER-PG-01 | FINAL-03 deadline/thread/message and extracted-deadline/chunk inserts are tested in deterministic writer-first and delete-first order; no active dependent remains |
| F03-LIFECYCLE-EDIT-DELETE-PG-01 | Ordinary deadline edits, thread renames, and deadline deletion race course deletion in both controlled orders without parent/child lock cycles |
| F07-FINALIZE-ORDER-PG-01 | Actual `complete_document_upload` runs against document deletion in both controlled orders; writer-first completes before tombstoning, delete-first rejects with `active_source_document_required`, and neither leaves an active chunk |

## Baseline targeted revalidation (18 December 2026)

The following results describe the fixtures included in `9f29645`.
See the [pinned CI receipt](#reproducible-ci-baseline-18-december-2026) above.

| Checklist item | Test/evidence → expected | Observed in baseline tests | Remaining limitation |
|---|---|---|---|
| 1. Metrics/coverage | Normal 2/4/5, midnight null/0/0, denominator 6; unknown eligibility does not hide known DAU. | Values, cutoff and coverage matched; frozen reads remained unchanged. | Per-row intervals were derived by the test. The baseline did not prove the public report emits them. |
| 2. Provider-error cohort | `F09-METRICS-COHORT-BOUNDARY-PG-01` | Admission-window boundary cases and success exclusion passed. | Synthetic disposable data only. |
| 3. Quota, completion, privacy | `F09-QUOTA-DISPATCH-PG-01`, `F09-QUOTA-DEMO-HOUR-PG-01`, `F09-CLEANUP-RETENTION-PG-01`, `F09-METRICS-PRUNE-PG-01` → admission/dispatch agree; completion counts survive pruning; terminal receipts contain no account identifier | Existing disposable assertions passed for minute/day/hour limits, terminal replay, account/document receipts and Storage-before-Auth ordering | No scheduled pruning or retention maximum is claimed; hosted Storage/Auth behavior is untested |
| 4. Wire contract | `F09-UPGRADE-FROZEN-RPC-PG-01`, `F09-WIRE-SQL-PG-01` | Upgrade, replay and retrieval result matched the tested fixture. | Selected wire checks do not establish complete error coverage or hosted behavior. |

Later changes require new evidence at their exact revision.

The English presentation's 10/20/30-user and 100-user stress figures are
planning estimates only. No load or resource measurement for those cohorts
was run in this work.

## Migration hashes and pins in the baseline receipt

| Ordered migration | SHA-256 |
|---|---|
| `001_workspace.sql` | `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887` |
| `002_grants.sql` | `5d4164198bcb575143b18a59ee240e423ee77bdbabbbdbe83b40b393d4bf0d19` |
| `003_uploads.sql` | `e7308b0987cc3b5ef79a3b9c2f86f6c270bb96dda68d4d2c9188d0649af69e1c` |
| `004_usage_search_cleanup.sql` | `87806574fecad998dd7da6bc7a1908b8b5cbef1f7b3537cd4e073a325235c298` |
| `005_final09_review_fixes.sql` | `5059d2c7593b1e1533842ecb9162af55e76eccf788ed483035df54d5d13cdfa7` |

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
on candidate `96cfe4c0`, merged into the baseline main `96f682c`. These
receipts and the PR baseline above are distinct. Hosted Storage, Auth and
provider acceptance remain unverified.

The existing [English slide summary and speaker notes](../contributions/FINAL-09.json#L27-L28)
are linked from the handoff; they were not recreated.
