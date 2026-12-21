# SmartCampus Student Workspace: Business Case

**Document 01 · Owner: Gleb · Evidence cut: 18 December 2026, Asia/Almaty**
**Status: Owner submission · independent review and acceptance pending**

## Executive case

SmartCampus is an academic prototype for students who keep course material,
course questions and deadlines in separate places. Its proposed value is a
single course workspace that answers from a student's own material, shows the
source passage and keeps actionable deadlines beside that course. This is a
product-value hypothesis, not a measured improvement in grades, study time or
retention.

The current project is a bounded academic exercise. The target user is a
student; a future buyer or institutional sponsor is a separate, unvalidated
hypothesis. No real client agreement, paid customer, verified production
deployment, participant result or commercial revenue is evidenced here. The
owner-reported academic prototype launch below is not a production or
user-outcome claim.

**Owner update, 21 December 2026:** the owner reports that the academic
prototype has launched. This update does not verify a hosted production
deployment, personal-workspace access, real student use or a pilot; no
deployment URL, release ID or live usage evidence was supplied for this report.

## User need and representative scenario

Before a submission, a student remembers that an assignment date was mentioned
but not whether the syllabus also required an interview plan. They search a
course PDF, copy a date into a calendar and later lose the paragraph that
explains the requirement. Repeating this across courses creates a risk of
using an outdated date or missing a condition.

In the proposed flow, the student opens one course, asks a question about an
authorized course document, checks the cited page or section, and adds or
confirms a deadline with its source. If the date is only a relative phrase
(for example, "Week 8"), the system must not invent a calendar date. If there
is no supporting passage, it must say that evidence is insufficient.

The scenario explains the need; it is not a user interview or a claim that the
feature has been accepted in a hosted release.

## Proposed solution and alternatives

| Option | What the student does | Potential advantage | Trade-off / limitation |
|---|---|---|---|
| SmartCampus workspace | Keep course files together, ask a bounded question, inspect the cited source and manage sourced deadlines | Fewer context switches; a source can be checked in the same course context | Requires authorized uploads, secure ownership, reliable extraction, quotas and a working provider; incorrect retrieval remains a risk |
| Search a PDF manually | Use the document viewer's search and read surrounding pages | No new service, direct access to the original | Search terms may miss synonyms; dates and requirements still need manual tracking across files |
| Calendar plus manual notes | Read the course material and copy dates and conditions into existing tools | Familiar and independent of SmartCampus availability | Manual transcription can lose provenance or become stale; the calendar does not answer document questions |
| General-purpose chatbot | Ask a question without a course-scoped source workflow | Convenient for broad questions | May answer without the student's source; not a substitute for exact, verifiable course evidence |

SmartCampus is differentiated by the intended combination of course-scoped
retrieval, visible source locators and sourced deadline management, not by
claiming a new foundation model or guaranteed accuracy.

## Evidence, claims and limits

| Evidence / source | What it supports | What it does not support |
|---|---|---|
| Approved V2 product contract, mirrored in [AGENT_PLAYBOOK.md — approved V2 scope and acceptance](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/AGENT_PLAYBOOK.md) (SRC-02) | The target user journey, 12 story definitions, intended acceptance cases and release boundaries | User demand, adoption, time saved, student outcomes or product-market fit |
| FINAL-06 — local UI shell checks on the FINAL-02 — trilingual workspace design, using synthetic content | The shell exercised route, locale, theme and viewport states with authored synthetic content | A production UI, live authentication, real student behavior or hosted availability |
| FINAL-03 — schema/ownership and FINAL-07 — upload/ingestion, local and disposable-database evidence | Specific schema ownership, upload reservation, parsing and quota invariants passed in the documented test modes | Hosted Supabase acceptance, real Storage/TUS transfer, provider access or release authorization |
| FINAL-18 — pilot metrics and live status dated 14 December 2026 | Live analytics and pilot results were unavailable; workspace release authorization had not been granted as of that date | Zero users, a successful pilot or any numeric adoption result |
| Owner update dated 21 December 2026 | The owner reports that the academic prototype has launched | Hosted production availability, real student use, pilot outcomes or commercial revenue |
| Historical finance register SRC-03 and pinned `FORECAST.csv` | The verified historical model’s monthly distribution and annual projection | Actual cash flow, receipts, signed demand or realized profit |

