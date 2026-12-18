# FINAL-10 course, document and deadline QA

Baseline: accepted FINAL-06 merge `6c328b24f77e54f4e4efc0d520d1ce973510ac78`. Tested implementation commit `98d83b268c5d1c3b50a41cb36cfe79388073e156`, frontend tree `409849a2e5716a84dbbc59c77f2dc43adc667a16`. The delivery commit adds evidence and does not change the tested frontend tree.

| Workflow | Expected and observed in local Chromium |
| --- | --- |
| Course CRUD | Unicode create, whitespace rejection, rename after reload, cancel deletion with Escape, confirm deletion, focus fallback and empty document state. Scope stays on the selected course. |
| Upload boundaries | Reject unsupported type and 10,000,001 bytes. Process a 10,000,000-byte signature-only synthetic PDF in browser memory and a signature-only DOCX fixture. Report 6,291,456 bytes at interruption and resume in the same view. Reject duplicate bytes within the course. |
| Recovery and source | Cancel, retry, restart after simulated lease expiry, distinguish scanned and damaged signatures, confirm deletion, and open the curated original excerpt by keyboard. |
| Deadlines | Add, edit, complete, reopen and delete a date-only deadline. Verify 19:00 UTC changes the Almaty calendar day with the browser set to America/Los_Angeles. Confirm exact-date extraction explicitly, reject a relative candidate, and see provenance in the aggregate view. |
| Eligibility and presentation | Denied session hides the workspace. Unknown course ID returns the same unavailable view. Test EN/RU/KK × both themes × 375 and 1440 widths, mobile source drawer and return focus, and intercepted local session authorization. Existing synthetic-over-legacy regression remains in the full suite. |

## Mode, reproducibility and hold

From `frontend/` run `npm ci`, `npm run build`, `npx playwright test tests/v2-courses.spec.js`, and `npm test`. For fresh proof, pass an absolute directory in `FINAL10_CAPTURE_DIR` to the targeted run. Logs and [capture manifest](../evidence/FINAL-10/captures.json) are bundled together. The session HTTP request is fulfilled by Playwright and all foreign/API/Auth/Storage requests are blocked by the route guard in the local proof. App access still follows FINAL-06 server eligibility. Fixture mutations require a Vite development build, explicit enablement, same loopback origin and the browser fixture key. The guest replay stays read-only.

The transfer simulation reads file slices, validates a file signature and computes SHA-256. It has no TUS transport, backend parser, original-file storage or hosted authorization. Parser/lease outcomes are authored scenarios. Upload retry/resume retains offsets in the current view. Metadata and changes persist in tab-scoped, fixture-owner-keyed session storage. A reload discards unfinished bytes. The UI exposes the authored sample excerpt. Locally uploaded files have metadata only.

The published playbook uses 10,000,000 bytes. The unaccepted FINAL-07 packet in PR #43 uses 10,485,760 bytes. This fixture uses the playbook limit pending producer reconciliation. Authorized direct smoke remains unresolved. When FINAL-07/08 and the release owner supply the accepted environment and wire shape, verify the exact approved cap and cap+1, interruption/resume to the reserved private key, small finalize/retry bodies, duplicate/expiry and scoped source/deletion across two authorized synthetic accounts. Record actual network and storage proof before any hosted claim.

Browser fixtures cover the defined cases above. A manual screen-reader review, native linguistic review and hosted access verification remain open. `npm ci` reported two dependency advisories in the existing dependency set.

## 8 December rework for F10-ADAPTER-01

The November results above describe the originally reviewed head `9450bdfb6154fef20725b8d4f68af89af32d0c68`. The revised Chromium success cases use readable, synthetic course material. From `frontend/`, run `node tests/fixtures/readable-uploads.mjs /path/to/empty-output` to export the same files for a future isolated service test. The two large PDFs are generated on demand.

| File | Bytes | Expected content or result |
| --- | ---: | --- |
| `fixture-interrupted.pdf` | 10,000,000 | Page 1 states “Project proposal is due on 2026-11-28.” and “Peer review takes place in Week 8.” Only the first passage gives a calendar date. |
| `same-bytes.pdf` | 10,000,000 | Renamed duplicate with the same SHA-256, `29a563b3a13644f630624e29501dc24f27b5eb9b0a0146cc99a846306c2dd519`. |
| `oversized.pdf` | 10,000,001 | A readable copy above the decimal limit. The UI must reject it. |
| `fixture-expired.pdf` | 710 | A small, readable PDF for a successful retry. Lease expiry in the local suite is simulated by filename. |
| `outline.docx` | 936 | The second paragraph reads “Course reading is due on 2026-11-29.” |

On 8 December, `npm run build` passed and `npm test` passed all 94 Chromium tests in 38.7 seconds, including the nine FINAL-10 cases. This run used the local fixture profile with the revised files.

Offline verification used `wc -c` for the lengths, `cmp` for the duplicate, and `diff -rq` for two independent exports. Poppler `pdftotext` extracted both passages from the PDFs. `unzip -t` validated the DOCX archive and macOS `textutil -convert txt -stdout` extracted its dated paragraph. These checks establish the test inputs' readability. The application’s local transfer path still simulates interruption, ingestion and storage.

**Next service checks at 1440 and 375 px.** On the authorized combined candidate, reopen an owned course from a fresh signed-in context. Interrupt the supported transfer after a server-acknowledged chunk, resume it, and confirm the service receives exactly 10,000,000 bytes and finalizes one canonical document. Check the duplicate and deletion against service state. Compare the returned quotation and locator with the known PDF page or DOCX paragraph. Confirm the explicit date, leave Week 8 undated and verify completion and provenance after signing in again. Record the stage and producer revisions with the observed results. F10-ADAPTER-01 remains open pending accepted FINAL-04/07/08 inputs and these checks.
