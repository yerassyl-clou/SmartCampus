# Auto course composition P1 (source-only successor; held)

Rebased source-only on live 4b6fab without modifying the existing compact
Cloudflare quote-overflow authorization or count bound. The working
production build is unaffected. Keep **both** Auto flags disabled until the
exact combined successor is independently reviewed and protected Preview
is accepted. The earlier Chat V3 frontend chose Auto for every ordinary
non-QA composer when VITE_SMARTCAMPUS_AUTO_TURNS=1; backend disable alone
fell back to frozen local-only input. The new held successor exposes a
pre-dispatch user choice even when both flags are enabled: Auto local-first
(default, server decides exact intent/admission) or Full syllabus AI
(explicit existing validated /assistant/messages, original question,
selected current Ready document, current consent and quota). No UI
question classifier, speculative external re-routing, or automatic
downgrade after an accepted key. Each operation freezes its namespace and
key before any await; a mode switch only affects a new unsent question.
Pending Auto receipt readback is independent of the next mode; if the
prior status read fails in an existing thread, check again before sending.
Choice is in-memory per conversation and disabled while a send is pending;
consent withdrawal remains possible and prevents an unsent external
dispatch. A positively disabled Auto capability leaves the explicit legacy
choice available without automatically sending a local or external question.

This change admits one deterministic, course-bound composition family:
summary/outline/description/explanation of the selected course or syllabus
with exactly the four explicitly requested fields (objective, grading
breakdown, submission cutoff, closing deliverable). EN/RU/KK closed aliases,
ordering and separators are understood; extra instructions, unrelated course,
duplicate/missing/unknown list items and raw filename/question tricks never
gain this admission. No arbitrary topic, translation destination or broad
model classifier has been added. Explicit translations and other natural
questions still belong in the independently validated existing route.

The existing R4 manifest-backed course-scope proof is a necessary negative
boundary, not positive provenance. P1 requires a **closed known single-course
structure**: optional recognized syllabus root, one actual explicit course
title with at most one syntactically closed code, immediately following explicit course-level objective, then only
a coherent contiguous assessment table with optional total, and any exact
cutoff/deliverable in that order. All nonempty source lines must be accounted
for. An unknown ordinary heading after a positively proved title/objective
can expose only that early objective locally, never grade/cutoff/deliverable
from a later unproved scope; before the objective, abstain. Existing exact
unique whole-line citation/neighbor checks, coherent assessment table and
source conflict checks apply before any newly admitted local result or sender. Complete
summary facts are one atomic original-excerpt answer with actual citations
and zero external quota. Explanation is not called complete by literal
extracts. When proof is incomplete but the whole selected source satisfies this closed
positive structure and has no known ambiguity
or active prompt directives, the existing one-child runtime may run, with
the same source/owner/consent/admission and native reservation/mark/settle.
No extra continuity context is needed. Later subordinate/appendix/lab/week
scope cannot be assumed current: show only safe early partial evidence or
an actionable abstention, never a new external dispatch solely on that
unproved hierarchy. Known directive detection is the existing closed
instruction subset, not a guarantee that arbitrary hostile text is detected.

For a deterministically equivalent four-field Auto child, only the internal
validator question is mapped to the previously reviewed canonical outline.
Original user/provider text, effective response locale, private pin, consent,
source fingerprints, quotes, supported-fact and numeric/date rules are
unchanged. No new alias widens exceptional focused quote salvage; P0 compact overflow
remains gated by its original signed/isolated exact Cloudflare authority and
explicit private kwarg, independently of the mapped question. Otherwise
existing validation is untouched. Because multilingual field completeness
was not independently proved by the local assessment (or user requested an
explanation), a newly admitted Auto result that was validated grounded is
conservatively marked partial. No unsupported model claim is synthesized.
Known prewire/fully accounted failure can reuse the R2 exact same-parent
local writer; unknown delivery/usage is held and never automatically resent
or published.

No hosted config, API key, live inference, migration, protected Preview or
production operation is part of this source change. Exact combined review,
protected Preview and student usability acceptance remain necessary.
