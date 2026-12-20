"""Disposable loopback workspace. Run with the RC Python environment."""
from contextlib import contextmanager
import hashlib
import stat
import shutil
import tempfile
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
if not (BIN / "pg_ctl").exists() and shutil.which("pg_config"):
    BIN = Path(subprocess.check_output(["pg_config", "--bindir"], text=True).strip())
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
        for file in [HERE / "bootstrap.sql", *migrations, HERE / "accounts.sql", HERE / "release.sql",
                     ROOT / "database/supabase/operations/preview_api.sql",
                     ROOT / "database/supabase/operations/profile_api.sql", HERE / "server_login.sql"]:
            digest = hashlib.sha256(file.read_bytes()).hexdigest()
            done = db.execute("SELECT sha FROM local_install WHERE name=%s", (file.name,)).fetchone()
            if done:
                if done[0] != digest:
                    raise SystemExit(f"Applied SQL changed: {file.name}")
                continue
            print("Installing", file.name)
            db.execute(file.read_text())
            db.execute("INSERT INTO local_install VALUES (%s,%s)", (file.name, digest))


@contextmanager
def disposable_database():
    name = "verify_" + uuid.uuid4().hex
    run("createdb", name)
    try:
        yield name
    finally:
        run("dropdb", name)


def object_manifest(root, destination=None):
    """Copy and hash regular files. Open each entry relative to its parent without following links."""
    manifest = {}

    def visit(parent, relative):
        for name in os.listdir(parent):
            path = relative / name
            mode = os.stat(name, dir_fd=parent, follow_symlinks=False).st_mode
            flags = os.O_RDONLY | os.O_NOFOLLOW
            if stat.S_ISDIR(mode):
                if destination:
                    (destination / path).mkdir()
                child = os.open(name, flags | os.O_DIRECTORY, dir_fd=parent)
                try:
                    visit(child, path)
                finally:
                    os.close(child)
            elif stat.S_ISREG(mode):
                with os.fdopen(os.open(name, flags | os.O_NONBLOCK, dir_fd=parent), "rb") as stream:
                    if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                        raise SystemExit("Unexpected object type")
                    digest = hashlib.sha256()
                    size = 0
                    target = (destination / path).open("xb") if destination else None
                    try:
                        while block := stream.read(1024 * 1024):
                            digest.update(block)
                            size += len(block)
                            if target:
                                target.write(block)
                    finally:
                        if target:
                            target.close()
                    manifest[path.as_posix()] = (size, digest.hexdigest())
            else:
                raise SystemExit("Symlink or special file in private object storage")

    if destination:
        destination.mkdir()
    directory = os.open(root, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        visit(directory, Path())
    finally:
        os.close(directory)
    return manifest


def verify_objects(db, manifest):
    rows = db.execute("""SELECT d.source_key,d.source_bytes,d.source_sha256,
                         EXISTS (SELECT FROM public.upload_intents i
                             JOIN smartcampus_private.text_uploads t ON t.intent_id=i.id
                             WHERE i.document_id=d.id AND i.owner_key=d.owner_key AND i.status='ready'),
                         EXISTS (SELECT FROM public.document_chunks c WHERE c.owner_key=d.owner_key
                             AND c.document_id=d.id AND c.deleted_at IS NULL AND btrim(c.excerpt)<>'')
                         FROM public.documents d WHERE d.deleted_at IS NULL AND d.ingestion_status='ready'""").fetchall()
    for key, size, digest, text_only, has_text in rows:
        if text_only:
            if not has_text or not size or not digest or key in manifest:
                raise SystemExit("Ready text-only document lacks text, metadata, or still has original bytes")
            continue
        if not key or chr(92) in key or any(part in ("", ".", "..") for part in key.split("/")):
            raise SystemExit("Unsafe ready document source key")
        if manifest.get(key) != (size, digest):
            raise SystemExit("Ready document missing or inconsistent with restored bytes")
    return len(rows)


def verify():
    backup = Path(tempfile.mkdtemp(prefix="backup-", dir=HOME))
    with psycopg.connect(DSN) as db:
        if db.execute("SELECT EXISTS(SELECT FROM smartcampus_private.upload_parts)").fetchone()[0]:
            raise SystemExit("In-flight transfers. Finish or cancel transfers before backup.")
    run("pg_dump", "--no-unlogged-table-data", "-Fc", "-f", backup / "stage.dump", "smartcampus")
    original = object_manifest(HOME / "objects", backup / "objects")
    with disposable_database() as replica, tempfile.TemporaryDirectory(dir=HOME) as scratch:
        restored = Path(scratch) / "objects"
        saved = object_manifest(backup / "objects", restored)
        recovered = object_manifest(restored)
        if not original == saved == recovered == object_manifest(HOME / "objects"):
            raise SystemExit("Private object mismatch. Pause writes and rerun.")
        run("pg_restore", "--exit-on-error", "-d", replica, backup / "stage.dump")
        with psycopg.connect(DSN) as live, psycopg.connect(DSN, dbname=replica) as copy:
            live.read_only = copy.read_only = True
            tables = live.execute("SELECT schemaname,tablename FROM pg_tables WHERE "
                                  "schemaname NOT IN ('pg_catalog','information_schema')").fetchall()
            for schema, table in tables:
                query = psycopg.sql.SQL("SELECT count(*), sum(hashtextextended(row_to_json(t)::text,0)::numeric) "
                                        "FROM {} t").format(psycopg.sql.Identifier(schema, table))
                if live.execute(query).fetchone() != copy.execute(query).fetchone():
                    raise SystemExit(f"Mismatch in {schema}.{table}. Pause writes and rerun.")
            ready = verify_objects(copy, recovered)
            print(f"Restored and verified {len(tables)} tables, {len(saved)} files, "
                  f"{ready} active ready documents. Private backup {backup.name}")


def migration_checks():
    migrations = sorted((ROOT / "database/supabase/migrations").glob("*.sql"))
    # Roles already belong to the local cluster. Never apply the lab account override here.
    bootstrap = (HERE / "bootstrap.sql").read_text()
    bootstrap = bootstrap[bootstrap.index("CREATE SCHEMA auth;"):]
    for upgrade in (False, True):
        with disposable_database() as name, psycopg.connect(DSN, dbname=name, autocommit=True) as db:
            db.execute(bootstrap)
            for file in migrations:
                if not file.read_text().strip():
                    raise SystemExit(f"Empty migration {file.name}")
                db.execute(file.read_text())
                if upgrade and file.name == "005_workspace_session_rls.sql":
                    db.execute("""
                        INSERT INTO auth.users(id,email,email_confirmed_at)
                          VALUES (gen_random_uuid(),'prior@example.test',now());
                        INSERT INTO smartcampus_private.workspace_owner(owner_key,google_email,issuer)
                          SELECT id,email,'https://staging.supabase.co/auth/v1' FROM auth.users;
                        INSERT INTO public.courses(owner_key,title) SELECT id,'Existing' FROM auth.users;
                        INSERT INTO public.deadlines(owner_key,course_id,title,due_on)
                          SELECT owner_key,id,'Read','2026-12-31' FROM public.courses;
                        INSERT INTO public.threads(owner_key,course_id,title)
                          SELECT owner_key,id,'Study' FROM public.courses;
                        INSERT INTO public.messages(owner_key,thread_id,role,content)
                          SELECT owner_key,id,'user','Prior question' FROM public.threads;
                    """)
            singleton = db.execute("""SELECT pg_get_constraintdef(oid) FROM pg_constraint
                WHERE conrelid='smartcampus_private.workspace_owner'::regclass AND contype='p'""").fetchone()
            if singleton != ("PRIMARY KEY (singleton)",):
                raise SystemExit("Workspace singleton missing")
            if upgrade and db.execute("""
                SELECT c.title,d.title,d.due_on::text,m.content
                FROM smartcampus_private.workspace_owner w JOIN public.courses c USING(owner_key)
                JOIN public.deadlines d ON d.course_id=c.id JOIN public.threads t ON t.course_id=c.id
                JOIN public.messages m ON m.thread_id=t.id WHERE w.google_email='prior@example.test'
            """).fetchall() != [("Existing", "Read", "2026-12-31", "Prior question")]:
                raise SystemExit("Upgrade lost synthetic data")
            print("Upgrade" if upgrade else "Clean install", "passed", len(migrations), "migrations")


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
        case ["migrations"]:
            migration_checks()
        case ["verify"]:
            verify()
        case ["serve"] | ["check"]:
            sys.path.insert(0, str(ROOT))
            from emulator import serve
            serve(DSN, ROOT, test=sys.argv[1] == "check")
        case _:
            raise SystemExit("stage.py start|stop|dsn|migrations|verify|check|serve")
