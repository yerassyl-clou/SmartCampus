# FINAL-15 Handoff Envelope

**Owner:** Gleb · **Evidence cut:** 18 December 2026, Asia/Almaty
**Current branch:** `feature/FINAL-15-deliver-docs`
**State:** Owner-prepared revision in progress against independent review;
recipient and reviewer acceptance are not inferred.

## Artifact manifest

| Artifact | Path | Purpose / classification | Verification state |
|---|---|---|---|
| 01 Business Case PDF | `docs/final-exam/submission/01-business-case.pdf` | English owner submission: user need, value, evidence and financial boundaries | Rebuilt; 4 pages, 8 absolute HTTPS links; text/link extraction passed; first-page Quick Look preview inspected |
| 01 editable source | `docs/final-exam/business/BUSINESS_CASE.md` | Human-editable narrative and citations | Includes historical M10 limitation and no live-use claim |
| 03 Product Roadmap PDF | `docs/final-exam/submission/03-product-roadmap.pdf` | English dated stage plan, gates, priorities and current status | Rebuilt; 5 pages, 10 absolute HTTPS links; text/link extraction passed; first-page Quick Look preview inspected |
| 03 editable source | `docs/final-exam/planning/ROADMAP.md` | Human-editable roadmap and slide notes | Historical baseline and 19/20 Dec submission overlay are separate |
| PDF builder | `docs/final-exam/submission/sources/build_documents.py` | Rebuild PDFs from the Markdown sources using ReportLab | Command: `python3 docs/final-exam/submission/sources/build_documents.py` |
| Forecast | `docs/final-exam/finance/FORECAST.csv` | M1–M12 left unallocated; annual scenarios shown once | Annual arithmetic checked; permissioned SRC-03 monthly extract requested, not received |
| Resource plan | `docs/final-exam/finance/RESOURCE_PLAN.md` | Historical forecast vs $0 budget cap, scenario quota planning and unknown actuals | Provider usage/billing unverified |
| Story crosswalk | `docs/final-exam/requirements/USER_STORIES.md` | Canonical US01–US12 mapping | Danaya confirmation pending; test IDs are not pass results |
| Backlog | `docs/final-exam/requirements/PRODUCT_BACKLOG.md` | Ordered V2 priority and evidence state | Review pending |
| Sprint backlog | `docs/final-exam/planning/SPRINT_BACKLOG.md` | Dated task plan, owners, estimates, dependencies and evidence gates | Baseline estimates only; no completion or actual effort inferred |
| Risk register | `docs/final-exam/risk/RISK_REGISTER.md` | Approved RSK-V2-01…08 with source ratings, triggers, owners and responses | Canonical baseline preserved; Ratislav/FINAL-14 confirmation pending |
| Change note | `docs/final-exam/risk/CHANGE_REGISTER.md` | Documentation correction only; no scope change approved | Review pending |

### PDF checksums

| File | SHA-256 |
|---|---|
| `01-business-case.pdf` | `4866a444fbf9bf1ef22afa29f12790f87519eb3987f6daf1506f2ae02bed06b5` |
| `03-product-roadmap.pdf` | `9fcee9952385d4c0b9f9adca27f930c32fa262e8dcb941b9e3176418de31033d` |

Computed after final regeneration using `shasum -a 256` from this worktree.
The published PR commit is recorded after commit/push.

## Recipient handoffs

