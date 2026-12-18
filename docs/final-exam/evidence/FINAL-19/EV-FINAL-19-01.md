# EV-FINAL-19-01 · File 08 and packet validation

**Observed date:** 2026-12-18, Asia/Almaty (exact hour/minute not recorded)
**Mode:** Local, offline document build and static-data validation
**Classification:** Project documentation and team-work metadata; no user
records, credentials, invoices or private time logs included
records, credentials, invoices or private time logs included
**Role:** FINAL-19 owner-prepared evidence for independent review
**Baseline repository HEAD:** `96f682c82864184012dab4e3e62f0e0e2e51e89b`
**Published producer revision:** None; evidence and generated files are in the
current uncommitted worktree.

## Dataset and expected result

Inputs are the normalized historical scenario CSV, the actuals and owner
evidence ledgers, dated performance/scope CSVs, event timeline, retrospective
and report Markdown. The two FINAL scope observations are sourced to
authenticated 11 Dec and 14 Dec snapshots pinned at
`ff1a6f9244e931282bd78d082758bc3876d87cb6`. Historical SIS89 points are kept
in story-point units and linked to its sprint report/CSVs.

Expected: one English PDF, annual totals charged once, 12 unknown historical
month allocations, three reconciled projection scenarios, actual expense and
labor fields visibly unknown where unsupported, separate FINAL/SIS89 chart
panels, clickable source references, and a passing static validation without
claiming a hosted test or acceptance.

## Commands and observed results

| Command / check | Expected | Observed |
|---|---|---|
| `python3 docs/final-exam/submission/sources/build_08.py` | Build PDF from editable Markdown and normalized inputs | Passed; generated the PDF at the path below. |
| `python3 docs/final-exam/submission/sources/validate_19.py` | Validate arithmetic, CSV shapes, scope counts, timeline/actions, activity/JSON and PDF | Passed: 9 burnup rows, 15 dated ledger rows (not a continuous daily series), 14 timeline events, 3 proposed actions, activity/JSON checks, 3-page PDF text and source links. |
| `pypdf` read-back | Confirm readable page tree, contents and links | Passed: 3 A4 pages; required text includes `2,040`, the M10 limitation, unknown actuals, FINAL-15 gate and speaker notes; 6 clickable source annotations. |
| Forecast recomputation | Reconcile historical and downside scenarios | Passed: `5600 − 1920 − 840 − 800 = 2040`; `2400 − 1920 − 360 − 800 = -680`; `2800 − 1920 − 420 − 800 = -340`. |
| FINAL scope validation | Preserve the filtered 21-task count and two dates | Passed: both 11 Dec and 14 Dec show 3 Done / 18 not Done; no current 18 Dec status inferred. |
| CSV shape and whitespace | Parse rows consistently; no trailing whitespace in assembled text files | Passed for 15 text files; all three validation CSVs have consistent row widths. |
| Hosted service, live account, charge or user test | No such test was authorized or required for this report build | Not run. No hosted/provider/user result is claimed. |

The chart is embedded as a vector visual in the PDF, page 2. FINAL task
counts and historical SIS89 story points are separate series and scales;
unknown 4 Nov EOD remains visibly marked unknown. It is not a product
screenshot or evidence of live service use.

## Artifact and input checksums

SHA-256 uses `shasum -a 256`; generated artifact checksum is the primary
reference for consumer verification.

| File | SHA-256 |
|---|---|
| `docs/final-exam/submission/08-financial-and-resource-management-report.pdf` | `00f28b3843d3c012ad2ddd3a6fc99e0b670839c9c4c12d342b7d1a3135f51a14` |
| `docs/final-exam/submission/sources/08-financial-resource-management-report.md` | `0409c7586b8ffb74e193ac657eaf7d401b4ed06d808c6425b6ddc95ee959f09f` |
| `docs/final-exam/submission/sources/build_08.py` | `c71d19c8151e6b66ff4d0dd7014bb57ec47b30cea5bfb67d0dc21985f3e16cc2` |
| `docs/final-exam/submission/sources/validate_19.py` | `2fa6073b29bea344b6ef2be50c9482c98daf3a7de6e51f3e13d1082c1687ca94` |
| `docs/final-exam/finance/FORECAST.csv` | `c7763e1a58b75350b4910a3b0da5b0f8ac517b8535d75b59cd08d70554726733` |
| `docs/final-exam/finance/ACTUALS.md` | `774bddad79c1289a6a03034ab4fb249e41845cc5012795ffa208513f319215f9` |
| `docs/final-exam/monitoring/BURNUP.csv` | `9849f0499f2fe3ff005c29ed0df7252ef313e891ec30fd11f0d8356a92b3e769` |
| `docs/final-exam/monitoring/DAILY_PERFORMANCE.csv` | `ab23321c32e425fb8c369042fc7159fd3bb1268dfbf9139716763c2c3cf9146a` |
| `docs/final-exam/monitoring/PERFORMANCE.md` | `879aa5dda629ab043e0985ac72eb2b3847a0875749c623856fe63cd0374053c5` |
| `docs/final-exam/monitoring/EVENT_TIMELINE.md` | `48d6d8a26289e00556b2413cda3cecb2940df0ffa16b91ce4653453a21dbd26d` |
| `docs/final-exam/monitoring/RETROSPECTIVE.md` | `79eff4bfe736da023a0ba6c9a714414f4a32fde9800c3c73f466027560147e84` |
| `docs/final-exam/contributions/TEAM_CONTRIBUTION.md` | `2a7faf3662c23095057847393a14259d35a66fae8374b7e3c73614a50569675a` |
| `docs/final-exam/activity/FINAL-19.csv` | `683aa411d200bccfa8b2ca265c968efd7bb1bc2e712e7e928455d3986f9b6f17` |
| `docs/final-exam/contributions/FINAL-19.json` | `193dd4998437190076dd2d2b754c234bb8282f4f07ca7beb7fb06cf8620f16da` |

## Limits and access

This evidence establishes only local generation and static consistency at
the recorded cutoff. It does not establish accepted FINAL-15 assumptions,
full-period provider billing, actual cash/quota, owner hours, percentages,
recipient verification, a current PR head, reviewer acceptance or task
completion. The linked upstream repository sources are revision-pinned.
The new local artifacts have not yet been published; consumers need the
exact committed revision and must independently verify it before integration.
