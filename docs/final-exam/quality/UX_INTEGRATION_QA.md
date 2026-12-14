# FINAL-12 integration QA plan

## Evidence at the 8 December code handoff

The chat client accepts the session-scoped call from [FINAL-10 at 81026b1](https://github.com/yerassyl-clou/SmartCampus/commit/81026b1591b94c10915634ee94b87f223e2b4e3b). It uses distinct course and thread IDs and has no dependency on an unmerged module at build time. On the normal routes, verified students can return from held chat history to their course or open a labeled example. Signed-out visitors cannot read a transcript, and a student cannot open analytics. A verified admin sees a localized unavailable state until the aggregate service and reporting window are accepted.

| Verification | Scope and result |
| --- | --- |
| Standalone frontend | The full 92-test Playwright suite passed. The build and eight focused browser/contract checks also passed, including session gating, course/thread routing, unavailable analytics, locale/theme behavior and keyboard navigation at 375 and 1440 px. |
| Local combined HTTP | All five JS operations (list/create threads, list/send messages, retrieve source) ran against #57 at `a24ea7cb8d0c234468a0858047fb29c52f15a385`. The fresh synthetic session recovered the transcript and exact section/quote after a process restart. Pagination, repeat sends with the same key, provider-unavailable 503 and post-course-deletion 404 were exercised. |
| Chromium transcript | The isolated QA page read the restarted service over loopback, opened the original quotation and section, closed with Escape and restored focus. The response selector and source rows were synthetic. |
| Hosted and release | #52/#62 supply a protected demo-only Preview. An accepted FINAL-10/11, real session and durable store are required for private integration. #57 currently returns 403 for metrics/export; a matching SQL/API/CSV/UI window, admin success path, removed-source behavior after standalone document deletion and live inference remain open. |

From `frontend`, install the frontend lockfile, Playwright Chromium and the #57 Python requirements. Supply clean checkouts of the pinned producers to the HTTP/Chromium runner:

```sh
python tests/fixtures/chat_candidate_http.py --candidate-root "$CANDIDATE_57" \
  --frontend-client src/features/chat/chatClient.js \
  --workspace-transport "$CANDIDATE_54/frontend/src/features/auth/verifiedWorkspace.js" \
  --browser-playwright node_modules/playwright/index.mjs
```

## Acceptance setup

The matrix below describes full service acceptance. The partial local coverage above does not establish hosted completion. Use independent test contexts for two students and a synthetic admin, accepted pagination and versioned error fixtures. Bind SQL, API, CSV and UI to the same permitted reporting window. Verify loading, role changes and stale results using supported producer behavior.

## Cases

| ID / rubric | Action and controlled input | Expected user-visible and browser assertions |
| --- | --- | --- |
| H01 / T10 | Open an owned course with no chats. Start a chat, submit a question, then start a second chat. Reopen the first from course history. Repeat with a second owned course with the same display title. Use stable fixture IDs that differ across both courses and all threads. | Empty state and New chat are accessible. Route parameters and API request IDs identify the correct course and thread independently of title. Each course lists its own threads, and each thread shows only its ordered transcript. Reopening is read-only and issues no new send. A new thread opens without the old transcript. |
| H02 / T10 | Seed more than one page of threads and messages, including equal-time items ordered by the accepted contract. Load pages and reopen a thread from page two. | Existing entries remain usable, each record appears once, and the end of pagination is clear. Recover from a failed page request without clearing the good page or advancing its cursor. |
| H03 / T10, T13 | Reload an authorized thread URL and restore the same transport session via the allowlisted flow. Sign out, then sign in as the same student in a fresh browser context and reopen the saved thread. Repeat as student B using fixture navigation and controlled denial responses. | No private content paints before verified eligibility. The same owner sees saved history on a fresh read. Student B gets the generic unavailable or denied state with no owner A title, transcript, quote or actions. Back navigation or an in-flight response after logout reveals no private content. |
| H04 / T09, T14 | Ask EN, RU, and KK questions across UI locales. Reopen the resulting answers after changing shell language. Open a grounded citation for a synthetic original in a different language. | Shell labels follow the preference and stored answer language follows the question. The source shows the exact original quote with its language and the accepted page/section anchor tied to the correct document. Grounded history preserves this evidence across reopening. |
| H05 / T09 | Return insufficiency for a valid question, then load a known citation whose source subsequently becomes unavailable. | Insufficiency has no evidence action. Unavailable source shows a safe localized state and clears any stale source content. Source dialog is keyboard operable, closes on Escape and restores focus. |
| H06 / T10, T11 | Defer a send, exercise keyboard and repeated activation, then return the accepted rate-limit or provider failure. Resolve an older history/source response after navigation or session invalidation. | Pending status is announced and submission is guarded. Retain the draft or question per accepted behavior and show the supported recovery action without a duplicate send. A late response cannot replace the current course, transcript or source. |
| D01 / T12 | Show one exact-date candidate and one relative Week 8 candidate. Open exact-date source, cancel confirmation, then confirm explicitly and reload. Separately reject a candidate and fail a confirmation before retrying. | The exact date and source anchor are visible. Cancel/failure leaves the candidate actionable and creates no deadline. Confirmation creates exactly one dated deadline with provenance. Relative text stays undated, and rejection creates no deadline. |
| A01 / T15 | Visit `/app/admin` as signed out, verified student and verified admin. Independently return 401 and 403 from metrics and export after admin eligibility. | The first two have no admin nav, metrics or export. Admin may request aggregates after verification. Endpoint denial clears protected output and prevents CSV download. Loading/auth gating emits no premature aggregate or export request. |
| A02 / T15 | Submit the shortest and maximum accepted ranges, a reversed range, and one day beyond the maximum. Run a valid range with a browser timezone different from `Asia/Almaty`. | Range labels, validation, request bounds and day grouping follow the accepted contract. Invalid input has field-level feedback and produces no fetch/export. The labeled day table follows Almaty calendar boundaries. |
| A03 / T15 | Load the known fixture, inspect the day table and download CSV. Use controlled fixture records on both sides of midnight in Almaty, at inclusive start and exclusive end, and replay one synthetic operation ID. | Compare SQL, accepted API, rendered UI and parsed CSV using the same inclusive/exclusive reporting window, `Asia/Almaty` timezone, eligibility filters, and data cutoff. Preserve the known snapshot descriptor in the evidence. Excluded staff/automated/guest records cannot enter live totals. Replay counts once. Daily distinct counts and overall distinct counts stay separate. CSV has aggregate allowlisted columns only, with matching dates and values and no identifiers or private content. |
| A04 / T15 | Drive loading, legitimate empty/zero, source unavailable or partial loss, network failure and successful retry. Overlap range A with newer range B, then deny or sign out before a delayed response completes. | Empty/zero is explicit, while missing metrics show unavailable (or the contract’s null marker). Errors are localized and retryable. Never re-enable CSV for stale, denied or mismatched data. The newest valid range and session alone control displayed/exported data. |
| V01 / T14 | Walk course → chat → history → citation, candidate → confirmation, and admin → filters → day table → export using keyboard. Cover EN/RU/KK and light/dark at 375 and 1440 CSS px. Run the critical paths at 200% browser zoom. | Focus order and visible focus are consistent, dialogs return focus, status is announced, and controls remain reachable. Long localized strings and quotes wrap. No document-level horizontal overflow, clipped controls or unreadable table headings. Preference persists on reload. Measure effective viewport for 200% zoom, since device pixel ratio alone does not change layout. |

**Metrics fixture anchor.** The playbook example specifies four synthetic accounts, two eligible live-class accounts, one staff and one automated. Both eligible accounts are active and one is active across two Almaty dates. This predicts two distinct eligible actives and one returned for that example only. Confirm producer-seed totals, cohort rules, cutoff, partial days, timezone and export projection before recording acceptance results.

## Combined service smoke

After dependency acceptance, replay H01, H03, A01 and A03 with the authorized synthetic accounts on the pinned combined release. At 375 and 1440 CSS px, reopen a service-created chat in a fresh authenticated context, verify protected aggregate read and export across supported roles, and reconcile SQL/API/UI/CSV against the same recorded reporting window. Use the real service responses for these cases and collect sanitized request IDs and the snapshot inputs. Keep the fixture matrix evidence usable on its own while the combined smoke is held.

## Code seams and evidence

- Route/session entry is `frontend/src/app/v2Routes.js`, `frontend/src/app/Shell.jsx`, and `frontend/src/features/auth/{WorkspaceAuth.jsx,client.js}`. Connect course history to `frontend/src/features/courses/Workspace.jsx` and source/candidate behavior to `WorkspaceDialog.jsx` and `frontend/src/features/deadlines/WorkspaceDeadlines.jsx`. Current candidate fixture loads course/deadlines only. Thread and admin still render the shell’s held content.
- Use `frontend/src/i18n/{copy.js,locale.js}`, `frontend/src/features/courses/workspaceCopy.js`, and `frontend/src/styles/shell.css` for translation and layout parity. Reuse synthetic `app/components.jsx` dialog ergonomics. Keep existing `v2-shell.spec.js`, `v2-courses.spec.js`, and `chat.spec.js` as shell, course/deadline and legacy regression checks.
- Once enabled, archive exact focused and regression Playwright commands, build exit status, sanitized request-count and CSV comparisons, and screenshots for history/citation, exact-date confirmation, metrics success/denied/empty or unavailable, and each viewport/theme combination exercised. Record 200% zoom and keyboard outcomes separately. Index evidence under `docs/final-exam/evidence/FINAL-12/` and `UX_INTEGRATION_QA.md` with case ID, expected and observed, timestamp, SHA, mode, fixture/cutoff, viewport and locale. Mark unexecuted cases and blockers explicitly. Redact credentials, private text and identifying records from captures and traces.

## 11 December combined local checkpoint

The disposable composition used FINAL-12 `f296b23a481762a6561826a494a7062fd8e334db`, FINAL-10 `8b226658f1470b53ce75b96f2327a37b5ff28449`, and pinned FINAL-11 FastAPI fixture `a24ea7cb8d0c234468a0858047fb29c52f15a385` with main `6c328b24f77e54f4e4efc0d520d1ce973510ac78` as the common frontend baseline. The production build passed. Chromium used the ordinary Vite app and real loopback session requests. The test seeded a fresh synthetic bearer after restarting the service and simulated the identity provider's sign-out response.

At **375 and 1440 CSS px**, session verification returned 200. The normal thread route displayed held history in EN/RU/KK. Its course recovery link worked by keyboard, the course screen stayed held, a student was denied access to admin, and sign-out returned to the sign-in gate. The only service calls emitted from these normal routes were to session. History, citations and aggregates were still held.

Separate HTTP calls recovered the persisted thread and its distinct course ID after restart. The provider returned 503 `provider_unavailable` and both metrics endpoints returned 403 `admin_required`. The [FINAL-18 synthetic parity checker](https://github.com/yerassyl-clou/SmartCampus/blob/1753f4088f3127a8d2cfea9fa7064b095383bb27/docs/final-exam/pilot/check_metrics.py) passed all seven checks, including fixed Almaty cutoff, DAU and rolling 30-date MAU, unknown data and identical fixture SQL/API/UI/CSV projections. Authorized aggregates and a normal persisted transcript remain acceptance gates.

## 14 December normal application checkpoint

This supersedes the session-only local result for the opt-in development composition. Hosted access stays held. Standalone #60 builds with the chat course entry and thread routes. The combined course screen also includes the #54 document and deadline panels. The [integration patch](combined-workspace.patch) reconciles both branches’ auth component and Playwright project definitions. The course and chat sections use distinct React keys to avoid duplicate document panels after a dialog closes.

### Reproduction for FINAL-13 and FINAL-14

1. In a disposable copy of main `6c328b24f77e54f4e4efc0d520d1ce973510ac78`, overlay the changed frontend paths from [#54](https://github.com/yerassyl-clou/SmartCampus/commit/f05b3e80f9e42d8b115078981cc88854a1765e48), then the changed frontend paths from this #60 revision. Preserve the #54-only files. Copy this revision’s quality directory too.
2. From the root run `patch -p1 < docs/final-exam/quality/combined-workspace.patch`. The patch is for this disposable composition only. Install locked frontend packages and Chromium. In frontend run `npm run build` and `npm test`.
3. Only for the separate synthetic consent experiment, apply `patch -p1 < docs/final-exam/quality/notice-proposal.patch` to the composition after step 2. The normal combined suite above uses no proposal. This patch is a review artifact for the loopback fixture, pending the shared auth decision in [#62](https://github.com/yerassyl-clou/SmartCampus/pull/62#issuecomment-7698076172). It does not change either standalone auth contract.
4. Use a separate clean backend candidate at [#57](https://github.com/yerassyl-clou/SmartCampus/commit/a24ea7cb8d0c234468a0858047fb29c52f15a385) with its Python dependencies and no backend .env. From the composed root run `python frontend/tests/fixtures/chat_candidate_http.py --candidate-root "$CANDIDATE_57" --workspace-browser --captures "$CAPTURE_DIR"`. Port 5218 must be free. This option exercises both branches together.

### Earlier observations before the P1 fixes

The standalone frontend build and 94 Playwright cases passed. The combined build, 25 service tests and 104 Playwright cases passed. A separate Chromium run used ordinary /app routes, loopback Vite and FastAPI with temporary SQLite, seeded chunks, test identity tokens, a synthetic selector in phase one and a simulated identity-provider logout. No external provider or real student was involved.

- Both 375 and 1440 CSS px passed course creation, rename, reopen and deletion, deadline completion and reopening, excerpt inspection, explicit-date confirmation, relative-date rejection and reload. Upload stayed held.
- Chat creation used separate course and thread IDs. Losing the committed response and retrying sent one key twice and persisted one question and one answer. After FastAPI restart a fresh synthetic session recovered both. Opening the citation fetched the exact original French excerpt and section. Escape returned focus.
- EN/RU/KK in light and dark themes fit without horizontal overflow. Provider 503 preserved the draft without adding a phantom message. A mismatched course did not request history. A second synthetic owner could not read the thread or excerpt. Sign-out returned to the guard. Student navigation sent no analytics request. Direct metrics and export returned 403. Course deletion removed fixture access to the thread and source.
- Live OAuth, durable multi-owner staging, stored-byte ingestion, hosted cleanup, real provider metering and permitted aggregate success remain unverified. Ratislav supplies the accepted contract and fixtures. Yerassyl pins the FINAL-18 Almaty window, cohort and data cutoff before SQL/API/UI/CSV comparison. Do not infer zeros from missing access.

### Presentation evidence

[Desktop source](../evidence/FINAL-12/dec14/1440-en-light-source.png) and [mobile deadline](../evidence/FINAL-12/dec14/375-kk-dark-deadlines.png) show the authored guest replay. The offline build used the main baseline plus #54’s Kazakh date fix. All twelve viewport, theme and language combinations passed keyboard activation, Escape and overflow checks without external requests. [Desktop workspace](../evidence/FINAL-12/dec14/workspace-chat-kk-dark-1440.png) and [mobile source](../evidence/FINAL-12/dec14/workspace-source-375.png) show the local synthetic service only. Preserve these labels. No hosted user or pilot evidence is shown.

### Independent re-review after the P1 fixes

Use the revision containing this record with FINAL-10 f05b3e80f9e42d8b115078981cc88854a1765e48. Composition patch SHA-256 `e1f2af6205e9079c38e441cd5c10916de90f1e6cbc372e070c986b9cd4a6070d`. The refreshed patch uses wider context around the auth and Playwright joins. Both shells now forward the locale. No producer branch was changed.

| Candidate | Observations |
| --- | --- |
| Reviewed #54 effc821 | Two red corrections after zero local writes. Lost acknowledgement passed. |
| Reviewed #60 5c18a07 | RU and KK sent en. After a successful POST and history 429, a second key created four records. Lost acknowledgement passed. |
| Corrected #54 alone | Build and three targeted normal-route cases passed. Both corrected inputs committed once. An uncertain request retained its original key. |
| Corrected #60 alone | Build and three targeted normal-route cases passed. Actual request JSON followed en → ru → kk → en. GET recovery and lost acknowledgement each left one pair in the file-backed fixture. |
| Combined, steps 1–2 | Build passed. Node service suite 25 passed. Chromium 110 passed including the six targeted cases, guest replay, demo, protected routes, denial, sign-out and production guard. |

For the standalone browser cases use `npx playwright test -g "verified chat writes"` on #60 or `npx playwright test -g "course service mutation recovery"` on #54 after building. Wire values follow [Question.locale](https://github.com/yerassyl-clou/SmartCampus/blob/a24ea7cb8d0c234468a0858047fb29c52f15a385/backend/app/routes/v2/chat.py#L10-L19).

**Separate FastAPI run, steps 3–4.** Both synthetic participants opened the notice via /app/courses, declined to demo, reopened and explicitly accepted. The runner no longer grants browser participants consent through setup calls. A stale version was injected for one session read per participant. The UI required renewed acceptance and fetched the session again. No protected content or resource call preceded consent. Current #57 persists only owner membership. Approved notice copy, actual version persistence and authorization for the shared change remain pending. Keep F13-CONSENT-01 open.

At 375 px a successful POST followed by an intercepted history GET 429 required only a GET retry. At 1440 px a response lost after commit caused two POST attempts using one key. Direct SQLite inspection found one sends row and exactly one user and one assistant record per thread. After a restart both histories and the original quotation reopened. Provider 503 retained the draft. Foreign ownership, course mismatch, student metrics/export denial, logout and cascade checks passed. The fixture waits a minute before provider-error checks to respect the service limit.

**Producer gates.** [F11-SOURCE-01 and F04-CONTRACT-01](https://github.com/yerassyl-clou/SmartCampus/pull/57#issuecomment-7698076682) remain open. #55 6167dcce4d7621c3547b4095b95c8c4144c283a8 has no reconciled canonical fixture. Replay both clients only after the producer publishes the new SHA. Positive protected aggregates, durable storage, hosted provider and rollback qualification remain pending.

The two-section probe added a lexically earlier introductory chunk to the same owned document after the successful single-section check. The stored citation and extracted date both targeted the second chunk. The actual #57 source endpoint returned the first. Both ordinary UI paths rejected it and displayed no incorrect excerpt. This reproduces the producer defect and verifies safe rejection only. Exact navigation still needs an owner-scoped document and chunk selector.

## F12-THREAD-01 · 14 December 2026

The [reviewed revision](https://github.com/yerassyl-clou/SmartCampus/commit/a876b06a443270787c68f7a23c831897ecc8f493) treated a protocol error with HTTP 201 as a definite failure. The next New chat action issued a second key. A client and course now scope one creation intent. The request body stays empty. Invalid local input and definitive rejection clear the intent. Transport loss, timeout, server failure, an unreadable 201 or an invalid success row retain the key. A valid owned thread ID completes the operation. The message-send path is unchanged.

### Reproduction and results

In frontend, install the locked dependencies and Playwright Chromium. Run `npm run build` and `npx playwright test --project=v2-chat-admin --workers=2`. The standalone build and 19 tests passed. To reproduce the new cases only, append `-g "thread creation"`. The Playwright fixture writes a file in the Node test process before breaking the first response. It reads the file again on replay and validates the owner, key, path, body, stored thread and final navigation. On the original source, the two truncated responses and recovery after a locally invalid key failed. Four other creation controls passed. All seven passed after correction, including invalid data inside valid JSON, HTTP 429, a genuinely new operation after success and an account switch on the same course.

For FINAL-13/14, use the [coordinator export procedure](https://github.com/yerassyl-clou/SmartCampus/blob/f1335be3df7ff5b7747f1f456b47cdf02e7380da/infra/integration/export_review_candidate.sh) with the chat pin replaced by the commit containing this entry and the expected tree values below. Keep main 6c328b24f77e54f4e4efc0d520d1ce973510ac78, #54 f05b3e80f9e42d8b115078981cc88854a1765e48 and #58 fdb250eddc958aa2911a12a9c5cc89cbcb731b33 (backend, database, pytest.ini). The #57 producer remains a24ea7cb8d0c234468a0858047fb29c52f15a385. The prior normal runtime reproduced as 3d47a326eb6f25099c200ca4316b51e11b9f29a8. Only WorkspaceChat.jsx and v2-chat-admin.spec.js changed in the runtime. Both original patch digests remain valid.

- Normal tree `1c67185f14ef18d4bbb8f9a15299f0b9e5f85d8a`. In frontend, `npm run build` passed, `npm run test:services` passed 25 tests and `npx playwright test --project=v2-chat-admin --project=v2-courses --project=v2-shell --workers=3` passed 45 scoped cases. These include the earlier message retry, locale, authorization and course corrections.
- Isolated notice proposal tree `007f7d8226eaf6c065736665fee1a7aae2b2e7e1`. For a separate local persistence diagnostic, start the loopback FastAPI fixture with a temporary SQLite store and synthetic user, no provider. Accept through the existing proposal UI, create a fresh course for each case and use the ordinary course screen. Intercept only the create-thread POST. Forward it with Playwright route.fetch and zero retries, record the returned 201 ID, then truncate the JSON or abort delivery. Click New chat again. Compare request keys and IDs, count main-frame chat navigations, then query threads by course_id and requests by owner. The diagnostic inspected real SQLite rows independently of displayed history.

| Fault at both 375 and 1440 CSS px | Reviewed build per width | Corrected build per width |
| --- | --- | --- |
| Truncated HTTP 201 after insert | Two keys and two rows, opened the duplicate | Two attempts, one key, one row, one navigation to the original ID |
| Lost transport acknowledgement after insert | One key and one row | Two attempts, one key, one row, one navigation to the original ID |

The isolated check establishes thread recovery only. F13-CONSENT-01 awaits authoritative active and accepted versions, approved copy and persistence with stale denial. F11-SOURCE-01 awaits the owned document/chunk locator. Preserve strict equality. Do not run the coordinator consent qualification against unchanged producers. F04-CONTRACT-01, hosted storage, live provider, authorized analytics/export and stage recovery remain open. Both public modes stay on HOLD.