The project should test the value hypothesis with an authorized, privacy-safe
pilot. Useful measures are: answer correctness against a reviewed source,
whether the student opens the cited passage, time to locate a course
requirement, deadline confirmation errors, and repeat use. Record a baseline,
task, sample size, observation window and mode. Separate real eligible
participants from guests, team QA and synthetic fixtures. No such outcome is
claimed in this document.

## Historical financial projection (USD; forecast, not actual)

The historical source states 28 department-months at $200 each, $160 fixed
cost for each of 12 months, $30 variable cost per department-month, and one
$800 startup cost:

| Annual historical scenario | Calculation | Projected USD |
|---|---:|---:|
| Revenue | 28 x $200 | $5,600 |
| Fixed cost | 12 x $160 | ($1,920) |
| Variable cost | 28 x $30 | ($840) |
| Startup cost | One-time | ($800) |
| Net projection | $5,600 - $1,920 - $840 - $800 | **$2,040** |

The original SRC-03 worksheet was checked on 18 December 2026. In the
projection, startup is $800 **before M1**; there is no second startup
charge. The annual summary is a rollup, not another cash-flow entry.

| Period | Department-months | Cumulative net (USD) | Period | Department-months | Cumulative net (USD) |
|---|---:|---:|---|---:|---:|
| Pre-M1 | 0 | ($800) | M7 | 2 | ($900) |
| M1 | 0 | ($960) | M8 | 3 | ($550) |
| M2 | 0 | ($1,120) | M9 | 4 | ($30) |
| M3 | 0 | ($1,280) | M10 | 4 | $490 |
| M4 | 1 | ($1,270) | M11 | 5 | $1,180 |
| M5 | 1 | ($1,260) | M12 | 6 | $2,040 |
| M6 | 2 | ($1,080) | | | |

**Projected break-even: M10.** Cumulative net moves from -$30 in M9 to
+$490 in M10, the first nonnegative month in the historical model. The
separate annual volume threshold is ($1,920 + $800) / ($200 - $30) = 16
department-months; it is not a date. Neither result is realized profit.

| Downside case | Annual calculation | Projected net |
|---|---:|---:|
| Half-demand, rounded down separately each month; 12 units total | 12 x $200 - $1,920 - 12 x $30 - $800 | **($680)** |
| Exactly 14 department-months in the year | 14 x $200 - $1,920 - 14 x $30 - $800 | **($340)** |

The two downside rows are distinct projections. Halving each projected
month and rounding down yields 12 units, not simply 28 / 2 = 14.

## Current exam prototype: strict $0 budget is not zero actual spend

The academic V2 plan sets a **$0 billed-operations budget** for the bounded
exam window. It does not establish that the account was billed $0. No billing
receipt, live account quota snapshot or verified spend ledger was present in
the inspected sources. Actual billed spend is therefore **unknown**, not
zero. Unpaid human effort is also unknown and must not be valued at zero.

The approved V2 contract gives planning scenarios, not measurements:

| Planned cohort | Estimated demand from contract | Conservative admission / stop behavior | Current observed usage and remaining headroom |
|---|---|---|---|
| 10 | 40 documents / 80 MB originals; 60 AI requests including demo/ops; 60.8 MB estimated database demand | Up to 40 ingestion attempts/day; shared AI reservation and provider headers govern | Unknown; no authorized live snapshot |
| 20 | 80 documents / 160 MB; 100 AI requests; 71.6 MB estimated database demand | Spread ingestion across at least two daily caps; reserve only admitted AI calls | Unknown; no authorized live snapshot |
| 30 | 120 documents / 240 MB; 140 AI requests desired, application ceiling 110; 82.4 MB estimated database demand | At most 110 admitted AI requests/day; at most 40 ingests/day; defer work at quota | Unknown; no authorized live snapshot |
| 100 stress | 400 documents / 800 MB desired; 420 AI requests; 158 MB estimated database demand before caps | Global stored-byte cap 700 MB, AI admission ceiling 110/day and 40 ingests/day; stop or defer at guard | Unknown; no authorized live snapshot |

