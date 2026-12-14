#!/usr/bin/env python3
"""Restore a reviewed SmartCampus schema and synthetic rows in disposable clusters."""

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic


REVISION = "90d412440b31710298aa1e2bb22361007c4825cb"
MIGRATION_ROOT = "database/supabase/migrations"
MIGRATION_NAME = re.compile(r"([0-9]+)_[A-Za-z0-9][A-Za-z0-9_-]*\.sql")
SHELL_ENV = {"PATH": os.environ.get("PATH", os.defpath), "LC_ALL": "C", "TZ": "UTC"}
PORT = "55443"
OPERATOR = "smartcampus_rehearsal"
BOOTSTRAP_ROLES = """
CREATE ROLE anon NOLOGIN;
CREATE ROLE authenticated NOLOGIN;
CREATE ROLE service_role NOLOGIN;
"""
BOOTSTRAP_AUTH = """
CREATE SCHEMA auth;
CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS 'SELECT NULL::uuid';
"""
ACCESS_FIXTURE = """
CREATE OR REPLACE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS
  $$ SELECT nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
GRANT USAGE ON SCHEMA auth TO authenticated;
CREATE TABLE public.unrelated_fixture (id bigint GENERATED ALWAYS AS IDENTITY);
GRANT SELECT ON public.unrelated_fixture TO anon, authenticated, service_role;
GRANT USAGE ON SEQUENCE public.unrelated_fixture_id_seq TO anon, authenticated;
"""
UNRELATED_GRANTS = """
SELECT json_build_object(
  'table_select', json_build_array(
    has_table_privilege('anon', 'public.unrelated_fixture', 'SELECT'),
    has_table_privilege('authenticated', 'public.unrelated_fixture', 'SELECT'),
    has_table_privilege('service_role', 'public.unrelated_fixture', 'SELECT')
  ),
  'sequence_usage', json_build_array(
    has_sequence_privilege('anon', 'public.unrelated_fixture_id_seq', 'USAGE'),
    has_sequence_privilege('authenticated', 'public.unrelated_fixture_id_seq', 'USAGE')
  )
);
"""
PROFILE_GRANTS = """
SELECT json_build_object(
  'is_admin_insert', has_column_privilege('authenticated', 'public.auth_profiles', 'is_admin', 'INSERT'),
  'is_admin_update', has_column_privilege('authenticated', 'public.auth_profiles', 'is_admin', 'UPDATE'),
  'verified_consent_insert', has_column_privilege('authenticated', 'public.auth_profiles', 'verified_consent', 'INSERT'),
  'verified_consent_update', has_column_privilege('authenticated', 'public.auth_profiles', 'verified_consent', 'UPDATE')
);
"""
PROFILE_FIXTURES = """
INSERT INTO auth_profiles(owner_key, display_name, created_at, updated_at) VALUES
  ('10000000-0000-4000-8000-000000000001', 'Synthetic A', '2026-12-01', '2026-12-01'),
  ('10000000-0000-4000-8000-000000000002', 'Synthetic B', '2026-12-01', '2026-12-01');
"""
FIXTURES = PROFILE_FIXTURES + """
INSERT INTO courses(id, owner_key, title, created_at) VALUES
  ('20000000-0000-4000-8000-000000000001', '10000000-0000-4000-8000-000000000001',
   'Synthetic Course A', '2026-12-01'),
  ('20000000-0000-4000-8000-000000000002', '10000000-0000-4000-8000-000000000002',
   'Synthetic Course B', '2026-12-01');
INSERT INTO upload_reservations
  (id, owner_key, object_path, byte_count, status, expires_at, created_at)
VALUES ('30000000-0000-4000-8000-000000000001', '10000000-0000-4000-8000-000000000001',
        'synthetic/sample.pdf', 10000000, 'reserved', '2026-12-09', '2026-12-01');
"""
INSPECT = """
SELECT json_build_object(
  'fixture_counts', json_build_array(
    (SELECT count(*) FROM public.auth_profiles),
    (SELECT count(*) FROM public.courses),
    (SELECT count(*) FROM public.upload_reservations)
  ),
  'fixture_fingerprint', (
    SELECT md5(string_agg(payload, '|' ORDER BY payload)) FROM (
      SELECT row_to_json(p)::text AS payload FROM public.auth_profiles p
      UNION ALL SELECT row_to_json(c)::text FROM public.courses c
      UNION ALL SELECT row_to_json(u)::text FROM public.upload_reservations u
    ) AS fixtures
  ),
  'public_tables', (
    SELECT count(*) FROM pg_class JOIN pg_namespace ON pg_namespace.oid = relnamespace
    WHERE nspname = 'public' AND relkind = 'r'
  ),
  'rls_enabled_tables', (
    SELECT count(*) FROM pg_class JOIN pg_namespace ON pg_namespace.oid = relnamespace
    WHERE nspname = 'public' AND relkind = 'r' AND relrowsecurity
  ),
  'public_policies', (SELECT count(*) FROM pg_policies WHERE schemaname = 'public'),
  'upload_reservation_constraint', (
    SELECT pg_get_constraintdef(oid) FROM pg_constraint
    WHERE conrelid = 'public.upload_reservations'::regclass
        AND conname = 'upload_reservations_byte_count_check'
  ),
  'authenticated_select_grants', json_build_object(
    'courses', has_table_privilege('authenticated', 'public.courses', 'select'),
    'upload_reservations', has_table_privilege('authenticated', 'public.upload_reservations', 'select'),
    'ai_usage', has_table_privilege('authenticated', 'public.ai_usage', 'select')
  )
);
"""
ACL_TRIGGER_FIXTURE = """
CREATE ROLE postgres LOGIN NOSUPERUSER;
ALTER SCHEMA public OWNER TO postgres;
CREATE FUNCTION public.rls_auto_enable() RETURNS event_trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    relation regclass;
BEGIN
    IF current_setting('smartcampus.fixture_disable_auto_rls', true) = 'on' THEN
        RETURN;
    END IF;
    FOR relation IN
        SELECT objid::regclass FROM pg_event_trigger_ddl_commands()
        WHERE command_tag = 'CREATE TABLE' AND object_type = 'table' AND schema_name = 'public'
    LOOP
        EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', relation);
    END LOOP;
END;
$$;
ALTER FUNCTION public.rls_auto_enable() OWNER TO postgres;
CREATE EVENT TRIGGER ensure_rls ON ddl_command_end WHEN TAG IN ('CREATE TABLE')
EXECUTE FUNCTION public.rls_auto_enable();
"""
ACL_TRIGGER_STATE = """
SELECT json_build_object(
    'acl', (SELECT array_agg(entry::text ORDER BY entry::text COLLATE "C")
            FROM unnest(coalesce(proacl, acldefault('f', proowner))) AS entry),
    'acl_is_default', proacl IS NULL,
    'execute', json_build_array(
        has_function_privilege('anon', oid, 'EXECUTE'),
        has_function_privilege('authenticated', oid, 'EXECUTE'),
        has_function_privilege('service_role', oid, 'EXECUTE'),
        has_function_privilege('postgres', oid, 'EXECUTE')),
    'probe_absent', to_regclass('public.__smartcampus_final05_rls_probe') IS NULL
)
FROM pg_proc WHERE oid = 'public.rls_auto_enable()'::regprocedure;
"""


