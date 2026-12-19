# SmartCampus HTTP API v2.1.0

Base path `/api/v2`. The fixture catalog (`docs/final-exam/contracts/api-v2-fixtures.json`) gives synthetic exchanges and case-mapped negative examples across `T01–T16`. UUIDs in the examples are deterministic identifiers, never credentials. The catalog describes the target interface; a fixture is not evidence of a deployed route.

## Envelope, Headers and Idempotency

- Success responses return `{data, request_id}` (`application/json`) or CSV (`text/csv`) for `/admin/metrics/export`.
- Failure responses return `{error: {code, message_key, retry_after_seconds?}, request_id}`.
- All `/api/v2` responses include `Cache-Control: no-store`.
- JSON control requests are capped at `65,536` bytes (`413 body_too_large`) and non-empty bodies require `Content-Type: application/json` (`415 json_required`).
- File bytes go directly from the browser to private Supabase Storage via TUS after an authorized reservation. Upload ceiling is `10,000,000` bytes inclusive (`413 upload_size_limit_exceeded`).
- Collection pagination uses opaque `cursor` + `limit` (default `20`, max `50`), returning `{items, next_cursor}`.
- Every mutation (`POST`, `PATCH`, `DELETE`) requires a UUID `Idempotency-Key` header scoped to `(actor, method, route)`: identical input replays the recorded result; conflicting payload returns `409 idempotency_conflict`; concurrent in-flight chat send returns `409 send_pending`. Do not send a second provider request after `503 provider_timeout`.

## Versioned Session, Consent and Producer Alignment (v2.1.0)

- **Session (`GET /api/v2/session`):** Returns `{role, verified, allowed_mode, current_notice_version, notice_version, consent_state, prefs}`. `current_notice_version` identifies the active server notice (configurable via `SMARTCAMPUS_NOTICE_VERSION`, default `v2.0.0`); `consent_state` is `"accepted"`, `"stale"`, `"declined"`, or `"missing"`. `notice_version` holds the active accepted version when `"accepted"`, the latest prior accepted version when `"stale"` (or `"declined"` after a prior version), or `null` when never accepted. `prefs` holds `{locale, theme}`.
- **Consent (`POST /api/v2/session/consent`):** Accepts `{notice_version, accepted}` when `notice_version == current_notice_version` — both acceptance (`accepted: true`) and saved decline (`accepted: false`) persist `(owner, notice_version, accepted)` and return `200 {"accepted": <bool>}`. Only stale or mismatched `notice_version != current_notice_version` returns `422 consent_invalid`. Protected routes return `403 consent_required` unless `notice_version == current_notice_version` and `consent_state == "accepted"`.
- **Courses (`GET /api/v2/courses`, `/courses/{id}`):** Course objects include `{id, name, document_count, created_at}`; the `GET /courses` collection also exposes `{owned_count, course_limit: 10}`.
- **Exact Source Locator (`GET /api/v2/documents/{id}/source?chunk_id=...`):** Accepts optional `chunk_id` UUID query parameter so chat citations and deadline candidates resolve their exact cited section (`{document_id, chunk_id, page_or_section, quote}`). Unknown, foreign, or cross-document `chunk_id` returns `404 resource_missing`.
- **Messages (`GET /api/v2/threads/{id}/messages`, `POST .../messages`):** Every message item carries `role` (`"user"` or `"assistant"`). Assistant messages carry `kind` (`"grounded"` or `"insufficient"`), `locale` (`"en" | "ru" | "kk"`), `text`, and `citations`.
- **Deadlines & Candidates:** Every deadline response (`GET /deadlines`, `POST /courses/{id}/deadlines`, `PATCH /deadlines/{id}`, `POST /candidates/{id}/confirm`) includes `state` (`"upcoming" | "due_today" | "overdue" | "completed"`) and `origin` (`"manual" | "document"`). Every candidate item in `GET /courses/{id}/candidates` includes `{id, course_id, title, date, literal, source}`. Relative expressions such as `"Week 8"` keep `date: null` and return `422 explicit_date_required` if confirmed.
- **Protected Admin Metrics (`GET /api/v2/admin/metrics`, `GET /api/v2/admin/metrics/export`):** Protected by `admin_required` (`403` for non-admin/student, `401` if unauthenticated) and `Cache-Control: no-store`. JSON `{meta, metrics}` and CSV export share the exact `snapshot_id`, `as_of`, `release_id`, `timezone` (`Asia/Almaty`), `observed_from`, `classification`, `source_version`, and per-metric `{metric, from, until, value, denominator, availability, limitation}`. Unavailable sources return `value: null`, `denominator: null` (blank cells in CSV), never `0`.

## Legacy Endpoints & Reference Links

Legacy `/api/health`, `/api/chat`, `/api/deadlines`, and `/api/feedback` retain their existing shapes for local baseline fixtures. A legacy answer cannot establish V2 citation provenance. Public-demo replay serves authored examples only (`mode: "demo_example"`), never accepts real uploads, and never signs students in.

Canonical sample: `Design Research`, `research-brief-due`, `section 3`, `2026-11-30`, locales `en`, `ru`, `kk`, stories `V2-US01…09`. See the approved Product, API, Data and Resource Contract in ClickUp and historical `docs/API_CONTRACT.md`.
