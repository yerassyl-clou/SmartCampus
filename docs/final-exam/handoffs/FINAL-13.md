# FINAL-13 handoff

## 18 December 2026 · In Progress · Yerassyl Babayev

[Current manifest, producer SHAs and T01–T16](../product/STAGING_MANIFEST.md) · [Draft #62](https://github.com/yerassyl-clou/SmartCampus/pull/62) · [File 04](../submission/04-sprint-backlog-and-task-board.pdf) · [Editable source](../submission/04-sprint-backlog-and-task-board.json)

**Pass** — local 5b96728 to 80816c6 switch, health 200, disabled session 404 and byte-identical file recovery. **Fail** — temporary path comparison during setup, corrected before probing. **Not run** — hosted T01–T16. FINAL-05 and FINAL-12 remain mandatory. Keep FINAL-14 pending and FINAL-17 on hold. No self-approval.

The [independent review](https://github.com/yerassyl-clou/SmartCampus/pull/62#issuecomment-7848140126) accepted the local rehearsal, source lock and dated draft for preparation only. [CI 50348018269](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50348018269) passed for head `ae62dd8` on merge checkout `6da844f`. The documentation update does not extend that result to a new head.

**File 04** — The reviewer read 21 FINAL task statuses online around 22:25 Almaty on 18 December 2026. Seven were Done (01, 02, 03, 06, 07, 09, 18), 14 In Progress, zero Review and zero To Do. All 21 task links match the [native ID mapping](../evidence/FINAL-01/board.json). Owners, priorities and deadlines remain dated 14 December. Estimates are from 8 December. Current remaining hours are unknown. Page 3 preserves the historical 11 December offline capture. A matching screenshot and instructor access remain pending with Yerassyl. Rebuild from the repository root with `python3 docs/final-exam/management/render_task_board.py docs/final-exam/submission/04-sprint-backlog-and-task-board.json`.

**Slide text** — The local rollback preserved the synthetic file and returned expected health and session responses on both revisions. Hosted qualification remains open.

**Speaker notes** — Show the 10,000,000-byte checksum comparison. Explain that the file stayed on disk. Google login, direct delivery and consent evidence came from separate checks. No integrated SmartCampus download was observed.

**AI disclosure** — Codex compared GitHub revisions, prepared and ran the local drill, drafted the handoff and rendered File 04 from archived records. Codex incorporated the independent status readback without rerunning the application. Human time remains unconfirmed.

## Earlier checkpoints

H-FINAL-13 · 8 December 2026 · preliminary · Yerassyl to FINAL-14 / Ratislav.

Inspect synthetic health and the fixture suite now. Qualify service behavior only after the present gates clear. [Versioned operator packet](../product/STAGING_MANIFEST.md).

Accepted schema and adapters, authorized identities, hosted recovery, current board evidence and independent FINAL-14 qualification remain open.

**11 December · Routing handoff to FINAL-14.** Use the [11 December manifest](../product/STAGING_MANIFEST.md#11-december-2026--current-protected-routing-candidate) for the exact protected synthetic pair, the observed browser results and the known fallback. This scope is available for fixture routing checks. Hold service qualification pending the accepted dependency revisions and hosted recovery evidence.

**14 December · Earlier fixture checkpoint.** The build, 22 frontend service tests, 102 Chromium cases and the added backend release test passed on tree `fcc2750d241fbf76f7b7a9e8edcf96a317545a70`. [Earlier composition](../product/STAGING_MANIFEST.md#14-december-2026--local-composition-with-final-12)

**14 December · Combined local service handoff to Ratislav.** Reproduce tree `3451bed7c5aae70a2487f5eaa05d99090957fdc7` and independently review the changed normal course, deadline, source and chat routes at 375 and 1440 px, including restart, owner denial and the admin access gate. The production build, 25 service tests, 34 scoped Chromium cases and the separate loopback browser run passed. Use the protected 11 December pair for synthetic routing checks. Hosted qualification remains held pending the schema, durable adapters, authorized OAuth, private Storage and hosted recovery result, followed by verification on an approved immutable Preview pair. [Reproduction and observations](../product/STAGING_MANIFEST.md#14-december-2026--combined-local-service-route-checks) · [F05-STAGE-01](https://github.com/yerassyl-clou/SmartCampus/pull/52)

## 14 December · F13-CONSENT-01, F11-SOURCE-01 and the next FINAL-14 candidate

**Danaya and Ratislav.** Please agree on the wire fields and return the corrected producer commit SHAs and route fixtures in one handoff. The following names and runtime setting are proposed for the shared regression contract.

| Owner | Change and acceptance condition |
| --- | --- |
| Danaya · shared auth and normal workspace routes | Carry `current_notice_version` and `notice_version` from `GET /api/v2/session` through shared eligibility. A verified account without current consent sees the notice inline or through `/privacy` before any private request. Show the current version and approved notice text with explicit, keyboard-operable Accept and Decline actions. Accept sends `{accepted: true, notice_version: <displayed version>}` with a UUID idempotency key, refreshes server eligibility and opens the allowlisted workspace return route. Decline leaves the account unconsented and returns to `/demo`. Use the inline notice proposal as component evidence while wiring the agreed current-version source into shared auth. |
| Ratislav · session, persistence and source resolution | Return the active version as `current_notice_version` for verified actors and retain `notice_version` as the accepted version or `null`. Persist consent by actor and version across processes and new sessions. A missing or stale acceptance denies protected operations with `403 consent_required`. Accept the current notice and reject a stale submission with `422 consent_invalid`. Provide an isolated runtime setting for the active notice version, exercised as `SMARTCAMPUS_NOTICE_VERSION=v2.0.0` and then `v2.0.1` against the same fixture database. Resolve excerpts by the exact cited document and chunk under ownership and consent checks. Define the source wire locator for Danaya to pass when opening a citation. |
| Danaya and Ratislav · exact citation handoff | Return exact document ID, chunk ID, section and quote. An unknown or foreign locator returns `404 resource_missing`. The browser opens the selected section, displays its authentic quote, lets Escape close the dialog and restores focus to the source control. |

The prior combined fixture sent `POST /session/consent` before opening the browser. The new regression supplies synthetic sign-in state and sends ordinary workspace and notice traffic through loopback Vite to the candidate's FastAPI API. Three backend processes share one disposable SQLite file, rotate synthetic tokens for the same identity IDs and start new Chromium contexts. For rollover the runner changes only the backend process setting. No browser response or stored consent is injected. The source navigation test inserts synthetic course, chat and document records only after the first real browser acceptance succeeds.

### Reproduce the reviewed baseline

Export runtime tree `3451bed7c5aae70a2487f5eaa05d99090957fdc7` using the pinned composition in the [staging manifest](../product/STAGING_MANIFEST.md#14-december-2026--combined-local-service-route-checks). From the FINAL-13 checkout, set `candidate_dir` to that clean runtime and use Python with the candidate backend requirements installed. The Playwright browser tests need the candidate frontend lockfile and Chromium installed.

```sh
(cd "$candidate_dir/frontend" && npm ci && npx playwright install chromium)
python infra/integration/check_consent.py "$candidate_dir"
python infra/integration/check_consent.py "$candidate_dir" --reviewed-source-diagnostic
```

| Check | Observed on the reviewed tree |
| --- | --- |
| Fresh actor and direct protected requests | Passed. The real API returned `notice_version: null` and `403 consent_required` for course and deadline reads, source and chat reads, and course creation. |
| Fresh browser routes and explicit choice | Four failures. `/app/courses` requested `/api/v2/courses` before consent. `/privacy` had no visible current version, Accept or Decline. |
| Restart and new session | The unaccepted actor remained blocked. The accepting actor's restart case could not run because the initial browser acceptance failed. |
| Notice rollover | After the backend restarted with `v2.0.1`, `/session` omitted `current_notice_version`. The stale-acceptance denial and browser renewal case could not run because the initial browser acceptance failed. |
| F11-SOURCE-01 resolver diagnostic | Two failures. A direct call to the reviewed route function resolved the Methods section 3 citation to section 1 and the Design section 7 citation to section 2. The diagnostic supplies the function with a synthetic actor and source store directly and writes no consent state. |
| F11-SOURCE-01 browser navigation | The normal chat journey at 375 and 1440 px could not run because the initial browser acceptance failed. Once unblocked, each click checks the source API's exact IDs, section and quote and the visible dialog. Both synthetic documents contain an earlier decoy section and a later cited section. |

The browser run recorded **2 passed, 5 failed and 4 blocked**. Both commands exited `1`.

### Current thread creation pin

14 December 2026 · FINAL-13 remains In Progress. The [exporter and pinned inputs](../product/STAGING_MANIFEST.md#14-december-2026--producer-correction-retest) now use FINAL-12 `3b5a6eefcedb00cba4fa82a9388fec40d9a87900` with unchanged FINAL-10 and FINAL-14 revisions. Normal tree `1c67185f14ef18d4bbb8f9a15299f0b9e5f85d8a` and isolated notice proposal `007f7d8226eaf6c065736665fee1a7aae2b2e7e1` both built successfully. The normal tree passed 25 service tests and seven targeted Chromium creation cases.

Ratislav's versioned consent and owned document/chunk contracts, canonical fixtures and independent stage qualification remain pending. Danaya's shared auth and locator work depends on those contracts. Gleb's schema and private Storage remain prerequisites. This pin update establishes no new consent, source or hosted acceptance.

### Earlier consent and source results

**Historical results for FINAL-12 `a876b06`.** The [previous manifest](https://github.com/yerassyl-clou/SmartCampus/blob/f1335be3df7ff5b7747f1f456b47cdf02e7380da/docs/final-exam/product/STAGING_MANIFEST.md#14-december-2026--producer-correction-retest) records the exports used below. The coordinator repeated the proposal checks using Node 24.18.0, Playwright 1.64.1 and Python 3.12.1. The normal candidate passed the build and 25 service and 40 scoped Chromium cases using the manifest's historical project selection. The proposal build passed separately.

| Revision | Consent and exact-source regression results |
| --- | --- |
| Normal composition `3d47a326eb6f25099c200ca4316b51e11b9f29a8` | **2 passed, 5 failed, 4 blocked.** `/app/courses` still emitted a private course request before consent. The patched notice is absent from this runtime tree. |
| Isolated notice proposal `43aebb21917bbaea914f0eca927e971984bfdd21` | **7 passed, 4 failed.** The browser presented version `v2.0.0` and the notice text before the first protected request. Both explicit choices passed, and same-version acceptance and denial persisted across new tokens and a service restart. After starting the next process with `v2.0.1`, `/session` omitted `current_notice_version`. An account with real prior acceptance still received `200` from `GET /api/v2/courses`, where `403 consent_required` was expected. |
| Exact-source browser result on the proposal tree | At both 375 and 1440 CSS px, section 3 resolved to section 1 and section 7 resolved to section 2. The browser hid both wrong excerpts and restored keyboard focus after closing each dialog. Both exact-navigation cases failed. |

These runs are separate from the historical FINAL-13 result of 25 service and 34 scoped Chromium cases and Danaya's earlier independent result of 25 service and 104 Playwright cases. Her later full 110-case producer result covers the normal composition described in the producer report. [Danaya's source and rerun](https://github.com/yerassyl-clou/SmartCampus/blob/a876b06a443270787c68f7a23c831897ecc8f493/docs/final-exam/quality/UX_INTEGRATION_QA.md#independent-re-review-after-the-p1-fixes)

### Ratislav's qualification inputs after the producer handoff

Keep F14-STAGE-01 open. Once the required notice and locator contracts pass on accepted producer pins, record each full commit SHA, the resulting integration commit and runtime tree, the auth/service/storage/provider modes, the exact build and regression commands, and sanitized expected and observed results for [T01–T16](../RUBRIC_MATRIX.md#release-test-specification). Re-run the browser command without the reviewed-source diagnostic flag on that candidate. Attach both viewport results and the accepted source locator contract for T09.

Use the existing fixture evidence for T01 demo navigation, T04 course CRUD, T10 history, T12 deadline candidates and T14 responsive navigation as local inputs. T02 and T13 use the new consent, refusal, renewal and restart coverage as inputs to the separately authorized sign-in and account controls. T03 still requires cross-owner, direct-origin and private Storage checks. T05–T08 require actual stored-byte upload, parse, quota, deletion and cleanup. T09 requires exact owned source navigation, and T11 requires upstream provider and metering checks. T15 requires authorized SQL, API, UI and CSV reconciliation. T16 requires the immutable hosted pair and a verified isolated rollback. Accepted schema, durable adapters, approved provider configuration, authorized identities, private Storage and hosted recovery are still required before hosted qualification.
