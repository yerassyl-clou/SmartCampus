# FINAL-19 handoffs

**Owner:** Gleb Yurtayev · **Evidence cutoff:** 18 December 2026,
Asia/Almaty · **Packet state:** Prepared for independent review; recipient
checks and acceptance remain pending.

Contract: user-provided FINAL-19 task contract and
`docs/final-exam/ARTIFACT_SCHEMAS.md`. No semantic contract version was
supplied. All paths below are relative to `docs/final-exam/` unless rooted
from the repository.

## H-FINAL-19-09 · Dated series and retrospective input to Danaya

| Field | Record |
|---|---|
| From / to | Gleb Yurtayev → Danaya Aliyeva |
| Recipient task | [FINAL-16 · File 09](https://app.clickup.com/t/z8q7hby8dz) |
| State | 22 Dec [delivery](https://app.clickup.com/t/z8q7hby8dz#comment-1100310000340144). Recipient sign-off pending. |
| Intended use | File 09 dated performance, board-status series, source caveats, financial/effort unknowns and proposed next-cycle actions |
| Data subset | `monitoring/BURNUP.csv`; `monitoring/DAILY_PERFORMANCE.csv`; `monitoring/PERFORMANCE.md`; `monitoring/EVENT_TIMELINE.md`; `monitoring/RETROSPECTIVE.md`; `contributions/TEAM_CONTRIBUTION.md`; `evidence/FINAL-19/EV-FINAL-19-02.md` |
| Producer files | [PR #73 at 4985e086e7ae343b376afdacc835a0c688b06fc2](https://github.com/yerassyl-clou/SmartCampus/tree/4985e086e7ae343b376afdacc835a0c688b06fc2/docs/final-exam) |
| Evidence mode | Archived 11/14 Dec board snapshots plus reviewer-attested 17/18 Dec aggregates; local CSV/PDF consistency checks. No raw 17/18 Dec all-21 task export is attached. |
| Key checksums | `BURNUP.csv` SHA-256 `af0f8dcfcc94476b027f208692cc6b447840b08ddcc0127b94b13420e0702eed`; `DAILY_PERFORMANCE.csv` SHA-256 `09ef9fd11c3c4384117a19fab701733709edd10d09f4603aef556f817830076e`; `EV-FINAL-19-02.md` SHA-256 `bdf2415ac7b802b1a49ac7abb4e62dd4b88a4585c2cc63087a8448002975404e` |
| Data caveats | FINAL board Done counts are status observations, not accepted PR revisions, labor, grade or adoption. 17/18 Dec values are reviewer-attested and await permissioned filtered exports containing all 21 IDs/statuses, filter, exact cutoff and hash. No daily values are interpolated. SIS89 is a separate historical story-point series. Actual cash, quota and owner minutes remain unknown. Retrospective owners/actions are proposals pending team confirmation. |
| Historical deadline / next actor | FINAL-16's historical 18 Dec 19:00 Almaty refresh deadline elapsed. Danaya independently verifies revision, shape, chart units, source caveats and readiness; record a dated acknowledgment or requested change. No new recipient-check due time was supplied. |
| Recovery | If exports or owner confirmations remain unavailable, retain reviewer-attested classification, unknown fields and unconfirmed actions; do not infer missing task-level statuses or effort. |

## H-FINAL-19-21 · File 08 and evidence package to Yerassyl

| Field | Record |
|---|---|
| From / to | Gleb Yurtayev → Yerassyl Babayev |
| Recipient task | [FINAL-21 · integration](https://app.clickup.com/t/z8q7hby8e4) |
| State | 22 Dec [delivery](https://app.clickup.com/t/z8q7hby8e4#comment-1100310000340146). Recipient sign-off pending. |
| Artifact | `submission/08-financial-and-resource-management-report.pdf` |
| PDF SHA-256 | `bf5853b320d45ca23fdcb44ab44df95321804f21513af3c8425b982033b29dbc` |
| Editable source / validation | `submission/sources/08-financial-resource-management-report.md`; `submission/sources/build_08.py`; `submission/sources/validate_19.py` |
| Forecast baseline | [FINAL-15](https://github.com/yerassyl-clou/SmartCampus/blob/a1b0e7d640c561aac52ede5fe2ce7339b44fa8a3/docs/final-exam/finance/FORECAST.csv) blob `10130b7230c41a362167eb9f412f38cf4a0bc88e`. M0 once, projected M9 −$30 to M10 +$490. Review pending. |
| Evidence mode | Offline build twice and four-page PDF readback. Matched the published bytes. No provider or adoption test. |
| Supporting files | `finance/FORECAST.csv`; `finance/ACTUALS.md`; all monitoring files listed in H-FINAL-19-09; `contributions/TEAM_CONTRIBUTION.md`; `contributions/FINAL-19.json`; `evidence/FINAL-19/EV-FINAL-19-01.md`; `evidence/FINAL-19/EV-FINAL-19-02.md` |
| Producer files | [PR #73 at 4985e086e7ae343b376afdacc835a0c688b06fc2](https://github.com/yerassyl-clou/SmartCampus/tree/4985e086e7ae343b376afdacc835a0c688b06fc2/docs/final-exam) |
| Historical deadline / next actor | The original 2 Dec 12:45 Almaty deadline and updated 18 Dec delivery window elapsed. Yerassyl independently verifies the exact branch revision, shared forecast hash, PDF source pointers, finance limits and requested handoffs; record a dated acceptance or change request. |
| Recovery | Keep the $0 cap separate from unknown actual charges. Preserve the annual projection but do not claim FINAL-15 acceptance or realized income. Keep costs, quota, hours, variance and contributions unknown without evidence. |

## Packet verification and unresolved receipts

The local build and document checks are recorded in
`evidence/FINAL-19/EV-FINAL-19-01.md`. The reviewer source and its exact
body hash are recorded in `evidence/FINAL-19/EV-FINAL-19-02.md`. This
envelope records delivery only. [Ratislav’s 19 Dec receipt](https://app.clickup.com/t/z8q7hby8e2#comment-1100310000329679) confirms his contribution and P-02/P-03 ownership. Minutes remain untracked.
