# Local PostgreSQL backup and restore rehearsal

From the repository root, run the pinned PR #43 migrations on two disposable PostgreSQL clusters.

    python3 infra/staging/rehearse-postgres.py

If PostgreSQL is installed outside your PATH, provide its bin directory. For Homebrew PostgreSQL 16, use the following command.

    python3 infra/staging/rehearse-postgres.py --pg-bin "$(brew --prefix postgresql@16)/bin"

The runner reads migrations 001–004 from commit 90d412440b31710298aa1e2bb22361007c4825cb in the local Git object store. It requires Python 3.9+, Git, and a local PostgreSQL installation with pgcrypto. Use the same installation for the server and clients. No database URL or provider credentials are needed.

The two clusters use separate private Unix sockets with TCP disabled. The runner supplies a local placeholder for Supabase roles and auth.uid(), then restores a schema-only archive and an archive containing synthetic rows. It verifies schema fingerprints, fixture counts and fingerprints, and catalog metadata after restore. It stops both clusters and deletes the temporary databases and archives on exit.

The result verifies local migration order and PostgreSQL restore mechanics. Hosted recovery, Supabase Auth, RLS behavior and Storage objects remain separate checks. The current SQL reservation limit of 10,485,760 bytes still needs reconciliation with the approved 10,000,000-byte contract before hosted use.

## Profile and grant preflight

Set `candidate_revision` to the full reviewed migration commit before proposing hosted apply. Read the plan first. It lists the ordered migration filenames and exact SHA-256 digests from Git without starting PostgreSQL. Compare the output with the reviewed migration list and the deployment runner's pending order.

```sh
python3 infra/staging/rehearse-postgres.py --migration-plan "$candidate_revision"
python3 infra/staging/rehearse-postgres.py --preflight-access "$candidate_revision"
```

The access preflight applies the same plan in a new Unix-socket-only PostgreSQL cluster, including any SQL migration appended after 004. The plan expects flat, regular `<version>_<name>.sql` files with distinct versions in increasing filename order. The JSON reports whether each authenticated actor sees only its own profile, protected profile columns remain unwriteable by that role, and the unrelated table and sequence retain their grants. Exit 1 reports a failed check. The 8 December result on the current producer pin records PostgreSQL `42P17`, protected-column grants and unrelated ACL drift. Complete separate Storage, Auth, role and recovery checks before hosted apply as described in [the staging contract](PRIVATE_STORAGE_AND_SESSION.md).

## Automatic RLS trigger ACL

Rehearse the ACL change in a disposable cluster with a synthetic `ensure_rls` trigger and a non-superuser `postgres` owner. This command checks the original and narrowed ACL, successful rollback, failure on unexpected ACL drift, and rollback of the ACL change when a probe fails.

```sh
python3 infra/staging/rehearse-postgres.py --pg-bin "$(brew --prefix postgresql@16)/bin" --rehearse-rls-acl
```

Run the operator SQL against the explicitly approved project as `postgres`. Cross-check the project ref and connection details in the project's Connect panel. Use the direct connection or the Session pooler on port 5432, the dashboard CA certificate, and an interactive password prompt. Set `approved_db` to a **password-free** libpq connection string such as `host=DB_HOST port=5432 user=DB_USER dbname=postgres sslmode=verify-full sslrootcert=/path/to/ca.crt`, using `postgres.<project-ref>` for the Session pooler. Run during the agreed change window without other operators modifying the function or trigger. [Supabase psql connection instructions](https://supabase.com/docs/guides/database/psql)

```sh
psql -X --password --dbname "$approved_db" --set=action=verify \
  --file=infra/staging/rls-auto-enable-acl.sql
```

| Action | Required starting ACL | Result on success |
|---|---|---|
| `verify` | `postgres=X/postgres` | Checks the current narrowed state and that automatic RLS still works. |
| `tighten` | `=X/postgres`, `postgres=X/postgres` | Revokes function `EXECUTE` from `PUBLIC`, `anon` and `authenticated`. Leaves the owner entry. |
| `rollback` | `postgres=X/postgres` | Restores the original `PUBLIC` `EXECUTE` entry on this function only. Requires approval to restore API roles' inherited access. |

Each action requires `ensure_rls` to be enabled and attached to the existing `public.rls_auto_enable()` function. It checks effective `EXECUTE` for `anon`, `authenticated`, `service_role` and `postgres`, verifies that creating an empty probe table in `public` automatically enables its RLS, then rolls back the probe before commit. An unexpected ACL, role inheritance, trigger, pre-existing probe name or failed test aborts the transaction. PostgreSQL can represent the original default ACL as `NULL`. Rollback restores the exact logical ACL entries, including grantors and grant options, as an explicit ACL. After an authorized hosted change, reconnect for catalog readback and rerun security advisor. [PostgreSQL privileges](https://www.postgresql.org/docs/16/ddl-priv.html) · [Supabase event triggers](https://supabase.com/docs/guides/database/postgres/event-triggers)

## Supabase Free recovery

Use the [manual backup and isolated restore runbook](SUPABASE_FREE_RECOVERY.md) for the authorized hosted project. A disposable PostgreSQL rehearsal verifies database mechanics. Hosted database, Auth and private Storage recovery require their own readback and acceptance.
