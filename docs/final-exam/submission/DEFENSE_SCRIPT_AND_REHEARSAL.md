# SmartCampus defense script and rehearsal plan

Draft for the 14 December 2026 checkpoint, Asia/Almaty. Exact deck: `defense-draft/10-final-presentation-dec14-danaya-format.pptx`, SHA-256 `6ab661b17c9575874c6cca323b79b10987e344d9d040399cbcb677ddd9c7d740`. These timings are targets, not evidence that a rehearsal took place. The 20-slide editable presentation is held privately outside Git. Slide numbers below refer to that deck. Do not present the guest example as a live, service-backed workspace.

## Seven-minute presentation

**Slide 1 — Yerassyl, 0:10**

Good morning. We are Yerassyl, Danaya, Gleb and Ratislav. Today we will show how SmartCampus connects student questions to course documents.

**Slides 2–4 — Gleb, 1:10**

Students often receive instructions in several places: course documents, messages and learning platforms. Finding the current requirement and checking its source takes attention away from the work itself. SmartCampus brings course material, a source-linked answer and a deadline view together. Our intended users are students working from course documents. The product question is whether they can find an instruction, trace it back to its source and return to their work later. The guest walkthrough uses authored example material; it does not demonstrate a measured reduction in study time.

Our business case is a bounded academic pilot under a zero-dollar operating cap. The planned pilot targets are 10 exploratory, 20 target and 30 stretch verified students after release approval. Those are targets, not results; registration alone does not establish active use. Paid upgrades, OCR and Teams integration are outside this release.

**Slides 5–6 — Danaya, 0:45**

A student sees a deadline in an answer. How can they check it before planning their week? We put the source next to the answer. A student can open the syllabus section, compare the exact wording and return to the same question. On a phone, the course has separate document, chat and deadline views. The interface switches between English, Russian and Kazakh while the original source keeps its wording. Our backlog separates grounded answers, story five, from personal data control, story seven. We test them separately because a correct answer alone tells us nothing about who can read it.

**Slide 7 — Gleb, 0:20**

We prioritized the core course workflow and its release controls first. Citations, deadline confirmation and private ownership are central; broader intake, OCR and paid expansion can follow. The sequence protects the student workflow from being presented as complete before its data and access controls are qualified.

**Slide 8 — Yerassyl, 0:20**

The protected demo works, but service integration and recovery remain open. Public launch is on hold. We review the package on December 19 and submit by December 20. Recruitment through December 27 depends on approval.

**Slide 9 — Gleb, 0:30**

The sprint plan assigned integration, interface, ingestion and qualification work across all four owners. The figures shown are the planned estimates from the 8 December replan, not confirmed actual effort. Integration depends on compatible schema, API and interface inputs; independent qualification follows an exact candidate. The team still needs to reconcile actual hours and the latest task estimates with the owners.

**Slide 10 — Yerassyl, 0:20**

On December 14, ClickUp showed 21 final sprint tasks. Three were done, fourteen in progress and four still to do. The image shows the wider 97-task board captured offline on December 11. File four separates those two snapshots.

**Slide 11 — Danaya, 0:28**

My frontend work covers the guest walkthrough, course and deadline controls, and the connection to the workspace service. We checked both phone and desktop layouts. In the example, the student can open the citation with a keyboard and return to the answer. On the protected Preview, routing passed, but the service still reports demo-only readiness. Private persistence needs a separate check. The pictured file 05 screen is a local authored guest example.

**Slide 12 — Danaya and Ratislav, 0:10**

Danaya: I will trace the answer to its source. Ratislav: I will show the deadline and explain the release mode.

**Slide 13 — Ratislav, 0:32**

The slide reports the 8 December fixture candidate: 142 backend tests and 94 Chromium tests passed, as did the frontend build. These figures apply to that pinned candidate and do not prove that the hosted services are ready. Health returned OK and readiness reported demo-only. A later or changed candidate needs its own relevant checks.

**Slide 14 — Ratislav, 0:27**

The release remains on hold. The outstanding controls include accepted schema and adapters, private storage, two-account ownership isolation, persistence, and hosted backup and recovery. The upload contract must also enforce the agreed ten-million-byte boundary. Independent qualification and an operator decision are required before release.

**Slide 15 — Gleb, 0:25**

The approved operating cap is zero dollars. The historical financial case is a classroom projection, not verified revenue or actual expenditure. We still need each owner to confirm actual effort and the operator to reconcile provider billing. Those missing actuals should remain visible in the financial report.

**Slide 16 — Yerassyl, 0:20**

