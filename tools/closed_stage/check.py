"""Test PKCE exchange, revocation, and both SQL-backed session roles in process."""
from hashlib import sha256
from secrets import token_urlsafe
from urllib.parse import urlparse, parse_qs

from fastapi.testclient import TestClient

from emulator import LOCAL, CALLBACK, b64


def check_privileges():
    import os
    import psycopg
    with psycopg.connect(os.environ["SMARTCAMPUS_DATABASE_URL"]) as db:
        login, privileged, inherits = db.execute("""
            SELECT rolname, rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb, rolinherit
            FROM pg_roles WHERE rolname=session_user
        """).fetchone()
        assert login == "sc_preview_login" and not privileged and not inherits
        db.execute("SET LOCAL ROLE smartcampus_workspace_api")
        assert db.execute("""SELECT
            pg_has_role(session_user,'service_role','MEMBER')
            OR has_schema_privilege('auth','USAGE')
            OR (SELECT count(*) <> 2 OR bool_or(has_table_privilege(c.oid,'SELECT'))
                FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname='auth' AND c.relname IN ('users','sessions'))
            OR has_schema_privilege('storage','USAGE')
            OR has_column_privilege('public.auth_profiles','is_admin','UPDATE')
            OR has_column_privilege('smartcampus_private.launch_participants','google_email','SELECT')
            OR has_table_privilege('public.operator_acl','INSERT')
            OR has_function_privilege('public.reserve_ai(uuid,text,uuid,integer)','EXECUTE')
            OR has_schema_privilege('public','CREATE')
            OR has_schema_privilege('smartcampus_private','CREATE')
        """).fetchone() == (False,)
        assert db.execute("SELECT count(*) FROM public.auth_profiles").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM smartcampus_private.report_accounts").fetchone() == (0,)
        print("Scoped login, RLS and denied privileges verified")


def check(app):
    check_privileges()
    with TestClient(app, base_url=LOCAL) as browser:
        for account, role in [("operator", "admin"), ("student", "student"), ("studentb", "student")]:
            verifier = token_urlsafe(48)
            params = dict(provider="google", redirect_to=CALLBACK+"?sb_flow_id="+"a"*32,
                          code_challenge=b64(sha256(verifier.encode()).digest()), code_challenge_method="s256")
            assert browser.get("/auth/v1/authorize", params=params).status_code == 200
            redirect = browser.get("/auth/v1/authorize", params=dict(params, account=account), follow_redirects=False)
            code = parse_qs(urlparse(redirect.headers["location"]).query)["code"][0]
            path = "/auth/v1/token?grant_type=pkce"
            body = dict(auth_code=code, code_verifier=verifier)
            tokens = browser.post(path, json=body).json()
            token = tokens["access_token"]
            assert browser.post(path, json=body).status_code == 400
            headers = {"Authorization": "Bearer " + token}
            path = "/api/v2/session"
            result = browser.get(path, headers=headers)
            assert result.status_code == 200, result.text
            assert result.json()["data"]["role"] == role
            assert browser.get(path, headers={"Authorization": "Bearer " + token + "x"}).status_code == 401
            refresh = "/auth/v1/token?grant_type=refresh_token"
            receipt = {"refresh_token": tokens["refresh_token"]}
            rotated = browser.post(refresh, json=receipt)
            assert rotated.status_code == 200
            assert browser.post(refresh, json=receipt).status_code == 401
            assert browser.get(path, headers=headers).status_code == 401
            headers = {"Authorization": "Bearer " + rotated.json()["access_token"]}
            assert browser.get(path, headers=headers).json()["data"]["role"] == role
            assert browser.delete(path, headers=headers).status_code == 204
            assert browser.get(path, headers=headers).status_code == 401
            print(account, "PKCE, session, token rotation and revocation verified")
