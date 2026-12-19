# FINAL-14 handoff · v2.1.2

H-FINAL-14-R · Ratislav → FINAL-15, FINAL-17, FINAL-20, FINAL-21 and Yerassyl · updated 2026-12-19T16:08:00+05:00.

`quality/cases.csv` (`16 rows x 8 fields`, `T16` quoted; `1 PASS* / 9 PARTIAL / 6 BLOCKED`), `TEST_PLAN.md`, `TESTING_REPORT.md`, `ISSUE_LOG.md`, `TECHNICAL_DEBT_LIST.md`, `submission/06-testing-report.pdf`, `submission/07-risk-and-issue-register.pdf`, and `build_reports.py` reflect the 19 Dec PM review round (merged `main` `5b96728`; local heads `#55` `364cfb3`, `#56` `3900952`, `#57` `dd36e06`; `T12` qualified `fresh/local`; `US07` acknowledgment pending).

Observed locally on Python `3.12.16` (`backend/requirements.txt`): `pytest backend/tests -q` passed `210 passed, 1 skipped, 1 warning in 2.37s`, `check_metrics.py` passed `19/19`, and deterministic double-build PDF SHA-256 digests (`06`: `42c38838be162f9398cdc749272b57939da6deecb0f9703ca93ba2250c58b468`, `07`: `562054cbc55938bfe3631169d57a26778a6cc2489dd558f5d92cdc93eba489d3`). Historical CI: `#55` `46461559463`, `#58` `49789613919`. Prior 19 Dec pushed CI: `#55` `9df9119` (no run), `#56` `50471923705`, `#57` `50471944409`, `#58` `50471076231`. Exam-assembly candidates only; **HOLD public release**.

Next operation: Push PRs `#55`–`#58` for full Python 3.12 + Node 22 CI; Yerassyl supplies signed `FINAL-13`/`17` stage/rollback manifest after Gleb (`FINAL-03`/`05`/`07`/`09`) and Danaya (`FINAL-10`/`12`) integrate dependencies; team completes `FINAL-20` laptop playback/instructor access check and `FINAL-21` Teams upload.
