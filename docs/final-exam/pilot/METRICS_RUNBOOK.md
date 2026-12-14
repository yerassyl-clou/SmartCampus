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
| Dashboard · FINAL-12 | The current `/app/admin` verifies the session and denies a learner. Once a verified admin is admitted, the route displays the unavailable state. Its browser tests assert that the table, date filters and export are absent. | Render counts, dates, coverage and unavailable state from the authorized aggregate. Download the same snapshot and verify both roles on the normal routes. [FINAL-12 source](https://github.com/yerassyl-clou/SmartCampus/tree/a876b06a443270787c68f7a23c831897ecc8f493) |
| Integrated runtime · FINAL-13 | The 11 December protected routing record shows health `200`, readiness `200 demo_only` and unsigned session `401 session_required`. FINAL-13 at `3b20c2af6f12b0686ad5da47298a93b5658a3a79` records local tree `3451bed7c5aae70a2487f5eaa05d99090957fdc7` with 25 service tests and 34 scoped Chromium cases passed. After the frontend updates, [FINAL-13](https://github.com/yerassyl-clou/SmartCampus/pull/62) composed #54 `f05b3e8`, #60 `a876b06` and #58 `fdb250e` as local tree `3d47a326eb6f25099c200ca4316b51e11b9f29a8`. The separate synthetic notice proposal produced tree `43aebb21917bbaea914f0eca927e971984bfdd21`. Neither supplies a qualified hosted snapshot. Live analytics remain unavailable. | Pin the accepted schema, API, UI and staging release configuration together. Run post-commit emission, role gates and the four-surface trial before FINAL-14 qualification. [Staging manifest](https://github.com/yerassyl-clou/SmartCampus/blob/3b20c2af6f12b0686ad5da47298a93b5658a3a79/docs/final-exam/product/STAGING_MANIFEST.md) |

## Activity and eligibility

A server-side event qualifies after the operation is committed. Check the verified provider identity, workspace consent, environment and effective cohort at occurrence. Count distinct eligible account IDs from the approved release and observation window. Exclude team, staff and admin testing, service and automation accounts, bots, test accounts, preview, demo, replay and accounts with unknown eligibility. Mark QA identities before use and reconcile exclusions against the release manifest. Keep unknown classifications visible as a data limitation where they can be reported safely.

| Success event | Accepted occurrence |
| --- | --- |
| Owned document ready | The owned document reached the persisted ready state after successful ingestion. Upload reservation, direct transfer, cancellation and parse failure do not qualify. |
| Deadline saved | A supported deadline save committed for the eligible owner. Drafts and failed saves do not qualify. |
| Cited chat succeeded | The owned chat response committed successfully with validated citations to the owner's materials. Errors, uncited answers and replayed example answers do not qualify. |

Map the fixture's event labels to the accepted FINAL-09 and FINAL-11 producer definitions before use. Each live event needs an immutable event UUID, a stable operation ID and trusted server occurrence time. Deduplicate by event UUID, then by release, qualifying event type and operation ID. Treat conflicting records for the same deduplication key as a source gap. Registrations, logins, navigation and course creation alone cannot establish activity. Keep registration, activation and returning-user metrics separate. The published playbook defines activation and returning users.

Every event must carry a stable account identifier in `actor`. The checker requires a nonblank JSON string before filtering. A missing, null, empty, whitespace-only or non-string ID invalidates the entire input. Reject the snapshot and correct the source before reporting any count. The producer must supply the same canonical ID across operations and sessions. The checker compares IDs exactly without coercion and counts each eligible actor once per window, even across different event types. Keep live identifiers out of the shared evidence.

The offline input requires JSON Booleans for `verified_at_event`, `consented_at_event` and `server_committed` on every event. All three must be `true` for an otherwise qualifying event to count. A Boolean `false` excludes the event. Missing keys, nulls, strings and numbers fail validation before eligibility filtering. The snapshot field `activity_source_available` also requires a Boolean.

## Time windows and missing sources

Use timezone-aware server timestamps and `Asia/Almaty` calendar dates. Resolve the local date containing the fixed `as_of` cutoff before deriving window starts. Query half-open intervals and admit only events with occurrence time earlier than `as_of`. State the actual covered interval independently of the requested dates.

| Metric | Numerator and interval |
| --- | --- |
| DAU | Distinct eligible actors since local midnight on the cutoff date. Label an in-progress day with its cutoff. |
| Rolling MAU | Distinct eligible actors from local midnight 29 calendar dates before the cutoff date through `as_of`. This contains 30 Almaty calendar dates including the cutoff date. |
| Unique eligible active accounts | Distinct eligible actors across the complete observed pilot interval through `as_of`. Report the playbook milestones separately (10 exploratory, 20 target, 30 stretch). The earlier 30-account comparison remains the stretch measure. |

Record the eligible-account denominator separately from each activity numerator. The eligible-account base is distinct verified provider accounts mapped to eligible active profiles at the cutoff, using the accepted identity source. A rate uses a denominator only where its window, eligibility and meaning are explicit. Report registered accounts as accounts, without inferring unique persons.

Identify trusted coverage with `observed_from` and `as_of`. Reject a snapshot whose `as_of` precedes `observed_from`. For each metric, set `from` to the later of its requested start and `observed_from` and set `until` to `as_of`. Apply the following cases in order.

| Coverage | Count contract |
| --- | --- |
| `from` equals `until` | `unavailable` with a null value and the limitation `no elapsed observation coverage`. Equal snapshot endpoints give this result for all activity metrics. Exact Almaty midnight also gives this result for DAU even when longer windows have coverage. |
| The activity source is unavailable | `unavailable` with a null value and the limitation `activity source unavailable`. The interval records the bounds checked for coverage. |
| Known coverage starts after the requested window start | `partial` with the distinct count for `[from, until)` and the limitation `known observation window starts after the requested window`. |
| The available activity source covers the entire nonempty window | `observed` with the distinct count for `[from, until)`. |

Zero requires nonempty covered time and no qualifying events. In JSON use null for an unavailable count. In CSV use a blank numeric cell. In the dashboard display an explicit unavailable state. The eligible-account denominator is independent of activity coverage and is null when the eligible-account source is unavailable. Resolve late arrivals through a new snapshot with a revised cutoff or source watermark and a recorded reason. Apply the approved deletion and retention policy before accepting an immutable aggregate. Build new snapshots from eligible data remaining after deletion and retain only approved immutable aggregates.

## Before release

1. Obtain the FINAL-09 query and event definitions, FINAL-11 producer and approved metrics API, FINAL-12 role-gated dashboard and CSV export, and FINAL-13 exact candidate and test-coverage receipt. Verify their revisions against the candidate that FINAL-14 qualifies and FINAL-17 records.
2. Use the authorized stage to verify that every qualifying operation emits the expected committed event exactly once and preserves the correct actor, environment, release and event time. Exercise an interrupted upload, an uncited chat, retries, staff and QA identities, and a known demo interaction. Inspect the permitted aggregate results without capturing account identifiers.
3. Verify the dashboard, JSON and CSV under an authorized analytics role. Verify the ordinary learner view with a permitted learner identity. Record each observed disposition and the pinned candidate. Keep the pilot claims held if source coverage, dashboard authorization or the release remains held.

## Permission and retention evidence

**Disposition on 14 December 2026, Asia/Almaty.** Only synthetic evidence is available for this handoff. Both public modes and recruitment remain on HOLD. No live pilot dataset was used.

| Area | Verified evidence | Pending before live use |
| --- | --- | --- |
| Permission to collect and share | The [FINAL-17 decision](https://github.com/yerassyl-clou/SmartCampus/blob/af4e3010da8d15a4db96e8083d51cb4abc154049/docs/final-exam/product/RELEASE_MANIFEST.md) holds signup. The [FINAL-16 worksheet](https://github.com/yerassyl-clou/SmartCampus/blob/a2b9de5e6dc83779586f56a172e1ec3f4f621683/docs/final-exam/pilot/RECRUITMENT.md) leaves the channel permission, privacy notice and consent fields blank. | Operator approval, processing purposes, recipients and data locations, authorized recruitment channel, participant consent and separate recording or screenshot permission. |
| Analytics access | Synthetic learner and signed-out checks denied access. The synthetic admin saw an unavailable state. | Verify authorized hosted admin read and export, learner denial, restricted evidence storage and reviewer access to sanitized aggregates. |
| Retention and cleanup | The [playbook](../AGENT_PLAYBOOK.md#privacy-legal-release-gate-and-post-exam) proposes removing personal material and identifiers within 30 days of closure or sooner. No approved deadline or completion receipt was supplied. | Confirm the operator, closure notice, deletion date, restricted backup schedule and cleanup receipt. Preserve only approved anonymous aggregates. |
| User controls | The [isolated notice proposal](https://github.com/yerassyl-clou/SmartCampus/blob/f1335be3df7ff5b7747f1f456b47cdf02e7380da/docs/final-exam/handoffs/FINAL-13.md#retest-the-new-producer-revisions) supported acceptance and refusal at the same version. The attempted version change still allowed a previously consenting account to read courses. | Verify renewed consent, withdrawal and support routes, personal data access and export, account deletion and cleanup on the authorized release. The invitation describes voluntary participation and stopping, but these controls have no live verification. |

Offline role checks passed in disposable checkouts of the pinned sources. At FINAL-11 `a24ea7c`, `python -m pytest -q backend/tests/test_v2_admin.py` confirmed learner denial with `403` and `Cache-Control: no-store` for both metrics routes. At FINAL-12 `a876b06`, three scoped `v2-chat-admin` Chromium cases covered signed-out denial, learner denial without output or export, and the verified admin's unavailable state. The browser tests intercepted the session response and used a loopback server. [Backend role test](https://github.com/yerassyl-clou/SmartCampus/blob/a24ea7cb8d0c234468a0858047fb29c52f15a385/backend/tests/test_v2_admin.py) · [Browser role tests](https://github.com/yerassyl-clou/SmartCampus/blob/a876b06a443270787c68f7a23c831897ecc8f493/frontend/tests/v2-chat-admin.spec.js)

## At the pilot cutoff

1. Read the accepted FINAL-17 release manifest and record the actual authorized mode, release ID, deployment revision, start and observation cutoff. Select the accepted workspace release scope and exact SQL and event source versions. When a rollout spans revisions, document the coverage and obtain agreement on release attribution before counting.
2. Freeze one aggregate snapshot with snapshot ID, `release_id`, `as_of`, timezone, `observed_from`, per-metric intervals, values, denominators, source version and limitations. Pin the aggregate input or query watermark in the access-controlled evidence. Use the same snapshot for all surfaces.
3. Compare the approved SQL/query aggregate, protected API JSON, rendered dashboard and downloaded CSV. Record the observed values and missing states for each view. A changed cutoff, coverage, number, denominator or release blocks sign-off on that snapshot. Fix the responsible producer or presentation, then rerun the four-way comparison using one snapshot.
4. Give authorized reviewers the dashboard access method and an anonymized screenshot that shows the release ID, date range, cutoff and limitations. Keep raw event data, personal IDs and credentials out of the repository, exports and screenshots. Apply small-cohort suppression where a group below five could identify a person. Verify viewer access before sharing evidence.
5. Record the actual distinct eligible active accounts, coverage and target shortfall if measured. A held release or missing inputs leaves the result unknown. Transfer the accepted aggregate CSV and pilot summary to FINAL-19 and FINAL-21 with the snapshot ID, release ID, source and publication permissions. [Handoff](../handoffs/FINAL-18.md)

## Anonymized reconciliation receipt

Record the exact SHA for SQL, API and dashboard and the export version. Include the snapshot ID, workspace release ID, classification, timezone (`Asia/Almaty`), `observed_from`, `as_of`, source version and limitation. For each metric capture the half-open interval, availability, value and eligible denominator across all four surfaces. Normalize the API `data` object and flatten the snapshot metadata onto every CSV data row. The static examples give the column order and distinguish a blank DAU cell from an observed zero. [Baseline CSV example](metrics-fixture.csv) · [Midnight CSV example](metrics-midnight-fixture.csv)

| Metric | Requested interval | SQL value / base | API value / base | UI value / base | CSV value / base | Availability and limitation |
| --- | --- | --- | --- | --- | --- | --- |
| DAU | Almaty midnight to `as_of` | Pending | Pending | Pending | Pending | Pending authorized release and source |
| Rolling MAU | Almaty midnight 29 dates before the cutoff date to `as_of` | Pending | Pending | Pending | Pending | Pending authorized release and source |
| Eligible active accounts | `observed_from` to `as_of` | Pending | Pending | Pending | Pending | Pending authorized release and source |

Record the four comparisons and their common cutoff before sign-off. Store the authorized aggregate screenshot reference and reviewer verdict with the receipt once observed. The shared copy contains aggregates and suppresses potentially identifying groups under five. The release date, cutoff and target result remain blank while the release is held.

## Offline verification

    python3 docs/final-exam/pilot/check_metrics.py

The runner uses the standard library and the system `Asia/Almaty` timezone data. All 19 offline tests passed on 14 December 2026. The 16 existing tests cover activity eligibility, strict Boolean flags, elapsed coverage, retries, time boundaries, unavailable sources and projection consistency. The three new tests reject invalid actors, check repeated and distinct actors across all windows and reject incomplete surface sets. Both baseline and midnight comparisons require `sql`, `api`, `ui` and `csv` together. A missing surface invalidates the comparison even when every supplied value agrees. Numeric counts and denominators must be nonnegative integers or null when unavailable. [Projection checks](check_metrics.py) · [Synthetic inputs and projections](metrics-fixture.json) · [Baseline CSV example](metrics-fixture.csv) · [Midnight CSV example](metrics-midnight-fixture.csv)

The SQL, API and UI projections and both CSVs are static fixtures for a synthetic release. The midnight fixture has unavailable DAU, partial MAU with zero eligible actors, and zero eligible active accounts across one observed hour. Live reconciliation requires executed SQL, an authorized API response, a rendered dashboard and a downloaded CSV at one cutoff on the qualified workspace revision. The live receipt remains pending while the release is on HOLD. [Live reconciliation receipt](#anonymized-reconciliation-receipt)
