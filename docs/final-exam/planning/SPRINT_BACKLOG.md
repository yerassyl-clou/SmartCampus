# FINAL V2 Sprint Backlog

**Owner input:** Gleb · **Evidence cut:** 18 December 2026, Asia/Almaty  
**State:** Historical baseline plus current packaging overlay; estimates are
plans, not actual effort or completion evidence.

## Scope and estimation rules

The approved V2 backlog is 12 user stories with priorities 9 Must / 1 Should /
1 Could / 1 Won't this cycle. See
[`requirements/PRODUCT_BACKLOG.md`](../requirements/PRODUCT_BACKLOG.md) for
the ranked story-level acceptance criteria and planned checks. This file
records the dated task sprint behind that backlog; it does not reinterpret
story points as hours.

Native task estimates below are copied from the approved
[Task Index](https://github.com/yerassyl-clou/SmartCampus/blob/96f682c82864184012dab4e3e62f0e0e2e51e89b/docs/final-exam/TASK_INDEX.md).
The four estimate fields are `owner-active / human-touch subset / rework
reserve / agent-only minutes`. Human touch is part of owner-active time, not
an additional amount; agent-only time is not staff capacity. The 5–8 owner
hours later recorded for FINAL-15 are a separate revised work estimate and
must not be added to the native 145-minute estimate as if both were actuals.

## Historical delivery sprint plan

All dates/times are 2026 Asia/Almaty (UTC+05:00). The dates are the approved
baseline, not proof of completion. Work evidence and acceptance are separate:
check the linked owner task/handoff and exact revision; a planned test ID is
not a test pass.

| Task | Planned window / owner due | Owner | Planned minutes: active / human subset / rework / agent-only | Native predecessor(s) | Evidence / exit gate |
|---|---|---|---:|---|---|
| FINAL-01 · baseline contracts | 25 Nov 09:00–10:00 | Yerassyl | 40 / 25 / 10 / 35 | None | Source register, task index, rubric and scope pin; reviewer acceptance is separate. |
| FINAL-02 · design | 25 Nov 09:00–13:30 | Danaya | 110 / 55 / 15 / 100 | None | UX handoff and approved routes/states; local prototype proof is not hosted release proof. |
| FINAL-03 · schema/ownership | 25 Nov 09:00–26 Nov 10:15 | Gleb | 160 / 70 / 25 / 170 | None | Schema/migrations and ownership evidence; local/disposable mode must be named. |
| FINAL-04 · API/CI contract | 25 Nov 09:00–14:30 | Ratislav | 115 / 55 / 15 / 110 | None | Versioned API examples and offline CI result. |
| FINAL-05 · platform/release authority | 25 Nov 10:30–26 Nov 14:00 | Yerassyl | 125 / 100 / 10 / 40 | FINAL-01 | Verified environment/authorization or explicit HOLD. |
| FINAL-06 · shell/auth/demo | 25 Nov 15:00–26 Nov 15:00 | Danaya | 150 / 65 / 20 / 160 | FINAL-02 | Shell QA, synthetic demo and limitations; no hosted OAuth claim without its own evidence. |
| FINAL-07 · ingestion | 26 Nov 11:30–27 Nov 12:00 | Gleb | 175 / 75 / 20 / 210 | FINAL-03 | Ingestion QA/handoff and mode-labeled local tests; hosted Storage/TUS requires separate gate. |
| FINAL-08 · workspace API | 25 Nov 16:00–27 Nov 10:30 | Ratislav | 180 / 70 / 25 / 190 | FINAL-04 | API/CRUD evidence and exact revision. |
| FINAL-09 · retrieval/quotas/deletion | 27 Nov 13:45–28 Nov 11:30 | Gleb | 165 / 65 / 20 / 175 | FINAL-07 | Scoped retrieval, durable usage controls and deletion evidence. |
| FINAL-10 · course/document/deadline UI | 26 Nov 16:00–28 Nov 09:45 | Danaya | 175 / 75 / 20 / 180 | FINAL-06 | Story-level workflow evidence and exact revision. |
| FINAL-11 · grounded chat/deadlines | 27 Nov 12:30–28 Nov 15:00 | Ratislav | 185 / 75 / 20 / 200 | FINAL-08 | Grounding/deadline evidence; separate hosted and fixture outcomes. |
| FINAL-12 · chat history/admin UI | 28 Nov 11:00–29 Nov 10:15 | Danaya | 150 / 75 / 20 / 155 | FINAL-10 | UI integration, analytics and visual QA with exact input revisions. |
| FINAL-13 · candidate integration | 26 Nov 15:00–29 Nov 13:30 | Yerassyl | 105 / 80 / 10 / 45 | FINAL-05 | Candidate manifest and rollback rehearsal. |
| FINAL-14 · release QA/risks | 28 Nov 16:15–29 Nov 18:00 | Ratislav | 135 / 90 / 20 / 100 | FINAL-11 | Integrated qualification, risk/issue evidence and reviewer disposition. |
| FINAL-15 · business/backlog/resources/risks | 28 Nov 13:00–29 Nov 15:30 | Gleb | 145 / 75 / 15 / 115 | None; FINAL-01/05 informational | This packet; source reconciliation, planning/risk files, PDFs and recipient checks remain review gates. |
| FINAL-16 · pilot UX | 29 Nov 11:30–2 Dec 11:00 | Danaya | 125 / 100 / 10 / 50 | FINAL-12 | Authorized recruitment only; absent authorization means HOLD, not zero-success. |
| FINAL-17 · release mode | 29 Nov 19:30–30 Nov 12:15 | Yerassyl | 70 / 55 / 10 / 25 | FINAL-13/14 | Dated mode decision and exact release evidence, otherwise HOLD. |
| FINAL-18 · metrics | 30 Nov 13:20–2 Dec 10:30 | Yerassyl | 75 / 55 / 10 / 25 | FINAL-17 | Reconciled metrics only after authorized observation; unavailable values stay unknown. |
| FINAL-19 · actuals/performance | 29 Nov 17:00–2 Dec 11:45 | Gleb | 140 / 85 / 15 / 95 | FINAL-15 | Dated actuals and evidence; forecasts, points and agent runtime are not actual effort. |
| FINAL-20 · backup demo | 29 Nov 19:30–1 Dec 13:00 | Ratislav | 130 / 85 / 15 / 75 | FINAL-14 | Offline demo evidence, not public availability or pilot evidence. |
| FINAL-21 · portfolio integration | 2 Dec 12:45–16:30 | Yerassyl | 85 / 70 / 15 / 40 | FINAL-16/18/19/20 | Exact artifact heads, receipts, review and submission evidence. |

These are individual work estimates from the delivery contract; they do not
prove that every task completed, that the owners had matching capacity, or
that a parallel date range represents active work. Historical due dates have
elapsed. The task status/evidence at a later cutoff must be read from dated
owner records and the task board, not projected from this schedule.

## FINAL-15 delivery work package

| Work item | Date/window | Owner | Estimate basis | Evidence / acceptance gate |
|---|---|---|---|---|
| Confirm V2 inputs and source permissions | Historical 28 Nov start; refresh 18 Dec | Gleb; source permission by Yerassyl | Part of native 145 active min; not separately estimated | V2 contract and SRC-03 route identified. Permissioned workbook/extract still not present. |
| Reconcile business case and forecast | Historical owner due 29 Nov 15:30; source-dependent M1-M12 work pending | Gleb | Native 145 active min (75 human-touch subset); later 5–8 owner hours estimate includes review/rework; capacity unconfirmed | Annual base/downside arithmetic verified. Monthly values and cumulative break-even require the original 12-Month Forecast extract or scoped coordinator disposition. |
| Restore and trace all 12 approved stories | 18 Dec owner rework | Gleb; consumer check by Danaya | Included in task estimate; no additional actual recorded | `requirements/USER_STORIES.md` maps 9/1/1/1 and corrected US02/05/07; recipient verification pending. |
| Roadmap, sprint and risk inputs | 18 Dec owner rework | Gleb; risk recipient Ratislav | Included in task estimate; no separate actual | `planning/ROADMAP.md`, this backlog, and `risk/RISK_REGISTER.md`; risk transfer receipt pending. |
| Build and inspect PDFs | 18 Dec owner rework; 19 Dec internal packaging target | Gleb | Native estimate is not a current time log; actual minutes unknown | Editable Markdown → ReportLab build; standalone PDF text, page and external-link inspection required. |
| Individual Teams submission | 20 Dec 2026; official hour not confirmed | Each student independently; coordinator confirms location/cutoff | Not estimated in FINAL-15 native minutes | One submission receipt per student; no submission is claimed until observed. |

## Capacity, dependencies and freeze rules

- Current owner capacity remains unconfirmed. The task estimate, later
  5–8-hour replan and calendar elapsed time are distinct values; actual work
  minutes remain unknown where no time log exists.
- FINAL-15 has no native blocking predecessor; FINAL-01 and FINAL-05 are
  informational inputs. The permissioned SRC-03 extract is a blocking
  evidence gate for monthly allocation and M10 verification, not for
  preparing the rest of the packet.
- Freeze only the exact reviewed revision. Every Must story needs observed
  evidence or explicit blocked/unknown state; source checksums, recipient
  decisions and reviewer decision must be pinned. Missing private inputs
  require a named owner request and scoped disposition, not a synthetic
  replacement.
- Public release and recruitment remain HOLD until the separate authorization
  and privacy/quota gates are verified.

## Sources

- [Approved task dates, ownership and effort estimates](https://github.com/yerassyl-clou/SmartCampus/blob/96f682c82864184012dab4e3e62f0e0e2e51e89b/docs/final-exam/TASK_INDEX.md).
- [Ranked user-story backlog](../requirements/PRODUCT_BACKLOG.md) and
  [canonical story acceptance](../requirements/USER_STORIES.md).
- [FINAL-15 source register](https://github.com/yerassyl-clou/SmartCampus/blob/96f682c82864184012dab4e3e62f0e0e2e51e89b/docs/final-exam/SOURCE_REGISTER.md);
  the private SRC-03 workbook route is a locator, not a verified extract.
- [FINAL-18 release/metrics status](https://github.com/yerassyl-clou/SmartCampus/blob/96f682c82864184012dab4e3e62f0e0e2e51e89b/docs/final-exam/handoffs/FINAL-18.md).
