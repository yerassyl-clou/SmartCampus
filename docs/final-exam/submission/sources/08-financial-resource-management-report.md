# Financial and Resource Management Report

**File 08 · SmartCampus Student Workspace · Owner: Gleb**
**Evidence cutoff:** 18 December 2026, Asia/Almaty
**Status:** Owner-prepared review draft; FINAL-15 acceptance and independent
review are pending.

## Executive summary

The approved V2 plan sets a USD 0 billed-operations cap. This is a spending
control, not evidence that actual project spending was USD 0. Available
provider billing and usage evidence is incomplete; supported actual cash,
quota consumption and human effort remain **unknown**. No variance is
calculated when actual and budget periods or amounts cannot be reconciled.

The historical business model projects USD 2,040 annual net on 28
department-months. This is not realized income. Its monthly allocation is
unavailable, so the historical M10 break-even claim remains unverified. A
16 department-month annual coverage threshold is not a calendar month.

## Historical projection, separate from exam actuals

{{FORECAST}}

Source: SRC-03, historical SIS89/SIS1011 forecast pointer in the
[pinned source register](https://github.com/yerassyl-clou/SmartCampus/blob/825b18c96cdd7645cba590a11bb07b983e5f695a/docs/final-exam/SOURCE_REGISTER.md).
The annual scenario rows and explicit unknown-month rows are byte-identical
to FINAL-15 PR #72's `finance/FORECAST.csv` at
[revision `bdbc380e55a3dbc3e39726ea68e5c1d49121b4f9`](https://github.com/yerassyl-clou/SmartCampus/blob/bdbc380e55a3dbc3e39726ea68e5c1d49121b4f9/docs/final-exam/finance/FORECAST.csv)
(Git blob SHA-1 `6393b965ad223b3c11088ebdfad06446f014d003`). This shared input
does not imply FINAL-15 acceptance. The permissioned source workbook and
monthly schedule were not present in the reviewed repository. M1-M12 remain
unallocated; annual values are recorded once, with one USD 800 startup cost.
No labor rate was provided, so labor is not converted into a fabricated
expense.

## Approved cap, provider actuals and variance

{{ACTUALS}}

Variance convention: supported actual minus approved budget in the same
currency, scope and period. Unknown actual means unknown variance, not zero.
Quota units are shown separately and are never added to dollars.
The [coordinator's dated cost review](https://github.com/yerassyl-clou/SmartCampus/blob/825b18c96cdd7645cba590a11bb07b983e5f695a/docs/final-exam/management/CONTRIBUTION_AND_COST_EVIDENCE.md)
records the scoped provider-query failure and unavailable invoice.

## Planned resources and supported effort

{{EFFORT}}

The 8-SP SIS89 delivery, 13-SP SIS6-7 planning baseline and FINAL V2 task
board are separate scopes. Story points, task estimates, local test duration
and AI processing are not human labor hours. The historic 114-hour draft is
not confirmed as the accepted FINAL-15 plan. All four owners' actual human
minutes remain unconfirmed in this evidence cut.

## Dated performance and scope

{{CHARTS}}

The FINAL chart has dated observations for the filtered 21 FINAL tasks; it
is not a daily burnup. The 17/18 Dec counts are reviewer-attested aggregates:
the permissioned filter/export with each of the 21 task IDs and statuses is
not attached, so those cuts are not independently re-read raw snapshots.
Markers are discrete and are not connected or interpolated. The SIS89 chart
is a different historical 8-SP series; no graph joins those units. All
points, unknowns and cutoff dates are reproducible from
`docs/final-exam/monitoring/BURNUP.csv`; daily source events are in
`DAILY_PERFORMANCE.csv`. The [11 Dec board snapshot](https://github.com/yerassyl-clou/SmartCampus/blob/ff1a6f9244e931282bd78d082758bc3876d87cb6/docs/final-exam/evidence/FINAL-13/board-2026-12-11.json)
and [14 Dec snapshot](https://github.com/yerassyl-clou/SmartCampus/blob/ff1a6f9244e931282bd78d082758bc3876d87cb6/docs/final-exam/evidence/FINAL-13/board-2026-12-14.json)
are the archived exact exports. The [17/18 Dec cutoff aggregates](https://app.clickup.co/t/z8q7hby8e2#comment-1100310000326391)
are reviewer-confirmed; the missing all-21 filtered export remains an open
evidence request recorded in `EV-FINAL-19-02.md`. Historical SIS89 points
are supported by the [pinned sprint review](https://github.com/yerassyl-clou/SmartCampus/blob/96f682c82864184012dab4e3e62f0e0e2e51e89b/docs/SIS89_09_SPRINT_REVIEW.md)
and its separate CSVs.

## Four-owner contribution and actuals

{{CONTRIBUTORS}}

The coordinator's 14 December evidence review says the task records support
technical artifacts but do not certify person-hours, acceptance or
percentages. Danaya's dated addendum also states that owner confirmation and
human time remain pending. No percentage share is assigned. See
`docs/final-exam/contributions/TEAM_CONTRIBUTION.md`.

## Decision, risks and next evidence

Selected local and disposable test evidence supports implementation claims
within those modes. It does not establish hosted release, pilot use, zero
spend, remaining free-tier quota or actual labor. Keep personal workspace,
recruitment and paid usage on HOLD until the release owner verifies
authorization, account-specific quota, billing and privacy controls.

Request the redacted Vercel/Supabase/provider usage and billing evidence for
an explicit period, each owner's dated time confirmation, permissioned
17/18 Dec all-21 board exports with filter/time, and FINAL-15's accepted
forecast revision or scoped coordinator disposition. Record any later
evidence as a dated appendix; do not rewrite this 18 December cutoff.

### Slide-ready summary

**On slide:** “USD 0 is the operating cap, not verified spend. Historical
USD 2,040 is a forecast, not revenue. Actual cash and team hours remain
unknown; the latest FINAL-board aggregates are reviewer-attested, with raw
task-level exports still pending.”

**Speaker notes:** Separate historical 8-SP SIS89 close from the 21-task
V2 board and from the 13-SP SIS6-7 planning baseline. Explain why discrete
FINAL board observations cannot show daily throughput and that later
aggregates are reviewer-attested pending their source export. The $2,040 projection
reconciles once; M10 does not without a monthly schedule. No contribution
shares are assigned without four owner confirmations and a defensible
denominator.

**Visual:** Use the two-panel FINAL board-status / SIS89 accepted-scope chart generated from
`BURNUP.csv`; label FINAL tasks and historical SIS89 story points separately.
Use the finance table with “actual unknown” visible.

**AI disclosure:** AI assistance was used to reconcile repository and
permissioned task evidence, check arithmetic, draft the report and generate
the chart/PDF. Owner time, costs, interpretations and final acceptance
remain subject to human confirmation and independent review.
