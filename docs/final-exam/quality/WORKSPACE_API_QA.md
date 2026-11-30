# Workspace API qualification

The existing FastAPI app mounts /api/v2 separately. The 64 KiB JSON cap applies while reading the stream; scoped errors carry a generated request ID and no-store. Private identity comes from the configured Supabase Auth user service. The route rejects an absent bearer, unverified/non-Google identity and unavailable configuration. No hosted identity request was performed.

Isolated QA injects two synthetic actor UUIDs and a temporary SQLite file, never a browser-selectable test role. Transactions serialize owner-scoped writes, save mutation results and cascade manual deadlines on course removal. The test creates and renames a course, replays and conflicts a key, creates/completes a deadline, changes actor and verifies owner isolation, then removes the course. The default persistence dependency returns unavailable pending the accepted schema adapter; real workspace writes stay held.

Python 3.12, python -m pytest backend/tests -q: 131 passed, one deprecation warning. Health and readiness indicate the demo mode. Production row policies, cloud persistence, consent retention, live auth, and direct-upload integration still need the producer’s accepted revision and authorized Preview.
