# FINAL-04 handoff · v2.1.0

H-FINAL-04-R · Ratislav → Danaya, Gleb and Yerassyl · ready · 2026-12-16T15:35:00+05:00.

See `contracts/API_V2.md`, `contracts/api-v2-fixtures.json`, `backend/tests/test_v2_contracts.py`, and `quality/BASELINE_CI.md` for the v2.1.0 contract remediation (`F04-CONTRACT-01`) and offline verification.

Changes in v2.1.0:
- Added `current_notice_version` and `prefs` (`locale`, `theme`) to `GET /api/v2/session`, plus an unconsented `notice_version: null` scenario.
- Added `owned_count`, `course_limit`, `document_count`, and `created_at` to course fixtures.
- Added optional `chunk_id` locator query on `GET /api/v2/documents/{id}/source` (`F11-SOURCE-01`).
- Added `role` (`user` / `assistant`) to message fixtures (`#60 chatClient.js`), `state` to all deadline fixtures (`#54 ServiceWorkspace.jsx`), and `course_id` + `literal` (plus a `Week 8` `date: null` row) to deadline candidate fixtures (`#54 ServiceCourseDocuments.jsx`).
- Aligned `GET /api/v2/admin/metrics` and `GET /api/v2/admin/metrics/export` JSON + CSV parity (`snapshot_id`, `as_of`, `release_id`, `timezone`, `observed_from`, `classification`, `source_version`, null handling for `unavailable`) with Playbook §7 and `FINAL-18` `check_metrics.py`.
- Added case-mapped `negative_operations` covering `401`, `403`, `404`, `409`, `413`, `415`, `422`, `429`, and `503` across `T01–T16`.

Observed: `python3 backend/tests/test_v2_contracts.py` (5/5 passed) and `python3 docs/final-exam/pilot/check_metrics.py` (19/19 passed) on Python 3.9.6 locally; full Python 3.12 `pytest` and Playwright suite run via GitHub Actions CI on PR `#55`.

Next operation: `FINAL-08` and `FINAL-11` align backend routes to v2.1.0, and `FINAL-10`/`FINAL-12` consume the updated session, exact source, and admin metrics contracts.
