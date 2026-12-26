"""Local synthetic identities. Never include this module in a deployment."""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteError

LOCAL = "http://127.0.0.1:5197"
REMOTE_LABEL = "https://staging.supabase.co"
PUBLIC = "sb_publishable_browser_test_fixture"
CALLBACK = LOCAL + "/auth/callback"


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


class Auth:
    def __init__(self, dsn, key):
        self.dsn = dsn
        self.key = key
        self.codes = {}

    def sign(self, claims):
        payload = b64(b'{"alg":"HS256","typ":"JWT"}') + "." + b64(json.dumps(claims).encode())
        return payload + "." + b64(hmac.digest(self.key, payload.encode(), "sha256"))

    def decode(self, token, kind="access"):
        try:
            raw = token.split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
            if (hmac.compare_digest(self.sign(claims), token) and claims["kind"] == kind
                    and claims["exp"] > time.time()):
                return claims
        except (ValueError, KeyError, IndexError, TypeError):
            pass
        return None

    def authorize(self, provider: str, redirect_to: str, code_challenge: str,
                  code_challenge_method: str, account: str = ""):
        if (provider != "google" or code_challenge_method.lower() != "s256"
                or not re.fullmatch(r"[A-Za-z0-9_-]{43}", code_challenge)
                or not re.fullmatch(re.escape(CALLBACK) + r"(?:\?sb_flow_id=[0-9a-f]{32})?", redirect_to)):
            raise HTTPException(400)
        if not account:
            from html import escape
            fields = {"provider": provider, "redirect_to": redirect_to, "code_challenge": code_challenge,
                      "code_challenge_method": code_challenge_method}
            inputs = "".join(f'<input type=hidden name="{k}" value="{escape(v)}">' for k, v in fields.items())
            return HTMLResponse(f"""<!doctype html><title>Local sign-in</title>
                <main style="font:18px system-ui;margin:12vh auto;max-width:420px">
                <h1>Local sign-in</h1><p>Choose a synthetic SmartCampus account.</p>
                <form>{inputs}<button name=account value=operator>Operator</button>
                <button name=account value=student>Student</button>
                <button name=account value=studentb>Student B</button></form></main>""")
        if account not in ("operator", "student", "studentb"):
            raise HTTPException(400)
        code = secrets.token_urlsafe(36)
        self.codes[code] = (time.time() + 120, code_challenge, account)
        return RedirectResponse(redirect_to + ("&" if "?" in redirect_to else "?") + "code=" + code)

    def token(self, grant_type: str, body: dict):
        with psycopg.connect(self.dsn) as db:
            if grant_type == "pkce":
                expires, challenge, account = self.codes.pop(str(body.get("auth_code")), (0, "", ""))
                verifier = str(body.get("code_verifier", ""))
                if expires <= time.time() or not hmac.compare_digest(challenge, b64(hashlib.sha256(verifier.encode()).digest())):
                    raise HTTPException(400, "bad_code_verifier")
                sub, = db.execute("SELECT id FROM auth.users WHERE email=%s", (account+"@example.test",)).fetchone()
            elif grant_type == "refresh_token":
                old = self.decode(str(body.get("refresh_token", "")), "refresh")
                if not old or not db.execute("DELETE FROM auth.sessions WHERE id=%s AND user_id=%s "
                                             "AND not_after>now() RETURNING id",
                                             (old["session_id"], old["sub"])).fetchone():
                    raise HTTPException(401)
                sub = old["sub"]
            else:
                raise HTTPException(400)
            sid = str(uuid4())
            db.execute("INSERT INTO auth.sessions VALUES (%s,%s,now()+interval '1 day')", (sid, sub))
            now = int(time.time())
            claims = dict(sub=str(sub), session_id=sid, aud="authenticated", role="authenticated",
                          iss=REMOTE_LABEL+"/auth/v1", exp=now+3600, iat=now, kind="access",
                          is_anonymous=False, amr=[{"method": "oauth", "timestamp": now}])
            return dict(access_token=self.sign(claims), user=self.user(db, claims),
                        refresh_token=self.sign(dict(claims, kind="refresh", exp=now+86400)),
                        token_type="bearer", expires_in=3600, expires_at=now+3600)

    @staticmethod
    def user(db, claims):
        row = db.execute("""SELECT u.email,u.raw_user_meta_data FROM auth.users u
            JOIN auth.sessions s ON s.user_id=u.id WHERE u.id=%s AND s.id=%s AND s.not_after>now()""",
                         (claims["sub"], claims["session_id"])).fetchone()
        if row:
            return dict(id=claims["sub"], email=row[0], aud="authenticated", role="authenticated",
                        user_metadata={"full_name": row[1]["name"]}, app_metadata={"provider": "google"})

    def handle(self, request):
        claims = self.decode(request.headers.get("authorization", "").removeprefix("Bearer "))
        if not claims:
            return httpx.Response(401, json={"error_code": "invalid_token"})
        with psycopg.connect(self.dsn) as db:
            if request.url.path == "/auth/v1/logout":
                db.execute("DELETE FROM auth.sessions WHERE id=%s AND user_id=%s",
                           (claims["session_id"], claims["sub"]))
                return httpx.Response(204)
            if request.url.path == "/auth/v1/user":
                user = self.user(db, claims)
                return httpx.Response(200 if user else 401, json=user)
            if request.url.path == "/rest/v1/rpc/workspace_session_access":
                db.execute("SET LOCAL ROLE authenticated")
                db.execute("SELECT set_config('request.jwt.claims',%s,true)", (json.dumps(claims),))
                return httpx.Response(200, json=db.execute("SELECT public.workspace_session_access()").fetchone()[0])
        return httpx.Response(404)

    def client(self, origin, publishable_key, token):
        if origin != REMOTE_LABEL or publishable_key != PUBLIC:
            raise RuntimeError("Unexpected auth configuration")
        return httpx.AsyncClient(base_url=origin, transport=httpx.MockTransport(self.handle),
                                 headers={"Authorization": "Bearer "+token}, trust_env=False)

    def browser(self, request: Request):
        result = self.handle(httpx.Request(request.method, str(request.url), headers=request.headers))
        return Response(result.content, status_code=result.status_code, media_type="application/json")


