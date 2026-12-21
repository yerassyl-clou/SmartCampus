# FINAL-15 Handoff Envelope

**Owner:** Gleb · **Evidence cut:** 18 December 2026, Asia/Almaty
**Current branch:** `feature/FINAL-15-deliver-docs`
**State:** Corrected review candidate. The original packet was prepared by the task owner;
these targeted editorial fixes were made at the coordinator’s request. Nothing here signs
for the owner, a consumer or the independent reviewer.

## Artifact manifest

| Artifact | Path | Purpose / classification | Verification state |
|---|---|---|---|
| 01 Business Case PDF | `docs/final-exam/submission/01-business-case.pdf` | English owner submission: user need, value, evidence and financial boundaries | [4 pages](https://github.com/yerassyl-clou/SmartCampus/blob/a1b0e7d640c561aac52ede5fe2ce7339b44fa8a3/docs/final-exam/submission/01-business-case.pdf), downloaded bytes matched SHA-256. |
| 01 editable source | `docs/final-exam/business/BUSINESS_CASE.md` | Human-editable narrative and citations | Reconciles the historical model’s M10 crossing and makes no live-use claim |
| 03 Product Roadmap PDF | `docs/final-exam/submission/03-product-roadmap.pdf` | English dated stage plan, gates, priorities and current status | [4 pages](https://github.com/yerassyl-clou/SmartCampus/blob/a1b0e7d640c561aac52ede5fe2ce7339b44fa8a3/docs/final-exam/submission/03-product-roadmap.pdf), downloaded bytes matched SHA-256. |
| 03 editable source | `docs/final-exam/planning/ROADMAP.md` | Human-editable roadmap and slide notes | Historical baseline and 19/20 Dec submission overlay are separate |
| PDF builder | `docs/final-exam/submission/sources/build_documents.py` | Rebuild PDFs from the Markdown sources using ReportLab | Command: `python3 docs/final-exam/submission/sources/build_documents.py` |
| Forecast | `docs/final-exam/finance/FORECAST.csv` | Historical M0-M12 with one annual rollup and separate downside scenarios | Authorized original checked; normalized projections verified against the cell map |
| Resource plan | `docs/final-exam/finance/RESOURCE_PLAN.md` | Historical forecast vs $0 budget cap, scenario quota planning and unknown actuals | Provider usage/billing unverified |
| Story crosswalk | `docs/final-exam/requirements/USER_STORIES.md` | Canonical US01–US12 mapping | Danaya confirmation pending; test IDs are not pass results |
| Backlog | `docs/final-exam/requirements/PRODUCT_BACKLOG.md` | Ordered V2 priority and evidence state | Review pending |
| Sprint backlog | `docs/final-exam/planning/SPRINT_BACKLOG.md` | Dated task plan, owners, estimates, dependencies and evidence gates | Baseline estimates only; no completion or actual effort inferred |
| Risk register | `docs/final-exam/risk/RISK_REGISTER.md` | Approved RSK-V2-01…08 with source ratings, triggers, owners and responses | Canonical baseline preserved; See the scoped 19 Dec input receipt |
| Change note | `docs/final-exam/risk/CHANGE_REGISTER.md` | Documentation correction only; no scope change approved | Review pending |

### PDF checksums for this revision

| File | SHA-256 |
|---|---|
| `01-business-case.pdf` | `4f756772d3f2463bb89262df18bc34b504ee8cdcfa5e59d7edf4aa7254534cba` |
| `03-product-roadmap.pdf` | `6dc2abf224e0518e21c881edde94938a58cb76a713252922c4ca869c4ac31cc6` |

Computed directly from the published PDFs at `a1b0e7d640c561aac52ede5fe2ce7339b44fa8a3`. Use these exact exports for the handoff. See the source map above for the builder.

## Recipient handoffs

| Handoff | To | State | Content / next action |
|---|---|---|---|
| H-F15-SRC03-01 | Yerassyl / [FINAL-15](https://app.clickup.com/t/z8q7hby8dy) | Original verified on 18 December after [the access request](https://app.clickup.com/t/z8q7hby8dy#comment-1100310000326425) | See [exact source and scope notes](#exact-source-and-scope-notes) for fingerprint, sheet, cell mapping and distribution limits. This validates the source, not other handoffs or formal acceptance. |
| H-F15-DANAYA-01 | Danaya / [FINAL-12](https://app.clickup.com/t/z8q7hby8dv) | [delivery](https://app.clickup.com/t/z8q7hby8dv#comment-1100310000340143) | US02 sessions, US05 grounded answers, US07 deletion. Danaya’s confirmation pending. |
| H-F15-RATISLAV-01 | Ratislav / [FINAL-14](https://app.clickup.com/t/z8q7hby8dx) | [19 Dec input receipt](https://app.clickup.com/t/z8q7hby8dy#comment-1100310000329659) | Ratislav received the 4dd1bc0 risk and US07 inputs. No new sign-off inferred. |
| H-F15-FINAL19-01 | Gleb / [FINAL-19](https://app.clickup.com/t/z8q7hby8e2) | [delivery](https://app.clickup.com/t/z8q7hby8e2#comment-1100310000340145) | File 08 now uses the same 10130b72 blob. Owner review pending. |
| H-F15-FINAL21-01 | Yerassyl / [FINAL-21](https://app.clickup.com/t/z8q7hby8e4) | [delivery](https://app.clickup.com/t/z8q7hby8e4#comment-1100310000340146) | Exact PDFs received for assembly. Examiner access and acceptance unverified. |

## Risk and issue cross-reference for FINAL-14

The approved risk register uses `RSK-V2-01`…`RSK-V2-08` from the Task Index.
These are not the same IDs as FINAL-14's open `R14-01`…`R14-04` issues. The
source issue log is pinned at
[SHA `137bc7e`](https://github.com/yerassyl-clou/SmartCampus/blob/137bc7eb3d3b529a871b29a8904dcc807c1d3000/docs/final-exam/risk/ISSUE_LOG.md).
The historical boundary issue is R14-02 ↔ RSK-V2-04. The locally accepted FINAL-07 [ingestion QA](https://github.com/yerassyl-clou/SmartCampus/blob/96f682c82864184012dab4e3e62f0e0e2e51e89b/docs/final-exam/quality/INGESTION_QA.md) uses exactly 10,000,000 bytes. Hosted Storage/TUS resume and two-account isolation still require authorized evidence; R14-01/03 describe
release/provider/authorization gates, while R14-04 is related UI/admin
qualification context, not a replacement risk ID. The 19 December input receipt covers mapping. File 07 acceptance remains separate.

## Exact source and scope notes

- Historical finance: authorized SRC-03 workbook verified on 18 December 2026.
  SHA-256: `da01f0efad3813ed4c7e9cb5ef22c0dd4833e813e53e40e92696aff552a7e0da` (same bytes in the standalone copy and the archive member).
  [Controlled source and cell map](../finance/RESOURCE_PLAN.md#controlled-source-and-reconciliation)
  identifies the original and the `12-Month Forecast` tab, including pre-M1
  startup in B17, monthly cumulative C18:N18, and annual O18. M9 -$30 → M10
  +$490 is the first projected crossing. Full-year model net is +$2,040;
  no projection is actual revenue, billing or spend. The raw source stays
  out of the repository and submission.
- V2 stories: 9 Must / 1 Should / 1 Could / 1 Won't; Danaya's independent
  confirmation has not been received.
- Review baseline in the supplied guide: PR #43 at
  `90d412440b31710298aa1e2bb22361007c4825cb`. The active review vehicle is
  [PR #72](https://github.com/yerassyl-clou/SmartCampus/pull/72). The exact
  producer parent checked for this finance revision is `c421fe4c189f7cfa2e381142b070be83730b936e`; the source/blob manifest below identifies the corrected files without a circular self-reference.
- Business Case and Roadmap source citations are absolute HTTPS repository
  links including branch paths resolved at the delivery cutoff; the PDFs must contain no relative repository
  links.
- No evidence file is fabricated. Existing local/disposable test records are
  referenced at their stated modes; live launch, usage, charges, actual
  effort, recipient acceptance and final review remain unknown
  or pending.

## Current consumer packets: immutable content, not approval

Open this handoff at the exact PR commit being reviewed, not the floating branch. The relative links below resolve within that same commit. Git blob IDs identify the bytes independently of commit or consumer branch.

| Recipient / deliverable | Source at this same revision (Git blob) | What to verify or reuse |
|---|---|---|
| FINAL-12 / File 02 | [requirements/USER_STORIES.md](../requirements/USER_STORIES.md) `939803ef9cdc1430c195edd3927b36605024e8d5`; [requirements/PRODUCT_BACKLOG.md](../requirements/PRODUCT_BACKLOG.md) `8c59d379911879bdaad908aa5926988f2ae3c10a` | Match 9 Must / 1 Should / 1 Could / 1 Won’t; US02 = sign-in/session, US05 = grounded chat, US07 = privacy/deletion. Record the consumer version; planned tests are not observed passes. |
| FINAL-14 / File 07 | [risk/RISK_REGISTER.md](../risk/RISK_REGISTER.md) `9dd083b013b226cbcfaf48b237f660ab442c0f7a` | Reuse RSK-V2-01…08; distinguish historical R14-02, the accepted local cap, and open hosted gates. Record the consumer version or precise mismatch. |
| FINAL-19 / File 08 | [finance/FORECAST.csv](../finance/FORECAST.csv) `10130b7230c41a362167eb9f412f38cf4a0bc88e`; [finance/RESOURCE_PLAN.md](../finance/RESOURCE_PLAN.md) `87f34b6e77bc86a90e915af54195bde16f0660a3` | Carry forward projections only. File 08 consumes 10130b72, as recorded above. |
| FINAL-21 / Files 01 and 03 | [submission/01-business-case.pdf](../submission/01-business-case.pdf) `8366d3727c08fcda2296967e5b6646604b1028be` and [business/BUSINESS_CASE.md](../business/BUSINESS_CASE.md) `732774a0e7c6cf63a48f6e5419a50259e54304be`; [submission/03-product-roadmap.pdf](../submission/03-product-roadmap.pdf) `dc5f21355ab585616207899615d81037fda38314` and [planning/ROADMAP.md](../planning/ROADMAP.md) `787133507637ce797c4f409b1b02b7b421bc908f` | Verify PDF SHA-256 above before copying; do not reuse superseded exports or treat the 19 Dec packaging target as a submission receipt. |

**22 Dec verification.** Producer revision `a1b0e7d640c561aac52ede5fe2ce7339b44fa8a3`. Checked the four-page 01 and 03 files against the delivered bytes and the SRC-03 workbook against the M0–M12 series. [File 08](https://github.com/yerassyl-clou/SmartCampus/blob/4985e086e7ae343b376afdacc835a0c688b06fc2/docs/final-exam/submission/08-financial-and-resource-management-report.pdf) consumes the identical CSV. Review remains open.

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
