"""Bounded synthetic V2 workload. Requires the running socket-only stage cluster."""
from concurrent.futures import ThreadPoolExecutor
import csv
import io
import os
import secrets
import statistics
import sys
import time
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient

from emulator import Auth, LOCAL, PUBLIC, REMOTE_LABEL
from stage import DSN, HERE, ROOT, disposable_database

RUN = "cohort-" + uuid4().hex
REPORT = "/admin/metrics"


def provision(db, auth):
    bootstrap = (HERE / "bootstrap.sql").read_text()
    db.execute("\n".join(line for line in bootstrap.splitlines() if not line.startswith("CREATE ROLE ")))
    for path in sorted((ROOT / "database/supabase/migrations").glob("*.sql")):
        db.execute(path.read_text())
    db.execute((HERE / "release.sql").read_text())
    role = (ROOT / "database/supabase/operations/preview_api.sql").read_text()
    db.execute("\n".join(line for line in role.splitlines() if not line.startswith("create role ")))
    db.execute((ROOT / "database/supabase/operations/profile_api.sql").read_text())
    tokens = {}
    for index in range(53):
        user, session = uuid4(), uuid4()
        role = "student" if index else "operator"
        email = f"fixture{index}@example.test"
        issuer = REMOTE_LABEL + "/auth/v1"
        db.execute("""INSERT INTO auth.users(id,email,email_confirmed_at,raw_user_meta_data)
                      VALUES (%s,%s,now(),'{"name":"Fixture"}')""", (user, email))
        db.execute("INSERT INTO auth.sessions VALUES (%s,%s,now()+interval '1 hour')", (session, user))
        db.execute("""INSERT INTO auth.identities SELECT id,'google',
            jsonb_build_object('email',email,'email_verified',true,'sub',id::text)
            FROM auth.users WHERE id=%s""", (user,))
        db.execute("""INSERT INTO smartcampus_private.launch_participants
            (owner_key,run_id,role,active,google_email,issuer) VALUES (%s,%s,%s,true,%s,%s)""",
                   (user, RUN, role, email, issuer))
        if not index:
            db.execute("UPDATE auth_profiles SET is_admin=true WHERE owner_key=%s", (user,))
            db.execute("INSERT INTO operator_acl(owner_key) VALUES (%s)", (user,))
        now = int(time.time())
        tokens[str(user)] = auth.sign(dict(sub=str(user), session_id=str(session), role="authenticated",
            aud="authenticated", iss=issuer, exp=now+3600, iat=now, kind="access", is_anonymous=False,
            amr=[dict(method="oauth", timestamp=now)]))
    return tokens


