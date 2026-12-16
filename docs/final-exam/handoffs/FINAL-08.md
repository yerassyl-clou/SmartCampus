# FINAL-08 handoff · v2.1.0

H-FINAL-08-R · Ratislav → FINAL-10, FINAL-11, FINAL-12, and FINAL-13 · ready (consent contract) / blocked (`F08-STORE-01`) · 2026-12-16T15:40:00+05:00.

`quality/WORKSPACE_API_QA.md` documents the mounted `/api/v2` workspace API, versioned notice consent (`F13-CONSENT-01`), and fixture-only storage boundary (`F08-STORE-01`).

Contract & route remediation (`F13-CONSENT-01`):
- `GET /api/v2/session` returns `{role, verified, allowed_mode, current_notice_version, notice_version, consent_state, prefs}` (`SMARTCAMPUS_NOTICE_VERSION`, default `v2.0.0`).
- `POST /api/v2/session/consent` persists `(owner, notice_version, accepted, updated_at)` in SQLite, returns `{"accepted": body.accepted}`, and rejects stale/mismatched `notice_version` with `422 consent_invalid`.
- `consented` dependency enforces `state["notice_version"] == state["current_notice_version"]`, raising `403 consent_required` on missing, declined, or stale consent across restarts and version rollovers.
- Added synthetic restart, decline, and rollover (`v2.0.0` → `v2.0.1`) regression coverage in `backend/tests/test_v2_workspace.py`.

Next operation: `FINAL-11` inherits the updated consent boundary; Danaya (`FINAL-10`/`12`) and Yerassyl (`FINAL-13`) can verify `check_consent.py` with the `SMARTCAMPUS_NOTICE_VERSION` wire contract. `F08-STORE-01` remains separate and held pending accepted `FINAL-03` schema and `FINAL-05` Supabase authorization.
