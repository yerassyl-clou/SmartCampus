# FINAL-10 | Course, document and deadline workflows

Owner: Danaya Aliyeva. Reviewer: Yerassyl Babayev. [ClickUp task](https://app.clickup.com/t/z8q7hby8dt). Branch `codex/final-10-course-deadline-ui`. Implementation `98d83b268c5d1c3b50a41cb36cfe79388073e156`.

## Implementation and verification

The authorized local QA workspace extends the accepted shell with course cards and scoped detail, a localized syllabus picker and resumable fixture transfer, source drawer, and manual and suggested deadline actions. Course, document and deadline deletions require confirmation. Deadlines use calendar dates in Asia/Almaty and display manual or confirmed extraction provenance. Relative dates stay unconfirmed. Producer integration status and the direct-upload smoke procedure are recorded in [COURSE_UI_QA](../quality/COURSE_UI_QA.md).

Install and build passed, targeted Chromium passed 9/9, and the full frontend suite passed 94/94. Tested frontend tree `409849a2e5716a84dbbc59c77f2dc43adc667a16`. [Install and build](../evidence/FINAL-10/build.log), [targeted Chromium run](../evidence/FINAL-10/targeted.log), [full frontend run](../evidence/FINAL-10/full.log), [annotated screenshot manifest](../evidence/FINAL-10/captures.json).

## English slides and speaking notes

| Slide | Summary | Speaking notes |
| --- | --- | --- |
| 6 | Course setup, visible document state and one deadline list keep student work scoped. | Open the synthetic course and show the source and deadline panels. |
| 11 | The source drawer, form focus and provenance remain available in the mobile layout. | Show the RU dark source drawer, then switch to KK. Explain that the source quotation stays in its original language. |
| 12 | Resume a synthetic 10 MB transfer and confirm a dated suggestion before it appears in the active list. | Show the interrupted state and saved offset. Open the suggestion, review the date and source, and confirm. Point out the disabled action for Week 8. State that TUS and ingestion are simulated. |

## Independent reviewer checklist

- Match the PR frontier and tested frontend tree, then rerun the build, targeted specs and existing suite.
- Verify local session eligibility, course scope, production hold and synthetic-over-legacy isolation.
- Review file limits, byte-progress and retry states, confirmation and focus at desktop/mobile widths, date-only rules, provenance and the synthetic data classification.
- Record any required fixes against the current head. Record direct TUS smoke as held until FINAL-07/08, infrastructure and the designated QA account are authorized.

Codex assisted with implementation, translations, tests, evidence and drafting. Browser proof was generated against the running Vite app. Human hands-on minutes and independent acceptance are pending owner/reviewer entry.

## 11 December verification

The accepted main baseline is `6c328b24f77e54f4e4efc0d520d1ce973510ac78`. The tested FINAL-10 frontend revision is `8b226658f1470b53ce75b96f2327a37b5ff28449`. This checkpoint retains the historical fixture results and adds local verification against FINAL-12 `f296b23a481762a6561826a494a7062fd8e334db`.

- The production build and 22 service tests passed. The published Chromium regression passed for relative, explicit same-origin and separate API origins, verifying the synthetic deployment cookie, app bearer and unauthenticated 401 at the HTTP boundary.
- Chromium restored the same 10,000,000-byte readable PDF after resuming at byte 6,291,456 at both 375 and 1440 CSS px. SHA-256 `29a563b3a13644f630624e29501dc24f27b5eb9b0a0146cc99a846306c2dd519`. The byte-limit suite rejected 10,000,001 bytes before Storage IO.
- Nine document/provenance exchanges matched the pinned [FINAL-04 catalog](https://github.com/yerassyl-clou/SmartCampus/pull/55). Normal Vite session verification passed against local synthetic FastAPI. The normal course screen displayed the integration hold. The separately tested service component awaits the accepted producer.
- [Yerassyl verified F10-PREVIEW-01 on 11 December](https://github.com/yerassyl-clou/SmartCampus/pull/54#issuecomment-7614109494) on integrated source `686055f27b0b4878506396199f2a56be7ffb57ae`. Authenticated Chrome received relative health 200 ok, readiness 200 demo_only and session 401 session_required without an application bearer. Signed-out Chromium reached Vercel Authentication. All 74 deployment source digests matched.

F10-ADAPTER-01 still needs the accepted hosted schema, private Storage and parser, fresh sign-in persistence, and real-source and date-provenance verification. Use historical fixture visuals with an explicit synthetic label. Human effort and independent acceptance remain unrecorded.

## 14 December implementation

[Normal-route QA and release limits](../quality/COURSE_SERVICE_QA.md#14-december--normal-application-routes). The loopback service adapter now drives courses, deadlines, document excerpts and date decisions in the application. The opt-in is restricted to the development fixture. Private hosted access, upload, deduplication and Storage cleanup remain gated. The Kazakh date label now uses the month name even when the browser lacks Kazakh locale data.

## 14 December scoped re-review · F10-VALIDATION-01

Reproduced on effc821de1f6c1e93f137c3a8fed2cb62cd33dd3 with the three new normal-route tests in frontend/tests/v2-courses.spec.js. Both corrected forms remained blocked and the lost-response case passed. A status-less local invalid-input now releases the unused intent. A prior uncertain write retains its key and payload guard.

Run npm run build, then npx playwright test --project=v2-courses -g "course service mutation recovery" in frontend. The standalone build and all three targeted tests passed. An 81-character course at 375 px and a blank deadline title at 1440 px produced zero POSTs before correction, then one each in the same dialog. A lost acknowledgement produced two identical requests with one key and one stored course. The browser API is intercepted. F10-PREVIEW-01 remains verified. F10-ADAPTER-01 and exact-section producer qualification remain open. Independent verification requested.
