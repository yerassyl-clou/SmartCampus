# FINAL-08 handoff · v2.1.0

H-FINAL-08-R · Ratislav → FINAL-10, FINAL-11, FINAL-12, and FINAL-13 · ready (consent contract) / blocked (`F08-STORE-01`) · 2026-12-16T15:40:00+05:00.

`quality/WORKSPACE_API_QA.md` documents the mounted `/api/v2` workspace API, versioned notice consent (`F13-CONSENT-01`), and fixture-only storage boundary (`F08-STORE-01`).

Contract & route remediation (`F13-CONSENT-01`):
- `GET /api/v2/session` returns `{role, verified, allowed_mode, current_notice_version, notice_version, consent_state, prefs}` (`SMARTCAMPUS_NOTICE_VERSION`, default `v2.0.0`).
- `POST /api/v2/session/consent` persists `(owner, notice_version, accepted, updated_at)` in SQLite, returns `{"accepted": body.accepted}`, and rejects stale/mismatched `notice_version` with `422 consent_invalid`.
- `consented` dependency enforces `state["notice_version"] == state["current_notice_version"]`, raising `403 consent_required` on missing, declined, or stale consent across restarts and version rollovers.
- Added synthetic restart, decline, and rollover (`v2.0.0` → `v2.0.1`) regression coverage in `backend/tests/test_v2_workspace.py`.

Next operation: `FINAL-11` inherits the updated consent boundary; Danaya (`FINAL-10`/`12`) and Yerassyl (`FINAL-13`) can verify `check_consent.py` with the `SMARTCAMPUS_NOTICE_VERSION` wire contract.

## 19 December 2026 · Upstream pin reconciliation (for FINAL-13)

- Merged `main` (`5b96728`): pins Gleb's accepted `#68` (`c9c5832`, `SCHEMA_V2`, migrations `001`/`002`), `#69` (`ff76bcb`, merge `96f682c`, `INGEST_V2`, migration `003`, local 10,000,000-byte cap), `#70` (`5b96728`, `contracts/DATA_OPS_V2.md` `v2.7.0`, migrations `007`/`008`), and Yerassyl's `#74` (`80816c6`, `backend/app/routes/session.py`, migrations `004`/`005`, owner-only Google OAuth on protected Preview).
- Draft `#75` (`30b3db7`, `private-document` Edge Function): isolated synthetic lab proof only (lab paused); **not consumed or enabled** until `#75` is approved and merged.
- Note on routing: this branch mounts synthetic `/api/v2` via `application.py` (`c00d314` tested in the `#58` stack on Python `3.12.16`). Do not merge `origin/main`'s `#74` `session_router` directly onto `/api/v2/session` without reconciling the single `/api/v2/session` owner route. `F08-STORE-01` remains fail-closed (`503 storage_unavailable`) until durable PostgreSQL wiring and hosted restart/two-account verification run on an approved `FINAL-05` environment.
