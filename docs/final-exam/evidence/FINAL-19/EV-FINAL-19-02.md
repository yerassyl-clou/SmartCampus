# EV-FINAL-19-02 · Reviewer-attested FINAL board aggregates

**Observed/retrieved:** 2026-12-18 19:22:08 Asia/Almaty
**Source timestamp:** 2026-12-18T14:22:08Z
**Mode:** Read-only retrieval of the GitHub PR review body; no board export was
retrieved or attached
**Classification:** Reviewer-attested aggregate status; not a raw task-level
snapshot and not independently re-read by this packet
**Role:** Supporting evidence for the 17/18 Dec aggregate rows in
`monitoring/BURNUP.csv` and `monitoring/DAILY_PERFORMANCE.csv`

## Source and integrity

- GitHub PR #73 review ID: `6412089575`, submitted by `yerassyl-clou` at the
  source timestamp above, on reviewed head
  `70b2d95b5c669c85de6ee43489f49177a9848a2d`.
- Read-only API source:
  <https://api.github.com/repos/yerassyl-clou/SmartCampus/pulls/73/reviews/6412089575>
- Human-readable source:
  <https://github.com/yerassyl-clou/SmartCampus/pull/73#pullrequestreview-6412089575>
- Corresponding ClickUp review receipt:
  <https://app.clickup.co/t/z8q7hby8e2#comment-1100310000326391>
- SHA-256 of exact UTF-8 bytes in the API response's `body` field:
  `4a2eb684fea852a0f5e569d0a39559531f1f397b628890d789f26485ccf61ff3`
- Retrieved body length: 3,372 bytes. The review was not edited or
  reinterpreted to create per-task statuses.

## Expected and observed

| Almaty cutoff | Expected from review | Observed in reviewer attestation | This packet's classification |
|---|---|---|---|
| 2026-12-17 10:00 | FINAL-only denominator 21 | 5 Done / 16 not Done | Reviewer-confirmed aggregate; no per-task rows attached |
| 2026-12-18 10:00 | FINAL-only denominator 21 | 6 Done / 15 In Progress | Reviewer-confirmed aggregate; no per-task rows attached |
| 2026-12-18 19:21:50 | FINAL-only denominator 21 | 6 Done / 13 In Progress / 2 Review, identified as FINAL-09 and FINAL-19 | Separate pre-review aggregate; no per-task rows attached |

These are board statuses, not accepted PR revisions, Git merge events, human
effort, grade or adoption measures. The review body does not provide the
all-21 task IDs/statuses, filter configuration, or an export/capture hash.
No missing task-level statuses have been inferred.

## Reproduction and limits

The review was retrieved through the GitHub API using a read-only GET. The
body SHA-256 was computed over `response["body"].encode("utf-8")`. Expected:
HTTP 200, review ID `6412089575`, the source timestamp and body SHA above.
Observed: all matched.

Still requested from the board owner/coordinator: a permissioned FINAL-only
export or capture for each of the three cutoffs, including the filter,
cutoff/time zone and all 21 task IDs/statuses, plus an exact source hash.
Until that evidence is supplied and independently reconciled, retain this
review-attested classification and do not call these raw board snapshots.
