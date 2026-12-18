# Task board evidence

[SmartCampus native list](https://app.clickup.com/1100310000007240/v/l/z8q7hb2y28-378) · workspace 1100310000007240 · list 1100310000045293.

EV-FINAL-01-01. Authenticated ClickUp connector `filter_tasks` (tag `final-exam`, closed included) and `get_task` with dependency detail; native FINAL-01 update read back at 2026-11-26T18:28:20+05:00. Expected 21 task IDs and 20 published native dependencies. Observed 21 tagged tasks and 20 directed edges; start/due, primary assignment, priority, estimate and native predecessors match the published tables. FINAL-21 lists all other owners as co-assignees per its task contract. Mode: management, real authenticated records. Classification: restricted original board; this evidence lists stable IDs and project roles only. Device: connector, viewport not applicable. Revision: task settings read at execution; see native links and [snapshot](../evidence/FINAL-01/board.json) for the countable proof. Board snapshot SHA-256: `751c45ccff73acfa93233d8e140c32aa871fb07d565f4f21f947d25cb173f20f`. The browser was signed in as a different user, so visual capture under Yerassyl and team/instructor access remain open.

## Historical project activity

- EV-FINAL-01-02. Authenticated ClickUp `get_task_comments` returned the accepted after process pilot comment posted 2026-11-24T17:29:59+05:00. Expected comment exists; observed the dated native ID and content. Real historical SIS13, one task; restricted source. Device: connector, no viewport. [Native comment](https://app.clickup.com/t/z8q7hbx7w3#comment-1100310000222417). Source comment text SHA-256 (UTF-8): `44226e6b1aead414f563bf0200e91ad1cd91575dff81ea904208a8f558eb69b8`.
- EV-FINAL-01-03. Authenticated ClickUp `get_task_comments` returned the baseline process pilot comment posted 2026-11-23T08:44:42+05:00. Expected comment exists; observed the dated native ID and content. Real historical SIS13, one task; restricted source. Device: connector, no viewport. [Native comment](https://app.clickup.com/t/z8q7hbx7w3#comment-1100310000219176). Source comment text SHA-256 (UTF-8): `8f7eb83efa9d9a45370086c58526fcfe7d0badea0f43c8f87965ae745d59fafb`.
- The [pinned SIS13 process evidence](https://github.com/yerassyl-clou/SmartCampus/blob/34275e2a8ffcc0378efb74e5f20200334a1e421c/docs/SIS13/evidence/process/README.md) anchors the two events. Use the original comments where the reviewer has access.

## SIS13 residual at this read

All 18 tasks tagged `sis13` are marked Done. The open PR and evidence gaps below still need owner confirmation. No historical task edits were made.

| Owner | Residual or evidence gap | Confirmed remaining effort |
| --- | --- | --- |
| Yerassyl | Review [presentation PR #49](https://github.com/yerassyl-clou/SmartCampus/pull/49); verify rehearsal and attendance with the team. Local deck has uncommitted edits in the historical worktree. | Unknown |
| Danaya | Confirm individual ratings provenance and publication consent before reuse if applicable. | Unknown |
| Gleb | Existing process pilot is one task. [PR #43](https://github.com/yerassyl-clou/SmartCampus/pull/43) remains open and includes work from both phases. | Unknown |
| Ratislav | No open SIS13 technical board task observed. Confirm any remaining rehearsal or disclosure work. | Unknown |

## Coordinator disposition

On 26 November 2026 the coordinator accepted the dated 21-task, 20-edge connector snapshot for internal documentation acceptance. The fresh check verified 19 tasks and 18 incoming edges without planned-field discrepancies. The connector daily limit prevented fresh detailed reads of FINAL-07 and FINAL-13. Capture an authenticated Final Exam board image and verify eligible viewer access during portfolio preparation.

## File 04 capture plan for 18 December 2026

1. Sign in as Yerassyl, open the [native board](https://app.clickup.com/1100310000007240/v/b/z8q7hb2y28-418) and filter to `final-exam` including closed tasks. Confirm a live refresh, workspace, filter and visible columns. If offline or signed in as someone else, record the gap and leave File 04 unchanged.
2. Capture the native view without unrelated personal details. Save the restricted original as `clickup-board-2026-12-18.png` beside a new `board-2026-12-18.json` in a private review directory. Record Almaty timestamp, viewport, filter, visible subset and image SHA-256. Preserve the 11 December offline image and 14 December readback under their original dates.
3. Use the [14 December schema](../evidence/FINAL-13/board-2026-12-14.json) for a fresh connector read. Match FINAL-01 through FINAL-21 exactly once by native task ID, reconcile totals and columns, refresh owners, dates, estimates and decisions, and flag unconfirmed hours. Set screenshot.file and screenshot.caption only for the verified image. Check the renderer for date-specific text before exporting a separate proof.
4. From this directory run `python3 render_task_board.py "$PRIVATE/board-2026-12-18.json" --output "$PRIVATE/04-review.pdf"`. Inspect every page and test the board and proof links with an instructor-equivalent viewer. Log viewer role, timestamp and outcome separately. An operator capture alone cannot establish examiner access.
