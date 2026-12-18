# FINAL-13 · Integrate an isolated candidate and rehearse rollback

## 18 December 2026 · In Progress · Yerassyl Babayev

[Current manifest, producer SHAs and T01–T16](../product/STAGING_MANIFEST.md) · [Draft #62](https://github.com/yerassyl-clou/SmartCampus/pull/62) · [File 04](../submission/04-sprint-backlog-and-task-board.pdf) · [Editable source](../submission/04-sprint-backlog-and-task-board.json)

**Pass** — local 5b96728 to 80816c6 switch, health 200, disabled session 404 and byte-identical file recovery. **Fail** — temporary path comparison during setup, corrected before probing. **Not run** — hosted T01–T16 and live board verification. FINAL-05 and FINAL-12 remain mandatory. Keep FINAL-14 pending and FINAL-17 on hold. No self-approval.

File 04 retains the 14 December readback, 8 December estimates and 11 December offline image. The ClickUp task and board were inaccessible in this session. Yerassyl must verify the live capture and examiner access. All four owners must refresh estimates. Rebuild from the repository root with `python3 docs/final-exam/management/render_task_board.py docs/final-exam/submission/04-sprint-backlog-and-task-board.json`.

**Slide text** — The local rollback preserved the synthetic file and returned expected health and session responses on both revisions. Hosted qualification remains open.

**Speaker notes** — Show the 10,000,000-byte checksum comparison. Explain that the file stayed on disk. Google login, direct delivery and consent evidence came from separate checks. No integrated SmartCampus download was observed.

**AI disclosure** — Codex compared GitHub revisions, prepared and ran the local drill, drafted the handoff and rendered File 04 from archived records. Human time and independent review are unconfirmed.

## Earlier checkpoints

[ClickUp task](https://app.clickup.com/t/z8q7hby8dw) · Yerassyl Babayev · Preliminary work, 8 December 2026, Asia/Almaty. The reviewed baseline is `6c328b24f77e54f4e4efc0d520d1ce973510ac78`. The task PR identifies the exact preparation revision.

Composed and tested the pinned UI and API, recorded deployment and rollback inputs, and prepared the preliminary English sprint-board PDF.

142 backend tests, 94 Chromium tests and a frontend production build passed on the combined source. The initial sprint board PDF used the reviewer’s 8 December after-replan readback. It covered all 21 FINAL tasks, six reopened historical checks, deadlines and remaining owner-hour estimates.

Accepted schema and adapters, authorized identities, hosted recovery, current board evidence and independent FINAL-14 qualification remain open. [Operator packet](../product/STAGING_MANIFEST.md) · [Handoff](../handoffs/FINAL-13.md).

**11 December 2026 · Current checkpoint.** Qualified the new protected synthetic rewrite in ordinary signed-in Chrome and recorded its immutable frontend and reused backend with a rollback target. Both existing offline session checks passed. The refreshed [sprint board PDF](../submission/04-sprint-backlog-and-task-board.pdf) covers the dated 97-task readback and five verified workflow transitions, with the 8 December estimates and the recorded decisions. Page 3 contains the authenticated [board capture](../evidence/FINAL-13/clickup-board-2026-12-11.png). Chrome displayed Offline mode and the visible counts matched the independently verified readback. The instructor’s board access and service-backed acceptance of FINAL-05 and FINAL-12 remain pending.

**Exam slide note.** Composed and tested the pinned UI and API, recorded deployment and rollback inputs, and prepared the preliminary English sprint-board PDF. Show the evidence classification alongside the result. Human time and independent confirmation are pending.

**14 December 2026 · Local integration and board refresh.** The [local composition](../product/STAGING_MANIFEST.md#14-december-2026--local-composition-with-final-12) adds the chat and admin interface to fixture qualification. No new service deployment took place. The [editable readback](../evidence/FINAL-13/board-2026-12-14.json) covers the 21 final sprint tasks at 13:46 Almaty. The connector returned three Done, fourteen In Progress, four To Do and none in Review. The [three-page PDF](../submission/04-sprint-backlog-and-task-board.pdf) separates current deadlines and owners from 8 December planning ranges and the 11 December offline image. Browser access failed before a new screenshot could be obtained. Refresh the capture and owner estimates on 18 December and verify access with an authorized viewer.

**14 December 2026 · Combined local service routes.** The new FINAL-10 and FINAL-12 heads, their composition patch and the pinned FINAL-14 backend reproduce tree `3451bed7c5aae70a2487f5eaa05d99090957fdc7`. The build, 25 service tests and 34 scoped Chromium cases passed. The normal routes also passed at 375 and 1440 px against the loopback fixture, including document source, exact-date confirmation, chat reload after restart, idempotent retry and owner/admin denial. Independent fixture review and hosted acceptance remain pending. [Staging manifest](../product/STAGING_MANIFEST.md#14-december-2026--combined-local-service-route-checks) · [FINAL-14 handoff](../handoffs/FINAL-13.md)

**14 December 2026 · Independent review correction.** The updated normal composition passed 25 service and 40 scoped Chromium cases. Its consent check still reproduced the premature protected request. The isolated producer notice proposal passed initial choice and same-version restart using real loopback traffic. Genuine notice rollover remained ineffective in the backend, and exact source navigation returned two wrong sections at both widths. F13-CONSENT-01 and F14-STAGE-01 remain In Progress pending an accepted shared consent contract, versioned backend persistence and the owner-scoped exact source fix. [Regression results and producer handoff](../handoffs/FINAL-13.md#14-december--f13-consent-01-f11-source-01-and-the-next-final-14-candidate)
