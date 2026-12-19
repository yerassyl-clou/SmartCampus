"""Disposable loopback workspace. Run with the RC Python environment."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import uuid

import psycopg

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
HOME = Path.home() / ".smartcampus-closed-stage"
DATA = HOME / "cluster"
BIN = Path("/opt/homebrew/opt/postgresql@16/bin")
DSN = psycopg.conninfo.make_conninfo(host=str(HOME), port=55497, user="postgres", dbname="smartcampus")
PG_ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "PGHOST": str(HOME),
          "PGUSER": "postgres", "PGPORT": "55497", "PGDATABASE": "smartcampus"}


def run(tool, *args):
    subprocess.run([BIN / tool, *args], env=PG_ENV, check=True, cwd=HOME)


def start():
    if not (DATA / "PG_VERSION").exists():
        run("initdb", "-D", DATA, "-U", "postgres", "-E", "UTF8", "--locale=C",
            "--auth-local=trust", "--auth-host=reject")
        with (DATA / "postgresql.conf").open("a") as stream:
            stream.write(f"\nlisten_addresses=''\nport=55497\nunix_socket_directories='{HOME}'\n")
    if not (DATA / "postmaster.pid").exists():
        run("pg_ctl", "-D", DATA, "-l", HOME / "postgres.log", "-w", "start")
    with psycopg.connect(DSN, dbname="postgres", autocommit=True) as db:
        if not db.execute("SELECT 1 FROM pg_database WHERE datname='smartcampus'").fetchone():
            db.execute("CREATE DATABASE smartcampus")
    with psycopg.connect(DSN, autocommit=True) as db:
        db.execute("CREATE TABLE IF NOT EXISTS local_install(name text PRIMARY KEY, sha text)")
        migrations = sorted((ROOT / "database/supabase/migrations").glob("*.sql"))
        for file in [HERE / "bootstrap.sql", *migrations, HERE / "accounts.sql"]:
            digest = hashlib.sha256(file.read_bytes()).hexdigest()
            done = db.execute("SELECT sha FROM local_install WHERE name=%s", (file.name,)).fetchone()
            if done:
                if done[0] != digest:
                    raise SystemExit(f"Applied SQL changed: {file.name}")
                continue
            print("Installing", file.name)
            db.execute(file.read_text())
            db.execute("INSERT INTO local_install VALUES (%s,%s)", (file.name, digest))


def verify():
    backup = HOME / "stage.dump"
    replica = "verify_" + uuid.uuid4().hex
    run("pg_dump", "-Fc", "-f", backup, "smartcampus")
    run("createdb", replica)
    try:
        run("pg_restore", "--exit-on-error", "-d", replica, backup)
        with psycopg.connect(DSN) as live, psycopg.connect(DSN, dbname=replica) as copy:
            tables = live.execute("SELECT schemaname,tablename FROM pg_tables WHERE "
                                  "schemaname NOT IN ('pg_catalog','information_schema')").fetchall()
            for schema, table in tables:
                query = psycopg.sql.SQL("SELECT count(*), sum(hashtextextended(row_to_json(t)::text,0)::numeric) "
                                        "FROM {} t").format(psycopg.sql.Identifier(schema, table))
                if live.execute(query).fetchone() != copy.execute(query).fetchone():
                    raise SystemExit(f"Mismatch in {schema}.{table}. Pause writes and rerun.")
            print(f"Restored and verified {len(tables)} tables")
    finally:
        run("dropdb", replica)


if __name__ == "__main__":
    os.umask(0o077)
    for key in list(os.environ):
        if key.startswith(("PG", "SUPABASE", "VERCEL")):
            del os.environ[key]
    HOME.mkdir(mode=0o700, exist_ok=True)
    if HOME.is_symlink() or HOME.stat().st_uid != os.getuid() or HOME.stat().st_mode & 0o077:
        raise SystemExit("Private stage directory required")
    match sys.argv[1:]:
        case ["start"]:
            start()
        case ["stop"]:
            run("pg_ctl", "-D", DATA, "-w", "stop")
        case ["dsn"]:
            print(DSN)
        case ["verify"]:
            verify()
        case ["serve"] | ["check"]:
            sys.path.insert(0, str(ROOT))
            from emulator import serve
            serve(DSN, ROOT, test=sys.argv[1] == "check")
        case _:
            raise SystemExit("stage.py start|stop|dsn|verify|check|serve")