def run(*args, input_data=None):
    result = subprocess.run(args, input=input_data, capture_output=True, env=SHELL_ENV)
    if result.returncode:
        details = (result.stderr or result.stdout).decode(errors="replace").strip()
        raise RuntimeError(f"{Path(args[0]).name} exited {result.returncode}: {details}")
    return result.stdout


class LocalCluster:
    def __init__(self, tools, directory):
        self.tools = tools
        directory.mkdir(mode=0o700)
        self.data = directory / "data"
        self.socket = directory / "socket"
        self.socket.mkdir(mode=0o700)
        self.log = directory / "postgres.log"
        self.connection = ("-h", str(self.socket), "-p", PORT, "-U", OPERATOR)

    def start(self):
        run(self.tools["initdb"], "-D", str(self.data), "-U", OPERATOR,
            "--auth-local=trust", "--auth-host=reject", "--locale=C", "--encoding=UTF8")
        options = shlex.join(("-c", "listen_addresses=", "-c",
                             f"unix_socket_directories={self.socket}", "-c",
                             "unix_socket_permissions=0700", "-p", PORT))
        try:
            run(self.tools["pg_ctl"], "-D", str(self.data), "-l", str(self.log),
                "-o", options, "-w", "start")
        except RuntimeError as error:
            if self.log.is_file():
                raise RuntimeError(f"{error}\n{self.log.read_text(errors='replace')}") from error
            raise
        if self.sql("postgres", """
            SELECT inet_server_addr() IS NULL AND current_setting('listen_addresses') = '';
        """) != b"t\n":
            raise RuntimeError("Postgres did not report Unix-socket-only mode")
        self.sql("postgres", BOOTSTRAP_ROLES)

    def stop(self):
        if (self.data / "postmaster.pid").is_file():
            run(self.tools["pg_ctl"], "-D", str(self.data), "-m", "fast", "-w", "stop")

    def sql(self, database, sql):
        return run(self.tools["psql"], "-X", "-qAt", "-v", "ON_ERROR_STOP=1", "-v", "VERBOSITY=verbose", *self.connection,
                   "-d", database, "--single-transaction", "-f", "-",
                   input_data=sql.encode() if isinstance(sql, str) else sql)

    def create_db(self, name):
        run(self.tools["createdb"], *self.connection, "--maintenance-db=postgres", name)

    def dump(self, database, *options):
        return run(self.tools["pg_dump"], *self.connection, *options, database)

    def restore(self, archive, database, plan):
        digest = verify_backup(archive, plan)
        self.create_db(database)
        start = monotonic()
        run(self.tools["pg_restore"], *self.connection, "--exit-on-error", "--single-transaction",
            "-d", database, str(archive))
        return round(monotonic() - start, 3), digest

    def schema_hash(self, database):
        dump = self.dump(database, "--schema-only")
        content = b"".join(line for line in dump.splitlines(keepends=True)
                           if not line.startswith((b"\\restrict ", b"\\unrestrict ")))
        return sha256(content).hexdigest()


