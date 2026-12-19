# SmartCampus V2 | prototype handoff for Codex and GPT-6.3 Astra

Open `/sc-prototype/index.html#/review` in the supervised Vite preview. This is **not** a production entry or an authorization system. The second HTML file mounts React in `#study` with isolated `.studio` selectors. Only relative assets and installed React are used. No production imports, services, file input, cookies, browser storage or feature flags. No deploy configuration. The production build still has its original entry. Changes live in memory until reload. Review links seed fresh data; reset reloads the review page in English/light. Browser Back navigates hash history, not a history of edits. New local IDs are session-only.

## Screen map

The path before `#` is always `/sc-prototype/index.html`. Links here are relative to this folder. Append `?state=…` **inside** the hash to review a named state. `model.js` → `states` is the exact review manifest; `main.jsx` → Page matches paths, route() allowlists state names and App owns preferences, lifecycle and simulation state. Review labels and IDs are implementation-facing English, not student copy.

|Screen / actual route|Local preview|State variants or actions|Component / file|
|---|---|---|---|
|Landing `/`|[Home](./index.html#/)|Architecture, cited example, privacy, demo entry|Landing / Pages.jsx|
|Guest courses `/demo`|[Guest](./index.html#/demo)|One synthetic course, sample deadline, paused sign-in|CourseIndex / Pages.jsx|
|Guest course `/demo/course/:slug`|[Open answer](./index.html#/demo/course/design-research) / [play first](./index.html#/demo/course/design-research?state=start)|answer, start, closed, deadline, unknown slug|Course, Conversation, Evidence / Course.jsx; Reader / ui.jsx|
|Courses `/app/courses`|[Student](./index.html#/app/courses)|student, empty, loading, error, quota, create, rename, delete, success, required, outdated|CourseIndex + Rail / Pages.jsx; Editor / Student.jsx|
|Course `/app/courses/:id`|[Research](./index.html#/app/courses/research) / [interruption](./index.html#/app/courses/research?state=interrupted)|workspace, documents, choose, pending, uploading, interrupted, processing, ready, unsupported, large, failed, removed|StudentCourse + Editor / Student.jsx; Course / Course.jsx|
|Thread `/app/courses/:courseId/chats/:threadId`|[Thread](./index.html#/app/courses/research/chats/brief)|cited, new, sending, insufficient, provider, quota, unavailable|StudentCourse / Student.jsx; Conversation / Course.jsx|
|Deadlines `/app/deadlines`|[Review proposal](./index.html#/app/deadlines?state=candidate)|list, candidate, confirmed, rejected, completed, add, edit, empty; filter, reopen, delete|Dates + Editor / Student.jsx|
|Privacy `/privacy`|[Notice](./index.html#/privacy?state=required)|privacy, current, required, outdated|Access / Access.jsx|
|Sign-in `/signin`|[Paused](./index.html#/signin) / [Google simulation](./index.html#/signin?state=google&next=/app/deadlines)|paused, google|Access / Access.jsx|
|Callback `/auth/callback`|[Check](./index.html#/auth/callback?state=checking)|checking, success, cancelled, expired, denied, unavailable, retry|Access / Access.jsx|
|Settings `/app/settings`|[Account](./index.html#/app/settings)|settings, confirm, deleting, deleted, error; cancel, logout|Settings / Access.jsx|
|Admin `/app/admin`|[Student denied](./index.html#/app/admin) / [Admin default](./index.html#/app/admin?state=unavailable) / [Sample](./index.html#/app/admin?state=sample)|unavailable, denied, sample, zero, partial, loading|Admin / Access.jsx|
|Conditional `/legacy`|[Legacy](./index.html#/legacy)|Isolated local sample, no V2 navigation|Legacy / Access.jsx|
|Fallback|[Missing](./index.html#/missing) / [Unknown private ID](./index.html#/app/courses/unknown)|Generic recovery; no personal details|Page / main.jsx + Panel / Access.jsx|
|Prototype only|[Review](./index.html#/review)|71 scenario links, reset, control specimen|Review / Review.jsx|

## Evidence, intent and interaction

The wide view opens on a single reading surface, not a collection of course cards. Source material and thread history are on the left, evidence and question in the centre, dated work on the right. Keep the same reading order without artwork. Only the cited phrase gets the cut-corner highlighter. `ui.jsx` owns B (link/button), I (line icon), Prefs, Header, Stamp, Modal, Reader and source records. Copy in `words.js` starts with the checkout's trilingual dictionary, extended locally. `lang=en` on the quote keeps the exact excerpt intact on locale switches. `Intl.DateTimeFormat` uses Asia/Almaty. No countdown in demo.

* Try the demo → Design Research → Play sample answer → 1 or Syllabus, section 3 → View deadline → Back to answer. Direct desktop review starts with the reader already expanded. At phone width close the sheet before viewing the task. Scroll and trigger are retained when changing panes. The guest never writes. The question, answer and excerpt follow `syntheticReplay.js`.
* `brief` = Research brief, syllabus §3; `plan` = Interview plan, syllabus §4. Both are 2026-11-30. Keys resolve to document **and locator**, not date. `week` = syllabus §5, Week 8 has no date. The fixed calendar anchor for simulated groups is 2026-11-26. Review a proposed date and explicitly confirm before it appears in the list. Reject excludes it. Manual tasks have no source. Replace aliases with immutable owner/course/document/version/locator references in production. Never authorize by slug or retain a removed excerpt.
* Student → Research → Documents → Upload → Field notes.docx → interrupted → Resume → processing → ready. New chat → choose a sample, send, check citation. Ask about the interview plan → Review date → Confirm → mark complete → reopen. The uploaded notes have a separate pencil/notebook answer. Responses are authored, not semantic retrieval. Unknown questions receive no citation. Retry replaces the failed turn. Keep course and thread identifiers separate despite the repeated `:id` in the checkout.
* `contracts/INGEST_V2.md` specifies 10,000,000 bytes, PDF and DOCX, operation idempotency and one live intent per document, **not content-hash dedupe**. Sample selection is bounded and disables another transfer while busy. Unsupported, large and unreadable examples re-open selection on retry. No real upload, parser, persistence, quotas or credentials. The single valid sample is not a general file manager.
* Access is scripted. Google simulation allows only courses, deadlines or settings as return destinations, defaulting to courses. No legal consent is collected. In production recheck consent, ownership, session, admin eligibility, revocation and deletion state on the server before rendering or mutating private content.
* Admin: no route in student navigation. No live analytics. The example table is a fixed Nov 24–26 synthetic snapshot, not pilot evidence. Each dated row represents a cutoff at 18:00 Almaty, with the last selected cutoff shared by display and CSV preview. Verified totals include two illustrative noneligible accounts in the nonzero example. DAU and rolling 30-calendar-day MAU are independently authored distinct counts, never sums. Only committed qualifying activity from eligible students should count; exclude guests, staff, demos, test and unknown actors. Partial history gives null MAU (blank CSV field), not zero. The default unavailable admin has no export. No actual downloads.

## System

`styles.css` owns base aliases; `pages.css` extends layouts and responsive exceptions. Values retain `tokens-v2.json` unless noted.

|Role|Light|Dark|
|---|---|---|
|bg / surface|#F6F8F6 / #FFFFFF|#121D1C / #1D2C29|
|ink / muted|#172625 / #4D625D|#E8F2EE / #A9C2B9|
|accent / on|#087560 / #FFFFFF|#6DCEB4 / #121D1C|
|tint / line|#E3F1EB / #CCDAD3|#233E35 / #455C53|
|due / danger|#875022 / #A33345|#F3B77D / #FFA5AE|
|new mark / warm paper|#E9F589 / #F8ECDC|#3E522C / #453628|

Rule mixes line at 65%. Near-black navigation stays white on #172625. Inter when locally available, Arial/system sans fallback; no font requests. Body 16/24, labels 14/20, title 30 (26 compact), answer 18–22, hero up to 58 rather than 76. Use tabular dates, 4 px rhythm, 9 px controls vs 10, 16 px group, 18 px chat shell. 1360 max vs 1240, 93% wide. Course split above 1149; 841–1149 uses a deadline drawer; ≤840 single-pane with explicit tabs, Chat first, source sheet, native scrolling and safe-area padding. Rail moves up at 960; lists and landing stack at 740; chat becomes edge-to-edge at 550. Keep native keyboard behavior, Shift+Enter for newline, Enter to send outside IME composition.

Visible 3 px accent focus with 3 px offset, 44 px controls (inline reference expands via pseudo-element). Route heading focus, skip action, nonmodal desktop reader, Escape and explicit close, native modal focus containment. Pending text and status announcements. Reader entry 200 ms, evidence wipe 220 ms, icon swap 120 ms, one check draw/pulse 180 ms. Reduced motion disables transitions and animations. No scroll reveals.

Assets: `SmartCampus_Cover.png` is the supplied original 2172×724 folded library, with a shallow second crop on the index. `mark.svg` is a local copy of `frontend/public/mark.svg`. OAK and Ronas references informed composition only; no third-party screenshots or device frames. No Figma node IDs.

## Observed checks and limits

Chromium against the existing Vite process: visually reviewed guest and student course, landing and candidate review at 1440×1000 and 375×812. Adjusted duplicate dates and prompts, prevented detached citations, brought the phone composer into view, and fixed deletion completion. All 71 review links mounted at both target sizes. Checked course citation, Escape, deadline and return across EN/RU/KK × light/dark at 320, 375, 390, 430, 768, 1024, 1280 and 1440, with reduced motion and no detected horizontal document overflow. Additional localized width checks on landing, demo, course list, student course, deadlines, settings, privacy and sample admin. Checked 720×500 CSS pixels at 2× density as a reflow proxy, not browser zoom. Twelve token foreground/background pairs measured 5.63:1 or higher. Confirmed original root heading and Make Browser's course title and excerpt.

Exercised guest playback, locale switch with open source, student upload recovery, new thread, insufficient evidence, candidate confirm/complete/reopen and reject, course and manual deadline CRUD, removal with draft preservation, keyboard citation focus return, required consent, callback to deadlines, deletion cancellation and receipt, denied admin vs unavailable vs zero. Route smoke is not exhaustive state testing. Not verified: physical keyboards on phones, actual 200% browser zoom, screen readers, all visual contrast combinations, every temporal edge case, native-language editorial review, Safari/Firefox or production packaging. All timers are simulated and some reset on navigation; review scenarios can be reopened directly. No live integrations or production changes should be inferred.
