# FINAL-10 · Candidate service adapter

The preceding fixture revision is `606ae52a674b57a4c387bd9baf92a902156ae439`. F10-ADAPTER-01 requires an accepted service, authorized staging and independent review. The public application keeps its existing readiness gate.

## What can run locally

- The shared JSON transport verifies the bearer session at `/api/v2/session` before exposing private operations. It accepts the code-owned V2 route and method combinations, preserves the V2 envelope, scopes cancellation to the session or operation and requires an explicit idempotency UUID for mutations. Course, document and chat feature clients can reuse the verified transport without repeating the auth code. Sign-out or a session change must abort the old client.
- The isolated course view exercises list, create, read, rename and delete, plus deadline pagination, creation, editing, completion, reopening and deletion. #56 supplies manual origin and Almaty date classifications. The test-only mount uses a local FastAPI and the upstream QA injection seams. Browser interception is limited to losing the acknowledgement of an actual committed write in the replay test.
- Document reservation sends file name, declared MIME and length to the control API. Bytes go directly to an **already authorized existing** TUS resource. Each transfer starts with HEAD and advances only on a matching offset. A 10,000,000-byte input needs two PATCH requests. An explicit retry sends only the remaining bytes. Independent session and Storage credentials are scoped to their configured origins.
- The reserved-upload controller retains the original file, reservation and finalization key. A failed transfer cannot finalize. After a lost finalization response it reuses that key without uploading again. It returns the complete server receipt, including duplicate or processing status. A new processing attempt uses the explicit document retry command. Final parser output, canonical duplicate ID and object reclamation still need the producer.
- Document deletion, source lookup and candidate list/confirm/reject use only the routes and bodies in the playbook and pinned #55 examples. The frontend preserves the supplied locator, text and date data. #56 has no document endpoints. The stage check must verify source revocation after deletion and a confirmed date backed by the original PDF page or DOCX section.

## Evidence and acceptance boundary

| Layer | Input and scope | Observation |
| --- | --- | --- |
| Shell/browser regressions | Existing seven Playwright projects with their original release, demo and fixture configurations | 94 passed on the isolated rerun after separating the two Playwright artifact directories. A concurrent run had reported one teardown error when its trace file disappeared. Fixture sessions and files cover UI behavior. |
| Local JS and storage transport | `npm run test:services` from frontend | 22 passed across client behavior, verified route and method scoping, document controls, interrupted HTTP, retry, offset checks and size bounds. Separate exact replay of all nine document and provenance exchanges against #55 passed. |
| Local FastAPI | #56 `abb18bf20f2072d2e1005ae20660b3b2f87dfd50`; disposable SQLite and two synthetic QA actors | All nine course/deadline operations passed. Fresh clients reopened persisted records, replayed an earlier operation, and checked deletions across two server restarts. |
| Browser with local FastAPI | Chromium at 375 and 1440 px with #56 | [375 px capture](../evidence/FINAL-10/service-candidate/course-service-375.png) and [1440 px capture](../evidence/FINAL-10/service-candidate/course-service-1440.png). Both scenarios passed, including authorization before consent, lost-response replay, course-scoped versus combined lists, reload, session change and deletion. The test runner is `frontend/tests/fixtures/run-course-service.py --candidate-root <clean-backend-checkout>`. |
| Chromium TUS | Real cross-origin loopback transfers using the published readable PDF | 375 and 1440 px both paused after a confirmed 6,291,456 bytes, resumed via HEAD and finished at 10,000,000. Storage received the original SHA-256 `29a563b3a13644f630624e29501dc24f27b5eb9b0a0146cc99a846306c2dd519`. Run `node tests/fixtures/browser-tus-resume.mjs` from frontend. |
| Control contract | #55 `6167dcce4d7621c3547b4095b95c8c4144c283a8` | Document control exchanges agree with the pinned candidate examples. This is a design-level test. |
| Protected Preview | [Operator handoff on #54](https://github.com/yerassyl-clou/SmartCampus/pull/54) and [FINAL-13 manifest](https://github.com/yerassyl-clou/SmartCampus/blob/25410d39f03bc2fe1bbc68197e3facaecd23bf31/docs/final-exam/product/STAGING_MANIFEST.md): health ok, readiness demo_only | No private stage calls. No production verification or pilot observations. |

## Required producer handoffs

Gleb (#43) supplies the approved 10,000,000-byte cap, a real authorized TUS resource or its documented creation exchange, Storage authorization, finalized duplicate/retry/delete lifecycle, source locators and date provenance. Ratislav (#55/#56) supplies accepted contracts and a hosted durable adapter. Yerassyl (#52) supplies a named authorized stage, migrations, private Storage, recoverable backup, scoped synthetic accounts and an applicable readiness decision. Then run F10-ADAPTER-01 at 375 and 1440 px with fresh sign-in, durable source and actual cleanup. Danaya submits the exact evidence and revision for independent review.

## Reproduce the candidate HTTP checks

Install the pinned backend requirements and the frontend lockfile in isolated checkouts. Pass the clean #56 checkout as the candidate root. These commands run against ephemeral loopback services. The owner, consent and storage dependency overrides are confined to the test processes.

```sh
cd frontend
python tests/fixtures/workspace-http/run.py --candidate-root "$CANDIDATE_56" --client src/features/courses/workspaceClient.js
python tests/fixtures/run-course-service.py --candidate-root "$CANDIDATE_56"
node tests/fixtures/browser-tus-resume.mjs
```

## 14 December • normal application routes

Use the ordinary Vite entry point in development with VITE_APP_MODE=workspace, VITE_WORKSPACE_SERVICE=true, the literal sb_publishable_browser_test_fixture key and HTTP loopback origins for the page, identity and API. A verified student session is required. The synthetic release, production build, nonlocal origins and unknown roles cannot opt in. A rejected authenticated call cancels the session scope. Signed-out users cannot keep the protected view.

The [combined runner in PR #60](https://github.com/yerassyl-clou/SmartCampus/pull/60) uses a clean [FINAL-11 candidate](https://github.com/yerassyl-clou/SmartCampus/tree/a24ea7cb8d0c234468a0858047fb29c52f15a385), ephemeral SQLite, seeded chunks, synthetic identity and an injected answer selector. It drives Chromium through /app/courses, course detail and /app/deadlines at 375 and 1440 CSS px. Both sizes passed course creation, opening, renaming, reopening and deletion. Manual deadlines survived completion and reload, reopened and were deleted. Enter opened the section 4 excerpt and Escape restored focus. The exact date 2099-12-30 was confirmed and retained its extracted label after reload. A week 8 suggestion could only be rejected. Upload stayed held.

The independent branch build passed with 25 service tests and 95 Playwright cases. The Kazakh date regression covers November and the January year boundary. The guest build was also exercised in both themes and three languages at both widths. The local source test starts from seeded text. It does not cover a stored-byte parser, hosting, real OAuth or Storage deletion. Use the earlier TUS checks only for transport behavior. F10-ADAPTER-01 stays open against the producer prerequisites above.
