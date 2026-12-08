# Local PostgreSQL backup and restore rehearsal

From the repository root, run the pinned PR #43 migrations on two disposable PostgreSQL clusters.

    python3 infra/staging/rehearse-postgres.py

If PostgreSQL is installed outside your PATH, provide its bin directory. For Homebrew PostgreSQL 16, use the following command.

    python3 infra/staging/rehearse-postgres.py --pg-bin "$(brew --prefix postgresql@16)/bin"

The runner reads migrations 001–004 from commit 90d412440b31710298aa1e2bb22361007c4825cb in the local Git object store. It requires Python 3.9+, Git, and a local PostgreSQL installation with pgcrypto. Use the same installation for the server and clients. No database URL or provider credentials are needed.

The two clusters use separate private Unix sockets with TCP disabled. The runner supplies a local placeholder for Supabase roles and auth.uid(), then restores a schema-only archive and an archive containing synthetic rows. It verifies schema fingerprints, fixture counts and fingerprints, and catalog metadata after restore. It stops both clusters and deletes the temporary databases and archives on exit.

The result verifies local migration order and PostgreSQL restore mechanics. Hosted recovery, Supabase Auth, RLS behavior and Storage objects remain separate checks. The current SQL reservation limit of 10,485,760 bytes still needs reconciliation with the approved 10,000,000-byte contract before hosted use.
