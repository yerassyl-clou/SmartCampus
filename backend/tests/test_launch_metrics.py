"""Exercise the account projection on a disposable, socket-only PostgreSQL instance."""
import csv
import json
import time
import os
import shutil
import subprocess
import tempfile
from contextlib import nullcontext
from io import StringIO
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.data.activity import record
from app.routes.v2 import reports

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = UUID("33333333-3333-4333-8333-333333333333")
OPERATOR = UUID("11111111-1111-4111-8111-111111111111")
STUDENT = UUID("22222222-2222-4222-8222-222222222222")


@pytest.fixture
def database(monkeypatch):
    psycopg = pytest.importorskip("psycopg")
    from psycopg.rows import dict_row

    binary = Path("/opt/homebrew/opt/postgresql@16/bin")
    if shutil.which("pg_config"):
        binary = Path(subprocess.check_output(["pg_config", "--bindir"], text=True).strip())
    if not (binary / "initdb").exists() or os.geteuid() == 0:
        pytest.skip("Requires local PostgreSQL binaries and an unprivileged user")
    with tempfile.TemporaryDirectory(dir="/tmp") as directory:
        def run(command, *args):
            subprocess.run([binary / command, "-D", directory + "/db", *args],
                           env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"}, check=True)

        run("initdb", "-U", "postgres", "-E", "UTF8", "--auth-local=trust", "--auth-host=reject")
        run("pg_ctl", "-o", f"-h '' -k {directory}", "-l", directory + "/postgres.log", "-w", "start")
        try:
            with psycopg.connect(host=directory, port=5432, dbname="postgres", user="postgres",
                                 row_factory=dict_row, autocommit=True) as db:
                stage = ROOT / "tools/closed_stage"
                migrations = ROOT / "database/supabase/migrations"
                db.execute("SET TIME ZONE 'UTC'")
                # Isolate this projection from the mutable stage provisioning scripts.
                db.execute((stage / "bootstrap.sql").read_text())
                for path in sorted(migrations.glob("*.sql")):
                    db.execute(path.read_text())
                db.execute((stage / "release.sql").read_text())
                db.execute((ROOT / "database/supabase/operations/preview_api.sql").read_text())
                db.execute((ROOT / "database/supabase/operations/profile_api.sql").read_text())
                monkeypatch.setenv("SMARTCAMPUS_METRICS_WORKSPACE_ID", str(WORKSPACE))
                monkeypatch.setenv("SMARTCAMPUS_METRICS_RELEASE_ID", "closed-rc")
                monkeypatch.setenv("SMARTCAMPUS_CAPTURE_FROM_INSTALL", "1")
                monkeypatch.setenv("SMARTCAMPUS_TEST_RUN_ID", "lab")
                monkeypatch.setattr(reports.pg, "transaction", lambda actor: nullcontext(db))
                yield db
        finally:
            run("pg_ctl", "-m", "immediate", "-w", "stop")


def test_frozen_accounts(database, monkeypatch):
    db = database
    real, empty, other = uuid4(), uuid4(), uuid4()
    for owner, run, role in [(real, None, "student"), (OPERATOR, "lab", "operator"),
                             (STUDENT, "lab", "student"), (empty, "lab", "student"),
                             (other, "different", "student")]:
        db.execute("""INSERT INTO auth.users(id,email,email_confirmed_at,raw_user_meta_data)
                      VALUES (%s,%s,now(),'{"name":"Example"}')""", (owner, str(owner)+"@example.test"))
        db.execute("""INSERT INTO smartcampus_private.launch_participants(owner_key,run_id,role,active,google_email,issuer)
                      SELECT id,%s,%s,true,email,'https://staging.supabase.co/auth/v1' FROM auth.users WHERE id=%s""",
                   (run, role, owner))
    db.execute("UPDATE public.auth_profiles SET is_admin=true WHERE owner_key=%s", (OPERATOR,))
    db.execute("INSERT INTO public.operator_acl(owner_key) VALUES (%s)", (OPERATOR,))
    issuer = "https://staging.supabase.co/auth/v1"
    session = uuid4()
    db.execute("INSERT INTO auth.sessions VALUES (%s,%s,NULL)", (session, OPERATOR))
    db.execute("""INSERT INTO auth.identities SELECT id,'google',
                  jsonb_build_object('email',email,'email_verified',true,'sub',id::text)
                  FROM auth.users WHERE id=%s""", (OPERATOR,))
    db.execute("""INSERT INTO smartcampus_private.workspace_owner(owner_key,google_email,issuer)
                  SELECT id,email,%s FROM auth.users WHERE id=%s""", (issuer, OPERATOR))
    claims = dict(sub=str(OPERATOR), session_id=str(session), role="authenticated", aud="authenticated",
                  exp=int(time.time()) + 300, is_anonymous=False, amr=[dict(method="oauth")], iss=issuer)
    db.execute("SELECT set_config('request.jwt.claims',%s,false)", (json.dumps(claims),))
    db.execute("SELECT public.accept_current_user_consent('privacy-v2')")
    with db.transaction():
        db.execute("SET LOCAL ROLE smartcampus_workspace_api")
        reports.pg.require_metrics_scope(db)
        for key, value in (("SMARTCAMPUS_METRICS_RELEASE_ID", "other"),
                           ("SMARTCAMPUS_METRICS_WORKSPACE_ID", str(uuid4()))):
            with monkeypatch.context() as patch:
                patch.setenv(key, value)
                with pytest.raises(HTTPException) as error:
                    reports.pg.require_metrics_scope(db)
                assert error.value.status_code == 503
        reports.pg.require_metrics_scope(db)
    with pytest.raises(HTTPException) as wrong_subject:
        reports.pg.profile(db, STUDENT)
    assert wrong_subject.value.status_code == 403
    args = reports.operator(db, OPERATOR)
    # Existing workspace enrollment predates the launch roster.
    db.execute("DELETE FROM smartcampus_private.launch_participants WHERE owner_key=%s", (real,))
    db.execute("""INSERT INTO public.workspace_release_accounts(workspace_id,owner_key,evidence_ref)
                  VALUES (%s,%s,'approved')""", (WORKSPACE, real))
    operation = uuid4()
    for _ in range(2):
        record(db, STUDENT, operation, "document_uploaded", True)
        record(db, STUDENT, operation, "user_messages")
    record(db, STUDENT, uuid4(), "document_uploaded", False)
    record(db, STUDENT, uuid4(), "document_ready", True)
    record(db, STUDENT, uuid4(), "assistant_messages")
    record(db, other, uuid4(), "user_messages")
    record(db, real, uuid4(), "user_messages")

    def snapshot(run):
        return UUID(reports.freeze(db, *args, run)["snapshot_id"])

    db.execute("""INSERT INTO auth.identities SELECT id,'google',
                  jsonb_build_object('email',email,'email_verified',true,'sub',id::text,'name','Former')
                  FROM auth.users WHERE id=%s""", (real,))
    live = reports.account_page(OPERATOR, snapshot(None), 1, 25)
    assert live["accounts"] == [dict(account_id=str(real), document_uploaded=0, user_messages=1, display_name=None)]
    assert {row["metric"]: row["value"] for row in reports.replay(
        db, UUID(live["snapshot_id"]), *args[:2])}["rolling_30_day_mau"] == 0
    sid = snapshot("lab")
    db.execute("DELETE FROM smartcampus_private.activity_receipts")
    rows = {row["metric"]: row["value"] for row in reports.replay(db, sid, *args[:2])}
    assert rows["total_registered"] == rows["document_uploaded"] == 2
    assert rows["active_accounts"] == rows["rolling_30_day_mau"] == 1
    assert rows["user_messages"] == rows["document_ready"] == 1
    pages = [reports.account_page(OPERATOR, sid, n, 1) for n in (1, 2)]
    accounts = [page["accounts"][0] for page in pages]
    assert {row["account_id"] for row in accounts} == {str(STUDENT), str(empty)}
    assert all(row.pop("display_name") is None for row in accounts)
    db.execute("""INSERT INTO auth.identities SELECT id,'google',
                  jsonb_build_object('email',email,'email_verified',true,'sub',id::text,'full_name','Google Name')
                  FROM auth.users WHERE id IN (%s,%s)""", (STUDENT, empty))
    def students():
        with db.transaction():
            db.execute("SET LOCAL ROLE smartcampus_workspace_api")
            return reports.account_page(OPERATOR, sid, 1, 25)["accounts"]

    assert students() == [dict(row, display_name="Google Name") for row in accounts]
    db.execute("UPDATE auth_profiles SET name_override='Әсем' WHERE owner_key IN (%s,%s)", (STUDENT, empty))
    assert students() == [dict(row, display_name="Әсем") for row in accounts]
    assert {r["metric"]: r["value"] for r in reports.replay(db, sid, *args[:2])} == rows
    db.execute("UPDATE auth.users SET deleted_at=now() WHERE id=%s", (empty,))
    db.execute("UPDATE smartcampus_private.launch_participants SET active=false WHERE owner_key=%s", (STUDENT,))
    assert students() == [dict(row, display_name=None) for row in accounts]
    assert b"display_name" not in reports.export_accounts(sid, OPERATOR).body
    csv_rows = list(csv.DictReader(StringIO(reports.export_accounts(sid, OPERATOR).body.decode())))
    for row, account in zip(csv_rows, accounts, strict=True):
        assert row["snapshot_id"] == str(sid) and row["classification"] == "synthetic"
        assert all(row[key] == str(value) for key, value in account.items())
    # Simulate the lease-bound scrub of a single frozen per-account row without
    # changing the authorized, already frozen numeric metrics or the other row.
    db.execute("""DELETE FROM smartcampus_private.report_accounts
                  WHERE snapshot_id=%s AND account_id=%s""", (sid, empty))
    remaining = reports.account_page(OPERATOR, sid, 1, 1)
    assert remaining["total"] == remaining["omitted_accounts"] == 1
    assert [row["account_id"] for row in remaining["accounts"]] == [str(STUDENT)]
    exhausted = reports.account_page(OPERATOR, sid, 2, 1)
    assert exhausted["total"] == exhausted["omitted_accounts"] == 1 and exhausted["accounts"] == []
    assert len(list(csv.DictReader(StringIO(reports.export_accounts(sid, OPERATOR).body.decode())))) == 1
    assert {r["metric"]: r["value"] for r in reports.replay(db, sid, *args[:2])} == rows
    with pytest.raises(HTTPException) as denied:
        reports.account_page(STUDENT, sid, 1, 1)
    assert denied.value.status_code == 403
    monkeypatch.delenv("SMARTCAMPUS_CAPTURE_FROM_INSTALL")
    unavailable = reports.account_page(OPERATOR, snapshot("lab"), 1, 25)
    assert unavailable["limitation"] and unavailable["coverage_status"] == "unavailable"
    assert all(row["document_uploaded"] is row["user_messages"] is None for row in unavailable["accounts"])
    monkeypatch.setenv("SMARTCAMPUS_TEST_RUN_ID", "different")
    with pytest.raises(HTTPException) as missing:
        reports.export_accounts(sid, OPERATOR)
    assert missing.value.status_code == 404
