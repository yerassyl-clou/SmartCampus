# FINAL-05 · Protected deployment and release authority

[Babayev Yerassyl · ClickUp](https://app.clickup.com/t/z8q7hby8dm) · In progress · 18 December 2026 · UTC+05 · independent review pending

**Decision for FINAL-13.** The existing Google account flow remains available behind Vercel protection. Keep hosted workspace writes, public signup, recruitment, smartcampus.live and Production on HOLD. The isolated cloud retest passed after replacing direct reads with per-request checks. Independent acceptance and app integration remain open.

## Scope and revisions

C05.1, C07.1/3/4, C08.1/4 · infrastructure and permissions for V2-US01/02/04/07/09. FINAL-01 shows Done. The current task also requires independent acceptance, consumer integration and an accepted merge. This packet supplies operator evidence only.

| Work | Baseline | Tested revision | Merge |
| --- | --- | --- | --- |
| [OAuth #74](https://github.com/yerassyl-clou/SmartCampus/pull/74) | `96f682c82864184012dab4e3e62f0e0e2e51e89b` | `0e30f79c9f99abc0b815058df1f80ad0b95ffe5e` | `80816c6b8e8c8d04954eed3ee798c4ad9d15fabc` verified on both Preview aliases |
| Evidence continuation on `codex/final-05-staging-evidence` | #74 merge above | `452ada7a0ac776cb03877a2a3f090426cd663d41` probe plus unchanged application | Pending. Use the draft PR head and its Actions run for the complete packet. |
| [Private delivery fix in #75](https://github.com/yerassyl-clou/SmartCampus/pull/75) | `6074106b6208eee286c78d263636885bdff5d63f` | `2738f5a5060a9527a715a1f204007aa7536a95a5` | Draft, unmerged |

The [older draft](https://github.com/yerassyl-clou/SmartCampus/pull/52) is historical. Only the disposable lab received the restrictive migration and private-document Edge Function. No active Preview, Production or user-facing screen changed. The newly authorized temporary project had separate users, signup disabled before seeding and its own private bucket. No real consent was given.

## Checklist and proof

* [CLOUD_GATES](../product/CLOUD_GATES.md) separates observed regions, plan usage, quote, unknown costs and approval boundaries. [DEPLOYMENT_RUNBOOK](../product/DEPLOYMENT_RUNBOOK.md) maps routes and records verification, migration order, restoration, rollback and hosted retest steps.
* [Evidence and fixture digests](../evidence/FINAL-05/README.md) record EV-FINAL-05-01 through 04. `git ls-remote origin refs/heads/main refs/heads/codex/f05-oauth` matched. Existing OAuth acceptance retained. No owner retest requested.
* [Disposable probe](../../../infra/deploy/verify_final05.py) · `python infra/deploy/verify_final05.py` passed all three local stacks. `python -m pytest backend/tests/test_v2_ingestion.py -q --disable-warnings` passed 16. The existing PR workflow checks frontend, backend, schema integration and metrics. The new probe and managed service checks run separately.
* [EV-FINAL-05-05](../evidence/FINAL-05/CONSENT-RETEST.md) covers the [migration](../../../database/supabase/migrations/20261218161659_private_document_delivery.sql), [handler](../../../database/supabase/functions/private-document/handler.ts), [entry point](../../../database/supabase/functions/private-document/index.ts) and [cloud assertions](../../../infra/deploy/check_private_delivery.py). [Local checks](../product/DEPLOYMENT_RUNBOOK.md#reproduction) passed 7 schema tests including [workspace revocation](../../../backend/tests/test_v2_schema_postgres.py) and 2 [function tests](../../../database/supabase/functions/private-document/handler_test.ts), plus Deno check, lint and formatting. Hosted checks ran separately.
* [FINAL-13 handoff](../handoffs/FINAL-05.md) covers the fixed lab regression, missing UI and hosted recovery gaps. [Activity](../activity/FINAL-05.csv) and [contribution](../contributions/FINAL-05.json) preserve unknown actuals. No independent receipt or acceptance inferred.

## Schedule and reporting

Planned start 25 Nov 10:30, delivery 26 Nov 14:00 and acceptance 15:00 Almaty. Original actual start unknown. Earliest linked preliminary artifact 26 Nov 18:58:44. The revised ClickUp target 9 Dec 14:00 has passed. Current verification recorded 18 Dec from the 20:43 inventory through the [handoff checkpoint](../handoffs/FINAL-05.md). Publication time is the draft PR creation time. Accepted delivery pending. Historical estimate 125 active owner minutes including about 100 direct, plus 40 agent-only minutes. The Dec 8 estimate of 4–7 remaining owner hours is a separate forecast. Actual effort and expense unknown.

## Slides 14–15

**14 · Who can enter?** Show the two protected deployments and their shared revision. Explain the separate decisions for Vercel admission, Google identity, workspace ownership and consent.

**15 · When must access stop?** Compare the original cached response with the same-session 403 after the fix. Show B regaining access while A remains blocked. Explain the limits for previously issued direct URLs.

Suggested visuals require review. Codex assisted with operator readback, synthetic verification, the replay script and evidence drafting. No contribution share or independent review is implied.
