"""Offline chat checks with a disposable migrated native PostgreSQL cluster."""
import os
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.routes.v2 import pg_chat


def test_extractive_answer_requires_match_and_retains_exact_utf8():
    text = "Задание " * 100 + "Research brief due 2026-12-01."
    rows = [{"quote": text, "chunk_id": "1"}]
    result = pg_chat.extract_answer(pg_chat.Question(question="When is the brief due?", locale="ru"), rows)
    quote = result["citations"][0]["quote"]
    assert quote in text and "brief" in quote and len(quote.encode()) <= 600
    other = pg_chat.extract_answer(pg_chat.Question(question="What is the cafeteria menu?"), rows)
    assert other["kind"] == "insufficient" and not other["citations"]


@pytest.fixture
def synthetic_chat_cluster(monkeypatch):
    import subprocess
    import sys
    import tempfile
    from pathlib import Path

    if os.environ.get("SMARTCAMPUS_CHAT_TEST") != "1":
        pytest.skip("set SMARTCAMPUS_CHAT_TEST=1 with local PostgreSQL 16")
    root = Path(__file__).resolve().parents[2]
    script = root / "tools/closed_stage/stage.py"
    if os.getenv("SMARTCAMPUS_TEST_TCP_LOOPBACK") == "1":
        # Some isolated Dot hosts forbid AF_UNIX. Keep the exact fixture SQL
        # and API role, but connect only to a fresh private loopback server
        # with SCRAM and a random disposable password (no inherited DSN).
        import psycopg
        from psycopg import sql
        from psycopg.conninfo import make_conninfo
        import secrets
        import socket
        pg=Path(os.environ["SMARTCAMPUS_LOCAL_POSTGRES_BIN"]).resolve(strict=True)
        closed=root/"tools/closed_stage"
        database=root/"database/supabase"
        with tempfile.TemporaryDirectory(prefix="sc-chat-loopback.",dir="/tmp") as scratch:
            home=Path(scratch);data=home/"cluster";pw=home/"pw"
            password=secrets.token_hex(32)
            pw.write_text(password+"\n");pw.chmod(0o600)
            env={"PATH":"/usr/bin:/bin","LC_ALL":"C","HOME":scratch}
            def run(tool,*args):
                subprocess.run([pg/tool,*map(str,args)],env=env,check=True,stdout=subprocess.DEVNULL)
            run("initdb","-D",data,"-U","postgres","-E","UTF8","--locale=C",
                "--auth-local=reject","--auth-host=scram-sha-256","--pwfile",pw)
            pw.unlink()
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
                sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
            run("pg_ctl","-D",data,"-l",home/"postgres.log","-o",f"-h 127.0.0.1 -k '' -p {port}","-w","start")
            dsn=make_conninfo(host="127.0.0.1",hostaddr="127.0.0.1",port=port,user="postgres",
                              dbname="smartcampus",password=password,sslmode="disable",connect_timeout=5)
            try:
                with psycopg.connect(dsn,dbname="postgres",autocommit=True) as db:
                    assert db.execute("select host(inet_server_addr())").fetchone()==("127.0.0.1",)
                    assert db.execute("show listen_addresses").fetchone()==("127.0.0.1",)
                    assert Path(db.execute("show data_directory").fetchone()[0]).resolve()==data.resolve()
                    db.execute("CREATE DATABASE smartcampus")
                with psycopg.connect(dsn,autocommit=True) as db:
                    for path in (closed/"bootstrap.sql",*sorted((database/"migrations").glob("*.sql")),
                                 closed/"accounts.sql",closed/"release.sql",database/"operations/preview_api.sql",
                                 database/"operations/profile_api.sql",closed/"server_login.sql"):
                        db.execute(path.read_text())
                    # Same NOINHERIT fixture login as Unix mode, only a
                    # temporary SCRAM password for the test transport.
                    db.execute(sql.SQL("ALTER ROLE sc_preview_login PASSWORD {}").format(sql.Literal(password)))
                    assert db.execute("select rolcanlogin,rolsuper,rolinherit from pg_roles where rolname='sc_preview_login'").fetchone()==(True,False,False)
                yield dsn
            finally:
                run("pg_ctl","-D",data,"-m","immediate","-w","stop")
        return
    with tempfile.TemporaryDirectory(prefix="sc-chat.", dir="/tmp") as home:
        monkeypatch.setenv("HOME", str(Path(home).resolve()))
        def stage(action):
            return subprocess.check_output([sys.executable, str(script), action], text=True).strip()
        try:
            stage("start")
            yield stage("dsn")
        finally:
            if (Path(home) / ".smartcampus-closed-stage/cluster/postmaster.pid").exists():
                stage("stop")


