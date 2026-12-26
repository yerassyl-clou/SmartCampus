> Historical planning record from 14 December. Review and submission dates below were targets. No completed rehearsal or delivery is implied.

# Defense computer and final acceptance checklist

**Proposed rehearsal:** 18 December 2026 at 20:00 Asia/Almaty. Yerassyl confirmed the proposed slot. The other presenters must still confirm. No timed run has been recorded.

## Before the talk

- [ ] Copy the ten review files and checksum manifest to the defense computer. Keep the permissioned video separate. Verify SHA-256 with `shasum -a 256 -c SHA256SUMS` from the review directory, or compare each file with `Get-FileHash -Algorithm SHA256` on Windows.
- [ ] Open the exact file 10 in the presentation application. Check all 20 slides, speaker notes, projector contrast, fonts, images, source links and the 4 real portraits. Disable notifications. Confirm a PDF fallback opens locally.
- [ ] Extract the complete file 05 into a new directory. Check Python 3.9 or later. Disconnect the demo machine from the network if this does not interrupt the meeting. From the extracted directory run `python3 run_demo.py` or `py -3 run_demo.py` on Windows. Keep the terminal open and use its printed loopback URL.
- [ ] Select **Try the demo** and Design Research. Play the sample answer. Open the syllabus citation with Enter, verify section 3, November 30, the research question and two interview prompts. Close with Escape. Show the deadline panel, using the Deadlines tab on narrow screens. Confirm the example label remains visible. Stop the launcher after the demo with Ctrl+C.
- [ ] Test the local video in the intended player, with captions readable from the back of the room. Check instructor-equivalent access to permissioned resources separately. Never show a logged-in operator dashboard or credentials to the audience.

## Backup evidence and timing

The coordinator retrieved the [FINAL-20 recording](https://github.com/yerassyl-clou/SmartCampus/blob/89c57406a9d02ac4440383fe0aadee1b265317ab/docs/final-exam/demo/VIDEO_INDEX.md) from ClickUp on 14 December. Full FFmpeg decoding and eight sampled frames passed. The file contains H.264 video, a 1280 × 860 encoded frame with captions and 141.640 seconds of playback. SHA-256 `6ff7b445f5491571aa5d6b6def28e1e1fac16aaaed4b1979e3fb9f5b27badc01`. This is a separate synthetic recording of main `6c328b2`. File 05 uses `6ef8fa3`.

If the prototype cannot start, identify the recording and play **00:16–01:31** (75 seconds). It shows the dashboard, course, sample answer and source. Reserve 25 seconds for the deadline and limitations. For a late failure, use only the remaining time or the labeled screenshots. Stop at 1:40 to preserve 3:20 for questions. The recording shows no live inference or production usage.

## Run log and acceptance

Record the actual date, presenter names, computer and application versions, file 05 and 10 hashes, measured talk and demo times, offline launch and playback results, failures, assigned fixes and retest evidence. Keep the log blank until the run.

- [ ] On 19 December the independent reviewer checks the ten hashes against the [source index](../management/SUBMISSION_SOURCE_INDEX.md), records the verdict for each artifact and verifies links as an authorized viewer. Resolve US07 and file 07 references, forecast duplication and FINAL-19 coverage. Carry unsupported amounts and hours as unknown.
- [ ] Confirm the team number, exact Teams cutoff and acceptance of ZIP delivery. On 20 December each member uploads all ten separate English files before the exam and retains their own receipt privately. Exclude source folders, this checklist, the video and the preview copy.
- [ ] Keep the pre-upload snapshot intact. Only a qualified workspace release permits recruitment through 27 December. Any later evidence belongs in a separate follow-up.
