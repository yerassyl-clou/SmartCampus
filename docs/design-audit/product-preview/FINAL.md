# Final UX candidate

This follows the review of 898a9312cb1a4e45cf1a350272b04308a6ecc02b. See [the original audit](REVIEW.md) for the inventory of 13 route patterns, the missing page and the conditional legacy entry. Main a171866cd4a5fba51c46e32e027d029b7fd8ac42 and integration 650641c474ddea56ada1f30fa3037f189fb0b535 shared tree e1f7c03a1f25dcb6e3dd874b4375292e21b7a8ad at the start.

## Interaction evidence

Matched measurements below used a Russian browser fixture containing the same short answer. Reading width is the transcript box. Gap is the distance from the citation control to the composer. The mobile navigation occupies a row.

| Viewport | Sidebar before → after | Reading width before → after | Gap before → after |
| --- | --- | --- | --- |
| 390 × 844 | Mobile | 358 → 358 | 147 → 24 |
| 1024 × 900 | 195 → 174 | 739 → 777 | 299 → 24 |
| 1280 × 720 | 224 → 188 | 800 → 850 | 107 → 24 |
| 1440 × 900 | 224 → 188 | 800 → 850 | 280 → 24 |
| 1920 × 900 | 224 → 188 | 800 → 850 | 271 → 24 |

- At 1280 the Russian headline now uses two lines and the Kazakh headline fits without splitting a word. The folded corner and the highlighted date relate the example to its excerpt. The held sign-in action explains access. Only the authored example links a section to a deadline.
- The scoped deadline tab differs from the all-course page. A tentative check stays in place until an ID-matched receipt arrives. On failure the original state returns and retry reuses the request key. Four sample tasks still fit at 390 × 844.
- Chat follows new messages only at the end. Request counts come from the usage endpoint. Near-limit feedback starts at 80 percent. A missing count can be retried. The server controls availability. Short landscape, interrupted source reveals, a retained draft and selection, and a delayed reply while reading older history were checked.
- Three shared durations govern icon changes, the moving tab indicator and source entry. The source highlight reveals its background while the text is readable. Profile save uses one confirmed pulse, a fixed-width control and a live announcement. The upload bar uses acknowledged bytes and switches to indeterminate processing. Busy lists delay their visual placeholder. Native disclosures keep their summary in place and animate where supported.
- The sheet has native scrolling, Escape and a visible close action. No custom drag, spring, blurred text, continuous shimmer, artificial progress or page entrance sequence. The API returns complete messages. Pending feedback covers the wait. Reduced motion disables transitions.
- In a local delayed-response sample, two animation frames after dispatch showed the pending save, open reader and selected documents tab in 19–55 ms across Chromium and WebKit at 390 and 1440. These observations are client feedback only.
- Integration CI caught an intermediate contrast failure on theme restoration. Frame samples during the switch reproduced a 1.08 minimum on mobile. Foreground and background now switch together before paint. Only the icon crossfades. The landing tests sample contrast before, during and after the switch and after reload.

## Validation boundary

Local production-mode build, Playwright, Node tests, backend pytest, disposable PostgreSQL/PostgREST, compatibility, cohort and closed-stage checks follow the repository workflow. The default frontend JS and CSS gzip total increased about 2.1 kB since the review. No package or service configuration changes. No separate lint or type-check script is defined.

Chromium and WebKit used 320, 375, 390, 430, 768, 1024, 1280, 1440, 1920 and short landscape, EN/RU/KK and both themes. Axe ran at 390 dark and 1440 light in all three languages. Chromium's native 200 percent zoom was checked separately on the entrance, thread, deadlines and report in a disposable browser profile. Physical devices, software keyboards and screen readers remain unverified.

Local response fixtures and a closed-stage HTTP run with synthetic accounts cannot establish hosted OAuth, provider billing or real operator access. Track hosted results and exact revisions in the release PR. Keep the main PR in draft until the protected integration candidate, account roles, provider, PDF/DOCX, session revocation, report cohort and both CSV exports have been verified. No data or schema migration is required by this frontend change. For a critical regression confirm release ownership and compatibility before restoring the previous immutable frontend and API pin. Verify domain revision, workspace health and access again and use a reviewed revert PR. Never roll back user data.
