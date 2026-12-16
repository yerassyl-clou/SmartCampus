# FINAL-11 · Ratislav’s delivery

Owner: Ratislav Ovchinnikov. Candidate parent revision: `1760228` (merged `codex/final-08-workspace-api`). Updated 2026-12-16T15:50:00+05:00 (`F11-SOURCE-01` remediation). Exact candidate head, run and eventual merge are tracked separately on pull request `#57`.

## Evidence and speaking notes

`quality/AI_SERVICE_QA.md` and the v2 chat, document and date tests show the synthetic API behavior.

`F11-SOURCE-01` resolved in synthetic QA: `GET /api/v2/documents/{id}/source` accepts optional `chunk_id` under active consent and `(owner, document_id)` binding (preserving document-level preview fallback when omitted), `POST /threads/{id}/messages` returns `role: "assistant"`, and two-section chat + date candidate regressions cover non-first-chunk excerpts. Guest examples cover three locales, and confirmed dates retain document origin.

Show the linked evidence and identify its test environment before presenting the result.

## Outstanding verification

`F11-PROVIDER-01` remains open on purpose (`503 storage_unavailable` / `503 provider_unavailable`): bind the accepted G07/G09 storage and quota services (`FINAL-03`/`05`/`07`/`09`) before enabling a provider or any hosted personal-data path.

Codex (2026-11-30) and Antigravity (2026-12-16) assisted with implementation, checks and evidence preparation. Human effort and independent confirmation remain unknown.

Baseline prior to 2026-12-16 update: `d9454be65cad2d866f9bc9506b2bd73d52a76205` in [run 46460548583](https://github.com/yerassyl-clou/SmartCampus/actions/runs/46460548583) (139 backend tests passed prior to 12-16 edits; updated CI verification runs on PR `#57` push). The planned active owner estimate is 185 minutes; actual human time is unknown.
