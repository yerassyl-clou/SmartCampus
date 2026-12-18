# Product Backlog

**Baseline:** Approved V2 story set · **As of:** 18 December 2026
**Status:** Priority baseline for review; acceptance state is not implied by
rank or by a planned test ID.

## Prioritization method

MoSCoW is retained from the approved V2 baseline. Must stories are ordered
first by user journey and release dependencies: safe guest entry and
identity, owned course/data lifecycle, source-backed use, deadline/privacy
controls, accessible UI, then evidence about real use. Should/Could/Won't
items are not release blockers for this cycle. A failed or unverified Must
does block the corresponding workspace release; it cannot be reclassified
as complete to meet a date.

| Rank | ID | MoSCoW | Backlog item / exit condition | Planned owner(s) | Dependency / planned check | Evidence state at 18 Dec 2026 |
|---:|---|---|---|---|---|---|
| 1 | US01 | Must | Labeled synthetic guest journey; no personal reads/writes; safe replay when live demo quota is exhausted | Danaya, Ratislav | Release profile; T01 | Design prototype evidence exists; integrated/public release not verified |
| 2 | US02 | Must | External Google sign-in, session persistence/return, sign-out; invalid credentials denied | Danaya, Ratislav, Yerassyl | FINAL-05 provider authorization; T02/T03 | Hosted provider acceptance not verified |
| 3 | US03 | Must | Owned course CRUD, persistence, isolation and 10-course cap | Danaya, Ratislav, Gleb | FINAL-03 schema/API; T03/T04 | Local schema evidence is scoped; end-to-end acceptance not confirmed |
| 4 | US04 | Must | Private bounded PDF/DOCX upload, parse states, duplicate/retry/source/delete | Danaya, Gleb, Ratislav | FINAL-03/07 contracts and FINAL-05; T05-T08 | FINAL-07 local/disposable evidence documented; hosted Storage/TUS not verified |
| 5 | US05 | Must | Course-scoped grounded answers, exact citations, history, bounded errors/quotas | Ratislav, Gleb, Danaya | FINAL-03/07 and provider authorization; T09-T11 | Current integrated hosted outcome not verified |
| 6 | US06 | Must | Deadline CRUD and provenance; extracted candidates require confirmation | Ratislav, Gleb, Danaya | Source locator and API; T12 | Test planned; current release outcome not verified |
| 7 | US07 | Must | Privacy notice, sign-out, deletion request/completion and access revocation | Ratislav, Gleb, Danaya | FINAL-03 lifecycle and authorization; T13 | Local schema controls do not establish hosted deletion acceptance |
| 8 | US08 | Must | Responsive accessible EN/RU/KK UI, themes and complete states | Danaya | Approved design/API; T14 | FINAL-02 local prototype checks documented; integrated runtime not verified |
| 9 | US09 | Must | Protected aggregates/CSV; tests/guests excluded and unknowns explicit | Yerassyl, Gleb, Ratislav, Danaya | Authorized live release and event/API/UI parity; T15/T16 | FINAL-18 says live release and metrics unavailable |
| 10 | US10 | Should | Optional cross-course search for the same owner only | Gleb, Ratislav | Must single-course retrieval; optional case, no dedicated T assigned | Deferred until capacity and Must acceptance |
| 11 | US11 | Could | Optional feedback; future general-answer mode clearly labeled and uncited | Ratislav, Danaya | Separate UX/privacy decision; no dedicated T assigned | Not in base release |
| 12 | US12 | Won't this cycle | Teams/Graph, OCR, partnership and other future integrations | Unassigned | Separate authorization, capacity and change decision | Explicitly deferred |

## Scope and evidence controls

- Priority counts: **9 Must / 1 Should / 1 Could / 1 Won't**.
- Planned test cases are not test results. A case becomes "passed" only with
  an exact revision, mode, command or procedure, expected/observed result and
  accessible evidence.
- The FINAL-15 mapping deliberately corrects US02, US05 and US07 to match
  the approved V2 contract. Danaya's recipient verification is pending.
- No approved scope change is recorded by this document. Keep optional
  features out of the release unless a separately reviewed change is
  accepted.

**Source:** `docs/final-exam/AGENT_PLAYBOOK.md`; `docs/final-exam/RUBRIC_MATRIX.md`;
`docs/final-exam/handoffs/FINAL-18.md`.
