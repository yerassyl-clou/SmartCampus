# FINAL-19 handoffs

**Owner:** Gleb Yurtayev · **Evidence cutoff:** 18 December 2026,
Asia/Almaty · **State:** Ready for independent review; not accepted.

## H-FINAL-19-09 · File 09 input to Danaya

| Field | Record |
|---|---|
| From / to | Gleb Yurtayev → Danaya Aliyeva |
| State | Ready for recipient check; not sent/accepted in ClickUp or PR |
| Contract/version | User-provided FINAL-19 task contract plus `docs/final-exam/ARTIFACT_SCHEMAS.md`; no semantic contract version was supplied. Packet version: owner draft v1. |
| Artifact | `docs/final-exam/submission/08-financial-and-resource-management-report.pdf` |
| SHA-256 | `00f28b3843d3c012ad2ddd3a6fc99e0b670839c9c4c12d342b7d1a3135f51a14` |
| Editable source | `submission/sources/08-financial-resource-management-report.md`; generator `submission/sources/build_08.py`; input rows `finance/FORECAST.csv`, `finance/ACTUALS.md`, `monitoring/BURNUP.csv`, `monitoring/DAILY_PERFORMANCE.csv` |
| Related material | `monitoring/PERFORMANCE.md`, `monitoring/EVENT_TIMELINE.md`, `monitoring/RETROSPECTIVE.md`, `contributions/TEAM_CONTRIBUTION.md`, `evidence/FINAL-19/EV-FINAL-19-01.md` |
| Producer revision | Local worktree baseline HEAD `96f682c82864184012dab4e3e62f0e0e2e51e89b`; files are uncommitted. No exact PR #43 head/producer SHA was verified. |
| Deadline | Historical acceptance deadline 2026-12-02 12:45 Asia/Almaty has elapsed. The current recipient-check due time was not supplied. |
| Next operation | Danaya independently verifies row counts, source classifications, chart units, conclusions and output shape before reusing in file 09. Record exact consumer SHA and acceptance/limitations; do not cite this envelope as recipient approval. |
| Recovery | If FINAL-15 or owner confirmations remain missing, keep projection labeled historical, values unknown, actions proposed, and file 09 status `awaiting recipient check`. Append later evidence with its own date. |

### Data envelope for file 09

- **FINAL task series:** 21-task denominator; 11 Dec and 14 Dec 13:46
  snapshots each show 3 Done / 18 not Done. The 14 Dec status breakdown is
  14 In Progress and 4 To Do. No later exact snapshot is available.
- **Historical SIS89 series:** 8 development SP; accepted 0/8 at 30 Oct EOD,
  1/8 at 2 Nov EOD, 8/8 at 3 Nov EOD, 8/8 at 4 Nov 12:42 interim; 4 Nov EOD
  unknown. This is not the FINAL task count.
- **SIS6–7:** 13 planned SP; provisional 16-SP capacity; delivered actual
  unknown. Do not mix with SIS89 or FINAL task points.
- **Files/units:** `BURNUP.csv` names the series, dates, units, scope,
  accepted count, remaining count, classification, source and notes.
  `DAILY_PERFORMANCE.csv` has 15 source-linked dated records, with owner
  minutes blank/unknown. `EVENT_TIMELINE.md` has 14 dated events.
- **Retrospective:** P-01 to P-03 include proposed owner(s), measurable
  exit criteria and pending confirmation. They are not agreed actions.
- **Effort/cash:** exam cap USD 0 is not observed spend; cash, provider
  quota, actual human minutes, variance and contribution shares are
  unknown. No arithmetic uses synthetic data as actuals.

## H-FINAL-19-21 · File 08 and evidence package to Yerassyl

| Field | Record |
|---|---|
| From / to | Gleb Yurtayev → Yerassyl Babayev |
| State | Ready for independent review; recipient decision pending |
| Contract/version | FINAL-19 task contract and artifact schemas; owner draft v1 |
| Artifact / checksum | File 08 PDF SHA-256 `00f28b3843d3c012ad2ddd3a6fc99e0b670839c9c4c12d342b7d1a3135f51a14`; editable sources and normalized inputs listed above |
| Intended use | FINAL-21 integration of finance, performance, actuals, limitations and owner evidence; do not mark accepted or complete without independent verification |
| Deadline | Historical 2026-12-02 12:45 Asia/Almaty; elapsed. Current receiving date not specified. |
| Next operation | Verify FINAL-15 dependency, source hashes and evidence mode; review the PDF and files; document accepted revision or requested changes and the actual board disposition. |
| Recovery | If owner confirmations/receipts are unavailable, retain null/unknown. Do not substitute planned hours, $0 cap, the 14 Dec snapshot or coordinator-only usage for project actuals. |

## Verification and release limits

The PDF was generated locally from its editable Markdown and normalized CSV.
The source report, build command and deterministic checks are in
`submission/sources/`. Exact PDF and input hashes, expected/observed results
and local evidence mode are in
`evidence/FINAL-19/EV-FINAL-19-01.md`.

The worktree is not a published PR revision. The reviewed PR #43 source head
in the task record (`90d412440b31710298aa1e2bb22361007c4825cb`) differs from
the current local baseline; this packet must not be presented as if merged
there. The FINAL-15 acceptance gate, team responses, both consumer checks
and the formal reviewer decision remain outstanding.
