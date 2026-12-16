# Offline baseline

At main `6c328b24f77e54f4e4efc0d520d1ce973510ac78`, Python 3.12 ran `python -m pytest backend/tests -q`: 129 passed with one Starlette deprecation warning. Merged `origin/main` (`512ce6c5fcf4142aafbe7c6811f7e166aaaa258a`) on 2026-12-16 to incorporate `docs/final-exam/pilot/check_metrics.py` and keep `.github/workflows/final-ci.yml` running `pytest backend/tests -q`, `check_metrics.py`, and frontend build/Playwright checks offline without Groq secrets or Auth projects.

Added `backend/tests/test_v2_contracts.py` to validate `docs/final-exam/contracts/api-v2-fixtures.json` (v2.1.0) against `#54` and `#60` client decoder invariants, `FINAL-18` JSON/CSV metrics parity, `Cache-Control: no-store`, and case-mapped negative responses across `T01–T16`. Local Python 3.9.6 verified `test_v2_contracts.py` (5/5) and `check_metrics.py` (19/19); full Python 3.12 and Node 22 CI results are recorded on PR `#55`.
