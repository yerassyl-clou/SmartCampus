# P0 / D4-OCR-06: held partial-PDF local excerpt backend

Base #138: `0cc5117c3eb0d4cd5f3e3321055e7989d0994ed8`, separate branch
`integration/dot3-partial-ocr-backend`. Continues the original
`sc-partial-chat-138-HELD-backend.patch`; frontend, ordinary Auto/Chat,
provider routing, OCR ingestion worker, source-proof writers and database
schema are unchanged. No deployment, hosted read/write, real student data,
new key, quota adjustment, real consent or inference request was made. This is
first-party partial OCR evidence retrieval, **not AI or Ready source support**.

## Native/source boundary

- Reuses existing `smartcampus_private.partial_pdf_ocr` / `finish_partial_pdf_ocr`
  and the currently verified own registered workspace actor/session/consent.
  A native incomplete upload stays `failed` (`document_ocr_partial`); no
  ordinary ready-source metadata, chunks, document text manifest or complete
  source proof is created. DOCX/ordinary complete PDF ingestion remains on
  its existing path. This candidate adds no new migration, privilege or OCR
  change. The existing partial table grant and full-manifest reader grant
  must both be available; otherwise no new search capability is advertised.
- `GET /courses/{course}/documents` exposes the existing partial coverage
  metadata and, only for the exact eligible PDF, an optional `receipt`. The
  v2 opaque receipt binds document UUID, upload intent UUID, original source
  SHA, page count, exact sorted missing pages and SHA256 of the exact
  **ordered JSONB chunk manifest**, computed in the same database read (`sha256`
  of `p.chunks::text`, UTF-8). No additional raw excerpt payload in the list;
  existing native per-owner/global partial capacity bounds its digest work.
  Same-header changed chunks, new intent/document, deletion or leaving failed
  state invalidate old evidence. The existing owner-only read-only
  `/documents/{document}/partial-source` viewer is not changed. Missing
  manifest grants preserve the original coverage/viewer, without search
  receipt. A malformed manifest may expose a version header but the search
  endpoint independently rejects it (409); a header is not Ready proof.
- The two new reads revalidate the exact owner+course+document+intent and
  failed PDF format, expected SHA where present, text upload registration,
  failed/positively-expired-and-original-absent state, nondeleted parent,
  no ordinary Ready metadata or visible ordinary chunks. Native trusted
  partial writer already rejects existing complete manifests before insertion;
  ordinary manifest RLS intentionally only exposes Ready sources. No new
  privilege to inspect hidden rows or mutate derived text. Full retained
  chunks are checked for exact shape, canonical page/row locator, ordered
  pages, length bounds, and complement to the explicit missing-page set.
  The version is recalculated under the same source/parent locks. No
  arbitrary source or filename fallback. Only after owner/source proof
  succeeds may the request acquire the shared local-only concurrency stripe;
  stale, foreign and Ready sources do not occupy it. No AI/student/provider
  quota is consulted or debited.
- The bounded selector returns at most three complete, literal safe lines
  (≤500 characters each) for conservative recognized single-intent questions
  about objective, overview, deadline, topics, assignments, grading or
  attendance. No generated/translated answer, inferred date, extracted task,
  calculated grade, or claim about unavailable pages. Foreign course,
  prompt directive, unrelated question, compound/unsupported scope, malformed
  coverage and unsafe/cancelled/example-qualified evidence are withheld.
  **#144 HOLD correction:** bare catalogue identities (including Unicode
  Cyrillic/Kazakh codes and a split same-page code/title), and explicit
  syllabus or code/title labels must match the selected exact name and
  consistent code. Explicit competing, unknown code-only, incomplete or
  ambiguous identities deny the whole selected source; an initialism is
  insufficient. Example/reference/appendix/stale/uncertain scope, including
  finite plural/multilingual reference and prerequisite headings, is
  quarantined across all following retained lines/chunks and missing-page
  gaps. Even a partial `Prerequisites: None` heading is not a root. Generic
  headings or a same-name example title cannot reset it. Only a positively
  named exact current-course root, or adjacent current-syllabus marker and
  exact title on one retained page, can re-establish a current segment;
  when a code is known, the positive reset also requires that exact code.
  Existing nearby-qualifier veto remains within that segment.
  Unqualified retained p1/p3 excerpts still work but remain partial; the
  absent p2 neither supplies evidence nor silently reopens scope.
  Bounded scan ≤256 KiB / 350 ms; when too large/slow, return
  `search_limited`, never a half-scanned answer. Question grammar recognizes
  RU/EN/KK independently of the UI locale. No fallback to Auto, ordinary chat
  or a provider, and no persistent transcript, message receipt, usage ledger,
  assistant attempt, activity event, ordinary citation or history write.
- Exact citation re-open supplies the original temporary question/locale and
  version, chunk index, half-open character offsets and quote digest. The
  server re-runs the same bounded selection against the same current
  source/coverage and accepts only an exact selected literal line. The
  SHA-256 digest binds the source version and exact locator/offset/text; it
  is unkeyed, not a signature or proof that a particular earlier HTTP response
  was issued. No persisted citation issuance/receipt. Re-open returns only
  the verified quote, not unrelated neighboring text or an ordinary chunk ID.

