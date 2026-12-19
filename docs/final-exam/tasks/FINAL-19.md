# FINAL-19 · Close actual performance, finances and contributions

[ClickUp task](https://app.clickup.co/t/z8q7hby8e2) · Owner: Gleb Yurtayev ·
Reviewer: Yerassyl Babayev · Evidence cutoff: 18 December 2026, Asia/Almaty.

**State: Ready for independent review; board status remains In Progress.**
This is a late owner-prepared, evidence-limited packet, not an accepted
delivery. FINAL-15 is still an acceptance dependency. No reviewer decision,
recipient receipt, PR head or merge is claimed.

## Revision and dates

| Record | Observed value |
|---|---|
| Current worktree branch | `feature/FINAL-19-actual-performance` |
| Baseline repository HEAD | `96f682c82864184012dab4e3e62f0e0e2e51e89b` |
| Relationship to PR #43 | The reviewed PR revision in the task record is `90d412440b31710298aa1e2bb22361007c4825cb`; this worktree baseline differs. No current PR #43 head linkage or accepted producer SHA was verified. |
| Owner deadline | Updated guidance identifies 18 Dec 2026, 17:00 Asia/Almaty; the native historical task date was 2 Dec 2026, 11:45. Both dates are elapsed at the 18 Dec evidence cutoff. |
| Actual start/end and human minutes | Not instrumented; actual human effort is unknown. The 4–7 owner-hour estimate is not a timesheet. |
| PDF SHA-256 | `00f28b3843d3c012ad2ddd3a6fc99e0b670839c9c4c12d342b7d1a3135f51a14` |

## Scope and implementation

Prepared [file 08](../submission/08-financial-and-resource-management-report.pdf)
and its editable narrative, generator and normalized forecast. Added/reconciled
the FINAL-19 actuals ledger, daily performance, separate FINAL board-status series,
event timeline, retrospective proposals, four-owner evidence matrix, task
record, handoff, activity and contribution record.

The report keeps the historical financial projection separate from exam
actuals and from the $0 operating cap. Its forecast CSV is byte-identical to
the current PR #72 source revision, blob
`6393b965ad223b3c11088ebdfad06446f014d003`; this does not imply FINAL-15
acceptance. It does not carry a year total into monthly rows. It explicitly
leaves unsupported months, spending, quota use, variance and human effort
unknown. The PDF has a separate panel for FINAL task counts and historical
SIS89 story points.

### Forecast and break-even reconciliation

| Scenario | Calculation | Projected net |
|---|---|---:|
| Historical annual base | `28 × $200 − 12 × $160 − 28 × $30 − $800 once` | $2,040 |
| Half-demand rounded scenario | `12 × $200 − 12 × $160 − 12 × $30 − $800 once` | −$680 |
| Exactly 14 department-months | `14 × $200 − 12 × $160 − 14 × $30 − $800 once` | −$340 |

The annual volume threshold is `($1,920 fixed + $800 startup) / ($200
revenue − $30 variable) = 16 department-months`. It is not a calendar
month. No source workbook/monthly allocation was available, so historical
“M10” break-even is not independently supported. M1–M12 are explicit
unknowns in `finance/FORECAST.csv`; the annual values appear once.

## Actuals and scope evidence

- Exam V2 billed-operations cap: USD 0. This is policy, not proof of actual
  spend. The Vercel query for 25 Nov–14 Dec UTC returned
  `costs_not_found`; a Supabase invoice and complete provider usage evidence
  were unavailable. Actual cash and variance remain unknown.
- Human labor actuals for all four owners are unknown. Estimates, story
  points, agent processing, commits, merge times and calendar spans are not
  treated as human effort.
- Archived FINAL-only snapshots show 3 Done / 18 not Done on 11 Dec and
  14 Dec 13:46. The reviewer attests to 5 Done / 16 not Done at 17 Dec
  10:00, 6 Done / 15 In Progress at 18 Dec 10:00, and 6 Done / 13 In
  Progress / 2 Review at 18 Dec 19:21:50. These later values are
  reviewer-attested aggregates; the permissioned filter/export with all
  21 task IDs/statuses is not attached. See EV-FINAL-19-02. Do not infer
  task transitions between cutoffs or treat status as effort/grade/adoption.
- Historical SIS89 is a separate 8-SP scope: 0/8 at 30 Oct EOD, 1/8 at
  2 Nov EOD, 8/8 at 3 Nov EOD and 8/8 at 4 Nov 12:42 interim; 4 Nov EOD is
  unknown. SIS6–7 is a distinct 13-SP planning baseline with provisional
  16-SP capacity and no supported delivered actual here.
- Timeline contains 15 dated events, distinguishing status snapshots, Git
  merge events and ClickUp closures. The three next-cycle actions in
  `monitoring/RETROSPECTIVE.md` are proposed, with named owners and exit
  criteria, but owners and actions remain unconfirmed. Specific outstanding
  confirmation/export requests are documented; no consensus is claimed.
- All four contribution records are supported only as artifact attribution.
  Actual person-hours, project-wide costs, independent confirmations and
  percentage shares remain unknown/not supplied. No share is assigned.

## Changed and generated files

- `docs/final-exam/finance/FORECAST.csv`, `finance/ACTUALS.md`
- `docs/final-exam/monitoring/DAILY_PERFORMANCE.csv`, `BURNUP.csv`,
  `PERFORMANCE.md`, `EVENT_TIMELINE.md`, `RETROSPECTIVE.md`
- `docs/final-exam/contributions/TEAM_CONTRIBUTION.md`
- `docs/final-exam/evidence/FINAL-19/EV-FINAL-19-02.md`
- `docs/final-exam/submission/08-financial-and-resource-management-report.pdf`
- Editable sources: `submission/sources/08-financial-resource-management-report.md`,
  `submission/sources/build_08.py`, and `submission/sources/validate_19.py`
- Required task package: this file, `handoffs/FINAL-19.md`,
  `activity/FINAL-19.csv`, `contributions/FINAL-19.json`,
  and `evidence/FINAL-19/`.

## Verification

| Command / check | Observed result |
|---|---|
| `python3 docs/final-exam/submission/sources/build_08.py` | Passed; generated the 3-page English PDF from the Markdown and CSV inputs. |
| `python3 docs/final-exam/submission/sources/validate_19.py` | Passed: scenario arithmetic, 9 burnup rows, 15 dated ledger rows (not a continuous daily series), 14 timeline events, 3 proposed actions, activity/JSON schemas and 3-page PDF text/source links. |
| PDF read-back with `pypdf` | Passed in the build inspection: 3 A4 pages, extracted expected financial/unknown-state text and 6 clickable source annotations. |
| CSV shape inspection | Daily (15 rows), burnup (9 rows) and forecast (15 rows) parse with consistent field counts. |
| Forecast arithmetic | Base `$5,600 − $1,920 − $840 − $800 = $2,040`; downside `$2,400 − $1,920 − $360 − $800 = −$680`; 14-unit `$2,800 − $1,920 − $420 − $800 = −$340`. |
| Trailing-whitespace check | Passed for all 15 text files in the assembled packet; `git diff --check` also exited successfully (the new worktree files remain untracked). |

No hosted project, production service, user account, test server, paid
provider or personal data was used. These are document/data consistency
checks, not a hosted release test. No test-server pass is implied.

## Evidence and handoffs

- [Evidence manifest](../evidence/FINAL-19/EV-FINAL-19-01.md): artifact
  checksum, generation mode, commands, expected/observed output, and input
  hashes.
- [EV-FINAL-19-02](../evidence/FINAL-19/EV-FINAL-19-02.md): exact hash and
  source pointer for the independent review attestation; the 21-task board
  export/filter remains outstanding.
- [Handoff to Danaya for file 09 and FINAL-21](../handoffs/FINAL-19.md):
  owner-prepared review packet; recipient verification and acceptance remain
  pending.
- Source links and snapshot identifiers are in the report, `BURNUP.csv`,
  `DAILY_PERFORMANCE.csv`, and `monitoring/PERFORMANCE.md`.

## Limitations and gates

1. FINAL-15 forecast approval, workbook/monthly schedule and accepted
   resource-plan revision remain unavailable; the historical model is
   therefore a source-attributed projection, not an accepted current budget.
2. No project-wide account receipts/usage and no four-owner time
   confirmations were supplied. Keep cash, quota, labor, variance and
   percentages unknown.
3. Only 11/14 Dec all-task board exports are attached. Three later
   aggregates are reviewer-attested, but the permissioned filter/export and
   task-level statuses remain unavailable; daily throughput and exact scope
   changes cannot be reconstructed.
4. No handoff recipient has independently verified this exact revision, and
   no reviewer acceptance has been received. The files are in the local
   worktree, not published in a verified current PR head.
5. The PDF/source are review-ready, but F19-LEDGER-01 and the native task
   remain In Progress pending FINAL-15, owner evidence, recipient checks and
   independent review.

## Slide-ready English summary

**Slide:** “USD 0 is the operating cap—not verified spend. USD 2,040 is a
historical forecast—not revenue. Actual cash and team hours remain unknown.
Later FINAL-board aggregates are reviewer-attested; raw task-level exports
are pending.”

**Speaker notes:** Compare the forecast table with the actuals ledger. The
annual model reconciles once, while M1–M12 and the claimed M10 crossing
remain unverified. Read the two chart panels separately: FINAL tasks are
counts, SIS89 is historical story points. The 17/18 Dec counts are
reviewer-attested, not per-task exports; no daily path is inferred. Explain
the missing provider receipts and four owner confirmations. The three
retrospective actions are proposals, not team decisions.

**Visual proof:** The PDF contains an annual scenario/actuals table and a
two-panel vector chart sourced from the versioned CSV rows. The chart and
tables are the report visuals; no external capture is represented as a live
product screenshot.

**AI disclosure:** Copilot SDK in VS Code assisted with repository review,
evidence reconciliation, arithmetic checks, report authoring, PDF/chart
generation and validation. Human effort, owner confirmations and acceptance
are not inferred from AI runtime.
