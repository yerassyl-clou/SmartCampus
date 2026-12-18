# FINAL-15 Handoff Envelope

**Owner:** Gleb · **Evidence cut:** 18 December 2026, Asia/Almaty
**Current branch:** `feature/FINAL-15-deliver-docs`
**State:** Corrected review candidate. The original packet was prepared by the task owner;
these targeted editorial fixes were made at the coordinator’s request. Nothing here signs
for the owner, a consumer or the independent reviewer.

## Artifact manifest

| Artifact | Path | Purpose / classification | Verification state |
|---|---|---|---|
| 01 Business Case PDF | `docs/final-exam/submission/01-business-case.pdf` | English owner submission: user need, value, evidence and financial boundaries | Rebuilt; 4 pages, 8 absolute HTTPS links; text/link extraction passed; all pages rendered and visually inspected |
| 01 editable source | `docs/final-exam/business/BUSINESS_CASE.md` | Human-editable narrative and citations | Includes historical M10 limitation and no live-use claim |
| 03 Product Roadmap PDF | `docs/final-exam/submission/03-product-roadmap.pdf` | English dated stage plan, gates, priorities and current status | Rebuilt; 5 pages, 10 absolute HTTPS links; text/link extraction passed; all pages rendered and visually inspected |
| 03 editable source | `docs/final-exam/planning/ROADMAP.md` | Human-editable roadmap and slide notes | Historical baseline and 19/20 Dec submission overlay are separate |
| PDF builder | `docs/final-exam/submission/sources/build_documents.py` | Rebuild PDFs from the Markdown sources using ReportLab | Command: `python3 docs/final-exam/submission/sources/build_documents.py` |
| Forecast | `docs/final-exam/finance/FORECAST.csv` | M1–M12 left unallocated; annual scenarios shown once | Annual arithmetic checked; permissioned SRC-03 monthly extract requested, not received |
| Resource plan | `docs/final-exam/finance/RESOURCE_PLAN.md` | Historical forecast vs $0 budget cap, scenario quota planning and unknown actuals | Provider usage/billing unverified |
| Story crosswalk | `docs/final-exam/requirements/USER_STORIES.md` | Canonical US01–US12 mapping | Danaya confirmation pending; test IDs are not pass results |
| Backlog | `docs/final-exam/requirements/PRODUCT_BACKLOG.md` | Ordered V2 priority and evidence state | Review pending |
| Sprint backlog | `docs/final-exam/planning/SPRINT_BACKLOG.md` | Dated task plan, owners, estimates, dependencies and evidence gates | Baseline estimates only; no completion or actual effort inferred |
| Risk register | `docs/final-exam/risk/RISK_REGISTER.md` | Approved RSK-V2-01…08 with source ratings, triggers, owners and responses | Canonical baseline preserved; Ratislav/FINAL-14 confirmation pending |
| Change note | `docs/final-exam/risk/CHANGE_REGISTER.md` | Documentation correction only; no scope change approved | Review pending |

### PDF checksums for this revision

| File | SHA-256 |
|---|---|
| `01-business-case.pdf` | `d7c4e6f8a394a58ca6c602b9a35889ef115cdca8dc90d3c6fb56308259be0ee8` |
| `03-product-roadmap.pdf` | `dc193d1788a0e9bd700f9581c2adf0f6a446942b9839d0324c8c9b149d5ba264` |

Computed from the files above. Reproduce using ReportLab 4.4.10:
`SOURCE_DATE_EPOCH=1797607246 python3 docs/final-exam/submission/sources/build_documents.py`.
The epoch fixes PDF metadata; it is not a human-work or approval timestamp.

## Recipient handoffs