def postgres_tools(bin_dir):
    tools = {}
    for name in ("initdb", "pg_ctl", "postgres", "psql", "createdb", "pg_dump", "pg_restore"):
        executable = shutil.which(name, path=str(bin_dir)) if bin_dir else shutil.which(name)
        if executable is None:
            raise RuntimeError(f"Missing PostgreSQL executable {name}. Set PATH or pass --pg-bin.")
        tools[name] = str(Path(executable).resolve())
    return tools


def candidate_migration_names(revision):
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise RuntimeError("The migration revision must be a full Git commit SHA")
    repo = Path(__file__).resolve().parents[2]
    git = ("git", "--no-pager", "-C", str(repo))
    commit = run(*git, "rev-parse", "--verify", f"{revision}^{{commit}}").strip()
    if commit != revision.encode("ascii"):
        raise RuntimeError("Migration revision must identify the reviewed commit itself")

    entries = run(*git, "ls-tree", "-rz", "--full-tree", revision, "--", MIGRATION_ROOT)
    migrations = []
    for entry in entries.rstrip(b"\0").split(b"\0"):
        if not entry.endswith(b".sql"):
            continue
        metadata, path = entry.split(b"\t", 1)
        name = path.removeprefix(f"{MIGRATION_ROOT}/".encode()).decode(errors="replace")
        match = MIGRATION_NAME.fullmatch(name)
        if not match or not metadata.startswith((b"100644 blob ", b"100755 blob ")):
            raise RuntimeError(f"Expected a regular, versioned SQL migration in {MIGRATION_ROOT}: {name!r}")
        migrations.append((name, int(match[1])))

    if not migrations:
        raise RuntimeError(f"No SQL migrations found in {MIGRATION_ROOT} at {revision}")
    migrations.sort()
    versions = [version for _, version in migrations]
    if versions != sorted(set(versions)):
        raise RuntimeError("Migration versions must be unique and increase in filename order")
    return [name for name, _ in migrations]


