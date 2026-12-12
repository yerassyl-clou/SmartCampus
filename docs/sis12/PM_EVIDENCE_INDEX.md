# SIS12 PM Evidence Index

Prepared 17 November 2026 (Asia/Almaty). Scope: [SIS12-02](https://app.clickup.com/t/z8q7hbw36q) and [SIS12-09](https://app.clickup.com/t/z8q7hbw386). This index records the evidence used for the PM deliverables, not completion of the whole SIS12 submission.

## Verified source register

| Source / action | Result | Boundary |
|---|---|---|
| GitHub plugin identity | `yerassyl-clou`, user ID `145484861`, primary connection `link_6ace8aae52a88191bff7ad46b9fe168c` | Verified with `get_user_login` before remote writes. |
| ClickUp plugin identity | `Babayev Yerassyl`, ID `308552668`, primary connection `link_6aea2e59ad0c819191e3ace260fd3560` | Verified with `clickup_get_user`; timezone Asia/Almaty. No alternate account used. |
| GitHub latest-main read | [`3e1807417c497330b24ea6b22c6eec9b3ce16589`](https://github.com/yerassyl-clou/SmartCampus/commit/3e1807417c497330b24ea6b22c6eec9b3ce16589) matched local HEAD before work | PM branch starts from this verified baseline. Existing unrelated working changes were preserved. |
| ClickUp filtered task read | 58 records; `has_more=false`; selected all 20 SIS10–11 and nine SIS12 records | Current assignees, status, closure and due fields; no independent historical assignee activity export. |
| ClickUp bulk `task.get_many` | All 29 requested records found; original estimates obtained from `data.time_mgmt.time_estimate` in milliseconds | The monolith schema nests time fields. Top-level null projections were not interpreted as absent estimates. Assignment uses `users[type=assigned]`, not creator/owner/watchers. |
| Current raw effort field | `data.time_mgmt.time_spent=null` in all 29 records | Earlier brief/policy reported normalized `time_spent=0` in the 20 historical details. Both observations show no positive tracked value in these fields; neither establishes actual human effort or absence of other logs. Prior time-entry API access was denied; it was not retried here. |
| [SIS12-09 policy](https://app.clickup.com/t/z8q7hbw386) | Comment `1100310000188264`, authored by verified primary Yerassyl, dated 17 Nov 2026 11:09:20 Asia/Almaty | Independently read in this session. Publication is implemented; adoption remains unverified. |
| Capacity provenance | Live [SIS12-02](https://app.clickup.com/t/z8q7hbw36q) description explicitly prescribes 8 h/member across 4–17 Nov, based on earlier 4 h/week | Original earlier availability commitment not located. Use as a capacity assumption, never verified hours available. |
| Historical acceptance | [Final acceptance report](https://github.com/yerassyl-clou/SmartCampus/blob/3e1807417c497330b24ea6b22c6eec9b3ce16589/docs/sis1011/FINAL_ACCEPTANCE_REPORT.md), [PR #22](https://github.com/yerassyl-clou/SmartCampus/pull/22), [PR #25](https://github.com/yerassyl-clou/SmartCampus/pull/25) | 126 backend, 70 browser and nine live tests recorded 10 Nov; no new application test run for these documentation changes. |
| Earlier redistribution | [SIS12-06](https://app.clickup.com/t/z8q7hbw37w) comment `1100310000188262`; [SIS12-07](https://app.clickup.com/t/z8q7hbw37x) comment `1100310000188263` | Transition evidence supplied in the brief and independently documented by Danaya in PR #26. Current assignments independently verified here. Those comment endpoints were not reread in this run. |
| Latest SIS12-01 transfer | [SIS12-01](https://app.clickup.com/t/z8q7hbw321): current assignee Danaya, estimate 60 min | Current state verified; prior owner/date supplied in brief. No independent activity-history export available. |

## Danaya review and integration

[PR #26](https://github.com/yerassyl-clou/SmartCampus/pull/26) was reviewed as `yerassyl-clou`: both commits resolve to author `aliyevadanaya`, and only `RESOURCE_INVENTORY.md` and `BOARD_BEFORE_AFTER_EVIDENCE.md` change. The review checked both file patches, task IDs, arithmetic, ownership separation and stated evidence limits. The documents explicitly describe a pre-publication To do snapshot; the PM's newer read shows her two tasks in Review. No Danaya task status or assignment was changed here.

Approval review ID: `5941070057`. PR #26 was merged through the GitHub plugin with expected head `699055579bccea13a5a9957cb479eca1262a39de`, producing [`736e30c020ac38ff3910bebc3fa9cedfd73a4dcc`](https://github.com/yerassyl-clou/SmartCampus/commit/736e30c020ac38ff3910bebc3fa9cedfd73a4dcc). This accepts her scoped documents; it does not prove actual human time, complete teammates' deliverables or close ClickUp tasks.

## PM artifacts and validation boundary

- [Workload matrix](WORKLOAD_MATRIX.md): 20 historical estimates, four named members and a separate current allocation.
- [Resource limits follow-up](RESOURCE_LIMITS_FOLLOWUP.md): planned-versus-actual boundaries, deviations and owner confirmations.
- [Time tracking protocol](TIME_TRACKING_PROTOCOL.md): usable start/finish log and variance procedure.
- [Resource optimization plan](RESOURCE_OPTIMIZATION_PLAN.md): PM controls, evidence, KPIs and dated next review.

Two requested GPT-6 Luna medium subagents drafted the workload and process documents locally. The coordinator independently recalculated source estimates and reviewed the final files. Remote publication and board changes are performed only by the coordinator through verified plugins. No measured human effort is available for this AI-assisted session, so no time entry is created from elapsed agent runtime. The full PDF, presentation, teammates' audits and final submission package are outside this run.


## Dated baseline control review — 17 November 2026

This review was performed during preparation of the PM documents. Original estimates were checked for all 29 selected records. Historical planned totals are 485/410/410/335 minutes (Yerassyl/Danaya/Gleb/Ratislav), 1,640 minutes overall; assumed team capacity is 1,920 minutes, giving 85.4167% planned utilization. Current individually assigned totals are 150/150/190/175 minutes (Yerassyl/Danaya/Ratislav/Gleb), 665 minutes overall; shared effort adds 120 once, giving 785. All nine SIS12 records have a positive estimate (9/9 setup coverage). Historical positive tracked-field coverage is 0/20; measured actual effort and pilot adoption remain unknown, and no actual-minus-planned value can be calculated.

Exceptions: human availability unconfirmed (all four owners to confirm); current actual human effort unmeasured; original capacity commitment and SIS12-01 transfer history unavailable; provider/billing limits await their assigned owners. Initial review did not find a substantiated actual overrun or financial overspend; it cannot rule either out. Next documented checkpoints are 17 Nov at 23:00 and 24 Nov at 18:00 Asia/Almaty, as planned control points rather than meetings already held or calendar events created here.


Validation performed on 17 November: all nine Markdown tables across the five PM files have consistent column counts; all relative document links resolve locally; every one of the 20 historical source task URLs appears in the workload table; independent integer-minute sums match 1,640 historical and 785 current project minutes. Historical lifecycle timestamps were converted to Asia/Almaty and distinguish 9 November creation, 10 November formal start/closure/deadline, and unverified labor dates. All nine current tasks were created and due 17 November. Application tests were not rerun because this change contains only scoped Markdown documents.

## Historical evidence follow-up — 8 December 2026

The 17 November decisions still govern the accepted work from [PR #27](https://github.com/yerassyl-clou/SmartCampus/pull/27), merged as [`926ef532`](https://github.com/yerassyl-clou/SmartCampus/commit/926ef53230a5a35c415b7219d811480747e2ebba). The PM [accepted the workload documents](https://app.clickup.com/t/z8q7hbw36q#comment-1100310000189462) and [accepted the logging policy](https://app.clickup.com/t/z8q7hbw386#comment-1100310000189463), with separate conditions on actual effort and the pilot checkpoint. This follow-up records what is visible on 8 December. The planned 24 November checkpoint still has no dated completion evidence.

Reviewed all nine SIS12 task comment histories and the local SIS12 package, report draft and evidence register. A ClickUp time-entry query for the four named participants covering 4 November 00:00 through 24 November 00:00 Almaty returned `You have no access`. Closure timestamps establish the following board coverage for the planned pilot window, 17 November 00:00 through 24 November 00:00 Almaty, end exclusive.

| Measure | Observation | Evidence boundary |
|---|---|---|
| Estimate setup | 9/9 positive baseline task estimates | 17 November baseline. The three December follow-up estimates describe different work. |
| Tasks recorded as closed during the window | 6/9 planned SIS12 tasks | [01](https://app.clickup.com/t/z8q7hbw321), [05](https://app.clickup.com/t/z8q7hbw376), [06](https://app.clickup.com/t/z8q7hbw37w) and [07](https://app.clickup.com/t/z8q7hbw37x) closed 17 November. [03](https://app.clickup.com/t/z8q7hbw36w) and [04](https://app.clickup.com/t/z8q7hbw371) closed 18 November. The other three current records have no closure timestamp. |
| Completion comments with human minutes and a documented basis | 0/6 among the observed closures | Manual comment coverage only. The time-entry query did not yield data. Actual end-record coverage across all sources remains unknown. |
| Measured-log adoption among actual pilot starts | Unknown eligible starts and unknown tracker numerator | Planned start dates, comments announcing PR review, and closure timestamps provide no human start measurement. |
| Historical actuals, variability and capacity | Unknown for all four members | A report draft assigns each completed task its original estimate. That completion proxy preserves 1,640 planned minutes and supplies no independent labor estimate. No comparable duration variance, verified utilization or ranked deviation is available. |

For FINAL-19, use 1,640 historical and 785 SIS12 **planned** minutes from the accepted matrix. The 480 minutes per person is historical assumed capacity. Preserve actual human minutes, variances, adoption and verified spend as unknown. The Groq inventory and the report draft provide no primary account usage or spending record. The dated exceptions for PM review are missing start/end coverage, restricted access to time entries, unconfirmed capacity and unverified provider actuals. A later owner-supplied time estimate needs a dated basis such as contemporaneous session notes before it can be considered under the original PM decision.

### SIS12-08 presentation provenance

The local `SmartCampus_SIS12_FINAL (1).pptx` is the candidate for review. Its SHA-256 is `ba4f5b1facb6916e4be0e02271bd2012c2f93890e83a3a9da52cac1f74a732ff`. It has 10 editable slides, 10 slide notes, native slide timing elements and Morph on slides 2–10. The notes assign all four presenters and total 6 minutes 45 seconds of planned speaking time. The slides leave human actuals and Groq actuals unverified, in line with the sources above.

The newer `SmartCampus_SIS12.pptx` copy (`e0549b53224faf206dff12da558d6e5519700bfbcad4bc3cf5c0bafc37f56628`) conflicts with its own notes. Slide 5 uses unsupported actuals of 180/150/165/180 minutes and shows +20 minutes. The figures sum to 675 minutes, or +10 against the displayed plan of 665. Slide 9 shows unsupported zeroes for Groq account usage and spending. The archived `SIS12_Deliverables/07_Team_Presentation` deck (`888fe85c2942a80542d761a136ffcde7465e7f5a761b343b1fa0a48fc08f17a7`) matches the preliminary folder copy byte for byte and retains a pending handoff. The [SIS12-08 task](https://app.clickup.com/t/z8q7hbw37y) and the inspected local records supplied no submitted-file receipt, dated four-person timed rehearsal or verified human effort.

## Findings follow-up · 11 December 2026 (Asia/Almaty)

The three task details exposed no attachments, Git links or linked tasks. The authorized workspace time-entry query covering the historical and pilot periods returned `You have no access`. The visible scalar time-spent value provides no entry-level evidence. The original work logs and meeting or submission records were unavailable in the readable archive.

| Finding | Evidence and correction recorded | Remaining historical evidence |
| --- | --- | --- |
| [H12-WORKLOAD-01](https://app.clickup.com/t/z8q7hbw36q#comment-1100310000270313) | Retain the accepted matrix and 1,640 historical / 785 SIS12 planned minutes. No comparable dated start/stop records or manually logged minutes were accessible. | Actual human minutes, verified capacity and actual-minus-plan variance remain unknown. |
| [H12-CHECKPOINT-01](https://app.clickup.com/t/z8q7hbw386#comment-1100310000270311) | Retain the published policy, 9/9 positive estimate setup, six observed closures and 0/6 complete manual logs in their completion comments. | The 24 November checkpoint record, attendees, decision and 17–23 November time entries are missing. Overall end-record coverage, adoption and variance remain unknown. |
| [H12-DEFENSE-01](https://app.clickup.com/t/z8q7hbw37y#comment-1100310000270310) | The local candidate matched the recorded SHA-256. Its ten slides, four planned speaking roles and 6:45 planned run remain the evidence available for review. | The submitted revision and receipt, dated four-person attendance, observed duration and human-effort records remain unverified. |

### PM decisions · 11 December 2026, Asia/Almaty

Yerassyl Babayev explicitly approved the following limited evidence for independent review. Each historical gap above remains open in the evidence record.

- **H12-WORKLOAD-01.** Accept the workload matrix and the two planned-effort totals.
- **H12-CHECKPOINT-01.** Accept the logging policy, estimate setup and the measured manual-comment coverage.
- **H12-DEFENSE-01.** Accept the checksum-pinned ten-slide candidate and planned 6:45 run with four speaking roles.
