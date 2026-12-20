# Closed local workspace

Use synthetic data only. Run from the repository root as an unprivileged user with Python 3.12, Node 22 and PostgreSQL 16 (Homebrew or the binaries returned by pg_config). The browser suite needs Chromium and a free loopback port 5197.

~~~sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-ci.txt
(cd frontend && npm ci && npx playwright install chromium)
sh tools/closed_stage/build.sh
sh tools/closed_stage/rehearse.sh
~~~

Rehearsal uses a private temporary home, migrates both an empty and an older populated database, tests token rotation, runs a real HTTP browser session, and restores a backup. It leaves the private directory printed on startup and shuts down the stage. Set STAGE_EVIDENCE to an existing private directory to keep synthetic screenshots. The standard frontend Playwright suite builds a different mode into dist. Run build.sh again before serving this stage.

~~~sh
.venv/bin/python tools/closed_stage/stage.py start
.venv/bin/python tools/closed_stage/stage.py check
.venv/bin/python tools/closed_stage/stage.py serve
~~~

Open http://127.0.0.1:5197/signin and use Continue with Google. The loopback PKCE emulator offers Student, Student B and Operator. A random run identifier links the three synthetic participants. Only the local auth emulator and fixture setup use the cluster owner. Workspace requests use a separate NOINHERIT login, a transaction-scoped role and row policies. The owner singleton stays intact. The inline extractor is local only. Hosted workspaces require an explicitly enabled, budgeted provider.

The API retains extracted text and metadata. Temporary transfer parts use an unlogged table with deletion triggers on completion, failure and cancellation. Expired transfers are purged on upload/list traffic. A separate, approved purge schedule is needed for an idle deployment. Keep the emulator, synthetic release and continuous-coverage flag local to this disposable lab.

Run `.venv/bin/python tools/closed_stage/compatibility.py` for the exact owner-only upgrade path and transactional rollback. While the socket-only cluster runs, `.venv/bin/python tools/closed_stage/cohort.py` creates an independent disposable database and exercises paginated reports with 52 synthetic students. It never connects to a hosted service.

Stop the foreground server with Ctrl-C before the following operations.

~~~sh
.venv/bin/python tools/closed_stage/stage.py migrations
.venv/bin/python tools/closed_stage/stage.py verify
.venv/bin/python tools/closed_stage/stage.py stop
~~~

Start reuses ~/.smartcampus-closed-stage and checks digests of applied SQL. The cluster accepts connections only through its private Unix socket. The migrations command checks a clean install and an upgrade after 005 with a prior synthetic account, course, deadline, thread and message. Both checks retain the singleton owner constraint.

Pause writes and complete or cancel in-flight transfers before verify. Unlogged data is excluded from the dump. Text-only rows are checked for extracted chunks, metadata and absence of original bytes. It saves stage.dump and objects together in a new private backup directory, then restores them to separate temporary locations. It compares table counts and aggregate hashes, every file’s length and SHA-256, and active source keys, sizes and digests. It rejects symlinks, special files and unsafe database paths. The restored test locations are removed. Keep the original backup pair private and together.
