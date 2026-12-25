# P0: verified useful ordinary Auto/local answers

Independent candidate from exact #138
`0cc5117c3eb0d4cd5f3e3321055e7989d0994ed8`, tree
`d321ec427292794dd28a4d19896c4da3e3e31160`. It does not apply or deploy
anything to main/production. This is distinct from the partial OCR backend
and Dot4's chat/menu/SAFE work.

## Provenance and causal baseline

The owner-provided WIP ZIP `SmartCampus-QA-Patches-Handoff-20261225.zip`
was downloaded and verified against SHA-256
`4918ca92446c5002bf9ecf2778e437ec12afdaebccf04054b9c9977d7a05fea3`.
All four listed per-file checksums passed. Only the assigned
`sc-d4-prereq-grade-138-UNREVIEWED.patch` and
`sc-general-locale-138.patch` were applied here, both cleanly. The provided
synthetic F1 and language test sources were retained, not a ground-up
alternative parser.

Independent before/after control: on a clean detached #138, adding only
the supplied synthetic test definitions and **not** the runtime patches:
- four real DOCX/native-PDF F1 variants failed the source/scope assertion;
- of nine real DOCX ordinary prototype-usability question / UI language
  combinations, the three matching languages passed and six crossed
  combinations failed.
This is the supplied synthetic F1 reconstruction. The archive does not
include the original production/QA document. No original student material
or private hosted record was accessed, so do not claim a live F1 replay.

## Intended safety and acceptance boundary

- Exempt only the exact current-course "Пререквизиты: не предусмотрены"
  metadata, not a prerequisite's syllabus, other named course, stale scope,
  foreign owner or ambiguous selection. Never reinterpret a different
  document as the selected source.
- Verify the course-level published assessment and exact distinct literal
  percentages. F1 synthetic 25/35/40 adds to 100; attendance >70 is a
  threshold, never a grade. A proven sum is not proof of all policies.
- A narrowly proven incomplete published grade breakdown uses only the
  available exact values with explicit missing/full-breakdown warning,
  no inferred remainder, no false complete or arbitrary nearest citation.
  Preserve the local partial qualification and no external eligibility
  for that result. Unsupported/unsafe/conflicting scope remains honest
  no-evidence/held, not a fabricated answer.
- Ordinary question grammar is independent of shell locale, constrained
  to exactly one full reviewed EN/RU/KK frame. Effective locale behavior,
  source validation and literal original-language citation are preserved.
  No new fuzzy matching or unrestricted provider route.
- For full OCR a combined citation may cover contiguous independently
  supported grade rows in one physical page only; do not cross unrelated
  text, blank/nonexistent page, another source, conflicting qualifier or
  duplicate quote. Native history must persist exact offsets/hash with
  authorized own-document citation readback and no extra external effect.
- Existing independent provider authority, marks, quota, consent,
  terminal status and no-repeat rules untouched. Do not bypass the
  local-first or owner selection gate to make a test pass.

## Integration handoff

P0 code is evaluated on exact #138 plus the two natural/grade/locale
deltas together, not on hosted DBs. Partial OCR backend is independent.
As observed at the start, #139 (64c529cc), #140 (f603d40c), #141
(3bdbc773), #142 (04c0fe81) were all open drafts; source diffs applied
sequentially cleanly on #138 in a separate no-push test checkout (tree
`207c1e7b177a9cada1341626e9b65d8cf676c74e`) and all three incoming
WIP patches passed apply-check against it. Final reviewed patch
compatibility must be rechecked, not inferred from the WIP.
Expected shared file is the additive CI fixture step, plus the existing
local assessor contract consumed by provider terminal recovery in other
drafts. Owner should verify exact final combined changes and rerun native
regressions. Do not change #139/#140/#141/#142/main, deploy, use hosted
data or provider APIs, or merge this source-only candidate.

Final test receipts and final combined apply-check will be pinned in the
draft handoff; broad product release remains Boss's responsibility.

## Exact local validation

The core fixture ran 129/129 with no skips on a fresh authenticated
loopback PostgreSQL 17.12 instance, actual ingestion and native API.
The ordinary fixture uses exact existing migration and API-role SQL; the
test-only TCP option verifies 127.0.0.1 and the fresh data directory with
a random SCRAM credential. Normal CI uses the existing Unix socket runner.
No migration or SQL guard is weakened.

