# SmartCampus defense script and rehearsal plan

Draft for the 14 December 2026 checkpoint, Asia/Almaty. These timings are targets, not evidence that a rehearsal took place. The 20-slide editable presentation is held privately outside Git. Slide numbers below refer to that deck. Do not present the guest example as a live, service-backed workspace.

## Seven-minute presentation

**Slide 1 — Yerassyl, 0:10**

Good morning. We are the SmartCampus team: Yerassyl, Danaya, Gleb and Ratislav. We will explain the problem, the product, our project decisions and the evidence behind the current release decision.

**Slides 2–4 — Gleb, 1:10**

Students often receive instructions in several places: course documents, messages and learning platforms. Finding the current requirement and checking its source takes attention away from the work itself. SmartCampus brings course material, a source-linked answer and a deadline view together. Our intended users are students working from course documents. The product question is whether they can find an instruction, trace it back to its source and return to their work later. The guest walkthrough uses authored example material; it does not demonstrate a measured reduction in study time.

Our business case is a bounded academic pilot under a zero-dollar operating cap. The planned pilot targets are 10 exploratory, 20 target and 30 stretch verified students after release approval. Those are targets, not results; registration alone does not establish active use. Paid upgrades, OCR and Teams integration are outside this release.

**Slides 5–6 — Danaya, 0:45**

The product vision is a workspace where a student can reopen course material and check where an answer came from. The guest objective is a responsive walkthrough with authored examples. The workspace objective is more demanding: a real sign-in, private ownership and durable data must be verified together. Our stories make the expected result observable. A student should be able to open a citation, confirm a suggested deadline, upload a permitted document privately and return to saved course changes. These are requirements; the demonstration does not establish that every service-backed story is complete.

**Slide 7 — Gleb, 0:20**

We prioritized the core course workflow and its release controls first. Citations, deadline confirmation and private ownership are central; broader intake, OCR and paid expansion can follow. The sequence protects the student workflow from being presented as complete before its data and access controls are qualified.

**Slide 8 — Yerassyl, 0:20**

The protected synthetic preview is an observed checkpoint. The service integration and recovery gates remained open at the 14 December checkpoint, so the public release is on hold. We will review the full submission package on 19 December; each team member is responsible for their own upload before the exam.

**Slide 9 — Gleb, 0:30**

The sprint plan assigned integration, interface, ingestion and qualification work across all four owners. The figures shown are the planned estimates from the 8 December replan, not confirmed actual effort. Integration depends on compatible schema, API and interface inputs; independent qualification follows an exact candidate. The team still needs to reconcile actual hours and the latest task estimates with the owners.

**Slide 10 — Yerassyl, 0:20**

ClickUp records ownership, dates, dependencies and linked evidence. At 13:46 Almaty on 14 December, the online final-exam tag contained 21 tasks: three Done, fourteen In Progress, four To Do and none in Review. This is a tagged subset, not the whole backlog. File 04 separately retains an 11 December offline screenshot. Verify access and screenshot reuse before defense.

**Slide 11 — Danaya, 0:28**

The guest interface is built with React and Vite and supports English, Russian and Kazakh. The screenshot shows an authored course example. Protected application routes have been checked, but durable workspace persistence, login and live AI are not established by this example. We distinguish the interface we can show from services that still need qualification.

**Slide 12 — Danaya and Ratislav, 0:10**

After the presentation we will open the sample course, follow a citation and show the associated deadline. The offline prototype runs locally with fictional material.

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

- **0:00–0:50, Danaya:** Open the guest sample course and the authored example answer. Open its citation and point to the matching source section. State that the sample is synthetic.
- **0:50–1:40, Ratislav:** Show the sourced deadline. Explain that the protected preview is demo-only and that durable accounts and private service-backed data have not been qualified. If the demo fails, switch to the approved recording within the remaining demo time and identify it as a recording.
- **1:40–5:00, all:** Questions. Suggested routing: Gleb for the business case and planning; Danaya for the user experience; Ratislav for test and risk evidence; Yerassyl for integration, release and submission. Say “not yet verified” when evidence is missing.

## Four-person rehearsal and final checks

1. All four confirm a mutually workable time before 19 December and test the defense computer, audio, network, presentation fonts and screen sharing. No meeting has been scheduled or held by this document.
2. Each presenter approves their contribution statement and AI disclosure, supplies an approved real photo, and confirms the team number. Gleb and Yerassyl reconcile actual time and costs. Obtain the accepted performance series and retrospective from the responsible owner.
3. Run the full seven-minute talk with a timer and record actual transition times. Run the five-minute demo/questions block separately, then test the local recording from the same computer without network access. Log date, participants, actual times, failures, owner and retest result; do not mark a run complete before it happens.
4. Verify instructor-equivalent access to the board, protected preview and all links. Confirm that the recording is approved for reuse and the sample content contains no private data.
5. On 19 December, review the current ten-file index, open every file and editable source, reconcile accepted revisions and pending claims, and confirm the Teams cutoff with the instructor. On 20 December, each member uploads the complete set individually and retains their own private receipt.

**Pending inputs:** official team number and upload cutoff; four approved photos, contribution confirmations and AI disclosures; accepted financial actuals and performance series; approved screenshot reuse; instructor-equivalent access; successful offline playback and a real timed rehearsal. Update the deck and this script if the 14 December release status changes. Live DAU/MAU must include the actual observation window and eligible denominator, and must not be invented while the pilot is held.
