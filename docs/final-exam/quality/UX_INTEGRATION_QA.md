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

1. In a disposable copy of main `6c328b24f77e54f4e4efc0d520d1ce973510ac78`, overlay the changed frontend paths from [#54](https://github.com/yerassyl-clou/SmartCampus/commit/effc821de1f6c1e93f137c3a8fed2cb62cd33dd3), then the changed frontend paths from this #60 revision. Preserve the #54-only files. Copy this revision’s quality directory too.
2. From the root run `patch -p1 < docs/final-exam/quality/combined-workspace.patch`. The patch is for this disposable composition only. Install locked frontend packages and Chromium. In frontend run `npm run build` and `npm test`.
3. Use a separate clean backend candidate at [#57](https://github.com/yerassyl-clou/SmartCampus/commit/a24ea7cb8d0c234468a0858047fb29c52f15a385) with its Python dependencies and no backend .env. From the composed root run `python frontend/tests/fixtures/chat_candidate_http.py --candidate-root "$CANDIDATE_57" --workspace-browser --captures "$CAPTURE_DIR"`. Port 5218 must be free. This option exercises both branches together.

### Observations

The standalone frontend build and 94 Playwright cases passed. The combined build, 25 service tests and 104 Playwright cases passed. A separate Chromium run used ordinary /app routes, loopback Vite and FastAPI with temporary SQLite, seeded chunks, test identity tokens, a synthetic selector in phase one and a simulated identity-provider logout. No external provider or real student was involved.

- Both 375 and 1440 CSS px passed course creation, rename, reopen and deletion, deadline completion and reopening, excerpt inspection, explicit-date confirmation, relative-date rejection and reload. Upload stayed held.
- Chat creation used separate course and thread IDs. Losing the committed response and retrying sent one key twice and persisted one question and one answer. After FastAPI restart a fresh synthetic session recovered both. Opening the citation fetched the exact original French excerpt and section. Escape returned focus.
- EN/RU/KK in light and dark themes fit without horizontal overflow. Provider 503 preserved the draft without adding a phantom message. A mismatched course did not request history. A second synthetic owner could not read the thread or excerpt. Sign-out returned to the guard. Student navigation sent no analytics request. Direct metrics and export returned 403. Course deletion removed fixture access to the thread and source.
- Live OAuth, durable multi-owner staging, stored-byte ingestion, hosted cleanup, real provider metering and permitted aggregate success remain unverified. Ratislav supplies the accepted contract and fixtures. Yerassyl pins the FINAL-18 Almaty window, cohort and data cutoff before SQL/API/UI/CSV comparison. Do not infer zeros from missing access.

### Presentation evidence

[Desktop source](../evidence/FINAL-12/dec14/1440-en-light-source.png) and [mobile deadline](../evidence/FINAL-12/dec14/375-kk-dark-deadlines.png) show the authored guest replay. The offline build used the main baseline plus #54’s Kazakh date fix. All twelve viewport, theme and language combinations passed keyboard activation, Escape and overflow checks without external requests. [Desktop workspace](../evidence/FINAL-12/dec14/workspace-chat-kk-dark-1440.png) and [mobile source](../evidence/FINAL-12/dec14/workspace-source-375.png) show the local synthetic service only. Preserve these labels. No hosted user or pilot evidence is shown.
