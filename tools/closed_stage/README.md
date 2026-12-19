# Closed local workspace

Use only for synthetic data on macOS with Homebrew PostgreSQL 16 and the RC Python dependencies. Run from the repository root.

```sh
.venv/bin/python tools/closed_stage/stage.py start
.venv/bin/python tools/closed_stage/stage.py check
.venv/bin/python tools/closed_stage/stage.py serve
```

Build frontend/dist first for serve with VITE_SUPABASE_URL=http://127.0.0.1:5197, VITE_SUPABASE_PUBLISHABLE_KEY=sb_publishable_browser_test_fixture and VITE_SMARTCAMPUS_WORKSPACE_SERVICE=1. Open http://127.0.0.1:5197. The Google button opens a synthetic Operator or Student selector. The issuer label exists only for the in-process mock. Both users are registered and the operator has the admin ACL. Only the local cluster allows two workspace owners. The access function is unchanged.

Stop the foreground server with Ctrl-C. The following commands inspect the socket database, verify a database backup during a pause in writes, and stop PostgreSQL.

```sh
/opt/homebrew/opt/postgresql@16/bin/psql -X "$(.venv/bin/python tools/closed_stage/stage.py dsn)"
.venv/bin/python tools/closed_stage/stage.py migrations
.venv/bin/python tools/closed_stage/stage.py verify
.venv/bin/python tools/closed_stage/stage.py stop
```

Start reuses the private ~/.smartcampus-closed-stage cluster and installs new migrations. Socket trust relies on the private directory permissions. Keep the entire directory private.

The migrations command creates two temporary databases for a clean install and an upgrade from migration 005 with a synthetic owner, course, deadline, thread and message. Both checks retain the original singleton owner constraint. Neither uses the local account override.

Pause writes before running verify. It reads the live database and objects tree, writes a new private backup-*/ directory containing stage.dump and objects/, and restores both to separate temporary locations. It compares table counts and aggregate hashes, every file’s byte length and SHA-256, and each active ready document’s source key, size and digest. It rejects symlinks, special files and unsafe database paths. The command removes the disposable restore locations and prints the retained backup directory name on success. Keep the dump and objects from the same successful run together.