def workload(client, tokens):
    operator, *students = tokens
    timings = []

    def request(user, path, body=None, expected=200):
        headers = {"Authorization": "Bearer " + tokens[user], "Idempotency-Key": str(uuid4())}
        before = time.perf_counter()
        reply = client.request("GET" if body is None else "POST", "/api/v2"+path, headers=headers, json=body)
        timings.append(1000 * (time.perf_counter() - before))
        assert reply.status_code == expected, (path, reply.status_code, reply.text[:160])
        if expected == 403:
            return
        if "text/csv" in reply.headers["content-type"]:
            reader = csv.DictReader(io.StringIO(reply.text))
            assert reader.fieldnames == [
                "snapshot_id", "workspace_id", "release_id", "classification", "mode", "window_from",
                "window_until", "timezone", "as_of", "observed_from", "effective_from", "effective_until",
                "coverage_status", "limitation", "account_id", "document_uploaded", "user_messages",
            ]
            return list(reader)
        return reply.json()["data"]

    def consent(user):
        request(user, "/session/consent", dict(accepted=True, notice_version="privacy-v2"))

    def exercise(user):
        consent(user)
        course = request(user, "/courses", {"name": "Synthetic lab"}, 201)
        request(user, "/courses/"+course["id"]+"/deadlines", dict(title="Lab", date="2030-01-01"), 201)
        assert [c["id"] for c in request(user, "/courses")["items"]] == [course["id"]]

    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(exercise, students))
    print(f"52 students, 4 workers, {len(timings)} requests in {time.perf_counter()-start:.2f}s, "
          f"p50 {statistics.median(timings):.1f}ms p95 {statistics.quantiles(timings,n=20)[18]:.1f}ms")
    consent(operator)
    request(students[0], REPORT, {}, 403)
    for synthetic, expected in [(False, []), (True, sorted(students))]:
        rows = request(operator, REPORT + ("?synthetic=true" if synthetic else ""), {})
        metrics = {row["metric"]: row["value"] for row in rows}
        assert metrics["total_registered"] == len(expected), metrics
        assert metrics["rolling_30_day_mau"] == len(expected), metrics
        sid = rows[0]["snapshot_id"]
        assert all(r["snapshot_id"] == sid for r in rows)
        if synthetic:
            assert all(r["classification"] == "synthetic" and r["mode"] == "test" for r in rows)
        endpoint = REPORT + "/accounts"
        query = "?snapshot_id=" + sid
        exported = request(operator, endpoint + "/export" + query)
        assert len(exported) == len(expected)
        combined = []
        sizes = []
        for page in range(1, (len(expected)+24)//25 + 2):
            result = request(operator, endpoint + query + f"&page={page}")
            assert result["snapshot_id"] == sid and result["total"] == len(expected)
            assert result["page"] == page and result["page_size"] == 25
            accounts = result["accounts"]
            sizes.append(len(accounts))
            assert [a["account_id"] for a in accounts] == expected[(page-1)*25:page*25]
            for account in accounts:
                merged = result | account
                combined.append({k: "null" if merged[k] is None else str(merged[k]) for k in exported[0]})
        assert combined == exported
        print(f"synthetic={synthetic} accounts pages={sizes} CSV={len(exported)}")
    print(f"{len(timings)} requests, 1 expected student denial, 0 unexpected errors")


def main(chat_load=None):
    if not __debug__:
        raise SystemExit("Assertions required")
    for key in list(os.environ):
        if key.startswith(("PG", "SMARTCAMPUS_", "VERCEL", "OPENAI_")):
            del os.environ[key]

    def guard(event, args):
        if event == "socket.getaddrinfo" or (event == "socket.connect" and not isinstance(args[1], str)):
            raise PermissionError("Network disabled")

    sys.addaudithook(guard)
    with disposable_database() as name:
        dsn = psycopg.conninfo.make_conninfo(DSN, dbname=name)
        auth = Auth(dsn, secrets.token_bytes(32))
        with psycopg.connect(dsn, autocommit=True) as db:
            tokens = provision(db, auth)
        os.environ.update(SMARTCAMPUS_WORKSPACE_SERVICE="1", SMARTCAMPUS_WORKSPACE_AUTH="1",
            SMARTCAMPUS_RELEASE_MODE="workspace", SMARTCAMPUS_DATABASE_URL=psycopg.conninfo.make_conninfo(dsn, user="sc_preview_login"),
            SMARTCAMPUS_SUPABASE_URL=REMOTE_LABEL, SMARTCAMPUS_SUPABASE_PUBLISHABLE_KEY=PUBLIC,
            SMARTCAMPUS_METRICS_WORKSPACE_ID="33333333-3333-4333-8333-333333333333",
            SMARTCAMPUS_METRICS_RELEASE_ID="closed-rc", SMARTCAMPUS_CAPTURE_FROM_INSTALL="1",
            SMARTCAMPUS_TEST_RUN_ID=RUN, PYTHON_DOTENV_DISABLED="1")
        sys.path.insert(0, str(ROOT))
        from backend.app.routes import session
        session.supabase_client = auth.client
        from backend.app.main import app
        with TestClient(app, base_url=LOCAL) as client:
            if chat_load is None:
                workload(client, tokens)
            else:
                with psycopg.connect(dsn, autocommit=True) as db:
                    chat_load(client, tokens, db)


if __name__ == "__main__":
    main()
