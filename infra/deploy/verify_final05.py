"""Disposable synthetic FINAL-05 probe. No cloud inputs or existing databases."""
import base64
import hashlib
from io import BytesIO
import tarfile
import hmac
import http.client
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
from contextlib import ExitStack
from urllib.parse import urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
SQL = ROOT / "database/supabase/migrations"
PG = "postgres:16-bookworm@sha256:8689d381567b857f523c0ec651a5b9143b352dc8b6c96c6823c566ba54a7458a"
REST = "postgrest/postgrest:v12.2.3@sha256:729bf65c733b73f5b52777f0e4b853f22ed73aa67a22d38269d289779b0a8401"
STORE = "supabase/storage-api:v1.98.7@sha256:4d72e2a446855a8c5e9c91b5772b39a28e9f492ef032bb30f2bb9e9749efca6f"
BUCKET = "smartcampus-documents"
LIMIT, CHUNK = 10_000_000, 6 * 1024**2
ISSUER = "https://fixture.supabase.co/auth/v1"
SIGNING = secrets.token_hex(32)
A, B, A1, A2, B1 = (str(uuid4()) for _ in range(5))


def require(condition, case):
    if not condition:
        raise RuntimeError(case)


def docker(*args, data=None, env=None):
    result = subprocess.run(["docker", *args], input=data, capture_output=True,
                            timeout=100, env={**os.environ, **(env or {})})
    if result.returncode:
        raise RuntimeError(f"Docker {args[0]} failed: {result.stderr.decode()[:280]}")
    return result.stdout


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=")


def session(uid, sid):
    claims = dict(sub=uid, session_id=sid, role="authenticated", aud="authenticated",
                  iss=ISSUER, exp=int(time.time()) + 1800, is_anonymous=False,
                  amr=[dict(method="oauth")])
    body = b64(b'{"alg":"HS256","typ":"JWT"}') + b"." + b64(json.dumps(claims).encode())
    return (body + b"." + b64(hmac.digest(SIGNING.encode(), body, "sha256"))).decode()


def wait_until(test, label):
    for _ in range(100):
        try:
            if test():
                return
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(0.25)
    raise RuntimeError(label)


