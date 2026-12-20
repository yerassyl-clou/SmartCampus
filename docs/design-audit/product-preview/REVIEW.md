# SmartCampus review build

## Audit before implementation

Production and integration were refreshed before editing. The frontend and backend READY records were paired by Git SHA. Production served a171866cd4a5fba51c46e32e027d029b7fd8ac42 (frontend 8ww2ebfpw, backend pdebvxowk). Integration served 650641c474ddea56ada1f30fa3037f189fb0b535 (frontend 4rpjaox44, backend et47i3d4k). HTML revision tags matched. The complete trees both resolve to e1f7c03a1f25dcb6e3dd874b4375292e21b7a8ad. The endpoint diff, including frontend, backend and contracts, is empty. No newer READY product preview appeared. The latest local design reference was 7daaa84. No prototype logic was imported. The OAK and Ronas screenshots and the supplied videos informed the two composition trials. Figma MCP was unavailable.

Production was visited read-only at 1440×900 and 390×844. Vercel login intervened in fresh browser contexts on integration. Protected workspace observations below use local Chromium, intercepted test sessions and V2 responses. Screenshots and explorations stay outside Git.

|Priority and task|Route and width|Observed friction|Change and acceptance|
|---|---|---|---|
|1 Resume a thread|/app/courses/:courseId/chats/:threadId, 390|Question field starts at y=1035, citation at 832. Settings, delete, rename and logout precede the answer. History lives under uploads.|Show the active thread first. Keep the composer within 844 px and restore source focus and draft after Escape.|
|2 Check the source|/ and /demo/course/design-research, both|Repeated demo and sign-in links. The home citation navigates away, then replay and open are needed. The desktop modal covers the conversation.|One activation from the home example to the passage. Place verified text beside the thread on wide screens and in a sheet on phones.|
|3 Choose the correct task|/app/deadlines, 390|Four tasks take a 1611 px page with three buttons each. Same-day titles are far apart.|Keep titles, dates and completion together. Change one row by ID and leave its same-day neighbor untouched.|
|4 Recover an upload|/app/courses/:id, 390|The invalid-file message is outside the first viewport. Three columns compete at 1440.|Keep the error near file selection. Show upload guidance when no materials exist.|
|5 Read activity|/app/admin, 390|Report is 4048 px long. Snapshot IDs precede every value. Account activity follows all detail.|Surface totals and the account table before technical metadata. Preserve unavailable, zero, partial and test distinctions.|
|6 Edit identity and manage data|/app/profile and /app/settings, 390|Validation falls below the initial view. Revocation and deletion sit together.|Keep invalid input and its error together, acknowledge only successful saves and isolate account deletion.|

Composition A used a full-width panorama, an example below it and a vertical workspace rail with horizontal course tabs. B placed the example over a cropped illustration alongside the headline and used horizontal workspace navigation with vertical course tabs. At 1440 B brings the whole example into view. At 390 the inset paper preserves the image but vertical course tabs squeeze reading. Use B for the entrance and A for study, adapting the rail on small screens.

## Route and state matrix

Image stems reference the private before/after sets, with 1440 or 390 appended. Public observations use the live read-only pages. Matched captures use the same app in a local browser. All signed-in data in those captures is synthetic.

|Route|Image stems|States covered and remaining dependency|
|---|---|---|
|/|landing|Live public, example source in one activation, offline guest link, locale and theme|
|/privacy|privacy|Live public, original processing, retention, visibility and guest notices|
|/signin|signin|Live sign-in screen only, local held and configured paths|
|/auth/callback|callback|Local cancellation, expired and rejected exchanges, allowed returns, URL cleanup and session recheck|
|/demo|demo|Live, isolated prepared example and due date|
|/demo/course/:slug|example, reply, evidence|Replay, original English text, missing slug, source, linked task, keyboard return|
|/app/courses|courses|Live unauthenticated gate, local consent, empty, populated and long lists, creation and pagination controls|
|/app/courses/:id|course, documents, upload-error|Saved chats, first upload, candidate inspection, duplicate handling, interrupted transfer, processing, deletion and rename dialog|
|/app/courses/:courseId/chats/:threadId|thread, source|Multiple citations, mismatched source, retry, long history, draft and scroll, unknown or exhausted usage, uncertain send, independent deadline error|
|/app/deadlines|deadlines|Same-day tasks with distinct IDs, course links, completion, reopen, edit and delete controls|
|/app/profile|profile, invalid|Validation, failed save, successful inline result, Google name restoration control|
|/app/settings|settings|Notice, withdrawal, gated cleanup, pending receipt, sign-out|
|/app/admin|admin|Denied student, empty, retry, absent test run, summary, partial and absent values, names, second page, both CSV controls|
|/app/unknown, /legacy|missing, legacy|Verified missing route, explicit legacy assistant, synthetic precedence|

The only link from the prepared excerpt to a deadline uses the authored syllabus section. The service deadline projection in backend/app/data/workspace_pg.py omits document and chunk IDs. No join by date, title or inferred text was added. Document candidates still use their own confirmed document and chunk identifiers.

## Verification and boundaries

- Run npm ci, npm run build, npm test, npx playwright test -c playwright.workspace.config.js, npx playwright test -c http-tests/playwright.documents.config.js and node --test http-tests/*.test.mjs from frontend. No lint script is defined. Run git diff --check from the root.
- Local Chromium and WebKit used emulated viewports, both themes, EN/RU/KK, reduced motion, 320, 375, 390, 430, 768, 1024, 1440, 1920 and 667×320. A 720×450 CSS viewport at 2× scale approximated a 1440×900 display at 200%. No physical keyboard, device, native zoom or screen reader certification. Axe ran on Chromium with English labels. Desktop and phone screenshots also include manual visual checks.
- In the matched 390×844 thread the question input moved from y=1035 to y=733 and the source control from y=832 to y=516. The four-item deadline page fits the viewport. The fixture operator page dropped from 4048 to 1342 px before expanding details. The source closes back to the trigger. The original synthetic home path took three actions to reach the excerpt, now one.
- The default Vite build adds about 6.1 kB gzip across both shell and lazy workspace JS/CSS. The campus asset, SDK and React runtime are unchanged. No new dependencies.
- The existing Vercel project enables the workspace service only for the integration Preview branch. Other Preview branches have a synthetic build gate. A protected synthetic Preview must keep Google sign-in held and use no workspace API. Local role fixtures stay outside application code and outside Vercel. Session tests exercise existing eligibility and permission checks with synthetic responses.
- Before release, use an authorized staging workspace to verify Google, uploads, provider responses, real session revocation, and operator snapshots and exports. The closed-stage PostgreSQL rehearsal requires migrations and was excluded. No remote branch, PR, production deployment, schema or environment edits are part of this work.
