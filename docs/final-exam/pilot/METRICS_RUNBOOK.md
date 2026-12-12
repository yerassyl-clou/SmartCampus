# FINAL-18 · Pilot metrics validation

Owner Yerassyl. Baseline main 6c328b24f77e54f4e4efc0d520d1ce973510ac78. This packet provides offline acceptance examples and a procedure for recording approved pilot evidence. Production counts and the pilot target remain unmeasured. [FINAL-18](https://app.clickup.com/t/z8q7hby8e1) · [Metrics, dashboard and recruitment](../AGENT_PLAYBOOK.md#metrics-dashboard-and-recruitment)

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
| Unique eligible active accounts | Distinct eligible actors across the complete observed pilot interval through `as_of`. Use this count against the target of 30. |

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

## Offline verification

    python3 docs/final-exam/pilot/check_metrics.py

The runner uses the standard library and the system `Asia/Almaty` timezone data. Seven checks passed locally on 8 December 2026. They cover local midnight and the rolling boundary, exclusion and event eligibility, benign replays and inconsistent duplicates, incomplete coverage, unavailable counts versus true zero, four-way fixture parity, and rejection of metadata or metric mismatches. The parity check accepts nonnegative integer counts and denominators, with null representing an unavailable number. The fixture's SQL, API and UI rows are modeled normalized examples. The CSV is a local export example. Its release and events are synthetic. [Projection checks](check_metrics.py) · [Synthetic inputs and projections](metrics-fixture.json) · [Synthetic CSV](metrics-fixture.csv)