| Handoff | To | State | Content / next action |
|---|---|---|---|
| H-F15-SRC03-01 | Yerassyl / [FINAL-15](https://app.clickup.com/t/z8q7hby8dy) | Requested in [ClickUp comment 1100310000326425](https://app.clickup.com/t/z8q7hby8dy#comment-1100310000326425); source/decision pending | Provide the permissioned SRC-03 monthly extract or scoped coordinator disposition. Until then, M1–M12/cumulative values stay blank and M10 unverified. |
| H-F15-DANAYA-01 | Danaya / [FINAL-12](https://app.clickup.com/t/z8q7hby8dv) | Ready for recipient verification; not accepted | Verify `requirements/USER_STORIES.md` IDs/priorities and US02/US05/US07 mapping against Exam File 02; confirm approved issue references and exact version. All T-case IDs remain planned unless a specific run is cited. |
| H-F15-RATISLAV-01 | Ratislav / [FINAL-14](https://app.clickup.com/t/z8q7hby8dx) | Canonical risk register prepared; recipient receipt pending | Review `risk/RISK_REGISTER.md`, confirm RSK-V2-01…08 and their relation to R14-01…04, then confirm file-07 reuse. No risk acceptance is claimed. |
| H-F15-FINAL19-01 | Gleb / [FINAL-19](https://app.clickup.com/t/z8q7hby8e2) | Use of the forecast blob was reported in [the producer thread](https://app.clickup.com/t/z8q7hby8dy?comment=1100310000326451); independent consumer acceptance pending | Use `finance/FORECAST.csv` and `finance/RESOURCE_PLAN.md` as projections and a $0 cap only. Obtain the SRC-03 extract; keep current spend, usage and time unknown until evidence exists. |
| H-F15-FINAL21-01 | Yerassyl / [FINAL-21](https://app.clickup.com/t/z8q7hby8e4) | Owner packet prepared; consumer receipt pending | Include PDFs, editable sources, source limits and checksums from the exact published head. Current live-release and pilot metrics remain unavailable. |

## Risk and issue cross-reference for FINAL-14

The approved risk register uses `RSK-V2-01`…`RSK-V2-08` from the Task Index.
These are not the same IDs as FINAL-14's open `R14-01`…`R14-04` issues. The
source issue log is pinned at
[SHA `137bc7e`](https://github.com/yerassyl-clou/SmartCampus/blob/137bc7eb3d3b529a871b29a8904dcc807c1d3000/docs/final-exam/risk/ISSUE_LOG.md).
The historical boundary issue is R14-02 ↔ RSK-V2-04. The locally accepted FINAL-07 [ingestion QA](https://github.com/yerassyl-clou/SmartCampus/blob/96f682c82864184012dab4e3e62f0e0e2e51e89b/docs/final-exam/quality/INGESTION_QA.md) uses exactly 10,000,000 bytes. Hosted Storage/TUS resume and two-account isolation still require authorized evidence; R14-01/03 describe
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
  producer parent checked for these fixes is `bdbc380e55a3dbc3e39726ea68e5c1d49121b4f9`; the source/blob manifest below identifies the corrected files without a circular self-reference.
- Business Case and Roadmap source citations are absolute HTTPS repository
  links pinned to revisions; the PDFs must contain no relative repository
  links.
- No evidence file is fabricated. Existing local/disposable test records are
  referenced at their stated modes; live launch, usage, charges, actual
  effort, M10 schedule, recipient acceptance and final review remain unknown
  or pending.

## Current consumer packets: immutable content, not approval

Open this handoff at the exact PR commit being reviewed, not the floating branch. The relative links below resolve within that same commit. Git blob IDs identify the bytes independently of commit or consumer branch.

| Recipient / deliverable | Source at this same revision (Git blob) | What to verify or reuse |
|---|---|---|
| FINAL-12 / File 02 | [requirements/USER_STORIES.md](../requirements/USER_STORIES.md) `939803ef9cdc1430c195edd3927b36605024e8d5`; [requirements/PRODUCT_BACKLOG.md](../requirements/PRODUCT_BACKLOG.md) `8c59d379911879bdaad908aa5926988f2ae3c10a` | Match 9 Must / 1 Should / 1 Could / 1 Won’t; US02 = sign-in/session, US05 = grounded chat, US07 = privacy/deletion. Record the consumer version; planned tests are not observed passes. |
| FINAL-14 / File 07 | [risk/RISK_REGISTER.md](../risk/RISK_REGISTER.md) `9dd083b013b226cbcfaf48b237f660ab442c0f7a` | Reuse RSK-V2-01…08; distinguish historical R14-02, the accepted local cap, and open hosted gates. Record the consumer version or precise mismatch. |
| FINAL-19 / File 08 | [finance/FORECAST.csv](../finance/FORECAST.csv) `6393b965ad223b3c11088ebdfad06446f014d003`; [finance/RESOURCE_PLAN.md](../finance/RESOURCE_PLAN.md) `e5543afdb2cfc41b7ebe6c7b4f1639f7eaf46f5f` | Carry forward projections only. The baseline reference reported in ClickUp is not proof the consumer has incorporated/accepted the exact revision. |
| FINAL-21 / Files 01 and 03 | [submission/01-business-case.pdf](../submission/01-business-case.pdf) `491d4727b86b29cae097df45750e0c91237ff0c9` and [business/BUSINESS_CASE.md](../business/BUSINESS_CASE.md) `677e2dd45cbd13eefc0f6c3d31c05a27e7bb7354`; [submission/03-product-roadmap.pdf](../submission/03-product-roadmap.pdf) `d5d91121f5ce015dacf5dbf7fb071ccd5082e6c2` and [planning/ROADMAP.md](../planning/ROADMAP.md) `b988225c330ac1965eebdb592c727e1fcfa753d1` | Verify PDF SHA-256 above before copying; do not reuse superseded exports or treat the 19 Dec packaging target as a submission receipt. |

**Controlled revision check (2026-12-18T20:22:24+05:00):** Both English PDFs rebuilt twice with the same bytes. PDF 01: 4 pages/8 HTTPS links; PDF 03: 5 pages/10 HTTPS links. All nine pages were rendered and visually inspected. All 13 distinct revision-pinned GitHub targets were independently fetched by path; this is not an instructor login/access check. The revised risk register SHA-256 is `d0b3ecae0133515aad48e575a72b56756d417715f15239979bcc1e57cc4e0477`. No workbook, recipient signature, hosted verification or release approval was inferred.

## Historical producer verification at the parent commit

The records below describe the previous producer artifacts only. The current checksums are above; the [task record](../tasks/FINAL-15.md) separates this correction from historical evidence.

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