class Lab(ExitStack):
    """Only random local containers, private network and loopback HTTP ports."""

    def __init__(self):
        super().__init__()
        self.name = "sc05-" + secrets.token_hex(6)

    def start(self, suffix, image, settings, port=None):
        name = self.name + "-" + suffix
        opts = ["--network", self.name, "--network-alias", suffix, "--name", name]
        if port:
            opts.extend(["-p", f"127.0.0.1::{port}"])
        if suffix == "store":
            opts.extend(["-v", "/var/lib/storage"])
        for key in settings:
            opts.extend(["-e", key])
        docker("run", "-d", *opts, image, env=settings)
        self.callback(docker, "rm", "-fv", name)
        if port:
            return int(docker("port", name, str(port)).strip().split(b":")[-1])
        return name

    def sql(self, query):
        return docker("exec", "-i", self.db, "psql", "-XAtq", "-v", "ON_ERROR_STOP=1",
                      "-U", "postgres", data=query.encode()).decode().strip()

    def boot(self, dump=None):
        docker("network", "create", self.name)
        self.callback(docker, "network", "rm", self.name)
        self.db = self.start("db", PG, {"POSTGRES_HOST_AUTH_METHOD": "trust"})
        wait_until(lambda: subprocess.call(
            ["docker", "exec", self.db, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0, "Postgres unavailable")
        self.sql("""
            CREATE ROLE anon NOLOGIN;
            CREATE ROLE authenticated NOLOGIN;
            CREATE ROLE service_role NOLOGIN BYPASSRLS;
            CREATE ROLE authenticator LOGIN NOINHERIT;
            GRANT anon, authenticated TO authenticator;
        """)
        if dump is None:
            self.sql("""
                CREATE SCHEMA auth;
                CREATE TABLE auth.users(id uuid PRIMARY KEY, raw_user_meta_data jsonb,
                    email text, email_confirmed_at timestamptz, banned_until timestamptz,
                    deleted_at timestamptz);
                CREATE TABLE auth.sessions(id uuid PRIMARY KEY, user_id uuid REFERENCES auth.users,
                    not_after timestamptz);
                CREATE TABLE auth.identities(user_id uuid REFERENCES auth.users,
                    provider text, identity_data jsonb);
                CREATE FUNCTION auth.jwt() RETURNS jsonb LANGUAGE sql STABLE AS $$
                    SELECT nullif(current_setting('request.jwt.claims', true),'')::jsonb
                $$;
                CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$
                    SELECT (auth.jwt()->>'sub')::uuid
                $$;
                GRANT USAGE ON SCHEMA auth TO authenticated, anon;
            """)
        else:
            docker("exec", "-i", self.db, "pg_restore", "-U", "postgres", "--exit-on-error",
                   "-d", "postgres", data=dump)
        self.storage = self.start("store", STORE, {
            "DATABASE_URL": "postgres://postgres@db:5432/postgres",
            "AUTH_JWT_SECRET": SIGNING, "STORAGE_BACKEND": "file",
            "FILE_STORAGE_BACKEND_PATH": "/var/lib/storage", "TENANT_ID": "fixture",
            "GLOBAL_S3_BUCKET": "fixture", "REGION": "local", "LOG_LEVEL": "error",
            "FILE_SIZE_LIMIT": "52428800", "TUS_PART_SIZE": "6",
        }, 5000)
        wait_until(lambda: self.request(None, "GET", "/status")[0] == 200, "Storage unavailable")

        if dump is None:
            # Bare Postgres lacks the managed platform's base grants. RLS stays enabled.
            self.sql("""
                GRANT USAGE ON SCHEMA storage TO anon, authenticated;
                GRANT USAGE ON SCHEMA storage TO service_role;
                GRANT ALL ON ALL TABLES IN SCHEMA storage TO service_role;
                GRANT SELECT ON storage.buckets TO anon, authenticated;
                GRANT SELECT, INSERT, UPDATE, DELETE ON storage.objects TO authenticated;
                GRANT SELECT ON storage.objects TO anon;
            """)
            require(self.sql("SELECT relrowsecurity FROM pg_class WHERE oid='storage.objects'::regclass") == "t",
                    "objects RLS missing")

    def api(self):
        self.rest = self.start("api", REST, {
            "PGRST_DB_URI": "postgres://authenticator@db:5432/postgres",
            "PGRST_DB_ANON_ROLE": "anon", "PGRST_JWT_SECRET": SIGNING,
            "PGRST_LOG_LEVEL": "error",
        }, 3000)
        wait_until(lambda: self.request(None, "GET", "/", api=True)[0] == 200, "REST unavailable")

    def migrate(self, numbers):
        for number in numbers:
            path, = SQL.glob(f"{number:03}_*.sql")
            self.sql(path.read_text())
            print(path.name, hashlib.sha256(path.read_bytes()).hexdigest())

    def request(self, token, method, path, body=None, headers=None, api=False):
        conn = http.client.HTTPConnection("127.0.0.1", self.rest if api else self.storage, timeout=20)
        fields = dict(headers or {})
        if token:
            fields["Authorization"] = "Bearer " + token
        if isinstance(body, dict):
            fields["Content-Type"] = "application/json"
            body = json.dumps(body).encode()
        try:
            conn.request(method, path, body=body, headers=fields)
            resp = conn.getresponse()
            raw = resp.read()
            return resp.status, raw, resp.headers
        finally:
            conn.close()

    def rpc(self, token, name, error=None, **params):
        code, raw, _ = self.request(token, "POST", "/rpc/" + name, params, api=True)
        if error:
            require(code in (400, 403, 404) and json.loads(raw)["message"] == error,
                    f"{name}: expected {error}, got {code}")
            return
        require(code in (200, 204), f"{name}: HTTP {code}")
        return json.loads(raw) if raw else None

    def reserve(self, token, label, size):
        course = self.rpc(token, "create_owned_course", p_title=label)
        document = self.rpc(token, "create_owned_document", p_course_id=course, p_title=label)
        params = dict(p_course_id=course, p_document_id=document, p_operation_id=str(uuid4()),
                      p_filename="test.pdf", p_media_type="application/pdf")
        self.rpc(token, "create_document_upload_intent", "upload_size_limit_exceeded",
                 p_reserved_bytes=LIMIT + 1, **params)
        first = self.rpc(token, "create_document_upload_intent", p_reserved_bytes=size, **params)
        require(first == self.rpc(token, "create_document_upload_intent",
                                  p_reserved_bytes=size, **params), "reservation replay")
        return first[0]["object_key"]

    def upload(self, actor, key, data, mime="application/pdf"):
        code, raw, _ = self.request(actor, "POST", f"/object/{BUCKET}/{key}", data,
                                    {"Content-Type": mime, "x-upsert": "false"})
        return code, json.loads(raw).get("code")

    def get(self, actor, key, public=False):
        prefix = "public" if public else "authenticated"
        return self.request(actor, "GET", f"/object/{prefix}/{BUCKET}/{key}")[:2]

    def tus(self, actor, key, data):
        meta = {"bucketName": BUCKET, "objectName": key, "contentType": "application/pdf"}
        metadata = ",".join(k + " " + base64.b64encode(v.encode()).decode() for k, v in meta.items())
        headers = {"Tus-Resumable": "1.0.0"}
        code, _, info = self.request(actor, "POST", "/upload/resumable", b"", {
            **headers, "Upload-Length": str(len(data)), "Upload-Metadata": metadata,
        })
        require(code == 201, f"TUS create HTTP {code}")
        path = urlsplit(info["Location"]).path
        require(path.startswith("/upload/resumable/"), "unexpected TUS path")
        for offset in (0, CHUNK):
            if offset:
                # Reconnect with a new HTTP connection and ask the server where to resume.
                status, _, head = self.request(actor, "HEAD", path, headers=headers)
                require(status == 200 and int(head["Upload-Offset"]) == offset, f"TUS HEAD {status}")
                print("PASS TUS HEAD resume offset", offset)
            part = data[offset:offset + CHUNK]
            code, _, result = self.request(actor, "PATCH", path, part, {
                **headers, "Content-Type": "application/offset+octet-stream",
                "Upload-Offset": str(offset),
            })
            require(code == 204 and int(result["Upload-Offset"]) == offset + len(part),
                    f"TUS PATCH at {offset} HTTP {code}")


def pdf(size):
    from pypdf import PdfWriter
    stream = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=120, height=120)
    writer.write(stream)
    raw = stream.getvalue()
    require(0 < len(raw) < size - 2 and raw.count(b"%%EOF") == 1, "PDF padding")
    return raw.replace(b"%%EOF", b"%" + b" " * (size - len(raw) - 2) + b"\n%%EOF")


def seed(lab):
    for owner, name in ((A, "alpha"), (B, "beta")):
        lab.sql(f"""
            INSERT INTO auth.users(id,email,email_confirmed_at)
                VALUES ('{owner}', '{name}@example.test', now());
            INSERT INTO auth.identities VALUES ('{owner}', 'google',
                '{{"sub":"{name}","email":"{name}@example.test","email_verified":true}}');
        """)
    lab.sql(f"INSERT INTO auth.sessions VALUES ('{A1}','{A}',null),"
            f"('{A2}','{A}',null),('{B1}','{B}',null)")


def accept(lab, actor, version="privacy-v2", error=None):
    lab.rpc(actor, "accept_current_user_consent", error, p_version=version)


def deny_read(lab, actor, key, public=False):
    code, data = lab.get(actor, key, public)
    expected = "NoSuchBucket" if public else ("NoSuchKey" if actor else "InvalidRequest")
    require(code in (400, 401, 403, 404) and json.loads(data)["code"] == expected,
            f"read denial HTTP {code}")
    return code


def two_users(lab, a, b):
    for user in (a, b):
        lab.rpc(user, "create_owned_course", "verified_consent_required", p_title="Before")
        accept(lab, user, "privacy-v1", "consent_version_not_current")
        accept(lab, user)
    one, two = pdf(LIMIT), pdf(1024)
    key_a = lab.reserve(a, "Alpha", len(one))
    key_b = lab.reserve(b, "Beta", len(two))
    print("PASS consent, stale notice, reservation cap and idempotency")
    for actor, key in ((a, key_b), (b, key_a)):
        code, reason = lab.upload(actor, key, two)
        require(code in (400, 403) and reason == "AccessDenied", f"cross-owner write HTTP {code}")
        status, rows, _ = lab.request(actor, "GET", "/documents?select=id", api=True)
        require(status == 200 and len(json.loads(rows)) == 1 and
                json.loads(rows)[0]["id"] != key.split("/")[2], "document isolation")
    status, mime = lab.upload(b, key_b, two, "text/plain")
    require(status in (400, 415) and mime == "InvalidMimeType", f"wrong MIME HTTP {status}")
    status, cap = lab.upload(a, key_a, one + b" ")
    require(status in (400, 413) and cap == "EntityTooLarge", f"bucket byte cap HTTP {status}")
    print("PASS bucket denied wrong MIME and 10000001 bytes", mime, cap)
    status, _ = lab.upload(b, key_b, two)
    require(status == 200, f"ordinary upload HTTP {status}")
    print("PASS two ordinary users, own upload and mutual write denial")
    lab.tus(a, key_a, one)
    for actor, key, data, other in ((a, key_a, one, b), (b, key_b, two, a)):
        require(lab.get(actor, key) == (200, data), "owner download")
        print("PASS bytes", len(data), hashlib.sha256(data).hexdigest(),
              "other/anon/public", deny_read(lab, other, key),
              deny_read(lab, None, key), deny_read(lab, None, key, True))
    return key_a, key_b


def grant_owner(lab):
    lab.sql(f"""
        INSERT INTO smartcampus_private.workspace_owner(owner_key,google_email,issuer)
        VALUES ('{A}', 'alpha@example.test', '{ISSUER}')
    """)


def verify_owner(lab, actor, other, key_a, key_b):
    require(lab.rpc(actor, "workspace_session_access") == "active", "owner access")
    require(lab.rpc(other, "workspace_session_access") == "denied", "other owner")
    require(lab.get(actor, key_a) == (200, pdf(LIMIT)), "private bytes")
    deny_read(lab, actor, key_b)
    deny_read(lab, other, key_a)
    deny_read(lab, other, key_b)
    require(lab.sql("SELECT count(*) FROM storage.objects") == "2", "object count")


def current_contract(lab, a, b, key_a, key_b):
    lab.migrate([4, 5])
    grant_owner(lab)
    lab.sql("NOTIFY pgrst, 'reload schema'")
    wait_until(lambda: lab.request(a, "POST", "/rpc/workspace_session_access", {}, api=True)[0] == 200,
               "workspace RPC not loaded")
    verify_owner(lab, a, b, key_a, key_b)
    accept(lab, b, error="active_workspace_session_required")
    a2 = session(A, A2)
    require(lab.get(a2, key_a) == (200, pdf(LIMIT)), "second owner session")
    lab.sql("UPDATE public.consent_policy SET current_version='privacy-v3' WHERE policy_key=1")
    for actor in (a, a2):
        require(lab.rpc(actor, "current_user_has_active_consent") is False, "stale version")
        deny_read(lab, actor, key_a)
        lab.rpc(actor, "create_owned_course", "verified_consent_required", p_title="Stale")
    accept(lab, a, error="consent_version_not_current")
    accept(lab, a, "privacy-v3")
    verify_owner(lab, a2, b, key_a, key_b)
    lab.sql(f"DELETE FROM auth.sessions WHERE id='{A1}'")
    deny_read(lab, a, key_a)
    require(lab.rpc(a, "workspace_session_access") == "invalid", "old session")
    verify_owner(lab, a2, b, key_a, key_b)
    print("PASS owner only, version changed, stale denial, reacceptance, sibling session survived")


def files(lab, archive=None):
    # Preserve file-backend metadata with GNU tar. Mount only this run's anonymous volume.
    mode = "ro" if archive is None else "rw"
    return docker("run", "--rm", "-i", "--network", "none", "--volumes-from",
                  f"{lab.name}-store:{mode}", PG, "tar", "--xattrs", "-C", "/var/lib/storage",
                  *(["-cf", "-", "."] if archive is None else ["-xf", "-"]), data=archive)


def inventory(archive):
    with tarfile.open(fileobj=BytesIO(archive)) as tar:
        return {member.name: hashlib.sha256(tar.extractfile(member).read()).digest()
                for member in tar if member.isfile()}


def backup(lab):
    # All writers are quiescent. Never carry login sessions into the restored cluster.
    dump = docker("exec", lab.db, "pg_dump", "-U", "postgres", "-Fc",
                  "--exclude-table-data=auth.sessions", "postgres")
    objects = files(lab)
    require(pdf(LIMIT) in objects and pdf(1024) in objects, "incomplete object archive")
    print("PASS populated dump and separate object archive", len(dump), len(objects))
    return dump, objects


def restore(lab, dump, objects, key_a, key_b):
    lab.boot(dump)
    require(lab.sql("SELECT count(*) FROM auth.sessions") == "0", "sessions carried over")
    files(lab, objects)
    require(inventory(files(lab)) == inventory(objects), "object archive changed")
    lab.api()
    sid, other = str(uuid4()), str(uuid4())
    lab.sql(f"INSERT INTO auth.sessions VALUES ('{sid}','{A}',null),('{other}','{B}',null)")
    actor, outsider = session(A, sid), session(B, other)
    verify_owner(lab, actor, outsider, key_a, key_b)
    require(lab.sql("SELECT count(*) FROM public.upload_intents") == "2", "intent count")
    require(lab.sql("SELECT current_version FROM public.consent_policy") == "privacy-v3", "policy")
    # Rehearse a fail-closed rollback on the disposable target only.
    lab.sql("DELETE FROM smartcampus_private.workspace_owner")
    deny_read(lab, actor, key_a)
    require(lab.rpc(actor, "workspace_session_access") == "denied", "hold")
    grant_owner(lab)
    verify_owner(lab, actor, outsider, key_a, key_b)
    print("PASS fresh restore, fresh sessions, owner hold, reopen and data preservation")


def hosted_order(lab):
    # Apply the missing upload migration last, only to a fresh synthetic schema.
    lab.boot()
    lab.migrate([1, 2, 4, 5])
    lab.sql("ALTER TABLE public.consent_policy ENABLE ROW LEVEL SECURITY")
    seed(lab)
    grant_owner(lab)
    lab.migrate([3])
    require(lab.sql(f"SELECT NOT public AND file_size_limit={LIMIT} FROM storage.buckets "
                    f"WHERE id='{BUCKET}'") == "t", "private bucket configuration")
    lab.api()
    a, sibling, b = session(A, A1), session(A, A2), session(B, B1)
    require(lab.rpc(a, "workspace_session_access") == "active", "Auth before consent")
    require(lab.rpc(a, "current_user_has_active_consent") is False, "implicit consent")
    lab.rpc(a, "create_owned_course", "verified_consent_required", p_title="Before")
    accept(lab, b, error="active_workspace_session_required")
    accept(lab, a)
    key = lab.reserve(a, "Owner", LIMIT)
    content = pdf(LIMIT)
    lab.tus(a, key, content)
    require(lab.get(sibling, key) == (200, content), "second session read")
    deny_read(lab, b, key)
    lab.sql("UPDATE public.consent_policy SET current_version='privacy-v3' WHERE policy_key=1")
    deny_read(lab, sibling, key)
    accept(lab, sibling, "privacy-v3")
    require(lab.get(a, key) == (200, content), "version reacceptance")
    print("PASS hosted-order candidate, two owner sessions, TUS resume and consent")


if __name__ == "__main__":
    endpoint = docker(
        "context", "inspect", "--format", "{{.Endpoints.docker.Host}}").decode().strip()
    require(endpoint.startswith("unix://") and os.environ.get("DOCKER_HOST", "unix://").startswith("unix://"),
            "local Docker socket required")
    with Lab() as candidate:
        hosted_order(candidate)
    with Lab() as source:
        source.boot()
        source.migrate([1, 2, 3])
        source.api()
        seed(source)
        alpha, beta = session(A, A1), session(B, B1)
        keys = two_users(source, alpha, beta)
        current_contract(source, alpha, beta, *keys)
        snapshot = backup(source)
    with Lab() as target:
        restore(target, *snapshot, *keys)
    print("PASS disposable environments removed")