These values are scenario estimates from the approved V2 planning contract,
not observed students or remaining provider capacity. Published provider
limits are not proof of this project's account entitlements. Before a live
workspace opens, the operator must verify current account limits and billing,
measure use, retain a reserve, stop new work before a hard quota, and keep a
clearly labeled synthetic replay fallback available. A $0 budget cap must not
be presented as a verified zero-dollar invoice.

## Decision and next proof

authorization is unavailable, use only the permitted local/synthetic mode
The owner reports that the academic prototype launched on 21 December 2026.
The deployment mode is not independently verified in the reviewed evidence;
the launch report does not establish a hosted production release, real-user
pilot, paid service or commercial commitment. Before enabling personal
workspace access, recruitment or paid usage, verify coordinator
authorization and the applicable privacy, security, provider, quota and
release checks. If authorization is unavailable, describe the available
local/synthetic mode and its limits accurately.

To validate the business case commercially, test demand and pricing rather
than treating the historical forecast as a sales result. Before claiming
user value, obtain an approved pilot and real observations with a
privacy-safe denominator.

## Slide-ready summary

**Slide title:** One course context for source-backed answers and deadlines.

**On-slide claim:** The owner reports that the SmartCampus academic prototype
launched on 21 December 2026 to bring course files, source-backed answers and
sourced deadlines together. Value and demand remain hypotheses; hosted
production use, pilot outcomes and commercial revenue are not evidenced.

**Speaker notes:** Compare the workflow with manual PDF search and calendar
entry. The prototype's differentiator is the intended source trail, not
guaranteed answer quality. The $2,040 figure is a historical annual forecast,
not team income. Historical projected break-even is M10, where cumulative
net first reaches +$490 after -$30 in M9. The exam prototype's $0 is a cap;
actual billing is unknown.

**AI disclosure:** Prepared with AI assistance for research synthesis,
drafting, arithmetic checks and document formatting. Controlled source verification is recorded separately; independent reviewer
acceptance is pending.

## Source notes

- **SRC-02 — approved V2 product and resource contract:** [AGENT_PLAYBOOK.md — approved V2 product/resource contract](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/AGENT_PLAYBOOK.md).
- **SRC-03 — historical forecast:** [SOURCE_REGISTER.md — source register and evidence route](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/SOURCE_REGISTER.md) and [FORECAST.csv — normalized annual scenarios](https://github.com/yerassyl-clou/SmartCampus/blob/feature/FINAL-15-deliver-docs/docs/final-exam/finance/FORECAST.csv). Controlled original verified on 18 December 2026: `12-Month Forecast`, rows 3, 7, 9-13 and 17-18. B17 is pre-M1 startup; K18 and L18 are the M9/M10 crossing. The permissioned original is not distributed. The repository finance packet records the workbook hash and normalized projections.
- **FINAL-02 — trilingual workspace design:** [task record](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/tasks/FINAL-02.md), [UX handoff](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/design/UX_HANDOFF.md) and [design evidence index](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/evidence/FINAL-02/captures.json).
- **FINAL-03 — schema/ownership:** [task record](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/tasks/FINAL-03.md) and [schema QA report](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/quality/SCHEMA_QA.md).
- **FINAL-06 — local UI shell checks:** [task record](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/tasks/FINAL-06.md) and [UI shell QA report](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/quality/UX_SHELL_QA.md).
- **FINAL-07 — bounded upload and document ingestion:** [task record](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/tasks/FINAL-07.md) and [ingestion QA report](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/quality/INGESTION_QA.md).
- **FINAL-13 — isolated cloud candidate and rollback (task-board source):** [official ClickUp task](https://app.clickup.com/t/z8q7hby8dw) and [current repository Task Index](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/TASK_INDEX.md). The 11 and 14 December snapshot JSON files cited in the earlier evidence cut are not present on the current repository branch.
- **FINAL-18 — pilot metrics and live status:** [task record](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/tasks/FINAL-18.md) and [handoff](https://github.com/yerassyl-clou/SmartCampus/blob/main/docs/final-exam/handoffs/FINAL-18.md), dated 14 December 2026; live analytics unavailable and workspace release authorization had not been granted as of that date.
