# 19 December · Release qualification and test report

**HOLD public release. Local synthetic demonstration available.** Upstream `main` (`5b96728`) now merges `#68` (`c9c5832`), `#69` (`ff76bcb`/`96f682c`, offline-accepted 10,000,000-byte cap), `#70` (`5b96728`, `DATA_OPS_V2 v2.7.0`), and `#74` (`80816c6`, owner-only Google OAuth on protected Preview). Draft `#75` (`30b3db7`) verified private 10,000,000-byte delivery and consent checks only on a separate paused synthetic lab, not in-app browser UI. `FINAL-17` release sign-off and `FINAL-20` defense-device playback/examiner-access gates remain open.

EV-FINAL-14-01 (Historical baseline): Original main `6c328b2` passed 129 backend tests; on the 30 Nov `FINAL-11` fixture revision (`a24ea7cb8d0c234468a0858047fb29c52f15a385`) plus initial `FINAL-14` regression test, 142 backend tests passed with one Starlette deprecation warning.

EV-FINAL-14-02 (Historical frontend baseline): `npm ci` installed 28 packages, `npm run build` passed, and Chromium Playwright passed 85 cases in 20.4 s on `6c328b2`. Separate combined checkpoint runs on `#54`/`#60`/`#62` (`25 service tests`, `104` / `34` scoped Chromium cases) remain non-additive local synthetic observations outside hosted qualification.

EV-FINAL-14-03 (19 December PM remediation & CI separation):
- Historical CI: `#55` `6167dcc` (`46461559463`), `#58` `137bc7e` (`49789613919`).
- Prior 19 Dec pushed CI: `#55` `9df9119` (**no run** — `.github/workflows/pull-request.yml` vs `final-ci.yml` rename conflict), `#56` `dc5b47f` (`50471923705`), `#57` `f9d44ae` (`50471944409`), `#58` `c04ea9d` (`50471076231`). CI does not render PDFs or qualify hosted/rollback.
- Updated local stack merged on `origin/main` (`5b96728`), pending push & exact-head CI: `#55` `364cfb3` (`pull-request.yml` + `requirements.txt` + consent decline/stale + distinct `chunk_id` `...0006`), `#56` `3900952` (preserving `#74` `session_router` on `GET`/`DELETE /api/v2/session`), `#57` `dd36e06` (idempotent legacy `deadlines.origin` upgrade + idempotent confirm retry test). Local Python `3.12.16`: **`210 passed, 1 skipped, 1 warning in 2.37s`** + `check_metrics.py` **`19/19`** + `cases.csv` **`16 rows x 8 fields` (`1 PASS / 9 PARTIAL / 6 BLOCKED`)**. `T12` stays qualified `fresh/local` until `dd36e06` passes exact-head CI.

The 16-case breakdown in `cases.csv` remains **`1 PASS*`, `9 PARTIAL`, `6 BLOCKED`** (unchanged; zero rescoring). `FINAL-14` contributes `test_v2_release.py`, `06-testing-report.pdf`, `07-risk-and-issue-register.pdf`, and editable source `docs/final-exam/submission/sources/build_reports.py` reconciled with `#72` (`4dd1bc0`) canonical risks `RSK-V2-01`…`RSK-V2-08` and `US07`.
