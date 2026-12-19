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
.venv/bin/python tools/closed_stage/stage.py verify
.venv/bin/python tools/closed_stage/stage.py stop
```

Start reuses the private ~/.smartcampus-closed-stage cluster and installs new migrations. Socket trust relies on the private directory permissions. The verify command overwrites stage.dump, restores into a temporary database, compares row counts and aggregate hashes, then drops only that temporary database. Back up objects/ separately for file recovery. Keep the entire directory private.
