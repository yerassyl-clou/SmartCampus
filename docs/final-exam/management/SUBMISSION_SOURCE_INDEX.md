# Exam evidence and review copies

The [updated handout summary](../requirements/OFFICIAL_EXAM_UPDATE.md) calls for ten separate English files. The old single-PDF plan is historical. Each presenter keeps a private submission receipt. Neither acceptance nor submission can be inferred from the presence of a file.

## Candidate register

The [team review task](https://app.clickup.com/t/z8q7hby8e4) tracks the private set. The versioned links below identify the original public work. Never substitute the earlier public exports for later private copies. The 18 December records remain dated snapshots.

| File | Source and owner | Outstanding check |
|---|---|---|
| 01, 03 and 08 | Gleb, frozen coordinator copies | Await corrected handoffs and one accepted monthly forecast. Keep unknown actuals separate from forecasts. |
| 02 | Danaya, [#60](https://github.com/yerassyl-clou/SmartCampus/blob/41e16afeca6fa820b5d47b8eec97015de78ed930/docs/final-exam/submission/02-product-backlog-and-user-stories.pdf) | Compare the later six-page copy with US02, US05 and US07. |
| 04 | Yerassyl, [#62](https://github.com/yerassyl-clou/SmartCampus/blob/c20ff99311f5febd8f778c4e1545790513f0cec3/docs/final-exam/submission/04-sprint-backlog-and-task-board.pdf) | Use the later private board review. Verify instructor access and permission to reuse the capture. |
| 05 | Yerassyl, [#63](https://github.com/yerassyl-clou/SmartCampus/blob/af4e3010da8d15a4db96e8083d51cb4abc154049/docs/final-exam/product/RELEASE_MANIFEST.md) | Verify offline launch on the venue computer and confirm ZIP eligibility. |
| 06 and 07 | Ratislav, [testing](../submission/06-testing-report.pdf) and [risks](../submission/07-risk-and-issue-register.pdf) | Four pages each. Preserve the historical [16 cases](../quality/cases.csv) with one offline pass, nine partial and six blocked. Obtain technical qualification separately. |
| 09 | Danaya, [#61](https://github.com/yerassyl-clou/SmartCampus/blob/d4041c2a2c234431566d6e037d7681b0a2741e7a/docs/final-exam/submission/09-project-performance-and-retrospective.pdf) | Reconcile the later four-page copy with dated performance and owner confirmations. |
| 10 | Team, [#65](https://github.com/yerassyl-clou/SmartCampus/blob/825b18c96cdd7645cba590a11bb07b983e5f695a/docs/final-exam/submission/PRESENTATION_HANDOFF.md) | Keep the editable deck private. Verify the team number, performance series, four approved portraits, contributions and a timed seven-minute presentation plus five minutes for the demo and questions. |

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
