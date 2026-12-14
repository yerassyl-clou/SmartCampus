# FINAL-18 · Pilot metrics validation

Owner Yerassyl. **Live analytics unavailable as of 14 December 2026, Asia/Almaty.** Public release is on HOLD and the protected candidate remains `demo_only`. There is no authorized workspace release ID or observation window. DAU, rolling MAU, eligible active accounts, the denominator and the result against the pilot goals are unavailable. [FINAL-18](https://app.clickup.com/t/z8q7hby8e1) · [Metrics, dashboard and recruitment](../AGENT_PLAYBOOK.md#metrics-dashboard-and-recruitment)

## Submission and follow-up windows

On 14 December the coordinator confirmed that Teams submission is due on 20 December 2026 and that recruitment may continue through 27 December. These dates do not change the ClickUp delivery date or authorize recruitment. Wait for Workspace GO and the authorized observation start. The defense order and exact cutoff times are unknown.

Freeze the submission evidence at the actual pre-upload cutoff. If the release is held, report live analytics unavailable. For approved follow-up, preserve the original snapshot and issue a separate dated aggregate through the authorized cutoff on 27 December. Record the exact time and coverage in Asia/Almaty. Do not backfill later participants into the submission or treat a partial 30-day history as complete. Keep identifiable records out of GitHub.

## 14 December instrumentation compatibility

Reviewed the producer source pins below against accepted main `6ef8fa3e9872a5a16b92b5d218b2c5583565fb16` and the existing FINAL-18 fixture. The hosted checkpoint evidence is from 11 December.

| Surface | Observed at the pinned revision | Acceptance evidence still due |
| --- | --- | --- |
| SQL · FINAL-09 | PR #43 declares `append_event` and `signup_hook` in `DATA_OPS_V2.md`. Migration `004_usage_search_cleanup.sql` defines `ai_usage` quota reservations and cleanup. No qualifying activity event producer or eligible-account aggregate query is present at this pin. Quota reservations cannot establish committed activity. | Version the eligible-account projection and event source. Confirm post-commit event type, server occurrence, release, operation ID and effective test/cohort/consent exclusions with the SQL owner. [FINAL-09 source](https://github.com/yerassyl-clou/SmartCampus/tree/90d412440b31710298aa1e2bb22361007c4825cb) |
| API and CSV · FINAL-11 | Both admin endpoints return `403 admin_required` after session verification. The target fixture returns only `verified_students: null` in JSON and a blank `verified_students` row in CSV. The fixture lacks common cutoff, coverage, release, DAU, MAU and denominator fields. | Supply authorized, no-store JSON and CSV for the same frozen aggregate. Exercise a successful admin read and signed-out/learner denial. [FINAL-11 source](https://github.com/yerassyl-clou/SmartCampus/tree/a24ea7cb8d0c234468a0858047fb29c52f15a385) |
| Dashboard · FINAL-12 | The current `/app/admin` verifies the session and denies a learner. Once a verified admin is admitted, the route displays the unavailable state. Its browser tests assert that the table, date filters and export are absent. | Render counts, dates, coverage and unavailable state from the authorized aggregate. Download the same snapshot and verify both roles on the normal routes. [FINAL-12 source](https://github.com/yerassyl-clou/SmartCampus/tree/a199a4b5bc652806f56d626188237591970b6373) |
| Integrated runtime · FINAL-13 | The protected routing record shows health `200`, readiness `200 demo_only` and unsigned session `401 session_required`. The protected runtime predates this FINAL-12 head. The 14 December local composition includes FINAL-12 and passed 102 Chromium cases, including the held dashboard. Neither candidate supplies live analytics. | Pin the accepted schema, API, UI and staging release configuration together. Run post-commit emission, role gates and the four-surface trial before FINAL-14 qualification. [Staging manifest](https://github.com/yerassyl-clou/SmartCampus/blob/ff1a6f9244e931282bd78d082758bc3876d87cb6/docs/final-exam/product/STAGING_MANIFEST.md) |

## Activity and eligibility

A server-side event qualifies after the operation is committed. Check the verified provider identity, workspace consent, environment and effective cohort at occurrence. Count distinct eligible account IDs from the approved release and observation window. Exclude team, staff and admin testing, service and automation accounts, bots, test accounts, preview, demo, replay and accounts with unknown eligibility. Mark QA identities before use and reconcile exclusions against the release manifest. Keep unknown classifications visible as a data limitation where they can be reported safely.

| Success event | Accepted occurrence |
| --- | --- |
| Owned document ready | The owned document reached the persisted ready state after successful ingestion. Upload reservation, direct transfer, cancellation and parse failure do not qualify. |
| Deadline saved | A supported deadline save committed for the eligible owner. Drafts and failed saves do not qualify. |
| Cited chat succeeded | The owned chat response committed successfully with validated citations to the owner's materials. Errors, uncited answers and replayed example answers do not qualify. |

Map the fixture's event labels to the accepted FINAL-09 and FINAL-11 producer definitions before use. Each live event needs an immutable event UUID, a stable operation ID and trusted server occurrence time. Deduplicate by event UUID, then by release, qualifying event type and operation ID. Treat conflicting records for the same deduplication key as a source gap. Registrations, logins, navigation and course creation alone cannot establish activity. Keep registration, activation and returning-user metrics separate. The published playbook defines activation and returning users.

## Time windows and missing sources

Use timezone-aware server timestamps and `Asia/Almaty` calendar dates. Resolve the local date containing the fixed `as_of` cutoff before deriving window starts. Query half-open intervals and admit only events with occurrence time earlier than `as_of`. State the actual covered interval independently of the requested dates.

| Metric | Numerator and interval |
| --- | --- |
| DAU | Distinct eligible actors since local midnight on the cutoff date. Label an in-progress day with its cutoff. |
| Rolling MAU | Distinct eligible actors from local midnight 29 calendar dates before the cutoff date through `as_of`. This contains 30 Almaty calendar dates including the cutoff date. |
| Unique eligible active accounts | Distinct eligible actors across the complete observed pilot interval through `as_of`. Report the playbook milestones separately (10 exploratory, 20 target, 30 stretch). The earlier 30-account comparison remains the stretch measure. |

Record the eligible-account denominator separately from each activity numerator. The eligible-account base is distinct verified provider accounts mapped to eligible active profiles at the cutoff, using the accepted identity source. A rate uses a denominator only where its window, eligibility and meaning are explicit. Report registered accounts as accounts, without inferring unique persons.

Identify trusted coverage with `observed_from` and `as_of`. For a known, contiguous post-release window shorter than the requested rolling window, label the observed count partial and show the covered start. An unavailable activity source yields a null value. An unavailable eligible-account source yields a null denominator even where activity counts are available. Zero requires a checked source covering the stated observation interval with no qualifying records. Use a blank numeric cell in CSV, null in JSON and an explicit unavailable state in the dashboard. Resolve late arrivals through a new snapshot with a revised cutoff or source watermark and a recorded reason. Apply the approved deletion and retention policy before accepting an immutable aggregate. Do not rebuild historical snapshots from deleted account-level data.

## Before release

1. Obtain the FINAL-09 query and event definitions, FINAL-11 producer and approved metrics API, FINAL-12 role-gated dashboard and CSV export, and FINAL-13 exact candidate and test-coverage receipt. Verify their revisions against the candidate that FINAL-14 qualifies and FINAL-17 records.
2. Use the authorized stage to verify that every qualifying operation emits the expected committed event exactly once and preserves the correct actor, environment, release and event time. Exercise an interrupted upload, an uncited chat, retries, staff and QA identities, and a known demo interaction. Inspect the permitted aggregate results without capturing account identifiers.
3. Verify the dashboard, JSON and CSV under an authorized analytics role. Verify the ordinary learner view with a permitted learner identity. Record each observed disposition and the pinned candidate. Keep the pilot claims held if source coverage, dashboard authorization or the release remains held.

## At the pilot cutoff

1. Read the accepted FINAL-17 release manifest and record the actual authorized mode, release ID, deployment revision, start and observation cutoff. Select the accepted workspace release scope and exact SQL and event source versions. When a rollout spans revisions, document the coverage and obtain agreement on release attribution before counting.
2. Freeze one aggregate snapshot with snapshot ID, `release_id`, `as_of`, timezone, `observed_from`, per-metric intervals, values, denominators, source version and limitations. Pin the aggregate input or query watermark in the access-controlled evidence. Use the same snapshot for all surfaces.
3. Compare the approved SQL/query aggregate, protected API JSON, rendered dashboard and downloaded CSV. Record the observed values and missing states for each view. A changed cutoff, coverage, number, denominator or release blocks sign-off on that snapshot. Fix the responsible producer or presentation, then rerun the four-way comparison using one snapshot.
4. Give authorized reviewers the dashboard access method and an anonymized screenshot that shows the release ID, date range, cutoff and limitations. Keep raw event data, personal IDs and credentials out of the repository, exports and screenshots. Apply small-cohort suppression where a group below five could identify a person. Verify viewer access before sharing evidence.
5. Record the actual distinct eligible active accounts, coverage and target shortfall if measured. A held release or missing inputs leaves the result unknown. Transfer the accepted aggregate CSV and pilot summary to FINAL-19 and FINAL-21 with the snapshot ID, release ID, source and publication permissions. [Handoff](../handoffs/FINAL-18.md)

## Anonymized reconciliation receipt

Record the exact SHA for SQL, API and dashboard and the export version. Include the snapshot ID, workspace release ID, classification, timezone (`Asia/Almaty`), `observed_from`, `as_of`, source version and limitation. For each metric capture the half-open interval, availability, value and eligible denominator across all four surfaces. Normalize the API `data` object and flatten the snapshot metadata onto every CSV data row. The checked-in CSV gives the column order and missing-cell behavior. [Synthetic layout example](metrics-fixture.csv)

| Metric | Requested interval | SQL value / base | API value / base | UI value / base | CSV value / base | Availability and limitation |
| --- | --- | --- | --- | --- | --- | --- |
| DAU | Almaty midnight to `as_of` | Pending | Pending | Pending | Pending | Pending authorized release and source |
| Rolling MAU | Almaty midnight 29 dates before the cutoff date to `as_of` | Pending | Pending | Pending | Pending | Pending authorized release and source |
| Eligible active accounts | `observed_from` to `as_of` | Pending | Pending | Pending | Pending | Pending authorized release and source |

Record the four comparisons and their common cutoff before sign-off. Store the authorized aggregate screenshot reference and reviewer verdict with the receipt once observed. The shared copy contains aggregates and suppresses potentially identifying groups under five. The release date, cutoff and target result remain blank while the release is held.

## Offline verification

    python3 docs/final-exam/pilot/check_metrics.py

The runner uses the standard library and the system `Asia/Almaty` timezone data. All seven checks passed again on 14 December 2026. They cover local midnight and the rolling boundary, exclusions and qualifying events, benign replays and inconsistent duplicates, incomplete coverage, unavailable counts versus true zero, four-way fixture parity, and rejection of metadata or metric mismatches. The parity check accepts nonnegative integer counts and denominators, with null representing an unavailable number. The SQL, API and UI rows are normalized fixture projections. The CSV is a local example with a synthetic release and events. [Projection checks](check_metrics.py) · [Synthetic inputs and projections](metrics-fixture.json) · [Synthetic CSV](metrics-fixture.csv)