Our performance ledger supports only a partial readout. It records dated checkpoints, but the accepted daily series needed for a reliable burnup or burndown is still pending. We will not invent a completed-scope trend or a schedule variance from incomplete data.

**Slide 17 — Ratislav, 0:24**

Our process lesson is to agree early on schema, API, interface and test inputs, then record the exact revision and reviewer at each handoff. We also learned to treat recovery and the offline demo as explicit rehearsal items. The retrospective is a draft until the team confirms it.

**Slides 18–19 — Yerassyl, 0:39**

Today we can show a synthetic course walkthrough and protected application routes. Public enrollment and live analytics remain unavailable while release is held. Our next decision depends on an accepted service candidate, recovery evidence, independent qualification and operator approval. The team contribution slide identifies each area of work; each person still needs to confirm their contribution and AI disclosure and approve their own photo. Thank you. We will now demonstrate the guest flow and take questions.

## Five-minute demonstration and questions

Before the timer starts, extract file 05 and run `python3 run_demo.py`. Open the printed local address and select **Try the demo**. Preload the approved recording separately. Keep the walkthrough within 100 seconds even if a fallback is needed.

- **0:00–0:50, Danaya:** Open the guest sample course and authored answer. Point to November 30 and the citation. Open section 3 with Enter, read the research question and two interview prompts, close with Escape, then select Deadlines. State that the sample is synthetic and no live provider call is shown.
- **0:50–1:40, Ratislav:** Show the sourced deadline. Explain that the protected preview is demo-only and that durable accounts and private service-backed data have not been qualified. If the demo fails, switch to the approved recording within the remaining demo time and identify it as a recording.
- **1:40–5:00, all:** Questions. Suggested routing: Gleb for the business case and planning; Danaya for the user experience; Ratislav for test and risk evidence; Yerassyl for integration, release and submission. Say “not yet verified” when evidence is missing.

## Four-person rehearsal and final checks

1. All four confirm the proposed 18 December slot at 20:00 Almaty or agree on an alternative before 19 December and test the defense computer, audio, network, presentation fonts and screen sharing. No meeting has been scheduled or held by this document.
2. Each presenter approves their contribution statement and AI disclosure, supplies an approved real photo, and confirms the team number. Gleb and Yerassyl reconcile actual time and costs. Obtain the accepted performance series and retrospective from the responsible owner.
3. Run the full seven-minute talk with a timer and record actual transition times. Run the five-minute demo/questions block separately, then test the local recording from the same computer without network access. Log date, participants, actual times, failures, owner and retest result; do not mark a run complete before it happens.
4. Verify instructor-equivalent access to the board, protected preview and all links. Confirm that the recording is approved for reuse and the sample content contains no private data.
5. On 19 December, review the current ten-file index, open every file and editable source, reconcile accepted revisions and pending claims, and confirm the Teams cutoff with the instructor. On 20 December, each member uploads the complete set individually and retains their own private receipt.

**Pending inputs:** official team number and Teams cutoff time on 20 December; four approved photos, contribution confirmations and AI disclosures; accepted financial actuals and performance series; a current board capture if available; instructor-equivalent access; successful offline playback and a real timed rehearsal. Update the deck and this script if the 14 December release status changes. Live DAU/MAU must include the actual observation window and eligible denominator, and must not be invented while the pilot is held.

## Questions from Danaya’s handoff

- **How is the answer grounded?** The replay answer and excerpt were authored together. A live answer still requires owned retrieval, a stable locator, a matching excerpt, and real parser and provider checks.
- **Why retain the source in English?** The interface is localized while the original wording remains available for direct comparison.
- **How is persistence tested?** Reopen data after sign-out in a clean session, then check that a second owner cannot read or change it. A disposable local store tests client behavior only.
- **What did the interrupted upload show?** Local Chromium resumed at byte 6,291,456 and recovered an identical 10,000,000-byte PDF. Private Storage, parsing, duplicate handling and cleanup still need approved-stage checks.
- **Why no usage figures?** Public GO is pending. Unavailable aggregate metrics remain unknown; compare SQL, API, UI and CSV on the same cutoff and cohort before reporting adoption.
- **What did Danaya contribute?** The evidence records frontend, source navigation, course and deadline workflows, guarded chat integration and defense preparation. Codex assisted development, testing and documentation. Danaya must confirm her statement and actual time.

Source: Danaya’s defense and contribution handoffs at `e1746ad27730493fb649b79f7be144b002b1f54e` and FINAL-12 QA at `5c18a0793af1f919de1056f536c01a0af4b00fd8`. File 05 is the offline guest prototype; FINAL-12 local synthetic service captures and protected Preview checks are separate evidence. None establishes hosted production use.
