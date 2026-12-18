# FINAL-05 · Protected deployment and release authority

[Babayev Yerassyl · ClickUp](https://app.clickup.com/t/z8q7hby8dm) · In progress · 18 December 2026 · UTC+05 · independent review pending

**Decision for FINAL-13.** The existing Google account flow remains available behind Vercel protection. Keep hosted workspace writes, public signup, recruitment, smartcampus.live and Production on HOLD. Previously read files remained readable after a consent version change in an isolated hosted test. Do not enable private file delivery until that test passes independently.

## Scope and revisions

C05.1, C07.1/3/4, C08.1/4 · infrastructure and permissions for V2-US01/02/04/07/09. FINAL-01 shows Done. The current task also requires independent acceptance, consumer integration and an accepted merge. This packet supplies operator evidence only.

| Work | Baseline | Tested revision | Merge |
| --- | --- | --- | --- |
| [OAuth #74](https://github.com/yerassyl-clou/SmartCampus/pull/74) | `96f682c82864184012dab4e3e62f0e0e2e51e89b` | `0e30f79c9f99abc0b815058df1f80ad0b95ffe5e` | `80816c6b8e8c8d04954eed3ee798c4ad9d15fabc` verified on both Preview aliases |
| Evidence continuation on `codex/final-05-staging-evidence` | #74 merge above | `452ada7a0ac776cb03877a2a3f090426cd663d41` probe plus unchanged application | Pending. Use the draft PR head and its Actions run for the complete packet. |

The [older draft](https://github.com/yerassyl-clou/SmartCampus/pull/52) is historical. No deployment, application route, migration source, user-facing screen or active provider configuration changed in this continuation. The newly authorized temporary project had separate users, signup disabled before seeding and its own private bucket. No real consent was given.

## Checklist and proof

* [CLOUD_GATES](../product/CLOUD_GATES.md) separates observed regions, plan usage, quote, unknown costs and approval boundaries. [DEPLOYMENT_RUNBOOK](../product/DEPLOYMENT_RUNBOOK.md) maps routes and records verification, migration order, restoration, rollback and hosted retest steps.
* [Evidence and fixture digests](../evidence/FINAL-05/README.md) record EV-FINAL-05-01 through 04. `git ls-remote origin refs/heads/main refs/heads/codex/f05-oauth` matched. Existing OAuth acceptance retained. No owner retest requested.
* [Disposable probe](../../../infra/deploy/verify_final05.py) · `python infra/deploy/verify_final05.py` passed all three local stacks. `python -m pytest backend/tests/test_v2_ingestion.py -q --disable-warnings` passed 16. The existing PR workflow checks frontend, backend, schema integration and metrics. The new probe and managed service checks run separately.
* [FINAL-13 handoff](../handoffs/FINAL-05.md) assigns the consent failure, missing UI and hosted recovery gaps. [Activity](../activity/FINAL-05.csv) and [contribution](../contributions/FINAL-05.json) preserve unknown actuals. No independent receipt or acceptance inferred.

## Schedule and reporting

Planned start 25 Nov 10:30, delivery 26 Nov 14:00 and acceptance 15:00 Almaty. Original actual start unknown. Earliest linked preliminary artifact 26 Nov 18:58:44. The revised ClickUp target 9 Dec 14:00 has passed. Current verification recorded 18 Dec from the 20:43 inventory through the [handoff checkpoint](../handoffs/FINAL-05.md). Publication time is the draft PR creation time. Accepted delivery pending. Historical estimate 125 active owner minutes including about 100 direct, plus 40 agent-only minutes. The Dec 8 estimate of 4–7 remaining owner hours is a separate forecast. Actual effort and expense unknown.

## Slides 14–15

**14 · Who can enter?** Show the two protected deployments and their shared revision. Explain the separate decisions for Vercel admission, Google identity, workspace ownership and consent.

**15 · When must access stop?** Show the sanitized local versus hosted consent result. Explain that two owners could only read their own files, yet a previously served copy remained available after the notice changed. Keep hosted intake closed while the team verifies revocation and recovery.

Suggested visuals require review. Codex assisted with operator readback, synthetic verification, the replay script and evidence drafting. No contribution share or independent review is implied.
