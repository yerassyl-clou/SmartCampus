# SmartCampus HTTP API v2.0.0

Base path `/api/v2`. The fixture catalog gives one synthetic exchange per operation. UUIDs in the examples are deterministic identifiers, never credentials. The catalog describes the target interface; a fixture is not evidence of a deployed route.

Return `{data,request_id}` on success and `{error:{code,message_key,retry_after_seconds?},request_id}` on failure. All responses use Cache-Control: no-store. Accept JSON control requests only, at most 64 KiB. Files go directly to private Storage after an authorized reservation. Upload ceiling 10,000,000 bytes. PR #43 currently uses 10 MiB; operator must reconcile both guards before enabling uploads.

For a private operation derive the actor from the verified server session. A missing or expired session returns 401; insufficient consent or role returns 403; a missing or another owner's object returns 404. Reject invalid input with 422. Bound collection pages to 20 by default, maximum 50, with opaque next_cursor or null. Mutations require a UUID Idempotency-Key scoped to actor, method and route. Replay the same outcome for identical input; conflicting input returns 409. Do not send a second provider request after an uncertain timeout. Classify quota exhaustion as 429 and unavailable integrations as 503.

Legacy /api/health, /api/chat, /api/deadlines and feedback retain their existing shapes. V2 adds session/consent, course ownership, document source locators, per-thread messages, candidate confirmation and role-protected aggregate reporting. A legacy answer cannot establish V2 citation provenance. Public-demo replay may show authored examples only; it never accepts real uploads or signs students in.

Canonical sample: Design Research, research-brief-due, section 3, 2026-11-30. Locale en, ru or kk. V2-US01…09. See the approved Product, API, Data and Resource Contract in ClickUp and the historical docs/API_CONTRACT.md.