- Six full F1 supplied synthetic ingestion variants (DOCX, native PDF,
  actual full-page OCR, each with two lab spellings), three native full
  Auto format tests and three native incomplete media variants × three
  languages. Exact owner-visible history and citation content/offset/hash
  replay, local_zero, no provider resolution/dispatch. An incomplete
  25/35 source stays explicitly partial/missing grading, with no 40/70/100
  inferred and no external eligibility.
- Nine question/UI combinations in synthetic real DOCX tests and nine
  actual native Auto combinations. Real second verified synthetic student,
  distinct owned DOCX/course/thread/grade values, both correct respective
  positives and reciprocal foreign document/thread selection/history
  denial without exposing citations. Prior accounted invalid recovery
  yields exactly one local pair and retained durable usage.
- Old pure focused: 503 passed + 34 subtests; 139 native skips in that
  explicitly pure invocation. Old native Auto/compose 45 passed and old
  native natural/grade groups 65 passed, run separately.
- New unconditional CI step uses JUnit evidence to require all 129
  core cases without skip/error/failure, including named ingestion,
  ownership, locale, recovery cases. It does not confuse an ordinary
  green job with executed native proofs.

### Exact F1 production-QA reproduction (synthetic source only)

Boss reported production QA returning needs_input/auto_source_conflict,
route none, no answer and zero usage on the English question
"How is the final grade calculated?". The original hosted document was
not provided or accessed. On the supplied fictional equivalent, the
actual native Auto handler/terminal path was rerun on byte-identical
DOCX, native PDF and OCR PDF across base and candidate, matching both
raw source SHA-256 and extracted text digest in all three cases.

- Base: 3/3 reproduced needs_input / none / auto_source_conflict,
  zero history messages and zero attempts/reserve/actual.
- Candidate: 3/3 completed / local / local_zero, two history messages,
  verified 25/35/40 sum 100, exact source citations, zero
  attempts/reserve/actual. Equivalent RU/KK calculations also succeed.
- Only complete, positively verified percentage calculation fields in
  clean grading scope count as complete; advice and compound/incomplete
  questions retain conservative partial status. Incomplete 25/35
  remains partial with missing grading and no external eligibility.
- Follow-up pure relevant regression: 289 passed; 99 native-only skips
  in that separate pure run. Exact core runner: 129 passed, zero skips.

### Independent HOLD follow-up: course-level grading proof

The exact previous draft head 726a22d46509a4e68bb2ca4201e5426bb1444ed8
incorrectly labeled a 25/35/40 DOCX table complete when its heading was
"Grading of the final project", "Assessment of lab work only" or
"Course credits". Real native Auto on these synthetic cases reproduced
completed/local/local_zero with an inappropriate overall-grade claim;
the original hosted source was not accessed.

The table reader now separates exact percentage arithmetic from verified
course-level semantics. Require a positive original, standalone heading
immediately preceding the actual table with exact heading citation; known
subordinate/credits/negative sections veto, numeric front-matter credits
do not. A nested heading or unknown table role cannot imply full grade:
when appropriate, exact individual values are explicitly not verified
as the overall course grade. The percentage reader also requires a
positive nearest original heading for complete status. No change to
provider admission, source ownership, or routes. Original F1 3/3 retains
complete with cited 25/35/40 and no provider calls. Native CI exercises
40 new scoped cases, including the three reported cases, intervening
subordinate/requirements/negated claims, unknown/nested scope, and
positive explicitly named current course grade.

Independent Astra additionally reproduced English bare-task and RU/KK
subordinate/negative-section counterexamples. The bounded task-heading
veto is persistent within the selected source root in all three languages;
legitimate numeric assessment component rows are not section headings.
Generic local-language grading headings cannot reopen an explicit credits
section; a positively course-named heading may re-establish scope.
A positive front-matter path is required for completeness: unrecognized
intervening sections stay partial, task-scoped grading/requirements/only
headings veto in EN/RU/KK, and ordinary numeric component values are
not section headings.
An explicit table/task/assessment role contradiction, even within a
typed course-description line, cannot be waived by a metadata label.
Bounded adjacent original table-suffix contradictions also veto; a
separate later assignment section or the ordinary attendance note is not
misclassified as an overall grading table.
