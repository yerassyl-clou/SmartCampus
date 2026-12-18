# V2 User Stories and Acceptance Traceability

**Baseline:** Approved V2 scope mirrored in `AGENT_PLAYBOOK.md` ·
**Priority control:** 9 Must / 1 Should / 1 Could / 1 Won't this cycle.
**Evidence status:** The test IDs below are planned acceptance cases, not
proof that a hosted release passed. See the evidence notes after the table.

| ID | Priority | User story and concise acceptance criterion | Planned owner(s) | Planned verification |
|---|---|---|---|---|
| US01 | Must | As a guest, I can explore a clearly labeled synthetic course, syllabus, deadlines and bounded demo chat without reading or writing personal workspace data. | Danaya, Ratislav | T01 |
| US02 | Must | As an eligible external user, I can register through Google, return to my session after reload/new tab and sign out; invalid, stale or unverified credentials are denied. | Danaya, Ratislav, Yerassyl | T02/T03 |
| US03 | Must | As a signed-in user, I can create, open, rename and delete up to 10 owned courses, retain them between sessions and not access another account's courses. | Danaya, Ratislav, Gleb | T03/T04 |
| US04 | Must | As a course owner, I can upload authorized PDF/DOCX within the approved limits, see processing/error/duplicate states, retry safely, open a source locator and delete the document and its derived evidence. | Danaya, Gleb, Ratislav | T05-T08 |
| US05 | Must | As a course owner, I can ask a bounded question about one course, receive validated exact citations or an explicit insufficient/error/rate-limit result, and reopen chat history without cross-course or cross-owner data. | Ratislav, Gleb, Danaya | T09-T11 |
| US06 | Must | As a student, I can manage course deadlines with provenance; a date extracted from a source remains a candidate until I confirm it, and relative dates are not guessed. | Ratislav, Gleb, Danaya | T12 |
| US07 | Must | As a user, I can review the privacy notice, sign out, request account deletion and have access revoked with owned data isolated during deletion. | Ratislav, Gleb, Danaya | T13 |
| US08 | Must | As a student, I can use responsive keyboard-accessible screens, light/dark themes and EN/RU/KK with loading, empty, success, error and denied states. | Danaya | T14 |
| US09 | Must | As an authorized reviewer, I can inspect protected, privacy-safe aggregates and CSV with real users separated from guests/tests and unavailable values shown as unknown. | Yerassyl, Gleb, Ratislav, Danaya | T15/T16 |
| US10 | Should | As a student, I can optionally search across my own courses while the same owner isolation and query limits apply. | Gleb, Ratislav | Optional; no dedicated T-case assigned in V2 |
| US11 | Could | As a student, I can optionally provide structured feedback; any future general-answer mode is labeled and never presents fabricated source citations. | Ratislav, Danaya | Optional; no dedicated T-case assigned in V2 |
| US12 | Won't this cycle | Teams/Graph, OCR, institutional partnership and other future integrations are explicitly outside this cycle and are not represented as delivered. | No owner assigned | Out of scope this cycle |

## Mapping corrections and evidence limits

- **US02** is external Google sign-in/session return, not private-profile
  editing.
- **US05** is grounded course chat with exact source citations, not a
  generic chat-only story.
- **US07** is personal-data control, not chat.
- The V2 contract names T01-T16 for applicable Must stories. Those IDs
  describe the acceptance plan. They do not mean every case ran or passed.
- FINAL-02, FINAL-03 and FINAL-07 contain scoped design/local/disposable
  evidence for some behaviors. They do not establish end-to-end hosted
  acceptance. FINAL-18 reports no verified live release or pilot snapshot as
  of 14 December 2026.
- Recipient confirmation from Danaya is pending. This file is a proposed
  FINAL-15 crosswalk for review, not a change to her independently owned
  FINAL-02 deliverable.

**Source:** `docs/final-exam/AGENT_PLAYBOOK.md`, approved V2 stories and
acceptance cases; `docs/final-exam/handoffs/FINAL-18.md`.
