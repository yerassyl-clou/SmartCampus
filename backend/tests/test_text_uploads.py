"""SMARTCAMPUS_POSTGRES_TEST=1 with PostgreSQL tools on PATH. Local socket only."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import BackgroundTasks, HTTPException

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
                db.execute((root / "database/supabase/operations/profile_api.sql").read_text())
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
        queue = BackgroundTasks()

        def finalize(operation):
            return files.finalize(doc, files.Version(version=1), req, operation, queue, actor)["data"]

        assert finalize(key)["status"] == "processing"
        assert parts() == 0
        for operation in (key, uuid4()):
            assert finalize(operation)["status"] == "processing"
        assert len(queue.tasks) == 1
        assert db.execute("SELECT count(*) FROM public.upload_processing_attempts WHERE intent_id=%s",
                          (upload,)).fetchone() == (1,)
        asyncio.run(queue())
        for operation in (key, uuid4()):
            receipt = finalize(operation)
            assert receipt["status"] == status
            if status == "failed":
                assert receipt["error_code"] == "malformed_document"
            assert len(queue.tasks) == 1 and parts() == 0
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


def test_abandoned_worker_expires_without_restarting_or_resurrecting_deleted_content(lab):
    db, actor, course = lab
    req = SimpleNamespace(method="POST", url=SimpleNamespace(path="/test"), state=SimpleNamespace(request_id="test"))
    data = make_pdf()

    def enqueue():
        body = files.Reservation(name="test.pdf", mime="application/pdf", bytes=len(data))
        result = files.reserve(course, body, req, uuid4(), actor)["data"]
        doc, upload = UUID(result["document_id"]), UUID(result["intent_id"])
        files.tus(actor, upload, data, "0")
        queue = BackgroundTasks()
        key = uuid4()
        assert files.finalize(doc, files.Version(version=1), req, key, queue, actor)["data"]["status"] == "processing"
        return doc, upload, key, queue

    doc, upload, key, queue = enqueue()
    db.execute("UPDATE upload_intents SET lease_expires_at=now()-interval '1 second' WHERE id=%s", (upload,))
    assert files.documents(course, req, actor)["data"]["items"][0]["status"] == "failed"
    receipt = files.finalize(doc, files.Version(version=1), req, key, queue, actor)["data"]
    assert receipt["status"] == "failed" and receipt["error_code"] == "document_processing_timeout"
    assert len(queue.tasks) == 1
    asyncio.run(queue())
    assert db.execute("SELECT count(*) FROM public.upload_processing_attempts").fetchone() == (1,)
    doc, upload, key, queue = enqueue()
    files.delete(doc, req, uuid4(), actor)
    asyncio.run(queue())
    assert db.execute("SELECT count(*) FROM public.document_chunks").fetchone() == (0,)
    assert db.execute("SELECT count(*) FROM smartcampus_private.upload_parts").fetchone() == (0,)


@pytest.mark.parametrize("delete_target", ["document", "course"])
def test_chat_keeps_ranked_citations_across_pagination_replay_and_deletion(lab, monkeypatch, delete_target):
    from io import BytesIO
    from docx import Document
    from backend.app.routes.v2 import pg_chat

    db, actor, course = lab
    # Structured chat must never dispatch a document or contact externally,
    # including on a deployment that has configured a provider.
    monkeypatch.setenv("SMARTCAMPUS_AI_MODE", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "synthetic")
    monkeypatch.setattr(pg_chat, "select_answer", lambda *args: pytest.fail("external selector invoked"))
    req = SimpleNamespace(method="POST", url=SimpleNamespace(path="/test"), state=SimpleNamespace(request_id="test"))
    docx = Document()
    docx.add_paragraph("Instructor: River Example")
    docx.add_paragraph("Email: river@example.test")
    table = docx.add_table(rows=3, cols=2)
    for cells, values in zip(table.rows, [("Lab", "19%"), ("Project", "81%"), ("Total", "100%")]):
        for cell, value in zip(cells.cells, values):
            cell.text = value
    data = BytesIO()
    docx.save(data)
    mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    body = files.Reservation(name="demo.docx", mime=mime, bytes=data.tell())
    reservation = files.reserve(course, body, req, uuid4(), actor)["data"]
    doc, upload = UUID(reservation["document_id"]), UUID(reservation["intent_id"])
    files.tus(actor, upload, data.getvalue(), "0")
    queue = BackgroundTasks()
    files.finalize(doc, files.Version(version=1), req, uuid4(), queue, actor)
    thread = UUID(pg_chat.new_thread(req, course, uuid4(), actor)["data"]["id"])
    prompt = pg_chat.Question(question="Как распределены баллы? Кто ведёт курс и какая у него почта?")

    def send(key):
        return pg_chat.send(req, thread, prompt, key, actor)["data"]

    processing = send(uuid4())
    assert processing["kind"] == "processing" and processing["citations"] == []
    asyncio.run(queue())
    key = uuid4()
    result = send(key)
    assert result["kind"] == "grounded" and result["locale"] == "ru"
    assert len(result["citations"]) == 4 and "river@example.test [4]" in result["text"]
    assert send(key) == result
    assert db.execute("SELECT count(*),sum(charged_tokens) FROM ai_usage_ledger").fetchone() == (0, None)
    with pg_chat.transaction(actor, consent=True) as conn:
        first = pg_chat.messages(conn, actor, thread, limit=3)
        assert len(first["items"]) == 3 and first["items"][1] == processing
        last = pg_chat.messages(conn, actor, thread, cursor=int(first["next_cursor"]), limit=1)
        assert last == {"items": [result], "next_cursor": None}
    for citation in result["citations"]:
        source = pg_chat.source_excerpt(req, doc, UUID(citation["chunk_id"]), actor)["data"]
        assert citation["quote"] in source["quote"] and citation["page_or_section"] == source["page_or_section"]
    assert db.execute("SELECT count(*) FROM message_citations").fetchone() == (4,)
    chunk = result["citations"][0]["chunk_id"]
    if delete_target == "course":
        from backend.app.routes.v2 import workspace

        other = workspace.pg_create_course(workspace.Course(name="Keep"), req, uuid4(), actor)["data"]["id"]
        delete = SimpleNamespace(method="DELETE", url=SimpleNamespace(path=f"/courses/{course}"), state=req.state)
        operation = uuid4()
        for _ in range(2):
            assert workspace.pg_delete_course(course, delete, operation, actor)["data"] == {"status": "deleted"}
        assert db.execute("SELECT id FROM courses").fetchall() == [(UUID(other),)]
        for table in ("messages", "threads", "message_citations", "document_chunks", "documents",
                      "upload_intents", "smartcampus_private.upload_parts"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,), table
        assert db.execute("SELECT state FROM cleanup_jobs").fetchall() == [("completed",)]
        assert db.execute("SELECT owner_key, terminal_status FROM upload_admission_receipts").fetchall() == [
            (UUID(actor), "removed")]
        assert db.execute("SELECT count(*) FROM upload_processing_attempts").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM ai_usage_ledger").fetchone() == (0,)
        with pytest.raises(HTTPException) as missing:
            pg_chat.source_excerpt(req, doc, UUID(chunk), actor)
        assert missing.value.status_code == 404
        return
    db.execute("UPDATE document_chunks SET locator='elsewhere' WHERE id=%s", (chunk,))
    assert send(key)["text"] == "[Source removed]"
    files.delete(doc, req, uuid4(), actor)
    removed = send(key)
    assert removed["text"] == "[Source removed]" and removed["citations"] == []
    assert db.execute("SELECT count(*) FROM message_citations").fetchone() == (0,)


def test_reselecting_same_file_resumes_tus_without_another_admission(lab):
    from hashlib import sha256

    db, actor, course = lab
    req = SimpleNamespace(method="POST", url=SimpleNamespace(path="/test"), state=SimpleNamespace(request_id="test"))
    data = make_pdf()
    body = files.Reservation(name="notes.pdf", mime="application/pdf", bytes=len(data),
                             sha256=sha256(data).hexdigest())

    def select():
        return files.reserve(course, body, req, uuid4(), actor)["data"]

    first = select()
    doc, upload = UUID(first["document_id"]), UUID(first["intent_id"])
    files.tus(actor, upload, data[:11], "0")
    assert select() == first
    assert files.tus(actor, upload, None, None).headers["Upload-Offset"] == "11"
    files.tus(actor, upload, data[11:], "11")
    queue = BackgroundTasks()
    files.finalize(doc, files.Version(version=1), req, uuid4(), queue, actor)
    assert select() == dict(first, status="processing")
    asyncio.run(queue())
    assert select() == dict(first, status="ready")
    with pytest.raises(HTTPException, match="duplicate_document"):
        files.reserve(course, body.model_copy(update={"syllabus": True}), req, uuid4(), actor)
    assert db.execute("SELECT count(*) FROM public.upload_admission_receipts").fetchone() == (1,)
    assert db.execute("SELECT count(*) FROM public.upload_processing_attempts").fetchone() == (1,)
    files.delete(doc, req, uuid4(), actor)
    fresh = select()
    assert fresh["document_id"] != str(doc)
    # A client-supplied fingerprint never replaces server verification.
    files.tus(actor, UUID(fresh["intent_id"]), b"x" * len(data), "0")
    queue = BackgroundTasks()
    files.finalize(UUID(fresh["document_id"]), files.Version(version=1), req, uuid4(), queue, actor)
    asyncio.run(queue())
    assert db.execute("SELECT status,error_code FROM public.upload_intents WHERE id=%s",
                      (fresh["intent_id"],)).fetchone() == ("failed", "upload_hash_mismatch")
    assert select() == dict(fresh, status="failed")
    assert db.execute("SELECT count(*) FROM public.upload_processing_attempts").fetchone() == (2,)


def test_daily_uploads_across_courses_and_unchanged_capacity(lab):
    from backend.app.routes.v2 import workspace

    db, actor, course = lab
    req = SimpleNamespace(method="POST", url=SimpleNamespace(path="/quota"), state=SimpleNamespace(request_id="test"))
    data = make_pdf()

    def reserve(index):
        body = files.Reservation(name=f"test-{index}.pdf", mime="application/pdf", bytes=len(data))
        return files.reserve(course, body, req, uuid4(), actor)["data"]

    for index in range(15):
        if index and index % 5 == 0:
            with pytest.raises(HTTPException, match="document_limit"):
                reserve(index)
            course = UUID(workspace.pg_create_course(workspace.Course(name=f"B{index}"), req, uuid4(), actor)["data"]["id"])
        item = reserve(index)
        files.tus(actor, UUID(item["intent_id"]), data, "0")
        queue = BackgroundTasks()
        doc = UUID(item["document_id"])
        files.finalize(doc, files.Version(version=1), req, uuid4(), queue, actor)
        asyncio.run(queue())
        assert db.execute("SELECT ingestion_status FROM documents WHERE id=%s", (doc,)).fetchone() == ("ready",)
    files.delete(doc, req, uuid4(), actor)
    with pytest.raises(HTTPException, match="upload_daily_limit"):
        reserve(16)
    assert db.execute("SELECT count(*) FROM upload_admission_receipts").fetchone() == (15,)
    assert db.execute("SELECT count(*) FROM upload_processing_attempts").fetchone() == (15,)


def test_rolling_processing_budget_and_daily_boundary(lab):
    db, actor, course = lab
    req = SimpleNamespace(method="POST", url=SimpleNamespace(path="/quota"), state=SimpleNamespace(request_id="test"))
    data = make_pdf()

    def reserve(name):
        body = files.Reservation(name=name, mime="application/pdf", bytes=len(data))
        return files.reserve(course, body, req, uuid4(), actor)["data"]

    item = reserve("a.pdf")
    files.tus(actor, UUID(item["intent_id"]), data, "0")
    doc = UUID(item["document_id"])
    queue = BackgroundTasks()
    db.execute("""INSERT INTO upload_processing_attempts(lease_token,intent_id,almaty_day,started_at,budget_ms)
                  VALUES (gen_random_uuid(),gen_random_uuid(),current_date-1,now()-interval '1 day',1075001)""")
    with pytest.raises(HTTPException, match="processing_cpu_limit"):
        reserve("b.pdf")
    with pytest.raises(HTTPException, match="processing_cpu_limit"):
        files.finalize(doc, files.Version(version=1), req, uuid4(), queue, actor)
    assert db.execute("SELECT count(*) FROM upload_admission_receipts").fetchone() == (1,)
    db.execute("UPDATE upload_processing_attempts SET started_at=now()-interval '31 days'")
    db.execute("""INSERT INTO upload_processing_attempts(lease_token,intent_id,almaty_day)
                  SELECT gen_random_uuid(),gen_random_uuid(),(now() at time zone 'Asia/Almaty')::date
                  FROM generate_series(1,149)""")
    files.finalize(doc, files.Version(version=1), req, uuid4(), queue, actor)
    sql = "SELECT measured_ms,budget_ms FROM upload_processing_attempts WHERE intent_id=%s"
    assert db.execute(sql, (item["intent_id"],)).fetchall() == [(None, 125000)]
    asyncio.run(queue())
    measured, charge = db.execute(sql, (item["intent_id"],)).fetchone()
    assert measured > 0 and charge == 1250 + (135 * measured + 99) // 100
    files.delete(doc, req, uuid4(), actor)
    with pytest.raises(HTTPException, match="processing_daily_limit"):
        reserve("c.pdf")
    assert db.execute(sql, (item["intent_id"],)).fetchall() == [(measured, charge)]
