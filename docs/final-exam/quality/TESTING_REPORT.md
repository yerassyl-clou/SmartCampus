# 16 December · Release qualification and test report

**HOLD public release. Local synthetic demonstration available.** No hosted stage release or rollback manifest has been accepted for this combined candidate, and `FINAL-03`/`05`/`07`/`09`, `FINAL-17`, and `FINAL-20` gates remain open. The local demo and isolated synthetic fixture remain the only verified runtime paths.

EV-FINAL-14-01 (Historical baseline): Original main `6c328b2` passed 129 backend tests; on the 30 Nov `FINAL-11` fixture revision (`a24ea7cb8d0c234468a0858047fb29c52f15a385`) plus initial `FINAL-14` regression test, 142 backend tests passed with one Starlette deprecation warning.

EV-FINAL-14-02 (Historical frontend baseline): `npm ci` installed 28 packages, `npm run build` passed, and Chromium Playwright passed 85 cases in 20.4 s on `6c328b2`. Separate combined checkpoint runs on `#54`/`#60`/`#62` (`25 service tests`, `104` / `34` scoped Chromium cases) remain non-additive local synthetic observations outside hosted qualification.

EV-FINAL-14-03 (16 December stacked remediation): Reconciled and updated `FINAL-04` (`9df9119`, `F04-CONTRACT-01`), `FINAL-08` (`c00d314`, `F13-CONSENT-01`), and `FINAL-11` (`aff14e6`, `F11-SOURCE-01`). Locally on macOS Python 3.9.6: `python3 backend/tests/test_v2_contracts.py` passed `5/5` (`0.001 s`), `python3 docs/final-exam/pilot/check_metrics.py` passed `19/19` (`0.006 s`), and `py_compile` passed on all modified v2 route/test modules. Full Python 3.12 `pytest` (`test_v2_workspace.py`, `test_v2_dates.py`, `test_v2_chat.py`, `test_v2_release.py`) and Node 22 Playwright run in GitHub Actions `.github/workflows/final-ci.yml` when PRs `#55`–`#58` are pushed (external GitHub write credentials are required to push).

The 16-case breakdown in `cases.csv` against candidate `aff14e6` remains `1 PASS*`, `9 PARTIAL`, `6 BLOCKED`. A row's revision is the implementation under test (`aff14e6`); `FINAL-14` contributes `test_v2_release.py`, `06-testing-report.pdf`, `07-risk-and-issue-register.pdf`, and editable source `docs/final-exam/submission/sources/build_reports.py`.
