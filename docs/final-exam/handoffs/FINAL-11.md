# FINAL-11 handoff · v2.1.0

H-FINAL-11-R · Ratislav → FINAL-12, FINAL-13, FINAL-14 and Yerassyl · updated 2026-12-16T15:50:00+05:00.

`quality/AI_SERVICE_QA.md` and the v2 chat, document, and date tests show the updated synthetic API behavior.

Resolved (`F11-SOURCE-01`): `GET /api/v2/documents/{id}/source` accepts optional `chunk_id` (enforcing consent + ownership + document binding while keeping document-level fallback), and `POST /threads/{id}/messages` returns `role: "assistant"`. Verified against two-section chat and date candidate regressions and direct `check_consent.py`-style Python invocation.

Next operation (`F11-PROVIDER-01`): Bind the accepted G07/G09 storage and quota services (`FINAL-03`/`05`/`07`/`09`) before enabling a provider or any hosted personal-data path. Confirm PR `#57` CI run before consuming this candidate.