class SPA(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteError as exc:
            if exc.status_code != 404 or path.startswith(("api/", "auth/v1/", "assets/")):
                raise
            return await super().get_response("index.html", scope)


def install(app: FastAPI, session, auth, dist):
    session.supabase_client = auth.client

    @app.middleware("http")
    async def local_only(request, call_next):
        if request.headers.get("host") != LOCAL[7:] or request.headers.get("origin", LOCAL) != LOCAL:
            return Response(status_code=403)
        result = await call_next(request)
        result.headers["Cache-Control"] = "private, no-store"
        result.headers["Content-Security-Policy"] = "connect-src 'self'; form-action 'self'; frame-ancestors 'none'"
        return result

    app.get("/auth/v1/authorize")(auth.authorize)
    app.post("/auth/v1/token")(auth.token)
    app.get("/auth/v1/user")(auth.browser)
    app.post("/auth/v1/logout")(auth.browser)
    app.mount("/", SPA(directory=dist, html=True))


def _stage_network_guard(root, home):
    def guard(event, args):
        if event == "socket.connect" and args[1] != str(home / ".s.PGSQL.55497"):
            raise PermissionError("Stage network disabled")
        # The sole child is the production offline decoder. It accepts stdin,
        # installs its own no-network/no-children hook and has no credentials.
        if event == "subprocess.Popen":
            worker = str(root / "backend/app/services/pdf_worker.py")
            runtime = {"PYTHONPATH": os.pathsep.join(p for p in sys.path if os.path.isabs(p)),
                       "OMP_THREAD_LIMIT": "1", "OPENBLAS_NUM_THREADS": "1"}
            base = [sys.executable, "-B", worker]
            # Ordinary PDF upload now has one bounded partial-OCR flag.
            # Retain the exact command, environment and working-directory gate.
            if args in ((sys.executable, base, None, runtime),
                        (sys.executable, [*base, "--partial-ocr-v1"], None, runtime)):
                return
        if event in ("subprocess.Popen", "os.system", "os.posix_spawn", "socket.getaddrinfo"):
            raise PermissionError("Stage external commands and DNS disabled")
    return guard


def serve(dsn, root, test=False):
    home = Path.home() / ".smartcampus-closed-stage"
    key = home / "local-signing-key"
    if not key.exists():
        key.write_bytes(secrets.token_bytes(32))

    with psycopg.connect(dsn) as db:
        run_id, = db.execute("SELECT DISTINCT run_id FROM smartcampus_private.launch_participants").fetchone()
        observed, = db.execute("SELECT min(created_at) FROM auth.users").fetchone()
    (home / "objects").mkdir(exist_ok=True, mode=0o700)
    sys.addaudithook(_stage_network_guard(root, home))
    os.environ.update(SMARTCAMPUS_WORKSPACE_SERVICE="1", SMARTCAMPUS_WORKSPACE_AUTH="1",
                      SMARTCAMPUS_RELEASE_MODE="workspace", SMARTCAMPUS_DATABASE_URL=psycopg.conninfo.make_conninfo(dsn, user="sc_preview_login"),
                      SMARTCAMPUS_SUPABASE_URL=REMOTE_LABEL, SMARTCAMPUS_SUPABASE_PUBLISHABLE_KEY=PUBLIC,
                      SMARTCAMPUS_PRIVATE_ROOT=str(home / "objects"),
                      SMARTCAMPUS_METRICS_WORKSPACE_ID="33333333-3333-4333-8333-333333333333",
                      SMARTCAMPUS_METRICS_RELEASE_ID="closed-rc", SMARTCAMPUS_CAPTURE_FROM_INSTALL="1",
                      SMARTCAMPUS_METRICS_OBSERVED_FROM=observed.isoformat(),
                      SMARTCAMPUS_TEST_RUN_ID=run_id, SMARTCAMPUS_AI_MODE="extractive",
                      PYTHON_DOTENV_DISABLED="1")
    from backend.app.routes import session
    auth = Auth(dsn, key.read_bytes())
    session.supabase_client = auth.client
    from backend.app.main import app
    install(app, session, auth, root / ("frontend" if test else "frontend/dist"))
    if test:
        from check import check
        return check(app)
    uvicorn.run(app, host="127.0.0.1", port=5197, access_log=False, proxy_headers=False, loop="asyncio")
