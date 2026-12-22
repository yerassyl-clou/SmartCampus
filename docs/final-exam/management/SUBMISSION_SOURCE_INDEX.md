# Exam evidence and review copies

The [updated handout summary](../requirements/OFFICIAL_EXAM_UPDATE.md) calls for ten separate English files. The old single-PDF plan is historical. Each presenter keeps a private submission receipt. Neither acceptance nor submission can be inferred from the presence of a file.

## Candidate register

The [22 December team review receipt](https://app.clickup.com/t/z8q7hby8e4#comment-1100310000343110) identifies the private ten-file defense set. The versioned links below identify public review copies, not an LMS submission. Never substitute the historical public exports for later private copies. The 18 December records remain dated snapshots.

| File | Source and owner | Outstanding check |
|---|---|---|
| 01, 03 and 08 | Gleb, [01](https://github.com/yerassyl-clou/SmartCampus/blob/a1b0e7d640c561aac52ede5fe2ce7339b44fa8a3/docs/final-exam/submission/01-business-case.pdf), [03](https://github.com/yerassyl-clou/SmartCampus/blob/a1b0e7d640c561aac52ede5fe2ce7339b44fa8a3/docs/final-exam/submission/03-product-roadmap.pdf) and [08](https://github.com/yerassyl-clou/SmartCampus/blob/4985e086e7ae343b376afdacc835a0c688b06fc2/docs/final-exam/submission/08-financial-and-resource-management-report.pdf) | Each delivered copy has four pages. Both source branches use forecast blob `10130b7230c41a362167eb9f412f38cf4a0bc88e`. Obtain independent review. Actual hours and costs remain unknown. |
| 02 | Danaya, [#60](https://github.com/yerassyl-clou/SmartCampus/blob/41e16afeca6fa820b5d47b8eec97015de78ed930/docs/final-exam/submission/02-product-backlog-and-user-stories.pdf) | The publicly pinned PDF has five pages. The newer six-page copy is in the controlled team package and maps US02 to sessions, US05 to grounded answers and US07 to privacy. Confirm the [mapping](https://github.com/yerassyl-clou/SmartCampus/blob/5d6b639d76d84619984f5a550414284fd6270359/docs/final-exam/handoffs/FINAL-15.md) with the owners. |
| 04 | Yerassyl, [#62](https://github.com/yerassyl-clou/SmartCampus/blob/c20ff99311f5febd8f778c4e1545790513f0cec3/docs/final-exam/submission/04-sprint-backlog-and-task-board.pdf) | The public PDF has three pages and preserves a historical board snapshot. Use the later private board review for defense. Verify instructor access and permission to reuse the capture. |
| 05 | Yerassyl, [#63](https://github.com/yerassyl-clou/SmartCampus/blob/af4e3010da8d15a4db96e8083d51cb4abc154049/docs/final-exam/product/RELEASE_MANIFEST.md) | Loopback playback reached the cited passage without external requests. Verify the venue computer and ZIP eligibility. |
| 06 and 07 | Ratislav, [testing](../submission/06-testing-report.pdf) and [risks](../submission/07-risk-and-issue-register.pdf) | Four pages each. Preserve the historical [16 cases](../quality/cases.csv) with one offline pass, nine partial and six blocked. Obtain technical qualification separately. |
| 09 | Danaya, [#61](https://github.com/yerassyl-clou/SmartCampus/blob/d4041c2a2c234431566d6e037d7681b0a2741e7a/docs/final-exam/submission/09-project-performance-and-retrospective.pdf) | The publicly pinned PDF has two pages and is historical. The later private four-page copy includes seven observations through 18 Dec. Keep the [dated inputs](https://github.com/yerassyl-clou/SmartCampus/blob/47ef4022e19be465807422e779dd14c3a6e38b48/docs/final-exam/handoffs/FINAL-19.md) distinct from SIS89 story points. Confirm team actions. |
| 10 | Team, [#65](https://github.com/yerassyl-clou/SmartCampus/blob/825b18c96cdd7645cba590a11bb07b983e5f695a/docs/final-exam/submission/PRESENTATION_HANDOFF.md) | Keep the editable deck private. The 22 Dec revision includes the seven-point burnup. Verify the team number, four approved portraits, contributions and a timed seven-minute presentation plus five minutes for the demo and questions. |

The [22 December delivery](https://app.clickup.com/t/z8q7hby8e4#comment-1100310000340146) records the exact 01, 03 and 08 exports. Compare their SHA-256 values before replacing any earlier copies.

- 01 · `4f756772d3f2463bb89262df18bc34b504ee8cdcfa5e59d7edf4aa7254534cba`
- 03 · `6dc2abf224e0518e21c881edde94938a58cb76a713252922c4ca869c4ac31cc6`
- 08 · `bf5853b320d45ca23fdcb44ab44df95321804f21513af3c8425b982033b29dbc`

## Checks for the team

Run `python3 docs/final-exam/submission/sources/build_reports.py` in a clean copy with Python 3.12 and ReportLab 4.1.0. Compare both files with the following SHA-256 values from [#58](https://github.com/yerassyl-clou/SmartCampus/blob/fb0d894172fc0c58352f82f2df39bad2379d8367/docs/final-exam/submission/sources/build_reports.py). The report describes its own historical test cut. Later runtime changes require a separate run.

- 06 · `746310864548e347870e7bd1d88b7606f598729db09fda64ce431a9b7e80dd4c`
- 07 · `ed7b241d774283990de5bf2b0cd6add70481b26aac771ef812cacbfd25fa6b5b`

Use the [device checklist](../submission/DEFENSE_COMPUTER_CHECKLIST.md), [technical notes](../presentation/TECHNICAL_SLIDE_INPUT.md), [English transcript](../demo/TRANSCRIPT.md) and [walkthrough](../product/DEMO_SCRIPT.md). The private recording remains deferred. The proposed 00:16–01:31 cue replaces the older 90-second cue. The offline app and recording are different builds. Neither demonstrates hosted inference.

## Credits

- [ratislavka · PR 58](https://github.com/yerassyl-clou/SmartCampus/pull/58) · [fb0d894172fc0c58352f82f2df39bad2379d8367](https://github.com/yerassyl-clou/SmartCampus/blob/fb0d894172fc0c58352f82f2df39bad2379d8367/docs/final-exam/submission/.gitattributes)
- [ratislavka · PR 59](https://github.com/yerassyl-clou/SmartCampus/pull/59) · [89c57406a9d02ac4440383fe0aadee1b265317ab](https://github.com/yerassyl-clou/SmartCampus/blob/89c57406a9d02ac4440383fe0aadee1b265317ab/docs/final-exam/demo/TRANSCRIPT.md)
- [aliyevadanaya · PR 60](https://github.com/yerassyl-clou/SmartCampus/pull/60) · [41e16afeca6fa820b5d47b8eec97015de78ed930](https://github.com/yerassyl-clou/SmartCampus/blob/41e16afeca6fa820b5d47b8eec97015de78ed930/docs/final-exam/submission/02-product-backlog-and-user-stories.pdf)
- [aliyevadanaya · PR 61](https://github.com/yerassyl-clou/SmartCampus/pull/61) · [d4041c2a2c234431566d6e037d7681b0a2741e7a](https://github.com/yerassyl-clou/SmartCampus/blob/d4041c2a2c234431566d6e037d7681b0a2741e7a/docs/final-exam/submission/09-project-performance-and-retrospective.pdf)
- [yerassyl-clou · PR 62](https://github.com/yerassyl-clou/SmartCampus/pull/62) · [c20ff99311f5febd8f778c4e1545790513f0cec3](https://github.com/yerassyl-clou/SmartCampus/blob/c20ff99311f5febd8f778c4e1545790513f0cec3/docs/final-exam/submission/04-sprint-backlog-and-task-board.pdf)
- [yerassyl-clou · PR 63](https://github.com/yerassyl-clou/SmartCampus/pull/63) · [af4e3010da8d15a4db96e8083d51cb4abc154049](https://github.com/yerassyl-clou/SmartCampus/blob/af4e3010da8d15a4db96e8083d51cb4abc154049/docs/final-exam/product/RELEASE_MANIFEST.md)
- [yerassyl-clou · PR 65](https://github.com/yerassyl-clou/SmartCampus/pull/65) · [825b18c96cdd7645cba590a11bb07b983e5f695a](https://github.com/yerassyl-clou/SmartCampus/blob/825b18c96cdd7645cba590a11bb07b983e5f695a/docs/final-exam/requirements/OFFICIAL_EXAM_UPDATE.md)

## Public archive and private delivery boundary

This branch preserves already-public PDF copies 01, 02 (historical), 03, 04 (historical), 06, 07, 08 and 09 (historical), and selected editable sources under `docs/final-exam/`. Files 05 and 10 are represented by their manifest and handoff; the offline bundle and editable slide deck are not distributed in this public repository. Approved portraits, private board captures, QA screenshots, test account data and individual submission receipts stay in authorized team storage. The private bundle is not evidence of instructor access, teammate acknowledgments, LMS turn-in, hosted qualification or recruitment.

### Rebuilding historical sources

The archival generators are retained for attribution, not as a standalone build. Use the original source checkout for the [File 05 handoff](https://github.com/yerassyl-clou/SmartCampus/blob/af4e3010da8d15a4db96e8083d51cb4abc154049/docs/final-exam/handoffs/FINAL-17.md) and [packager](https://github.com/yerassyl-clou/SmartCampus/blob/af4e3010da8d15a4db96e8083d51cb4abc154049/infra/release/build_trial_zip.py), the [File 08 build and verification inputs](https://github.com/yerassyl-clou/SmartCampus/blob/4985e086e7ae343b376afdacc835a0c688b06fc2/docs/final-exam/submission/sources/build_08.py), and the [presentation rehearsal handoff](https://github.com/yerassyl-clou/SmartCampus/blob/825b18c96cdd7645cba590a11bb07b983e5f695a/docs/final-exam/submission/DEFENSE_SCRIPT_AND_REHEARSAL.md). Previously published PDF bytes are unchanged.

### Dated production evidence

On 20 December 2026 SmartCampus went live at [smartcampus.live](https://smartcampus.live/) with the Google-authenticated workspace: [production deployment](https://vercel.com/yerassyl-clous-projects/smartcampus-frontend/41frQuLxcoAkwPpBzGiEYaD9ERkx), release commit [063c9e3](https://github.com/yerassyl-clou/SmartCampus/commit/063c9e3e7a935d47036abd576dea0f59317a3d53). The go-live date does not establish later QA acceptance, actual student reach or capacity for fifty simultaneous users. Report those separately from dated evidence.
