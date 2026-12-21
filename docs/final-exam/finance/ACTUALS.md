# FINAL-19 Actuals and Variance Ledger

**Evidence cutoff:** 18 December 2026, Asia/Almaty
**State:** Evidence-limited owner draft; actual values remain unknown unless
an observation is explicitly cited.

## Money and service usage

The approved V2 policy sets a **USD 0 billed-operations cap** for the exam
window. A cap is not a receipt. The coordinator's cost review records:

- Vercel billing query for 25 November 00:00 through 14 December 00:00 UTC
  (exclusive end) returned HTTP 404 `costs_not_found`; no project charge
  total was returned.
- Supabase Free preview was reported healthy, but no historical invoice for
  that period was available.
- Provider usage and storage spend remain unknown.
- A coordinator session-specific statement that no paid project was created,
  no plan upgraded, no services deployed and no live SmartCampus model call
  was made does **not** establish total project-wide cash spend for all
  owners and the full period.

| Period / timezone | Resource | Approved budget/cap | Forecast | Supported actual | Unit | Variance | Evidence / limitation |
|---|---|---:|---|---|---|---|---|
| 2026-11-25 00:00–2026-12-14 00:00 UTC (query window) | Vercel hosting / functions | USD 0 billed-operations cap | Free/Hobby plan assumed by V2; dollar forecast not an invoice | Unknown | USD | Unknown | Cost query returned `costs_not_found`; account-wide reconciliation absent |
| 2026-11-25 00:00–2026-12-14 00:00 UTC (invoice period not confirmed) | Supabase database / Storage / egress | USD 0 billed-operations cap | Free tier assumption; measured quota and dollar forecast unavailable | Unknown | USD | Unknown | No historical invoice/readout in available record; actual project usage and remaining quota not verified |
| Exam window | Model provider requests | USD 0 billed-operations cap | Bounded free-tier usage planned; no spend forecast accepted | Unknown | USD | Unknown | Project-wide provider usage/headers not supplied; one local session cannot establish period usage |
| Exam window | Development AI / tooling | USD 0 billed-operations cap | Not costed | Unknown | USD | Unknown | No attributable project invoice; shared/personal subscriptions not allocated |
| Exam window | Human labor | No approved monetary budget/rate recorded | Planned minutes/hours only; see workload table | Unknown | minutes / USD | Unknown | Four owners' actual human minutes and agreed rate are not independently confirmed |
| Historical annual model | Academic projection | Not an exam-window budget | USD 5,600 revenue; USD 3,560 operating/startup costs; USD 2,040 projected net | Unknown | USD / year | Unknown | Historical forecast only; no signed deal or cash receipt |

Variance convention: for monetary rows, `variance = supported actual - approved
budget` within the same currency, service scope and period. Since supported
actuals are unknown, the variance is unknown; it is not zero. Quotas (requests,
GB, MB, CPU time) are not summed or converted into USD without a sourced rate.

## Historical projection (not actual)

| Scenario | Revenue | Fixed | Variable | Startup | Projected net | Actual / variance |
|---|---:|---:|---:|---:|---:|---|
| Historical base: 28 department-months | 5,600 | 1,920 | 840 | 800 once | **2,040** | Unknown / unknown |
| Half-demand case: 12 units after per-period rounding-down | 2,400 | 1,920 | 360 | 800 once | **-680** | Unknown / unknown |
| Exactly 14 department-months | 2,800 | 1,920 | 420 | 800 once | **-340** | Unknown / unknown |

Formulas: `28 × 200 - 12 × 160 - 28 × 30 - 800 = 2,040`;
`12 × 200 - 12 × 160 - 12 × 30 - 800 = -680`;
`14 × 200 - 12 × 160 - 14 × 30 - 800 = -340`.
[FINAL-15 forecast](https://github.com/yerassyl-clou/SmartCampus/blob/a1b0e7d640c561aac52ede5fe2ce7339b44fa8a3/docs/final-exam/finance/FORECAST.csv) charges USD 800 at M0. Projected cumulative net moves from -30 at M9 to +490 at M10, then +2,040 at M12. The annual
contribution threshold is `(1,920 + 800) / (200 - 30) = 16
department-months`; this is not a calendar month.

## Workload and effort

| Scope | Planned effort | Supported actual effort | Variance / treatment |
|---|---|---|---|
| FINAL-19 — actual performance, finances and contributions: task estimate | 140 active owner minutes, including an 85-minute human-touch subset; 95 agent-only processing minutes; 15-minute rework reserve. These categories are estimates and are not additive measures of human labor. | Unknown | Actual time not captured; variance unknown |
| FINAL-19 — actual performance, finances and contributions: remaining-effort note, 8 Dec | 4–7 owner hours including review/rework; capacity unconfirmed | Unknown | Estimate only; no inference from elapsed time or tool runs |
| Earlier resource-plan draft, 8 Dec | 33 + 30 + 23 + 22 + 6 shared = 114 planned hours | Unknown | Draft, not confirmed as accepted FINAL-15 — business case, backlog, resource plan and risks baseline and not a timesheet |
| SIS 8–9 historical delivery | 8 development story points accepted cumulatively by 4 Nov 12:42 interim checkpoint | Actual human hours unknown | Story points are not labor hours |
| SIS 6–7 historical planning | 13 planned story points; provisional capacity 16 SP | Actual completion/effort not evidenced here | Separate period from SIS 8–9; do not combine SP or treat capacity as delivery |

## Evidence and owner reconciliation

The 14 December coordinator evidence note attributes repository artifacts to
all four owners but explicitly says task records do not certify person-hours,
acceptance or contribution percentages. All owner-level actual human minutes
remain unknown. Shared costs must be counted once at project level; no
individual expense allocation is supported.

See `../contributions/TEAM_CONTRIBUTION.md` for owner-by-owner source and
confirmation state. Do not infer hours from commits, test runtime, AI agent
duration, estimated effort, calendar spans or task status.

## Decision

The evidence supports that a $0 operating cap was intended and that selected
local/disposable work was performed. It does not establish zero billed spend,
complete provider headroom, real pilot use, cash revenue or actual human
hours. Keep paid features and public personal-workspace release on HOLD until
an authorized owner supplies dated billing/usage evidence and the release
operator verifies the quota. Record any recovered late evidence as a dated
appendix rather than rewriting the 18 December cutoff.

## Sources

- `docs/final-exam/management/CONTRIBUTION_AND_COST_EVIDENCE.md`, coordinator
  review dated 14 December 2026; source hash/pointer in published repository.
- `docs/final-exam/finance/ACTUALS.md` at the FINAL-15 historical source pin:
  cash, provider usage, spend and human time unknown.
- `docs/final-exam/finance/RESOURCE_PLAN.md` and `FORECAST.csv` at the
  historical source pin; planning assumptions are not actuals.
- `docs/final-exam/SOURCE_REGISTER.md` SRC-03/04/06/09.
