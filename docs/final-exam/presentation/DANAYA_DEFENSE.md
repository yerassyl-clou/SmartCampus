# Danaya Aliyeva • defense notes, 14 December 2026

For Yerassyl’s [20-slide plan](https://github.com/yerassyl-clou/SmartCampus/blob/6a314d49a5c81f3a3a8ad822ea3c6409e6cd95b7/docs/final-exam/submission/PRESENTATION_HANDOFF.md). Times are targets for rehearsal. The coordinator controls the official deck. Use the [two guest images and captions](VISUALS.md) with their synthetic label intact.

## Presentation cues

**Slides 5–6 · 45 seconds before Gleb.** “A student sees a deadline in an answer. How can they check it before planning their week? We put the source next to the answer. A student can open the syllabus section, compare the exact wording and return to the same question. On a phone, the course has separate document, chat and deadline views. The interface switches between English, Russian and Kazakh while the original source keeps its wording. Our backlog separates grounded answers, story five, from personal data control, story seven. We test them separately because a correct answer alone tells us nothing about who can read it.”

**Slide 11 · 28 seconds.** “My frontend work covers the guest walkthrough, course and deadline controls, and the connection to the workspace service. We checked both phone and desktop layouts. In the example, the student can open the citation with a keyboard and return to the answer. On the protected Preview, routing passed, but the service still reports demo-only readiness. Private persistence needs a separate check.”

**Slide 12 · shared 10 seconds.** Danaya says “I’ll trace the answer to its source.” Ratislav introduces the deadline and release mode. Return here after the seven-minute presentation.

## Demonstration and questions

| Time | Action and narration |
| --- | --- |
| 0:00–0:12 | Start the coordinator’s extracted [file 05](https://github.com/yerassyl-clou/SmartCampus/pull/63#issuecomment-7692864845) with `python3 run_demo.py` before the talk. Use [the protected synthetic Preview](https://smartcampus-frontend-ce3j7g8b9-yerassyl-clous-projects.vercel.app/demo) only with approved access, or start the local synthetic build at /demo. Identify the authored example and open Design Research. |
| 0:12–0:25 | Play the sample question. Point to November 30 and the citation. Avoid implying a live provider call. |
| 0:25–0:42 | Open section 3 with Enter. Read the requirement for a research question and two interview prompts. Close with Escape. |
| 0:42–0:50 | Select Deadlines. Hand over to Ratislav for 50 seconds, leaving 3:20 for questions. |

If connectivity fails, use the rehearsed local guest build or the approved FINAL-20 recording. If neither runs, use the two labeled images and describe the interaction as a walkthrough. Verify access on the defense computer first. The [operator check](https://github.com/yerassyl-clou/SmartCampus/pull/54#issuecomment-7614109494) covers the protected route, not classroom permissions.

## Questions to rehearse

- **How do you know the answer is grounded?** In this replay the answer and excerpt were written together. A live answer requires owned retrieval, a stable source locator and a matching excerpt. We still need the real parser and provider checks.
- **Why keep the quote in English?** Translating the original would make direct comparison harder. We localize the interface and label the source separately.
- **How do you test persistence?** Create data with one permitted account, sign out, start a clean session, then reopen it. Check a second owner cannot read or change it. A disposable store tests client behavior only.
- **What does an interrupted upload prove?** Local Chromium resumed at byte 6,291,456 and recovered an identical 10,000,000-byte PDF. We still need private Storage, parsing, duplicate handling and cleanup on the approved stage.
- **Why are there no usage numbers?** The pilot needs public GO. An unavailable aggregate stays unknown. Compare SQL, API, UI and CSV on one cutoff and cohort before reporting real adoption.
- **What did you contribute?** Review the [course](https://github.com/yerassyl-clou/SmartCampus/pull/54), [chat and backlog](https://github.com/yerassyl-clou/SmartCampus/pull/60) and [pilot preparation and report](https://github.com/yerassyl-clou/SmartCampus/pull/61) evidence. Explain one design decision and one test you can defend. Codex assisted with code, tests, localization, evidence and drafts. Confirm personal work and actual time before presenting.

Danaya must approve the wording, contribution and photo permission. Yerassyl checks the template, instructor-equivalent access, the four-person timed run and precise Teams cutoff. Each participant uploads all ten English files individually and retains their own receipt.

The [coordinator’s script](https://github.com/yerassyl-clou/SmartCampus/blob/6a314d49a5c81f3a3a8ad822ea3c6409e6cd95b7/docs/final-exam/submission/DEFENSE_SCRIPT_AND_REHEARSAL.md) governs the joint presentation. The proposed 18 December 20:00 Almaty rehearsal awaits Danaya’s confirmation. See [individual evidence and AI disclosure](../contributions/DANAYA-2026-12-14.md). Only verified evidence available before upload belongs in the submitted files. Later approved observations require a separate dated follow-up.
