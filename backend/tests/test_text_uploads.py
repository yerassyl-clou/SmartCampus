"""SMARTCAMPUS_POSTGRES_TEST=1 with PostgreSQL tools on PATH. Local socket only."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from backend.app.routes.session import verified_claims
from backend.app.routes.v2 import files
from backend.tests.test_v2_ingestion import make_pdf


@pytest.fixture
def lab(monkeypatch):
    if os.getenv("SMARTCAMPUS_POSTGRES_TEST") != "1":
        pytest.skip("requires disposable local PostgreSQL")
    import psycopg
    root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory(dir="/tmp") as socket:
        data = socket + "/db"
        subprocess.run(["initdb", "-D", data, "-U", "postgres", "-A", "trust",
                        "--locale=C", "-E", "UTF8"], check=True)
        subprocess.run(["pg_ctl", "-D", data, "-l", socket + "/log",
                        "-o", f"-h '' -k {socket}", "start"], check=True)
        try:
            dsn = f"host={socket} user=postgres dbname=postgres"
            monkeypatch.setenv("SMARTCAMPUS_DATABASE_URL", dsn)
            monkeypatch.delenv("SMARTCAMPUS_METRICS_RELEASE_ID", raising=False)
            with psycopg.connect(dsn, autocommit=True) as db:
                db.execute((root / "tools/closed_stage/bootstrap.sql").read_text())
                for migration in sorted((root / "database/supabase/migrations").glob("*.sql")):
                    db.execute(migration.read_text())
                db.execute((root / "database/supabase/operations/preview_api.sql").read_text())
                actor, session = str(uuid4()), str(uuid4())
                db.execute("INSERT INTO auth.users(id,email,email_confirmed_at) VALUES (%s,'a@example.test',now())", (actor,))
                db.execute("INSERT INTO auth.sessions(id,user_id) VALUES (%s,%s)", (session, actor))
                db.execute("""INSERT INTO auth.identities VALUES (%s,'google',
                    '{"email":"a@example.test","email_verified":true,"sub":"a"}')""", (actor,))
                db.execute("""INSERT INTO smartcampus_private.workspace_owner(owner_key,google_email,issuer)
                    VALUES (%s,'a@example.test','https://lab.supabase.co/auth/v1')""", (actor,))
                token = verified_claims.set(dict(sub=actor, session_id=session, role="authenticated",
                    aud="authenticated", iss="https://lab.supabase.co/auth/v1", exp=int(time.time())+600,
                    is_anonymous=False, amr=[{"method":"oauth"}]))
                try:
                    with db.transaction():
                        db.execute("SELECT set_config('request.jwt.claims',%s,true)", (json.dumps(verified_claims.get()),))
                        db.execute("SELECT public.accept_current_user_consent((SELECT current_version FROM public.consent_policy))")
                        course = db.execute("SELECT public.create_owned_course('A')").fetchone()[0]
                    yield db, actor, course
                finally:
                    verified_claims.reset(token)
        finally:
            subprocess.run(["pg_ctl", "-D", data, "stop"], check=True)


def test_text_upload_lifecycle(lab):
    db, actor, course = lab
    req = SimpleNamespace(method="POST", url=SimpleNamespace(path="/test"), state=SimpleNamespace(request_id="test"))

    def reserve(size):
        body = files.Reservation(name="a.pdf", mime="application/pdf", bytes=size)
        data = files.reserve(course, body, req, uuid4(), actor)["data"]
        return UUID(data["intent_id"]), UUID(data["document_id"])

    def parts():
        return db.execute("SELECT count(*) FROM smartcampus_private.upload_parts").fetchone()[0]

    assert db.execute("""SELECT relpersistence FROM pg_class WHERE oid=
        'smartcampus_private.upload_parts'::regclass""").fetchone()[0] == "u"
    for content, status in [(make_pdf(), "ready"), (b"bogus", "failed")]:
        upload, doc = reserve(len(content))
        with db.transaction():
            db.execute("SELECT set_config('request.jwt.claims',%s,true)", (json.dumps(verified_claims.get()),))
            assert not db.execute("""
                SELECT public.can_write_document_upload(bucket_id,object_key) AS allowed
                FROM public.upload_intents WHERE id=%s
            """, (upload,)).fetchone()[0]
        files.tus(actor, upload, content[:3], "0")
        assert files.tus(actor, upload, None, None).headers["Upload-Offset"] == "3"
        with pytest.raises(HTTPException) as error:
            files.tus(actor, upload, content[:3], "0")
        assert error.value.status_code == 409 and parts() == 1
        files.tus(actor, upload, content[3:], "3")
        key = uuid4()
        for _ in range(2):
            assert files.finalize(doc, files.Version(version=1), req, key, actor)["data"]["status"] == status
            assert parts() == 0
        files.delete(doc, req, uuid4(), actor)

    upload, doc = reserve(10_000_000)
    with pytest.raises(HTTPException) as error:
        files.tus(actor, upload, b"a" * (3 * 1024 * 1024 + 1), "0")
    assert error.value.status_code == 413 and parts() == 0
    files.tus(actor, upload, b"a" * (3 * 1024 * 1024), "0")
    key = uuid4()
    for _ in range(2):
        assert files.abort(upload, req, key, actor).status_code == 204
        assert parts() == 0

    upload, doc = reserve(4)
    files.tus(actor, upload, b"abcd", "0")
    db.execute("UPDATE public.upload_intents SET expires_at=now()-interval '1 second' WHERE id=%s", (upload,))
    assert files.tus(actor, upload, None, None).status_code == 410
    assert parts() == 0
    db.execute("DELETE FROM smartcampus_private.text_uploads WHERE intent_id=%s", (upload,))
    with pytest.raises(HTTPException) as error:
        files.delete(doc, req, uuid4(), actor)
    assert error.value.status_code == 503
    assert db.execute("SELECT deleted_at FROM public.documents WHERE id=%s", (doc,)).fetchone() == (None,)