## Dot4 frontend integration contract (not implemented here)

All paths below are under `/api/v2`, using ordinary verified workspace API
credentials and JSON only. The document list still has `status: "failed"`,
with optional `partial_ocr: {page_count, missing_pages, receipt?}`. Only an
explicitly selected **failed** PDF with a valid current receipt can open this
separate temporary local-only question flow. Missing receipt means existing
partial viewer only. Never let the selected partial PDF become Ready or
externally eligible, regardless of `is_syllabus`. Never silently select a
Ready sibling, switch to Auto or initiate another route on a failure.

**Search**

`POST /courses/{course}/documents/{document}/partial-search`

```json
{"receipt":"<64 lower-case hex from this selected document>","question":"Какая цель курса?","locale":"ru"}
```

Strict body: question 1–180 characters, locale `en`/`ru`/`kk`, no extra
keys or history/context. No idempotency key or thread is needed for this
read-only operation. The existing #138 verified transport nevertheless
requires a UUID for every POST: Dot4 must map only the two exact new POST
paths (no query string) into its verified allowlist and either exempt these
strict read-only requests or generate a transient per-request UUID to satisfy
that transport; backend ignores the header and writes no receipt. Do not
reuse a persistent/ordinary chat send key. The old `partialCoverage` mapper
in `ServiceCourseDocuments.jsx` reads only page count/missing pages and
ignores optional extra `receipt`, so the old viewer's contract remains
compatible by code inspection, not an executed browser test. Dot4 must
retain/validate the optional receipt in its new mapper.
The standard success envelope is `{data,request_id}`.
`data` has these exact fields:

```text
id: document UUID
receipt: opaque 64 lowercase hex
page_count: actual PDF page count
missing_pages: exact sorted missing page integers
locale: requested reply/UI locale
status: partial_excerpt | no_matching_excerpt | search_limited
mode: local_only
source_kind: partial_pdf_ocr
complete: false
saved: false
citations: [ { chunk_index, locator, page, quote_start, quote_end,
               quote, quote_sha256 } ]
```

`citations` is 1–3 lines only with `partial_excerpt`, empty otherwise. `page`
comes from the exact canonical `page:N` or `page:N,row:M` locator. Quote is
original-language plain text; no HTML/Markdown rendering or translation.
Offsets are Python Unicode character positions (not JS UTF-16 positions);
copy the values unchanged, never regenerate offsets or a hash in UI.

**Citation re-open**

`POST /courses/{course}/documents/{document}/partial-citation`

```json
{"receipt":"<same receipt>","question":"Какая цель курса?","locale":"ru","chunk_index":0,"quote_start":0,"quote_end":46,"quote_sha256":"<exact response digest>"}
```

Use the original temporary question and locale plus exact returned proof,
not a newly typed/media-translated question. Strict body only. Success is the
same metadata (`id`, `receipt`, `page_count`, `missing_pages`, `locale`,
`status:partial_excerpt`, `mode`, `source_kind`, `complete:false`,
`saved:false`), single `citation` with exact fields and `excerpt` equal to
`citation.quote`. Do not refer to ordinary `/source` or persist these as
normal cited messages; there is no ordinary `chunk_id`.

Both new success paths return `Cache-Control: private, no-store` (the outer
boundary may normalize to `no-store`) and `Vary: Authorization`. Errors use
the standard `{error:{code,message_key},request_id}` envelope and no-store:

| Result | Client handling |
|---|---|
| `200 partial_excerpt` | Show recovered literal lines and actual source page/locator; clearly incomplete and not saved. |
| `200 no_matching_excerpt` | No matching excerpt **in recovered pages**; never say full PDF lacks this fact. |
| `200 search_limited` | Local scan could not complete safely; no answer or fallback. Optional explicit user retry only. |
| `404 resource_missing` | Source unavailable/deleted/foreign/not eligible, or required legacy grants absent. Drop stale receipt/transcript and refresh own list if appropriate. |
| `409 partial_source_changed` | Current version differs. Invalidate all old temporary turns/citations; refresh selection. Never replay automatically. |
| `409 text_incomplete` | Invalid retained manifest; no source substitution or partial answer. |
| `409 partial_citation_unavailable` | Proof no longer selected/invalid; no invented citation and no ordinary source fallback. |
| `429 chat_rate_limit` | Local concurrency only (not exhausted AI quota); no automatic retry. |
| `422 invalid_request` | Correct payload/length/locale. |
| `401/403` | Existing session/consent/workspace rules; clear inaccessible temporary material. |
| `503 storage_unavailable` / existing safe service error | Cannot verify source now; no inference or false success. |

Show the missing-page disclosure for every temporary question and citation,
including no-match/limited responses. e.g. EN “Only recovered PDF pages are
available. Missing page(s): 2. Local excerpts, not a complete answer. Not
saved.” RU “Доступны только восстановленные страницы PDF. Отсутствуют:
2. Локальные фрагменты, не полный ответ. Не сохраняется.” KK “PDF-тің тек
қалпына келтірілген беттері қолжетімді. Жетіспейтін беттер: 2. Жергілікті
үзінділер, толық жауап емес. Сақталмайды.” Never infer absent page content,
treat a date as a complete official task schedule, or show a complete syllabus
answer. Render quote and locator as escaped/plain text; display original
language even when shell/question differs.