def test_chat_roundtrip(monkeypatch, synthetic_chat_cluster):
    import time
    import psycopg
    from backend.app.routes.session import verified_claims

    monkeypatch.setenv("SMARTCAMPUS_AI_MODE", "extractive")
    dsn = synthetic_chat_cluster
    monkeypatch.setenv("SMARTCAMPUS_DATABASE_URL", dsn)
    monkeypatch.delenv("SMARTCAMPUS_METRICS_RELEASE_ID", raising=False)
    course, document, chunk = [str(uuid4()) for _ in range(3)]
    with psycopg.connect(dsn) as db:
        owner, other = [str(r[0]) for r in db.execute("SELECT id FROM auth.users WHERE email IN ('student@example.test','operator@example.test') ORDER BY email DESC")]
        sessions = {user: str(uuid4()) for user in [owner, other]}
        for user in (owner, other):
            db.execute("INSERT INTO auth.sessions VALUES (%s,%s,now()+interval '1 hour')", (sessions[user],user))
            db.execute("""UPDATE auth_profiles SET verified_consent=true,consent_accepted_at=now(),
                consent_version=(SELECT current_version FROM consent_policy) WHERE owner_key=%s""", (user,))
        db.execute("INSERT INTO courses(id,owner_key,title) VALUES (%s,%s,'Math')", (course, owner))
        db.execute("""INSERT INTO documents(id,owner_key,course_id,title,ingestion_status)
            VALUES (%s,%s,%s,'Outline','ready')""", (document, owner, course))
        db.execute("""INSERT INTO document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt)
            VALUES (%s,%s,%s,0,'p1','Quiz due 2027-01-10. Week 3')""", (chunk, owner, document))

    app = FastAPI()
    app.include_router(pg_chat.router)
    actor = owner
    async def signed_actor():
        now = int(time.time())
        verified_claims.set(dict(sub=actor, session_id=sessions[actor], exp=now+3600, iat=now,
            role="authenticated", aud="authenticated", iss="https://staging.supabase.co/auth/v1",
            is_anonymous=False, amr=[{"method": "oauth", "timestamp": now}]))
        return actor
    app.dependency_overrides[pg_chat.require_actor] = signed_actor

    @app.middleware("http")
    async def trace(request, call_next):
        request.state.request_id = "test"
        return await call_next(request)

    client = TestClient(app)

    def post(path, body=None, key=None):
        return client.post(path, json=body, headers={"Idempotency-Key": key or str(uuid4())})

    path = f"/courses/{course}"
    thread = post(path + "/threads").json()["data"]["id"]
    endpoint = f"/threads/{thread}/messages"
    # Contains letters, so a differently cased UUID can exercise the exact
    # legacy text-equality rule deterministically.
    question, key = {"question": "When is the quiz?"}, "2f70ebde-4fc3-43c7-af4d-b804b0ebbb4f"
    first = post(endpoint, question, key)
    assert first.status_code == 200, first.text
    result = first.json()["data"]
    assert result["kind"] == "grounded"
    assert post(endpoint, question, key).json()["data"] == result
    assert post(endpoint, {"question": "different"}, key).status_code == 409
    empty = post(path + "/threads").json()["data"]["id"]
    listing = client.get(path + "/threads").json()["data"]["items"]
    latest, unused = sorted(listing, key=lambda row: row["activity_rank"])
    assert latest["id"] == thread and latest["preview"] == question["question"]
    assert unused["id"] == empty and unused["preview"] is None
    history = client.get(endpoint).json()["data"]["items"]
    assert [item["role"] for item in history] == ["user", "assistant"]
    assert history[-1] == result
    check = {"Idempotency-Key": key}
    # Count actual route-level SQL statements (the unchanged auth/consent
    # transaction setup is deliberately outside this proxy). The capability
    # check and optional receipt now share the selected-message query.
    from contextlib import contextmanager
    statements = []
    revoke_after_selection = [False]
    transaction = pg_chat.transaction
    class CountingDB:
        def __init__(self, connection):
            self.connection = connection
        def execute(self, sql, params=None):
            statements.append((sql, params))
            result = self.connection.execute(sql, params)
            if revoke_after_selection[0] and "WITH selected AS" in sql:
                revoke_after_selection[0] = False
                # A second local administrator connection revokes between
                # this page's capability snapshot and its metadata query.
                with psycopg.connect(dsn) as owner_db:
                    owner_db.execute("SET LOCAL lock_timeout='2s'")
                    owner_db.execute("""REVOKE SELECT ON smartcampus_private.assistant_message_metadata
                                     FROM smartcampus_workspace_api""")
            return result

    @contextmanager
    def counted(*args, **kwargs):
        with transaction(*args, **kwargs) as db:
            yield CountingDB(db)

    with monkeypatch.context() as patch:
        patch.setattr(pg_chat, "transaction", counted)
        def counted_page(url, headers, expected_queries, receipt_sql=False):
            statements.clear()
            outcome = client.get(url, headers=headers)
            assert outcome.status_code == 200, outcome.text
            assert len(statements) == expected_queries
            selected = statements[1][0]
            assert "has_table_privilege" in selected
            assert ("r.operation_id=%s" in selected) == receipt_sql
            assert "operation_id::text=%s" not in selected
            if receipt_sql:
                from uuid import UUID
                assert statements[1][1][-2:] == (actor, UUID(key))
            return outcome.json()["data"]

        # This initial ordinary-only fixture deliberately has no additive
        # assistant metadata SELECT grant. Do not perform a metadata query.
        assert counted_page(endpoint, {}, 2)["items"] == history
        assert counted_page(endpoint, check, 2, True)["acknowledged_id"] == result["id"]
        with psycopg.connect(dsn) as db:
            db.execute("SELECT smartcampus_private.configure_assistant_history_grants()")
        # A fresh page must see the newly installed grant without a cache.
        assert counted_page(endpoint, {}, 3)["items"] == history
        assert counted_page(endpoint, check, 3, True)["acknowledged_id"] == result["id"]
        first_page = counted_page(endpoint + "?limit=1", check, 2, True)
        assert "acknowledged_id" not in first_page
        assert first_page["items"] == history[:1] and first_page["next_cursor"]
        second_page = counted_page(endpoint + "?limit=1&cursor=" + first_page["next_cursor"], check, 3, True)
        assert second_page == {"items": history[1:], "next_cursor": None, "acknowledged_id": result["id"]}
        assert "acknowledged_id" not in counted_page(f"/threads/{empty}/messages", check, 2, True)
        for invalid_key in (key.upper(), key.replace("-", ""), "{"+key+"}", "invalid", "x' OR TRUE --"):
            page = counted_page(endpoint, {"Idempotency-Key": invalid_key}, 3)
            assert page["items"] == history and "acknowledged_id" not in page
        # A concurrent ACL revoke is still a database-enforced failure,
        # never an unguarded metadata disclosure or successful stale response.
        revoke_after_selection[0] = True
        denied = client.get(endpoint, headers=check)
        assert not revoke_after_selection[0] and denied.status_code == 403
        assert "data" not in denied.json()
        # Readback after revoke uses the ordinary rollback-safe envelope.
        assert counted_page(endpoint, check, 2, True)["acknowledged_id"] == result["id"]

    # This is the disposable fixture's actual PostgreSQL planner, not a
    # production EXPLAIN. Disable seq scans only in this transaction to make
    # the distinction deterministic even on the tiny test table.
    from uuid import UUID
    with psycopg.connect(dsn) as db:
        db.execute("SET LOCAL enable_seqscan=off")
        def index_conditions(plan):
            return ([plan["Index Cond"]] if "Index Cond" in plan else []) + [
                condition for child in plan.get("Plans", []) for condition in index_conditions(child)]
        old = db.execute("""EXPLAIN (FORMAT JSON, COSTS OFF)
            SELECT result->>'id' FROM smartcampus_private.workspace_requests
            WHERE owner_key=%s AND operation_id::text=%s""", (owner, key)).fetchone()[0][0]["Plan"]
        new = db.execute("""EXPLAIN (FORMAT JSON, COSTS OFF)
            SELECT result->>'id' FROM smartcampus_private.workspace_requests
            WHERE owner_key=%s AND operation_id=%s""", (owner, UUID(key))).fetchone()[0][0]["Plan"]
        assert any("owner_key" in condition for condition in index_conditions(old))
        assert all("operation_id" not in condition for condition in index_conditions(old))
        assert any("owner_key" in condition and "operation_id" in condition for condition in index_conditions(new))
    source = f"/documents/{document}/source?chunk_id="
    full = client.get(source + chunk).json()["data"]
    assert full["quote"] == "Quiz due 2027-01-10. Week 3"
    citation = result["citations"][0]
    assert citation == {**full, "quote": "Quiz due 2027-01-10."}
    assert citation["quote"] in full["quote"]
    assert client.get(source + str(uuid4())).status_code == 404
    actor = other
    for url in (endpoint, source + chunk, path + "/candidates", path + "/threads"):
        assert client.get(url).status_code == 404
    actor = owner
    explicit, vague = client.get(path + "/candidates").json()["data"]["items"]
    assert post(f"/candidates/{vague['id']}/confirm").status_code == 422
    assert post(f"/candidates/{vague['id']}/reject").status_code == 200
    url = f"/candidates/{explicit['id']}/confirm"
    assert post(url).json()["data"]["date"] == "2027-01-10"
    assert post(url).status_code == 404
    assert client.get(path + "/candidates").json()["data"]["items"] == []
    with psycopg.connect(dsn) as db:
        db.execute("UPDATE documents SET deleted_at=now() WHERE id=%s", (document,))
    assert client.get(source + chunk).status_code == 404
    assert post(endpoint, question, key).json()["data"]["text"] == "[Source removed]"
    for _ in range(3):
        assert post(endpoint, question).json()["data"]["kind"] == "insufficient"
    assert post(endpoint, question).status_code == 429
    # A full general-search window must not prevent local admission.
    local = {"question": "What is the grading breakdown?"}
    for _ in range(6):
        assert post(endpoint, local).status_code == 200
    assert post(endpoint, local).status_code == 429
    assert post(endpoint, question, key).json()["data"]["text"] == "[Source removed]"


def test_named_assignment_must_match_in_the_returned_quote():
    unrelated = "Quiz is due in April."
    target = "Orchid fieldwork is due on 2027-02-18."
    ask = pg_chat.Question(question="When is Orchid fieldwork due?")
    for text in (unrelated, "Fieldwork for another course is due soon.", "Orchid. Fieldwork is due soon."):
        result = pg_chat.extract_answer(ask, [{"quote": text, "chunk_id": "a"}])
        assert result["kind"] == "insufficient" and result["citations"] == []
    long = unrelated + " " + "Текст " * 170 + target
    result = pg_chat.extract_answer(ask, [{"quote": unrelated, "chunk_id": "a"},
                                          {"quote": long, "chunk_id": "b"}])
    item, = result["citations"]
    assert item["chunk_id"] == "b" and target in item["quote"] and item["quote"] in long
    assert len(item["quote"].encode()) <= 600 and unrelated not in item["quote"]