def migration_files(revision, names):
    repo = Path(__file__).resolve().parents[2]
    for name in names:
        sql = run("git", "--no-pager", "-C", str(repo), "show", f"{revision}:{MIGRATION_ROOT}/{name}")
        yield name, sql


def migration_plan(revision):
    migrations = dict(migration_files(revision, names=candidate_migration_names(revision)))
    return migrations, {
        "revision": revision,
        "migration_order": list(migrations),
        "migrations": {name: sha256(sql).hexdigest() for name, sql in migrations.items()},
    }


def read_manifest(path):
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate key {key!r}")
            result[key] = value
        return result

    try:
        manifest = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
        if not isinstance(manifest, dict):
            raise ValueError("expected a JSON object")
    except ValueError as error:
        raise RuntimeError(f"Invalid manifest {path}: {error}") from error
    return manifest


def verify_migration_plan(reviewed, observed):
    if reviewed.keys() != observed.keys():
        raise RuntimeError("Migration manifest must contain revision, migration_order and migrations")
    if reviewed["revision"] != observed["revision"]:
        raise RuntimeError("Migration manifest revision differs from the expected revision")
    reviewed_digests = reviewed["migrations"]
    observed_digests = observed["migrations"]
    if not isinstance(reviewed_digests, dict) or reviewed_digests.keys() != observed_digests.keys():
        raise RuntimeError("Migration manifest has missing or unexpected migrations")
    if reviewed["migration_order"] != observed["migration_order"]:
        raise RuntimeError("Migration manifest order differs from the expected order")
    changed = [name for name in observed["migration_order"] if reviewed_digests[name] != observed_digests[name]]
    if changed:
        raise RuntimeError(f"Migration SHA-256 mismatch: {', '.join(changed)}")


def archive_sha256(archive):
    digest = sha256()
    with archive.open("rb") as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(part)
    return digest.hexdigest()