| Handoff | To | State | Content / next action |
|---|---|---|---|
| H-F15-SRC03-01 | Yerassyl / [FINAL-15](https://app.clickup.com/t/z8q7hby8dy) | Requested in [ClickUp comment 1100310000326425](https://app.clickup.com/t/z8q7hby8dy#comment-1100310000326425); source/decision pending | Provide the permissioned SRC-03 monthly extract or scoped coordinator disposition. Until then, M1–M12/cumulative values stay blank and M10 unverified. |
| H-F15-DANAYA-01 | Danaya / [FINAL-12](https://app.clickup.com/t/z8q7hby8dv) | Ready for recipient verification; not accepted | Verify `requirements/USER_STORIES.md` IDs/priorities and US02/US05/US07 mapping against Exam File 02; confirm approved issue references and exact version. All T-case IDs remain planned unless a specific run is cited. |
| H-F15-RATISLAV-01 | Ratislav / [FINAL-14](https://app.clickup.com/t/z8q7hby8dx) | Canonical risk register prepared; recipient receipt pending | Review `risk/RISK_REGISTER.md`, confirm RSK-V2-01…08 and their relation to R14-01…04, then confirm file-07 reuse. No risk acceptance is claimed. |
| H-F15-FINAL19-01 | Gleb / [FINAL-19](https://app.clickup.com/t/z8q7hby8e2) | Ready as forecast/resource baseline; actuals unknown; receipt pending | Use `finance/FORECAST.csv` and `finance/RESOURCE_PLAN.md` as projections and a $0 cap only. Obtain the SRC-03 extract; keep current spend, usage and time unknown until evidence exists. |
| H-F15-FINAL21-01 | Yerassyl / [FINAL-21](https://app.clickup.com/t/z8q7hby8e4) | Owner packet prepared; consumer receipt pending | Include PDFs, editable sources, source limits and checksums from the exact published head. Current live-release and pilot metrics remain unavailable. |

## Risk and issue cross-reference for FINAL-14

The approved risk register uses `RSK-V2-01`…`RSK-V2-08` from the Task Index.
These are not the same IDs as FINAL-14's open `R14-01`…`R14-04` issues. The
source issue log is pinned at
[SHA `137bc7e`](https://github.com/yerassyl-clou/SmartCampus/blob/137bc7eb3d3b529a871b29a8904dcc807c1d3000/docs/final-exam/risk/ISSUE_LOG.md).
The direct boundary issue is R14-02 ↔ RSK-V2-04; R14-01/03 describe
release/provider/authorization gates, while R14-04 is related UI/admin
qualification context, not a replacement risk ID. Ratislav must confirm the
mapping and disposition before file 07 is treated as accepted.

## Exact source and scope notes

- Historical finance: SRC-03 projection inputs are 28 department-months,
  $200 revenue/unit, $160 fixed/month, $30 variable/unit, $800 one-time
  startup and projected $2,040 annual net. Monthly schedule is unavailable;
  M10 is explicitly unverified. Permissioned source request:
  [FINAL-15 ClickUp comment 1100310000326425](https://app.clickup.com/t/z8q7hby8dy#comment-1100310000326425).
- V2 stories: 9 Must / 1 Should / 1 Could / 1 Won't; Danaya's independent
  confirmation has not been received.
- Review baseline in the supplied guide: PR #43 at
  `90d412440b31710298aa1e2bb22361007c4825cb`. The active review vehicle is
  [PR #72](https://github.com/yerassyl-clou/SmartCampus/pull/72). The exact
  producer commit is recorded after edits are committed and published.
- Business Case and Roadmap source citations are absolute HTTPS repository
  links pinned to revisions; the PDFs must contain no relative repository
  links.
- No evidence file is fabricated. Existing local/disposable test records are
  referenced at their stated modes; live launch, usage, charges, actual
  effort, M10 schedule, recipient acceptance and final review remain unknown
  or pending.

## Evidence IDs and verification

The detailed test record is in `tasks/FINAL-15.md`. Key owner evidence:

| Evidence ID | Event / mode | Exact SHA-256 or record |
|---|---|---|
| EV-FINAL-15-01 | PDF built 18 Dec 2026 19:48:40 +05:00; local owner artifact; 4-page/text/8-link check at 19:49:24 +05:00 | `4866a444fbf9bf1ef22afa29f12790f87519eb3987f6daf1506f2ae02bed06b5` |
| EV-FINAL-15-02 | PDF built 18 Dec 2026 19:48:40 +05:00; local owner artifact; 5-page/text/10-link check at 19:49:24 +05:00 | `9fcee9952385d4c0b9f9adca27f930c32fa262e8dcb941b9e3176418de31033d` |
| EV-FINAL-15-03 | Local CSV arithmetic validation, 18 Dec 2026 19:49:24 +05:00; monthly schedule intentionally unknown | `dafcfdb793c86e5e702ca2083469b94e04a5adb98ca83f17c5c66cc87975dd07` |
| EV-FINAL-15-04 | Task Index cross-check, 18 Dec 2026 19:49:24 +05:00; plan/estimates only | `13c0133aa2d1bbf24af8f2e3c04037dbff0da7d7bc95b9c07440a3a189084619` |
| EV-FINAL-15-05 | Task Index / FINAL-14 issue-log cross-check, 18 Dec 2026 19:49:24 +05:00; recipient review pending | `5336e528723a200a192b51e73c6e5436548b698240a488d9f8144a175f9981ad` |
| EV-FINAL-15-06 | ClickUp source request posted 18 Dec 2026 19:43:28.238 +05:00; request only, no workbook received | Comment text SHA-256 `c5ae6c956579aa5c935d164c51c25d0eef324d32a28f92b01d97bc12b98345d8`; [comment 1100310000326425](https://app.clickup.com/t/z8q7hby8dy#comment-1100310000326425) |

**Next actor:** After the owner publishes the exact revision and checksums,
the independent reviewer verifies the PDFs, arithmetic and story mapping and
records a decision. Each recipient records a dated acceptance or a specific
gap; no one else's acceptance is assumed.
