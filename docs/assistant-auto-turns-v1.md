# Auto turns v1: held, additive rollout

Default off. SMARTCAMPUS_AUTO_TURNS=1 admits the versioned sending path only
after the reviewed migration and protected smoke, not an Assistant/provider
approval. Existing endpoints and UI remain compatible. Disable the flag to
stop new Auto POSTs while preserving authenticated owner/thread status GETs,
confirmed history, and existing holds. Do not drop the receipt table as a
normal rollback. No Vercel, Supabase or provider operation is part of this
patch.

## HTTP contract

- POST /api/v2/threads/{thread}/turns, header Idempotency-Key: UUID,
  JSON {question, locale, document_id?, local_only?, include_recent_context?}.
  A repeated key with the exact body reads one receipt; a mismatched payload or
  thread is 409. A durable current generating read is 202, confirmed terminal
  receipt is 200, pre-accept rejection is the usual typed 4xx/429/503. The
  synchronous creation request can run the sole child; no background worker
  or service-to-service HTTP call is added.
- GET /threads/{thread}/turns returns {items,enabled}, up to ten newest,
  recent non-completed owner/thread receipts. The same path with
  Idempotency-Key is an exact lookup, while the opaque /turns/{turn_id}
  reads one existing row. Readback never resolves or calls a sender. A 404
  on unknown delivery is not permission to repost, downgrade, switch
  upstreams or infer no spend.
- Receipts include turn_id, state, route, question (null on completion),
  locale, document_id, exact atomic user_message_id and assistant_message_id,
  error_code, next_action, budget. Fetch the existing authenticated chat
  history/citations by authoritative IDs. Caller must not put text in URLs,
  persistent browser storage, or telemetry. Version v1 intentionally reports
  categorical budget state, not numeric credits. Shared provider capacity
  accounting remains in the existing implementation. A completed local
  legacy partial can have exactly `text_incomplete/upload_original` advice,
  also written into its answer for reload. If either message is removed,
  exact receipt readback is rejected/resource_missing/new_question with no
  question or pair IDs, while preserving historical budget; it cannot replay.

## Invariants and scope

Assesses a bounded selected current source using exact filename matching,
source chunks, locked integrity manifest and machine-readable structured
evidence. More than one plausible syllabus requires selecting a source. A
conservative whole-clause allowlist covers narrow exact fields and compound
exact forms. Unrecognized topical scope does not silently trigger a provider;
validation aims to abstain rather than mislabel sparse coverage as complete.
The broad recognized overview form does not claim local completeness.
All recognized course overview forms use the same manifest-backed R4
front-matter boundary and unique exact citation proof before structured
rendering, narrowly literal rescue or external eligibility. No ambiguous
foreign/stale/subsection course claim or generic lexical match is published
or forwarded. An intact contiguous legacy source may yield a labelled local
narrow-field answer, never an external claim; generic overview lacks the
manifest needed to prove course scope, so requests the original upload.
Missing or damaged source never fabricates a manifest.

The private child key is bound once by a committed parent transaction and is
never supplied by the browser. A request context pin compares owner, thread,
child identifier, current declared syllabus, manifest-backed source fingerprint
and exact child payload fingerprint during native preparation. The existing
AssistantService keeps auth, consent/recipient, release/OIDC, limits, durable
claim and settlement. External publication attaches both real message IDs
inside that same transaction; rollback cannot leave an acknowledged duplicate
pair. Explicit local-only never resolves an external service. Unknown delivery
stays unknown; no retry or new hold from parent. A definite pre-wire
failure or durable failed child with complete accounting can reuse the
existing first-party local recovery writer, same source/payload pin and
native local idempotency receipt. The original Auto source assessment is
repeated under source locks and must still provide useful verified partial
evidence; no lexical promotion or source replacement. Its actual message IDs bind into the parent
in the same transaction. A marked, accounted failed child reports
external_metered (local answer, no additional AI call); a proven never-sent
child reports local_zero. Uncertain, blocked, source drift, unaccounted
attempts or no safe local evidence cannot create a local pair. Private bounded
question text lives within the
account/thread privacy boundary, is cleared on successful completion, and
inherits hard-deletion cascades. UI list recovery covers 24 hours; no new
automatic retention job is claimed. No user data in logs or metrics.

**Prelaunch still required:** exact combined backend/Chat V3 CI, independent
review, protected Preview and real controlled synthetic provider/browser smoke
under current admission, mixed-version and rollback checks. No new provider,
key, quota, authorization or live endpoint change is implied.