def record_backup(archive, plan):
    manifest = {"migration_plan": plan, "archive_sha256": archive_sha256(archive)}
    archive.with_suffix(".manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def verify_backup(archive, plan):
    manifest = read_manifest(archive.with_suffix(".manifest.json"))
    if manifest.get("migration_plan") != plan:
        raise RuntimeError("Recovery migration manifest differs from the rehearsal manifest")
    digest = archive_sha256(archive)
    if manifest.get("archive_sha256") != digest:
        raise RuntimeError("Recovery archive SHA-256 mismatch")
    return digest


def apply_migrations(cluster, database, migrations):
    for name, sql in migrations.items():
        try:
            cluster.sql(database, sql)
        except RuntimeError as error:
            raise RuntimeError(f"Migration {name} failed: {error}") from error


def preflight_access(tools, revision):
    migrations, plan = migration_plan(revision)
    database = "sc_access"
    with TemporaryDirectory(prefix="sc-pg-", dir="/tmp") as directory, ExitStack() as clean_up:
        cluster = LocalCluster(tools, Path(directory) / "source")
        clean_up.callback(cluster.stop)
        cluster.start()
        cluster.create_db(database)
        cluster.sql(database, BOOTSTRAP_AUTH + ACCESS_FIXTURE)
        before = json.loads(cluster.sql(database, UNRELATED_GRANTS))
        apply_migrations(cluster, database, migrations)
        after = json.loads(cluster.sql(database, UNRELATED_GRANTS))
        profile_grants = json.loads(cluster.sql(database, PROFILE_GRANTS))
        cluster.sql(database, PROFILE_FIXTURES)
        profiles = {}
        for suffix, expected in ((1, "Synthetic A"), (2, "Synthetic B")):
            try:
                rows = cluster.sql(database, f"""
                    SET LOCAL ROLE authenticated;
                    SET LOCAL request.jwt.claim.sub = '10000000-0000-4000-8000-00000000000{suffix}';
                    SELECT display_name FROM public.auth_profiles ORDER BY display_name;
                """).decode().splitlines()
                profiles[expected] = {"rows": rows, "passed": rows == [expected]}
            except RuntimeError as error:
                profiles[expected] = {"error": str(error).splitlines()[0], "passed": False}

    grants_preserved = before == after
    protected_columns_held = not any(profile_grants.values())
    return {
        **plan,
        "unrelated_grants": {"before": before, "after": after, "passed": grants_preserved},
        "authenticated_protected_column_grants": profile_grants,
        "profiles": profiles,
        "passed": grants_preserved and protected_columns_held
        and all(profile["passed"] for profile in profiles.values()),
    }


def rehearse_rls_acl(tools):
    database = "sc_rls_acl"
    script = Path(__file__).with_name("rls-auto-enable-acl.sql")
    report = {
        "postgres": run(tools["postgres"], "--version").decode().strip(),
        "execute_role_order": ["anon", "authenticated", "service_role", "postgres"],
        "checks": {},
    }
    with TemporaryDirectory(prefix="sc-pg-", dir="/tmp") as directory, ExitStack() as clean_up:
        cluster = LocalCluster(tools, Path(directory) / "source")
        clean_up.callback(cluster.stop)
        cluster.start()
        cluster.create_db(database)
        cluster.sql(database, ACL_TRIGGER_FIXTURE)

        def acl(action, expected_error=None, *psql_options):
            try:
                run(tools["psql"], "-Xq", *cluster.connection, "-U", "postgres", "-d", database,
                    "-v", f"action={action}", *psql_options, "-f", str(script))
            except RuntimeError as error:
                if not expected_error or expected_error not in str(error):
                    raise
            else:
                if expected_error:
                    raise RuntimeError(f"Expected {action} to fail: {expected_error}")
            return json.loads(cluster.sql(database, ACL_TRIGGER_STATE))

        probe_error = "The probe table did not acquire RLS automatically"
        disable_fixture_rls = ("-c", "SET smartcampus.fixture_disable_auto_rls = 'on'")
        original = json.loads(cluster.sql(database, ACL_TRIGGER_STATE))
        if acl("tighten", probe_error, *disable_fixture_rls) != original:
            raise RuntimeError("A failing RLS probe did not preserve the original ACL and remove the probe")
        report["checks"]["failed_tighten_probe_preserved_acl"] = True
        report["checks"]["default_acl_tighten"] = acl("tighten")
        narrow = {"acl": ["postgres=X/postgres"], "acl_is_default": False,
                  "execute": [False, False, False, True], "probe_absent": True}
        if report["checks"]["default_acl_tighten"] != narrow or acl("verify") != narrow:
            raise RuntimeError("Narrowed ACL or probe cleanup did not match the expected state")
        report["checks"]["rollback"] = acl("rollback")
        if report["checks"]["rollback"] != dict(original, acl_is_default=False):
            raise RuntimeError("Rollback did not restore exact ACL entries and effective privileges")
        if acl("tighten") != narrow:
            raise RuntimeError("Tightening the explicit original ACL failed")
        report["checks"]["explicit_acl_tighten"] = True

        if acl("rollback", probe_error, *disable_fixture_rls) != narrow:
            raise RuntimeError("A failing RLS probe did not preserve the narrowed ACL and remove the probe")
        report["checks"]["failed_rollback_probe_preserved_acl"] = True

        cluster.sql(database, "GRANT EXECUTE ON FUNCTION public.rls_auto_enable() TO authenticated;")
        drift = json.loads(cluster.sql(database, ACL_TRIGGER_STATE))
        if acl("rollback", "Unexpected starting ACL") != drift:
            raise RuntimeError("The script changed an unexpected starting ACL")
        report["checks"]["unexpected_acl_preserved"] = True
    return report


def rehearse(tools, reviewed_plan=None):
    revision = REVISION if reviewed_plan is None else reviewed_plan.get("revision")
    migrations, plan = migration_plan(revision)
    if reviewed_plan is not None:
        verify_migration_plan(reviewed_plan, plan)
    report = {
        **plan,
        "postgres": run(tools["postgres"], "--version").decode().strip(),
        "network": "two private Unix sockets; TCP disabled",
        "restores": {},
    }
    with TemporaryDirectory(prefix="sc-pg-", dir="/tmp") as directory, ExitStack() as clean_up:
        source = LocalCluster(tools, Path(directory) / "source")
        target = LocalCluster(tools, Path(directory) / "target")
        for cluster in (source, target):
            clean_up.callback(cluster.stop)
            cluster.start()
        source.create_db("sc_source")
        source.sql("sc_source", BOOTSTRAP_AUTH)
        apply_migrations(source, "sc_source", migrations)
        source.sql("sc_source", FIXTURES)
        schema_hash = source.schema_hash("sc_source")
        expected = json.loads(source.sql("sc_source", INSPECT))
        if expected["fixture_counts"] != [2, 2, 1] or not expected["fixture_fingerprint"]:
            raise RuntimeError("Source fixture verification failed")

        report["schema_sha256"] = schema_hash
        report["source_state"] = expected
        for mode, options in (("schema", ("--schema-only",)), ("synthetic", ())):
            archive = Path(directory) / f"{mode}.dump"
            source.dump("sc_source", "--format=custom", "--file", str(archive), *options)
            record_backup(archive, plan)
            database = f"sc_{mode}_restored"
            seconds, digest = target.restore(archive, database, plan)
            if target.schema_hash(database) != schema_hash:
                raise RuntimeError(f"{mode} restore schema fingerprint differs from the source")
            observed = json.loads(target.sql(database, INSPECT))
            restore_expected = expected
            if mode == "schema":
                restore_expected = dict(expected, fixture_counts=[0, 0, 0], fixture_fingerprint=None)
            if observed != restore_expected:
                raise RuntimeError(f"{mode} restore state differs from expected: {observed}")
            report["restores"][mode] = {
                "archive_bytes": archive.stat().st_size,
                "archive_sha256": digest,
                "restore_seconds": seconds,
                "fixture_counts": observed["fixture_counts"],
                "fixture_fingerprint": observed["fixture_fingerprint"],
            }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=lambda path: Path(path).expanduser().resolve(),
                        help="Directory containing the PostgreSQL server and client executables")
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--migration-plan", metavar="FULL_SHA",
                           help="Print the discovered migration order and hashes without running SQL")
    operation.add_argument("--rehearse", metavar="REVIEWED_MANIFEST",
                           type=Path, help="Rehearse backup and restore using the reviewed migration plan JSON")
    operation.add_argument("--preflight-access", metavar="FULL_SHA",
                           help="Check profile RLS and grant scope on a reviewed migration revision locally")
    operation.add_argument("--rehearse-rls-acl", action="store_true",
                           help="Rehearse the staging event-trigger ACL change and rollback locally")
    args = parser.parse_args()
    try:
        revision = args.migration_plan if args.migration_plan is not None else args.preflight_access
        if revision is not None and not re.fullmatch(r"[0-9a-f]{40}", revision):
            parser.error("The migration revision must be a full Git commit SHA")
        if args.migration_plan:
            _, plan = migration_plan(args.migration_plan)
            print(json.dumps(plan, indent=2))
            return
        if args.preflight_access:
            result = preflight_access(postgres_tools(args.pg_bin), args.preflight_access)
            print(json.dumps(result, indent=2))
            sys.exit(0 if result["passed"] else 1)
        if args.rehearse_rls_acl:
            print(json.dumps(rehearse_rls_acl(postgres_tools(args.pg_bin)), indent=2))
            return
        reviewed_plan = read_manifest(args.rehearse) if args.rehearse else None
        print(json.dumps(rehearse(postgres_tools(args.pg_bin), reviewed_plan), indent=2))
    except (OSError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