Keep the question/result/citation transcript in temporary component memory
only. No LocalStorage/sessionStorage/offline cache, durable thread/history,
Auto admission, provider operation, usage event, citation persistence or
Ready badge. Clear on owner/session/logout, course/document/thread selection,
receipt change, reload/reopen/Back or source invalidation. Key in-flight
responses by exact owner/course/document/receipt and request generation;
ignore late responses after navigation, logout or reupload. Prompt/launch
only by explicit user action in this mode. Reupload creates a distinct
selected document/intent; old document is not automatically the new source.
If the user explicitly reselects an old still-owned failed partial document,
only its current receipt may be queried. Deleted/transitioned sources are
invalidated natively. No inference, external opt-in or ordinary message POST
is allowed from this local-only lane.

## Local QA / held release gates

- `backend/tests/test_partial_pdf_search.py`: actual readable scanned page 1
  objective, deliberately unreadable scanned page 2, native-text page 3
  project deadline, synthetic mixed PDF through existing native reserve,
  consume, processing lease and actual ingestion/partial writer. Existing
  ready DOCX and full-source reader remain unaffected. Genuine local
  registered owner and separate verified student/session, actual owner RLS,
  consent, receipt and HTTP routes (synthetic verified-claims injection only,
  not real external Google login). Exact quotes/locator/page and 6 questions
  × 3 shell locales; separate RU/KK literal source tests. Actual old grant
  fallback, source format/hash, no ordinary chunks/complete source proof;
  cross actor/course/document; missing/malformed page coverage; foreign
  course, unsupported/unsafe question, forged citation; same-header changed
  ordered chunks; native expired-original release; deletion, reupload and
  lifecycle discard; stale receipt/session/consent; actual local advisory
  stripe 429 and no foreign stripe acquisition. Snapshot hashes across
  ordinary history, Auto, AI and provider ledger/attempts, activity receipts,
  documents/chunks/manifests/partial rows/intents prove read-only search and
  citation. No external requests or provider budgets exercised.
- Existing `SMARTCAMPUS_POSTGRES_TEST=1` Unix-domain fixture is used in CI.
  Explicit `SMARTCAMPUS_PARTIAL_TCP_TEST=1` creates a new private 127.0.0.1
  PostgreSQL cluster with random SCRAM, verified exact data directory and
  loopback address, no external DSN/key. Test-only CI addition is an
  unconditional dedicated closed-stage step adjacent to the existing native
  fixture step: the entire module must produce exactly 71 distinct passing
  JUnit cases, including both real native endpoint tests and the named HOLD
  regressions, with no skips/failures/errors. It uses the existing Unix lab
  with `SMARTCAMPUS_POSTGRES_TEST=1` and checks PostgreSQL is installed.
  No later provider/local-recovery workflow hunk is changed; independently
  review this shared workflow delta when combining with other branches.
- #144 earlier head `0cfe64c9aff2de5eee5fd95ec788bb79017b5ff3` reproduced
  three false-positive responses (HTTP 200 `partial_excerpt` on bare foreign
  code + objective, distant `Example only` + objective, and an example on p1
  leaking into p3 across missing p2) on actual local native routes. This
  correction checks those three plus Cyrillic/Kazakh and labeled identities,
  ambiguous title/code, cross-gap split, competing later root, all additional
  plural/multilingual reference, historical and prerequisite headings,
  exact coded/current named positive recovery,
  genuine p1/p3 and exact formerly forgeable citation denial. After patch:
  all three held cases `200 no_matching_excerpt` and empty citations;
  same-receipt forged exact line re-open `409 partial_citation_unavailable`.
  Both native tests ran on fresh disposable PG17.12, with exact read-only
  snapshots. **71/71** focused cases, no skips; **147 passed**, no skips,
  including existing partial OCR/ingestion/percentage-quality regressions.
  The prior broader source-proof and Auto/natural regression run was
  **193 passed, 55 skipped** (unchanged older Auto/natural native fixture
  needs local PostgreSQL 16; not a claim that those native cases ran here).
  Reproducible focused command:
  `SMARTCAMPUS_PARTIAL_TCP_TEST=1 python -m pytest -q backend/tests/test_partial_pdf_search.py`
  with local PG binaries on PATH. The native test never uses a hosted DSN.
- Installed migration/grants, real managed Auth/hosted environment, UI
  temporary local-only state and end-to-end browser behavior remain held.
  Dot4 must prove actual selected source, missing-page disclosure, escaping,
  citation proof match, reupload/navigation/logout/in-flight guards and no
  history/provider fallback. Combined #139/#140/#141/#142, locale and P0
  diff review by Boss is separate. No deployment or new production flags;
  no migration needed by this candidate beyond the already existing native
  partial OCR schema/grants. Do not promote partial to Ready to fix a UI bug.
