"""Local scheduler/worker envelope contract. No HTTP client or remote resources."""
import hashlib
import hmac
from pathlib import Path
from uuid import uuid4

from backend.tests.test_text_uploads import lab  # noqa: F401


PREVIEW = "abcdefghijklmnopqrst"
PRODUCTION = "uvwxyzabcdefghijklmn"
# Public synthetic fixture; not a deployable signing key.
SECRET_HEX = "42" * 32


# Only modules that require provider-created objects are stubbed. HMAC,
# grants, pinning, SQL transactions and nonce/time logic are real Postgres.
PROVIDER_FIXTURES = """
CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA extensions;
CREATE SCHEMA net;
CREATE SCHEMA vault;
CREATE SCHEMA cron;
CREATE TABLE vault.decrypted_secrets(name text, decrypted_secret text);
CREATE TABLE net._http_response(id bigint PRIMARY KEY,status_code integer,timed_out boolean);
CREATE TABLE net.test_requests (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, url text, body jsonb,
  headers jsonb, timeout_milliseconds integer
);
CREATE FUNCTION net.http_post(url text,body jsonb DEFAULT '{}',params jsonb DEFAULT '{}',
  headers jsonb DEFAULT '{}',timeout_milliseconds integer DEFAULT 1000) RETURNS bigint
LANGUAGE sql AS $$
  INSERT INTO net.test_requests (url,body,headers,timeout_milliseconds)
  VALUES ($1,$2,$4,$5) RETURNING id
$$;
CREATE FUNCTION cron.schedule(text,text,text) RETURNS bigint LANGUAGE sql AS $$SELECT 1::bigint$$;
"""

CLAIM = "SELECT public.claim_account_cleanup_edge_tick(%s,%s,%s)"
DISPATCH = "SELECT smartcampus_private.dispatch_account_cleanup_edge_tick()"


def test_preview_account_cleanup_cron_contract(lab):
    db, _, _ = lab
    assert db.info.host.startswith("/tmp/") and db.info.user == "postgres"
    operations = Path(__file__).resolve().parents[2] / "database" / "supabase" / "operations"
    db.execute(PROVIDER_FIXTURES)
    db.execute((operations / "account_cleanup_worker.sql").read_text())
    ddl = (operations / "account_cleanup_cron.sql").read_text()
    db.execute(ddl)
    db.execute(ddl)

    def result(sql, params=()):
        return db.execute(sql, params).fetchone()[0]

    def claim(ref, nonce, issued):
        with db.transaction():
            db.execute("SET LOCAL ROLE service_role")
            return result(CLAIM, (ref, nonce, issued))

    def now():
        return result("SELECT floor(extract(epoch FROM clock_timestamp()))::bigint")

    assert result(DISPATCH) is None
    assert not claim(PREVIEW, uuid4(), now())
    assert result("SELECT count(*) FROM net.test_requests") == 0
    for role in ("anon", "authenticated", "smartcampus_workspace_api"):
        for sig in (
            "public.claim_account_cleanup_edge_tick(text,uuid,bigint)",
            "smartcampus_private.dispatch_account_cleanup_edge_tick()",
        ):
            assert not result("SELECT has_function_privilege(%s,%s,'EXECUTE')", (role, sig))
    assert not result(
        "SELECT has_function_privilege('service_role', "
        "'smartcampus_private.dispatch_account_cleanup_edge_tick()','EXECUTE')"
    )

    db.execute(
        "UPDATE smartcampus_private.account_cleanup_cron_control "
        "SET dispatch_enabled=true, preview_ref=%s, production_ref=%s",
        (PREVIEW, PRODUCTION),
    )
    assert result(DISPATCH) is None  # Pinning alone does not arm policy or heartbeat.
    assert not claim(PREVIEW, uuid4(), now())
    db.execute(
        "UPDATE smartcampus_private.account_cleanup_control "
        "SET policy_revision='account-erasure-v1' WHERE singleton"
    )
    db.execute("INSERT INTO vault.decrypted_secrets VALUES (%s,%s)",
               ("smartcampus_account_cleanup_tick_secret_hex", SECRET_HEX))

    request_id = result(DISPATCH)
    url, body, headers, timeout = db.execute(
        "SELECT url,body,headers,timeout_milliseconds FROM net.test_requests WHERE id=%s",
        (request_id,),
    ).fetchone()
    assert url == f"https://{PREVIEW}.supabase.co/functions/v1/account-cleanup-tick"
    assert body == {} and timeout == 50000
    assert set(headers) == {"Content-Type", "X-SC-Tick-Timestamp", "X-SC-Tick-Nonce", "X-SC-Tick-Signature"}
    timestamp = headers["X-SC-Tick-Timestamp"]
    nonce = headers["X-SC-Tick-Nonce"]
    signed = f"account-cleanup-tick-v1\nPOST\n{PREVIEW}\n{timestamp}\n{nonce}"
    assert hmac.compare_digest(headers["X-SC-Tick-Signature"], hmac.new(
        bytes.fromhex(SECRET_HEX), signed.encode(), hashlib.sha256,
    ).hexdigest())
    assert result(DISPATCH) is None  # Await the prior async result.

    assert not claim(PRODUCTION, nonce, int(timestamp))
    assert not claim(PREVIEW, uuid4(), now() - 120)
    assert not claim(PREVIEW, uuid4(), now() + 60)
    assert claim(PREVIEW, nonce, int(timestamp))
    assert not claim(PREVIEW, uuid4(), now())  # Tick interval serializes work.
    db.execute("UPDATE smartcampus_private.account_cleanup_cron_control SET last_claim_at=now()-interval '50s'")
    assert not claim(PREVIEW, nonce, int(timestamp))  # Valid signature can be consumed once.

    db.execute("INSERT INTO net._http_response VALUES (%s,200,false)", (request_id,))
    assert result(DISPATCH) is None
    health = db.execute(
        "SELECT last_http_status,admission_mode,worker_ready,pending_count,active_lease_count "
        "FROM smartcampus_private.account_cleanup_cron_health"
    ).fetchone()
    assert health == (200, "closed", False, 0, 0)  # HTTP success alone cannot declare readiness.
    db.execute("UPDATE smartcampus_private.account_cleanup_cron_control SET dispatch_enabled=false")
    assert not claim(PREVIEW, uuid4(), now())
    assert result(DISPATCH) is None
    assert result("SELECT count(*) FROM net.test_requests") == 1
