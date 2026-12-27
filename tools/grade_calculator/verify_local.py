#!/usr/bin/env python3
"""Independent, entirely disposable grade-calculator API acceptance.

Run from anywhere with backend/requirements-ci.txt and a PostgreSQL 16+ server
installation: python tools/grade_calculator/verify_local.py --pg-bin /path/to/bin
--pg-share is optional (for a relocatable PostgreSQL distribution). Run as a
normal OS user: the command creates its own cluster, binds only to 127.0.0.1,
uses synthetic local identities and removes its temporary files at the end. No
pre-existing DSN, authentication, data, service, or provider is used.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import importlib
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
SUPA = ROOT / "database" / "supabase"
STAGE = ROOT / "tools" / "closed_stage"
A_ID = "22222222-2222-4222-8222-222222222222"
B_ID = "44444444-4444-4444-8444-444444444444"


def install(db):
    migrations = sorted((SUPA / "migrations").glob("*.sql"))
    for item in [STAGE / "bootstrap.sql", *migrations, STAGE / "accounts.sql", STAGE / "release.sql",
                 SUPA / "operations/preview_api.sql", SUPA / "operations/profile_api.sql",
                 SUPA / "operations/assistant_api_grants.sql", STAGE / "server_login.sql"]:
        try:
            db.execute(item.read_text(encoding="utf-8"))
        except Exception:
            print("Fixture installation failed:", item.name)
            raise
    db.execute("SELECT smartcampus_private.configure_course_grade_drafts_grants()")
    print(f"PASS fresh fixture: {len(migrations)} migrations and least-privilege API grants")


def verify_api(db, root_dsn, api_dsn):
    from fastapi.testclient import TestClient
    from emulator import Auth, CALLBACK, PUBLIC, REMOTE_LABEL, b64

    os.environ.update(SMARTCAMPUS_DATABASE_URL=api_dsn, SMARTCAMPUS_WORKSPACE_AUTH="1",
                      SMARTCAMPUS_WORKSPACE_SERVICE="1", SMARTCAMPUS_SUPABASE_URL=REMOTE_LABEL,
                      SMARTCAMPUS_SUPABASE_PUBLISHABLE_KEY=PUBLIC)
    # No network traffic to the label above: the existing stage GoTrue emulator
    # uses httpx.MockTransport, real local PostgreSQL sessions and PostgREST RPC.
    auth = Auth(root_dsn, secrets.token_bytes(32))
    from backend.app.routes import session
    session.supabase_client = auth.client
    from backend.app.routes.v2 import application

    courses = [str(uuid4()) for _ in range(3)]
    a, b, sibling = courses
    uri = lambda k: f"/courses/{k}/grades"
    with TestClient(application.api) as disabled:
        for method, tail in (("GET", ""), ("PUT", ""), ("GET", "/suggestions")):
            assert disabled.request(method, uri(a) + tail).status_code == 404

    os.environ["SMARTCAMPUS_COURSE_GRADES"] = "1"
    app = importlib.reload(application).api
    db.execute("""UPDATE public.auth_profiles SET verified_consent=true,
        consent_version=(SELECT current_version FROM public.consent_policy WHERE policy_key=1),
        consent_accepted_at=now() WHERE owner_key IN (%s,%s)""", (A_ID, B_ID))
    for uid, cid in [(A_ID, a), (B_ID, b), (A_ID, sibling)]:
        db.execute("INSERT INTO public.courses(id,owner_key,title) VALUES (%s,%s,'Synthetic course')", (cid, uid))

    def token(account):
        verifier = secrets.token_urlsafe(40)
        redirect = auth.authorize("google", CALLBACK, b64(hashlib.sha256(verifier.encode()).digest()), "s256", account)
        code = parse_qs(urlparse(redirect.headers["location"]).query)["code"][0]
        return auth.token("pkce", {"auth_code": code, "code_verifier": verifier})["access_token"]

    ta, tb = token("student"), token("studentb")
    def send(method, course, bearer, *, suffix="", data=None):
        with TestClient(app, raise_server_exceptions=False) as c:
            h = {"Idempotency-Key": str(uuid4())}
            if bearer:
                h["Authorization"] = "Bearer " + bearer
            kw = {"json": data} if data is not None else {}
            return c.request(method, uri(course) + suffix, headers=h, **kw)

    def expect(r, status, reason=None):
        assert r.status_code == status, (r.status_code, status, r.text[:250])
        assert "no-store" in r.headers.get("Cache-Control", "")
        body = r.json()
        if reason:
            assert body["error"]["code"] == reason, (reason, body)
        return body.get("data", body)

    def get(course, bearer, status=200, suffix=""):
        return expect(send("GET", course, bearer, suffix=suffix), status)

    def put(course, bearer, revision, draft, status=200, reason=None):
        return expect(send("PUT", course, bearer, data={"expectedRevision": revision, "draft": draft}), status, reason)

    def source(user, course, content, *, manifest=True):
        did, digest = str(uuid4()), hashlib.sha256(content.encode()).hexdigest()
        db.execute("""INSERT INTO public.documents(id,owner_key,course_id,title,ingestion_status,is_syllabus,
            source_sha256,source_format,source_bytes) VALUES(%s,%s,%s,'Synthetic text','ready',true,%s,'docx',%s)""",
                   (did, user, course, digest, len(content.encode())))
        db.execute("""INSERT INTO public.document_chunks(owner_key,document_id,chunk_index,locator,excerpt)
            VALUES(%s,%s,0,'page:1',%s)""", (user, did, content))
        if manifest:
            db.execute("""INSERT INTO smartcampus_private.document_text_manifests(owner_key,document_id,chunk_count,text_sha256)
                VALUES(%s,%s,1,%s)""", (user, did, digest))
        return did

    def suggest(course, bearer, did, status=200):
        return get(course, bearer, status, "/suggestions?locale=kk&document_id=" + did)

    assert get(a, ta) == {"draft": None, "revision": 0, "sourceStatus": "none"}
    get(a, None, 401)
    get(a, tb, 404)
    get(b, ta, 404)
    get(b, tb)
    print("PASS feature OFF/ON, local session authentication, owner isolation")
    groups = [{"id": key, "label": key, "mode": "total", "weight": v, "max": v, "score": score}
              for key, v, score in (("A1", 30, "0"), ("A2", 30, None), ("Final", 40, "33"))]
    plan = {"version": 1, "mode": "quick", "groups": groups, "finalGroupId": "Final",
            "rounding": {"digits": 2, "mode": "half-up", "basis": "raw"}, "scale": []}
    variant = deepcopy(plan)
    variant["groups"][0]["score"] = "1"

    # Explicit existing statistical/AI tables only; the new grade table is not
    # used to count UI traffic and must not alter previous activity reports.
    tables = [r[0] for r in db.execute("""SELECT quote_ident(table_schema)||'.'||quote_ident(table_name)
            FROM information_schema.tables WHERE (table_schema,table_name) IN
            (('public','workspace_activity_events'),('public','activity_events'),('public','messages'),
             ('smartcampus_private','assistant_operations'),('smartcampus_private','activity_receipts'),('smartcampus_private','workspace_requests'))""")]
    assert {"public.messages", "smartcampus_private.assistant_operations", "smartcampus_private.activity_receipts", "smartcampus_private.workspace_requests"} <= set(tables)
    counts = lambda: [db.execute("SELECT count(*) FROM " + t).fetchone()[0] for t in tables]
    before = counts()
    receipt = put(a, ta, 0, plan)
    assert receipt["revision"] == 1 and receipt["draft"]["groups"][0]["score"] == "0"
    assert receipt["draft"]["groups"][1]["score"] is None
    assert put(a, ta, 0, plan) == get(a, ta) == receipt
    put(a, ta, 0, variant, 409, "operation_conflict")
    put(a, tb, 1, variant, 404)
    assert get(b, tb)["draft"] is None and get(sibling, ta)["draft"] is None
    put(b, tb, 0, variant)

    for field, val in (("score", "500"), ("max", "10001"), ("label", "x"*81), ("id", "bad.id")):
        bad = deepcopy(plan)
        bad["groups"][0][field] = val
        put(a, ta, 1, bad, 422)
    for scale in ([{"min": 0, "letter": "A", "gpa": 11}], [{"min": 50, "letter": "A", "gpa": 1}]):
        put(a, ta, 1, dict(plan, scale=scale), 422)
    assert get(a, ta) == receipt
    print("PASS isolated save/reload, zero vs pending, idempotency, revision and invalid DTOs")

    content = "Grading policy\nAttestation 1: 30%\nAttestation 2: 30%\nFinal exam: 40%"
    da, db_other = source(A_ID, a, content), source(B_ID, b, content)
    suggest(a, ta, db_other, 404)
    s = suggest(a, ta, da)
    assert s["status"] == "suggested" and s["schemaSource"] and len(s["groups"]) == 3
    assert put(a, ta, 1, dict(plan, schemaSource=s["schemaSource"]))["sourceStatus"] == "current"
    foreign = suggest(b, tb, db_other)["schemaSource"]
    put(a, ta, 2, dict(variant, schemaSource=foreign), 409, "grade_source_changed")
    db.execute("UPDATE public.documents SET deleted_at=now() WHERE id=%s", (da,))
    assert get(a, ta)["sourceStatus"] == "stale"
    suggest(a, ta, da, 404)
    incomplete = source(A_ID, a, content, manifest=False)
    assert suggest(a, ta, incomplete)["status"] == "manual"
    bad = source(A_ID, a, "Week 3: exams. Credits: 5. Final is held on 12/09. No grade weights provided.")
    assert suggest(a, ta, bad)["status"] == "manual"
    db.execute("UPDATE smartcampus_private.document_text_manifests SET text_sha256=repeat('a',64) WHERE document_id=%s", (bad,))
    assert suggest(a, ta, bad)["reason"] == "text_incomplete"
    illustrative = source(A_ID, a, "Example marking scheme (not an official assessment plan).\n" + content)
    assert suggest(a, ta, illustrative)["status"] == "manual"
    print("PASS verified synthetic grading evidence, stale/foreign/unknown/missing/mismatched/hypothetical sources")

    def simultaneous(n):
        return send("PUT", a, ta, data={"expectedRevision": 2,
                    "draft": dict(variant, scale=[{"min": 0, "letter": str(n), "gpa": n}])}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:  # Two writes only; tests otherwise serial.
        assert sorted(pool.map(simultaneous, [1, 2])) == [200, 409]
    assert get(a, ta)["revision"] == 3
    assert put(a, ta, 3, None)["revision"] == put(a, ta, 3, None)["revision"] == 4
    put(a, ta, 4, plan)
    assert before == counts(), "pre-existing activity, receipts or AI counts changed"

    db.execute("""UPDATE public.auth_profiles SET consent_version=NULL,verified_consent=false,
                consent_accepted_at=NULL WHERE owner_key=%s""", (A_ID,))
    get(a, ta, 403)
    put(a, ta, 5, variant, 403)
    db.execute("UPDATE public.courses SET deleted_at=now() WHERE id=%s", (a,))
    assert db.execute("SELECT count(*) FROM smartcampus_private.course_grade_drafts WHERE course_id=%s", (a,)).fetchone() == (0,)
    assert get(b, tb)["revision"] == 1
    db.execute("DELETE FROM public.courses WHERE id=%s", (b,))
    assert db.execute("SELECT count(*) FROM smartcampus_private.course_grade_drafts").fetchone() == (0,)
    print("PASS conflicting writes, clear/retry, consent revocation, deletion, preserved neighboring grades and metric counts")


def verify_browser(db, owner_dsn, temp):
    """No intercepted backend responses: Vite + real service API + DB + existing local auth emulator."""
    import emulator
    from backend.app.routes import session
    from backend.app.main import app
    import uvicorn

    frontend = ROOT / "frontend"
    vite = frontend / "node_modules" / "vite" / "bin" / "vite.js"
    if not vite.exists() or not shutil.which("node"):
        raise SystemExit("--browser requires local Node + frontend/npm ci dependencies")
    # Use a bound socket so choosing the HTTP port doesn't race another worker.
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
    emulator.LOCAL, emulator.CALLBACK = origin, origin + "/auth/callback"
    auth = emulator.Auth(owner_dsn, secrets.token_bytes(32))
    build = temp / "www"
    # Do not pass arbitrary provider keys, Git auth or deployment state to Vite/Chromium.
    env = {k: os.environ[k] for k in ("PATH","HOME","TMPDIR","LANG","LC_ALL","LD_LIBRARY_PATH",
           "DYLD_LIBRARY_PATH","PLAYWRIGHT_BROWSERS_PATH","SC_GRADES_CHROMIUM") if k in os.environ}
    env.update(VITE_APP_MODE="workspace", VITE_SMARTCAMPUS_WORKSPACE_SERVICE="1", VITE_RELEASE_MODE="",
               VITE_SUPABASE_URL=origin, VITE_WORKSPACE_ORIGIN=origin, VITE_API_BASE_URL="",
               VITE_SUPABASE_PUBLISHABLE_KEY=emulator.PUBLIC, VITE_SMARTCAMPUS_COURSE_GRADES="1")
    empty_env_dir = temp / "empty-vite-env"
    empty_env_dir.mkdir(mode=0o700)
    # Vite otherwise auto-loads .env and .env.local even in a fresh subprocess.
    subprocess.run(["node", "--input-type=module", "-e",
                   "import {build} from 'vite'; await build({envDir:process.argv[1],build:{outDir:process.argv[2],emptyOutDir:false}});",
                   str(empty_env_dir), str(build)], env=env, cwd=frontend, check=True, stdout=subprocess.DEVNULL)
    emulator.install(app, session, auth, build)
    course = str(uuid4())
    db.execute("""UPDATE public.auth_profiles SET verified_consent=true,
             consent_version=(SELECT current_version FROM public.consent_policy WHERE policy_key=1),
             consent_accepted_at=now() WHERE owner_key=%s""", (A_ID,))
    db.execute("INSERT INTO public.courses(id,owner_key,title) VALUES(%s,%s,'Grade QA browser')", (course, A_ID))
    doc_id = str(uuid4())
    text = "Grading policy\nAttestation 1: 30%\nAttestation 2: 30%\nFinal exam: 40%"
    sha = hashlib.sha256(text.encode()).hexdigest()
    db.execute("""INSERT INTO public.documents(id,owner_key,course_id,title,ingestion_status,is_syllabus,
        source_sha256,source_format,source_bytes) VALUES(%s,%s,%s,'Grade QA example','ready',true,%s,'docx',%s)""",
               (doc_id, A_ID, course, sha, len(text.encode())))
    db.execute("""INSERT INTO public.document_chunks(owner_key,document_id,chunk_index,locator,excerpt)
                  VALUES(%s,%s,0,'page:1',%s)""", (A_ID, doc_id, text))
    db.execute("""INSERT INTO smartcampus_private.document_text_manifests(owner_key,document_id,chunk_count,text_sha256)
                  VALUES(%s,%s,1,%s)""", (A_ID, doc_id, sha))
    os.environ.update(SMARTCAMPUS_RELEASE_MODE="workspace", SMARTCAMPUS_METRICS_WORKSPACE_ID="33333333-3333-4333-8333-333333333333",
                      SMARTCAMPUS_METRICS_RELEASE_ID="closed-rc", SMARTCAMPUS_CAPTURE_FROM_INSTALL="1")
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, proxy_headers=False,
                                           log_level="warning", access_log=False, loop="asyncio"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        if not server.started:
            raise RuntimeError("local browser fixture did not start")
        subprocess.run(["node", str(frontend / "http-tests/grade-live-local.mjs"), origin, course, doc_id],
                       cwd=frontend, env=env, check=True, timeout=90)
        saved = db.execute("SELECT draft FROM smartcampus_private.course_grade_drafts WHERE owner_key=%s AND course_id=%s",
                           (A_ID, course)).fetchone()
        assert saved and [x["score"] for x in saved[0]["groups"]] == ["24", "27", "32"]
        print("PASS independent PostgreSQL readback after browser save")
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        listener.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, default=None, help="directory containing initdb and pg_ctl")
    parser.add_argument("--pg-share", type=Path, default=None, help="optional relocated postgres.bki directory")
    parser.add_argument("--browser", action="store_true", help="also build real SPA and exercise Chromium locally")
    args = parser.parse_args()
    if not args.pg_bin:
        init = shutil.which("initdb")
        if not init:
            parser.error("PostgreSQL server binaries required: supply --pg-bin; not a passing or skipped run")
        args.pg_bin = Path(init).parent
    if not all((args.pg_bin / f).is_file() for f in ("postgres", "initdb", "pg_ctl")):
        parser.error("missing PostgreSQL server binaries")
    if getattr(os, "geteuid", lambda: -1)() == 0:
        parser.error("run as a normal user, not as root")
    try:
        import psycopg
        from psycopg import sql
        from psycopg.conninfo import make_conninfo
    except ModuleNotFoundError:
        parser.error("install the repository's backend/requirements-ci.txt into an isolated environment")

    sys.path[:0] = [str(ROOT), str(STAGE)]
    for k in list(os.environ):
        if k.startswith(("PG", "SMARTCAMPUS_", "VERCEL")):
            del os.environ[k]
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"  # backend/app/main imports dotenv.
    def loopback_only(event, args):
        if event == "socket.connect" and isinstance(args[1], tuple) and args[1][0] not in ("127.0.0.1", "::1"):
            raise PermissionError("Non-loopback transport disabled for local grade QA")
    sys.addaudithook(loopback_only)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    with TemporaryDirectory(prefix="sc-grade-qa-") as temp:
        d = Path(temp)
        private = d / "local-init-password"
        private.write_text(secrets.token_urlsafe(32) + "\n", encoding="utf-8")
        private.chmod(0o600)
        owner_dsn = make_conninfo(host="127.0.0.1", port=port, dbname="postgres", user="local_grade_owner",
                                  password=private.read_text().strip(), sslmode="disable", connect_timeout=3)
        cluster = str(d / "data")
        init = [str(args.pg_bin / "initdb"), "-D", cluster, "--locale=C", "--encoding=UTF8", "--auth-host=scram-sha-256",
                "--auth-local=reject", "--username=local_grade_owner", "--pwfile=" + str(private)]
        if args.pg_share:
            init.extend(["-L", str(args.pg_share)])
        subprocess.run(init, stdout=subprocess.DEVNULL, check=True)
        ctl = [str(args.pg_bin / "pg_ctl"), "-D", cluster, "-w"]
        subprocess.run(ctl + ["-l", str(d / "local-postgres.log"), "-o",
                       f"-p {port} -c unix_socket_directories='' -c listen_addresses=127.0.0.1 -c max_connections=8 -c shared_buffers=16MB",
                       "start"], check=True)
        try:
            with psycopg.connect(owner_dsn, autocommit=True) as db:
                print("PostgreSQL", db.info.server_version, "isolated loopback, no inherited DSN")
                install(db)
                pwd = secrets.token_urlsafe(32)
                db.execute(sql.SQL("ALTER ROLE sc_preview_login PASSWORD {}").format(sql.Literal(pwd)))
                api_dsn = make_conninfo(host="127.0.0.1", port=port, dbname="postgres", user="sc_preview_login",
                                        password=pwd, sslmode="disable", connect_timeout=3)
                verify_api(db, owner_dsn, api_dsn)
                if args.browser:
                    verify_browser(db, owner_dsn, d)
        finally:
            subprocess.run(ctl + ["-m", "fast", "stop"], check=True)


if __name__ == "__main__":
    main()
