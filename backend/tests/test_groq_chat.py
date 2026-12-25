"""Offline provider transport against the disposable local chat database."""
from hashlib import sha256
import json
import logging
from pathlib import Path
import time
from types import SimpleNamespace
from uuid import uuid4

import httpx
import openai
import pytest
from fastapi import HTTPException

from backend.app.routes.session import verified_claims
from backend.app.routes.v2 import pg_chat
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401


def test_no_implicit_provider(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    for mode in ("", "groq", "extractive"):
        monkeypatch.setenv("SMARTCAMPUS_AI_MODE", mode)
        with pytest.raises(HTTPException) as error:
            pg_chat.select_answer(pg_chat.Question(question="Quiz?"), [{"chunk_id":"1","quote":"Quiz."}], "", None)
        assert error.value.status_code == 503


def _mock_http_client(monkeypatch, transport):
    clients = []

    def create(**options):
        # Inject only an offline transport. The production builder still
        # supplies every redirect/trust/timeout policy option.
        options.pop("transport").close()
        client = httpx.Client(transport=httpx.MockTransport(transport), **options)
        clients.append(client)
        return client

    monkeypatch.setattr(pg_chat, "HttpClient", create)
    return clients


@pytest.mark.parametrize(("failure", "detail"), [
    (302, "provider_unavailable"),
    (307, "provider_unavailable"),
    (503, "provider_unavailable"),
    ("read_timeout", "provider_timeout"),
])
def test_groq_transport_never_redispatches_or_forwards_prompt(monkeypatch, failure, detail):
    monkeypatch.setenv("HTTPS_PROXY", "https://ambient-proxy.invalid")
    monkeypatch.setenv("SSL_CERT_FILE", "/not-a-valid-ca-fixture.pem")
    events = []
    calls = []

    def transport(request):
        calls.append(request)
        events.append("wire")
        # Only the approved authority may receive the synthetic body, even
        # with a method-preserving redirect or a retryable upstream error.
        assert request.url == "https://api.groq.com/openai/v1/chat/completions"
        assert request.method == "POST"
        timeouts = request.extensions["timeout"]
        assert timeouts["read"] == 8
        assert all(0 < timeouts[k] <= 5 for k in ("connect","write","pool"))
        message = json.loads(json.loads(request.content)["messages"][1]["content"])
        assert message["passages"] == [{"chunk_id": "source_1", "quote": "Quiz due Monday."}]
        assert json.loads(request.content)["service_tier"] == "on_demand"
        if failure == "read_timeout":
            raise httpx.ReadTimeout("synthetic")
        return httpx.Response(failure, headers={
            "location": "https://redirected.invalid/receive",
            "retry-after": "0",
        }, json={"error": {"message": "synthetic"}})

    clients = _mock_http_client(monkeypatch, transport)
    with pytest.raises(HTTPException) as caught:
        pg_chat.select_answer(pg_chat.Question(question="When is the quiz?"),
                              [{"chunk_id": "synthetic", "quote": "Quiz due Monday."}],
                              "synthetic-key", lambda: events.append("marked"))
    assert caught.value.status_code == 503 and caught.value.detail == detail
    assert events == ["marked", "wire"] and len(calls) == 1
    client, = clients
    assert not client.follow_redirects and not client.trust_env and client.is_closed


def test_groq_transport_closes_when_selector_construction_fails(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("initialization failure must not send a request")

    def failed_selector(*args,**options):
        raise RuntimeError("synthetic selector initialization error")

    clients = _mock_http_client(monkeypatch, unexpected)
    monkeypatch.setattr(pg_chat, "groq_selector", failed_selector)
    with pytest.raises(RuntimeError, match="synthetic selector initialization error"):
        pg_chat.select_answer(pg_chat.Question(question="When is the quiz?"),
                              [{"chunk_id": "synthetic", "quote": "Quiz due Monday."}],
                              "synthetic-key", unexpected)
    client, = clients
    assert client.is_closed


def _seed_chat(monkeypatch, dsn):
    import psycopg
    monkeypatch.setenv("SMARTCAMPUS_DATABASE_URL", dsn)
    monkeypatch.setenv("SMARTCAMPUS_AI_MODE", "groq")
    monkeypatch.setenv("GROQ_API_KEY", KEY)
    monkeypatch.delenv("SMARTCAMPUS_METRICS_RELEASE_ID", raising=False)
    session, course, document, chunk, thread = [uuid4() for _ in range(5)]
    with psycopg.connect(dsn) as db:
        actor = str(db.execute("SELECT owner_key FROM auth_profiles WHERE NOT is_admin LIMIT 1").fetchone()[0])
        db.execute("INSERT INTO auth.sessions VALUES (%s,%s,now()+interval '1 hour')", (session, actor))
        db.execute("""UPDATE auth_profiles SET verified_consent=true,consent_accepted_at=now(),
            consent_version=(SELECT current_version FROM consent_policy) WHERE owner_key=%s""", (actor,))
        db.execute("INSERT INTO courses(id,owner_key,title) VALUES (%s,%s,'Math')", (course, actor))
        db.execute("INSERT INTO threads(id,owner_key,course_id,title) VALUES (%s,%s,%s,'Chat')", (thread, actor, course))
        db.execute("""INSERT INTO documents(id,owner_key,course_id,title,ingestion_status)
            VALUES (%s,%s,%s,'Outline','ready')""", (document, actor, course))
        db.execute("""INSERT INTO document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt)
            VALUES (%s,%s,%s,0,'p1','Quiz due Monday. Week 3')""", (chunk, actor, document))

    request = SimpleNamespace(method="POST", url=SimpleNamespace(path=f"/threads/{thread}/messages"),
                              state=SimpleNamespace(request_id="test"))
    question = pg_chat.Question(question="When is the quiz?")
    token = verified_claims.set(dict(sub=actor, session_id=str(session), exp=int(time.time())+600,
        role="authenticated", aud="authenticated", iss="https://staging.supabase.co/auth/v1",
        is_anonymous=False, amr=[{"method":"oauth"}]))
    return request, question, actor, thread, chunk, document, course, token



KEY = "gsk_FAKE_NOT_A_REAL_STUDENT_KEY"
DEPL = "dpl_SYNTHETICprodA"
GIT = "f" * 40
PROD = "fictionalprodrefabcd"
PREVIEW = "fictionalprevrefabcd"
TAG = "fixture_account"


def _fictional_pin():
    return pg_chat.ReleaseSequencePin(DEPL,11,12,int(time.time())+300)


def _production_config(monkeypatch, dsn=None):
    from backend.app.data import workspace_pg
    for name, value in dict(VERCEL="1", VERCEL_ENV="production", VERCEL_TARGET_ENV="production",
                            VERCEL_DEPLOYMENT_ID=DEPL, VERCEL_GIT_COMMIT_SHA=GIT,
                            SMARTCAMPUS_RELEASE_MODE="workspace", SMARTCAMPUS_WORKSPACE_SERVICE="1",
                            SMARTCAMPUS_WORKSPACE_AUTH="1", SMARTCAMPUS_AI_MODE="groq", SMARTCAMPUS_GROQ_PRODUCTION_KEY=KEY,
                            SMARTCAMPUS_ORDINARY_GROQ_FREE_GATE="prod-shared-personal-v1",
                            SMARTCAMPUS_ORDINARY_GROQ_ACCOUNT_TAG=TAG,
                            SMARTCAMPUS_PRODUCTION_SUPABASE_REF=PROD,
                            SMARTCAMPUS_PREVIEW_SUPABASE_REF=PREVIEW,
                            SMARTCAMPUS_SUPABASE_URL=f"https://{PROD}.supabase.co",
                            SMARTCAMPUS_METRICS_RELEASE_ID="closed-rc",
                            SMARTCAMPUS_METRICS_WORKSPACE_ID="33333333-3333-4333-8333-333333333333",
                            SMARTCAMPUS_GROQ_RATE_LIMIT_OBSERVATIONS="1").items():
        monkeypatch.setenv(name, value)
    if dsn:
        from psycopg.conninfo import conninfo_to_dict
        fields = conninfo_to_dict(dsn)
        assert fields["host"].startswith("/private/tmp/sc-chat.") or fields["host"].startswith("/tmp/sc-chat.")
        assert pg_chat._ordinary_groq_writer().secret == KEY
        # Exercise the exact production tenant/TLS validation without a
        # network connection; substitute only the dedicated PG Unix socket.
        assert workspace_pg.hosted_tls(f"host=local.pooler.supabase.com user=fixture.{PROD}")["sslmode"] == "verify-full"
        def local_only(candidate):
            assert candidate == dsn
            return {}
        monkeypatch.setattr(workspace_pg, "hosted_tls", local_only)
        # The exact signed resolver is independently audited with existing
        # fixtures; this isolated cluster has no signed deployed capsules.
        monkeypatch.setattr(pg_chat,"_ordinary_release_pin",lambda actor,writer:_fictional_pin())
        monkeypatch.setattr(pg_chat,"_ordinary_release_still_live",lambda actor,operation,writer,pin,approved:True)
        monkeypatch.setattr(pg_chat,"_ordinary_payload_is_eligible",lambda db,writer,pin,approved:True)
        from backend.app.services.ordinary_groq_authority import OrdinaryGroqGrant
        # Historical synthetic native/transport contract only: emulate its
        # one legacy question without reopening the R3 production grammar.
        monkeypatch.setattr(pg_chat.recovery,"exact_question",lambda body: body.question=="When is the quiz?" and not getattr(body,"local_only",False))
        monkeypatch.setattr(pg_chat,"_ordinary_recipient_grant",lambda actor,writer:OrdinaryGroqGrant(
            writer.deployment_id,18,int(time.time())+300,pg_chat.GROQ_NOTICE,pg_chat.GROQ_NOTICE_SHA256,
            "synthetic_nonpersonal","1"*64,"2"*64,"a"*64,writer.tag,writer.key_digest))
        monkeypatch.setattr(pg_chat,"_find_recipient_epoch",lambda *args:uuid4())
        monkeypatch.setattr(pg_chat,"_bind_recipient_receipt",lambda *args:None)
        monkeypatch.setattr(pg_chat,"_recipient_live",lambda *args:True)
        monkeypatch.setattr(pg_chat,"lock_release_pin",lambda *args:None)

        def previous_settle(db,op,tokens,outcome):
            if db.execute("SELECT public.current_user_has_active_consent() AS ok").fetchone()["ok"] is not True:
                raise HTTPException(403,"consent_required")
            return pg_chat.settle(db,op,tokens,outcome)
        monkeypatch.setattr(pg_chat,"_settle_recipient_only",previous_settle)


def _install_canonical_contract_double(db):
    # Disposable native PG only: exercise the exact connection/transaction
    # seam. Sol Quota owns verification and installation of actual wrappers.
    host=db.info.host
    assert host.startswith("/private/tmp/sc-chat.") or host.startswith("/tmp/sc-chat.")
    db.execute("""
        CREATE TABLE IF NOT EXISTS smartcampus_private.test_groq_personal_mark(
            op uuid PRIMARY KEY, actor uuid NOT NULL, state text NOT NULL DEFAULT 'marked');
        CREATE TABLE IF NOT EXISTS smartcampus_private.test_groq_personal_settings(
            singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
            deny text, lease_ms integer NOT NULL DEFAULT 5000, fail_settle boolean NOT NULL DEFAULT false);
        INSERT INTO smartcampus_private.test_groq_personal_settings DEFAULT VALUES ON CONFLICT DO NOTHING;
        CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_begin_with_personal(p_operation uuid)
        RETURNS TABLE(result text,launch_not_after timestamptz)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $fn$
        DECLARE s record;
        BEGIN
          IF smartcampus_private.begin_ai_send(p_operation) IS DISTINCT FROM true THEN
            RETURN QUERY SELECT 'operation_conflict'::text,NULL::timestamptz;
            RETURN;
          END IF;
          IF current_setting('smartcampus.personal_issue_seq',true) IS DISTINCT FROM '11'
            OR current_setting('smartcampus.personal_revoke_seq',true) IS DISTINCT FROM '12'
            OR coalesce(current_setting('smartcampus.personal_expires_epoch',true),'') !~ '^[0-9]{10}$'
            OR to_timestamp(current_setting('smartcampus.personal_expires_epoch',true)::bigint)<=clock_timestamp()
          THEN RETURN QUERY SELECT 'provider_unavailable'::text,NULL::timestamptz; RETURN; END IF;
          SELECT * INTO s FROM smartcampus_private.test_groq_personal_settings;
          IF s.deny IS NOT NULL THEN
            RETURN QUERY SELECT s.deny,NULL::timestamptz;
            RETURN;
          END IF;
          INSERT INTO smartcampus_private.test_groq_personal_mark(op,actor) VALUES(p_operation,auth.uid());
          RETURN QUERY SELECT 'newly_marked'::text,
            clock_timestamp()+s.lease_ms*interval '1 millisecond';
        END $fn$;
        CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_settle_with_personal(p_operation uuid,p_state text)
        RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $fn$
        BEGIN
          IF (SELECT s.fail_settle FROM smartcampus_private.test_groq_personal_settings s) THEN
            RETURN 'resource_missing';
          END IF;
          IF p_state NOT IN ('terminal','uncertain') THEN RETURN 'invalid_settlement'; END IF;
          UPDATE smartcampus_private.test_groq_personal_mark SET state=p_state
          WHERE op=p_operation AND actor=auth.uid() AND state='marked';
          RETURN CASE WHEN FOUND THEN 'settled' ELSE 'operation_conflict' END;
        END $fn$;
        CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_check_personal_launch(p_operation uuid)
        RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path='' AS $fn$
          select exists(select from smartcampus_private.test_groq_personal_mark m
              where m.op=p_operation and m.actor=auth.uid() and m.state='marked')
        $fn$;
        REVOKE ALL ON FUNCTION smartcampus_private.ordinary_begin_with_personal(uuid),
            smartcampus_private.ordinary_settle_with_personal(uuid,text),
            smartcampus_private.ordinary_check_personal_launch(uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION smartcampus_private.ordinary_begin_with_personal(uuid),
            smartcampus_private.ordinary_settle_with_personal(uuid,text),
            smartcampus_private.ordinary_check_personal_launch(uuid) TO smartcampus_workspace_api;
        """,prepare=False)


def _arm(db):
    _install_canonical_contract_double(db)
    db.execute("""UPDATE smartcampus_private.ordinary_groq_policy SET enforced=true,
        free_no_paid_verified=true,ordinary_privacy_verified=true,account_tag=%s,
        production_deployment_id=%s,production_git_sha=%s,production_ref=%s,production_key_sha256=%s,
        evidence_sha256=repeat('a',64), verified_at=clock_timestamp()-interval '10 seconds',
        valid_until=clock_timestamp()+interval '1 hour',
        verified_rpd=100,verified_rpm=10,verified_tpd=200000,verified_tpm=8000,
        external_rpd_bound=1,external_rpm_bound=1,external_tpd_bound=1500,external_tpm_bound=1500""",
        (TAG, DEPL, GIT, PROD, sha256(KEY.encode()).hexdigest()))


def _wire(request, dsn, actor, chunk, document, *, model="openai/gpt-oss-20b",
          raw_selection='{"chunk_id":"source_1"}'):
    import psycopg
    assert request.url == "https://api.groq.com/openai/v1/chat/completions"
    payload = json.loads(request.content)
    assert payload["service_tier"] == "on_demand"
    assert payload["model"] == "openai/gpt-oss-20b"
    assert payload["max_completion_tokens"] == 300
    assert str(document) not in str(payload) and str(chunk) not in str(payload) and str(actor) not in str(payload)
    assert json.loads(payload["messages"][1]["content"])["passages"] == [
        {"chunk_id":"source_1","quote":"Quiz due Monday."}]
    with psycopg.connect(dsn) as observer:
        assert observer.execute("SELECT reserved_tokens FROM ai_usage_ledger WHERE state='sending'").fetchall() == [(1500,)]
    return httpx.Response(200, json={"id":"fixture","object":"chat.completion","created":0,
        "model":model,"usage":{"total_tokens":91,"prompt_tokens":80,"completion_tokens":11},
        "choices":[{"index":0,"finish_reason":"stop","message":{
            "role":"assistant","content":raw_selection}}]})


def _summary(db):
    report = (Path(__file__).resolve().parents[2] / "database/supabase/operations/"
              "ordinary_groq_metrics_readonly.sql").read_text()
    with db.transaction():
        db.execute("SET TRANSACTION READ ONLY")
        cursor=db.execute(report)
        return dict(zip((column.name for column in cursor.description),cursor.fetchone(),strict=True))


def _clear_minute(db):
    db.execute("DELETE FROM smartcampus_private.chat_window")


@pytest.mark.parametrize("change", [
    {"VERCEL":"0"}, {"VERCEL_ENV":"preview"}, {"VERCEL_TARGET_ENV":"preview"},
    {"SMARTCAMPUS_ORDINARY_GROQ_FREE_GATE":""}, {"SMARTCAMPUS_ORDINARY_GROQ_FREE_GATE":"prod-single-writer-v1"},
    {"VERCEL_DEPLOYMENT_ID":"unknown"},
    {"SMARTCAMPUS_PRODUCTION_SUPABASE_REF":PREVIEW},
])
def test_nonproduction_or_unpinned_config_never_reads_key(monkeypatch, change):
    _production_config(monkeypatch)
    for name, value in change.items():
        monkeypatch.setenv(name,value)
    read = pg_chat.os.getenv
    def no_key(name, *args):
        assert name not in ("GROQ_API_KEY","SMARTCAMPUS_GROQ_PRODUCTION_KEY")
        return read(name,*args)
    monkeypatch.setattr(pg_chat.os,"getenv",no_key)
    assert pg_chat._ordinary_groq_writer() is None


def test_production_writer_never_falls_back_to_legacy_key(monkeypatch):
    _production_config(monkeypatch)
    monkeypatch.delenv("SMARTCAMPUS_GROQ_PRODUCTION_KEY")
    monkeypatch.setenv("GROQ_API_KEY",KEY)
    assert pg_chat._ordinary_groq_writer() is None
    monkeypatch.setenv("SMARTCAMPUS_GROQ_PRODUCTION_KEY",KEY)
    monkeypatch.setenv("GROQ_API_KEY","gsk_WRONG_LEGACY_IGNORED")
    assert pg_chat._ordinary_groq_writer().secret==KEY


def test_native_dormant_single_writer_and_15th_16th(monkeypatch, synthetic_chat_cluster):
    import psycopg

    dsn = synthetic_chat_cluster
    request, question, actor, thread, chunk, document, _, token = _seed_chat(monkeypatch, dsn)
    _production_config(monkeypatch, dsn)
    calls = []
    def transport(req):
        calls.append(req)
        return _wire(req, dsn, actor, chunk, document)
    _mock_http_client(monkeypatch, transport)

    def turn(key=None):
        key = key or uuid4()
        answer = pg_chat.send(request, thread, question, key, actor)["data"]
        assert answer["citations"][0]["quote"] == "Quiz due Monday."
        assert answer["citations"][0]["chunk_id"] == str(chunk)
        assert pg_chat.send(request, thread, question, key, actor)["data"] == answer

    try:
        with psycopg.connect(dsn,autocommit=True) as db:
            turn()
            assert not calls and _summary(db)["proof"] == "off"
            _arm(db)
            observed=_summary(db)
            assert (observed["proof"],observed["circuit"],observed["global_cap"],observed["registered_cap"]) == (
                "current","clear",89,89)
            assert (observed["rolling_requests_left_24h"],observed["rolling_requests_left_60s"],
                    observed["rolling_tokens_left_24h"],observed["rolling_tokens_left_60s"]) == (89,3,163500,4500)
            for name, val in (
                ("VERCEL_DEPLOYMENT_ID","dpl_wrongSYNTHETIC"),
                ("VERCEL_GIT_COMMIT_SHA","e"*40),
                ("SMARTCAMPUS_ORDINARY_GROQ_ACCOUNT_TAG","wrong_fixture_account"),
                ("SMARTCAMPUS_GROQ_PRODUCTION_KEY","gsk_DIFFERENT_FAKE_NOT_A_REAL_KEY"),
                ("VERCEL_ENV","preview"),
            ):
                with monkeypatch.context() as changed:
                    changed.setenv(name,val)
                    _clear_minute(db)
                    turn()
                    assert not calls
            for sql in (
                "external_rpm_bound=4", "external_tpm_bound=5000",
                "external_tpd_bound=164000", "external_rpd_bound=90",
                "external_rpd_bound=NULL", "ordinary_privacy_verified=false", "free_no_paid_verified=false",
                "verified_at=now()-interval '2 hours',valid_until=now()-interval '1 hour'",
            ):
                _clear_minute(db)
                db.execute("UPDATE smartcampus_private.ordinary_groq_policy SET " + sql)
                turn()
                assert not calls
                _arm(db)
            assert db.execute("SELECT count(*) FROM ai_usage_ledger").fetchone() == (0,)
            db.execute("""
                INSERT INTO ai_usage_ledger(operation_id,actor_class,subject_key,almaty_day,
                    reserved_tokens,state,send_started_at,charged_tokens,outcome_code,dispatch_almaty_day)
                SELECT gen_random_uuid(),'registered',%s,(now() at time zone 'Asia/Almaty')::date,
                  1500,'settled',now()-interval '5 minutes',91,'groq',(now() at time zone 'Asia/Almaty')::date
                FROM generate_series(1,14)
                """,(actor,))
            _clear_minute(db)
            turn()
            assert len(calls) == 1
            assert db.execute("SELECT count(*),sum(charged_tokens) FROM ai_usage_ledger").fetchone() == (15,1365)
            assert db.execute("SELECT state FROM smartcampus_private.test_groq_personal_mark").fetchall()==[("terminal",)]
            used=pg_chat.chat_usage(request,actor)["data"]
            assert (used["used"],used["daily_limit"]) == (15,15)
            assert used["resets_at"].timestamp() % 86400 == 19 * 3600
            turn()
            assert len(calls) == 1
            # Revoking proof does not alter current history or counts.
            db.execute("UPDATE smartcampus_private.ordinary_groq_policy SET free_no_paid_verified=false")
            snapshot=_summary(db)
            assert snapshot["proof"] == "unverified" and snapshot["rolling_requests_left_24h"] is None
            turn()
            assert len(calls) == 1
    finally:
        verified_claims.reset(token)


@pytest.mark.parametrize("failure",["429","timeout","wrong_model","consent_revoked","unknown_alias","duplicate_alias",
                                    "slow_commit","sdk_debug_after_mark"])
def test_native_uncertain_or_upstream_429_freezes_without_retry(monkeypatch, synthetic_chat_cluster, failure, caplog):
    import psycopg

    dsn=synthetic_chat_cluster
    request, question, actor, thread, chunk, document, _, token = _seed_chat(monkeypatch,dsn)
    _production_config(monkeypatch,dsn)
    calls=[]
    headers={"x-ratelimit-limit-requests":"100","x-ratelimit-remaining-requests":"99",
             "x-ratelimit-limit-tokens":"8000","x-ratelimit-remaining-tokens":"7733"}
    expected={"429":"provider_rate_limit","timeout":"provider_timeout",
              "wrong_model":"provider_invalid_response","consent_revoked":"consent_required",
              "unknown_alias":"provider_invalid_response","duplicate_alias":"provider_invalid_response",
              "slow_commit":"provider_dispatch_expired","sdk_debug_after_mark":"provider_unavailable"}[failure]
    known_failure=failure in {"unknown_alias","duplicate_alias"}
    if failure=="slow_commit":
        fake_time=[200.0]
        real_admit=pg_chat.admit
        already_marked=[False]
        real_commit=psycopg.Connection.commit
        def late(*args):
            expiry=real_admit(*args)
            already_marked[0]=True
            return expiry
        def slow_ack(db):
            real_commit(db)
            if already_marked[0]:
                fake_time[0]+=6
                already_marked[0]=False
        monkeypatch.setattr(pg_chat,"monotonic",lambda:fake_time[0])
        monkeypatch.setattr(pg_chat,"admit",late)
        monkeypatch.setattr(psycopg.Connection,"commit",slow_ack)
    if failure=="sdk_debug_after_mark":
        real_admit=pg_chat.admit
        def late_logging(*args):
            expiry=real_admit(*args)
            caplog.set_level(logging.DEBUG,logger="openai._base_client")
            return expiry
        monkeypatch.setattr(pg_chat,"admit",late_logging)
    def transport(req):
        calls.append(req)
        selection={"unknown_alias":'{"chunk_id":"source_99"}',
                   "duplicate_alias":'{"chunk_id":"source_1","chunk_id":"source_1"}'}.get(
                       failure,'{"chunk_id":"source_1"}')
        reply=_wire(req,dsn,actor,chunk,document,
                    model="different-synthetic-model" if failure=="wrong_model" else "openai/gpt-oss-20b",
                    raw_selection=selection)
        if failure=="429":
            return httpx.Response(429,headers=headers,json={"error":{"message":"never-log-this"}})
        if failure=="timeout":
            raise httpx.ReadTimeout("never-log-this")
        if failure=="consent_revoked":
            with psycopg.connect(dsn,autocommit=True) as db:
                db.execute("""UPDATE public.auth_profiles SET verified_consent=false,
                    consent_accepted_at=NULL,consent_version=NULL WHERE owner_key=%s""",(actor,))
        return reply
    _mock_http_client(monkeypatch,transport)
    try:
        with psycopg.connect(dsn,autocommit=True) as db:
            _arm(db)
            ident=uuid4()
            with pytest.raises(HTTPException,match=expected):
                pg_chat.send(request,thread,question,ident,actor)
            if failure=="consent_revoked":
                # Before any renewal there is no new outgoing call, even with fresh key/budget.
                with pytest.raises(HTTPException,match="consent_required"):
                    pg_chat.send(request,thread,question,uuid4(),actor)
                db.execute("""UPDATE public.auth_profiles SET verified_consent=true,consent_accepted_at=now(),
                    consent_version=(SELECT current_version FROM public.consent_policy) WHERE owner_key=%s""",(actor,))
                assert db.execute("SELECT state,charged_tokens FROM ai_usage_ledger").fetchall() == [("sending",0)]
            else:
                with pytest.raises(HTTPException,match=expected):
                    pg_chat.send(request,thread,question,ident,actor)
                expected_meter=[("settled",91)] if known_failure else [("uncertain",1500)]
                assert db.execute("SELECT state,charged_tokens FROM ai_usage_ledger").fetchall() == expected_meter
            if failure=="429":
                assert db.execute("SELECT outcome_code FROM ai_usage_ledger").fetchone() == ("provider_rate_limit",)
                assert "rpd_remaining=99 tpm_limit=8000 tpm_remaining=7733" in caplog.text
            if failure=="slow_commit":
                assert db.execute("SELECT outcome_code FROM ai_usage_ledger").fetchone() == ("provider_dispatch_expired",)
            if known_failure:
                assert db.execute("SELECT outcome_code FROM ai_usage_ledger").fetchone() == ("provider_protocol_rejected",)
            assert db.execute("SELECT count(*) FROM messages").fetchone() == (0,)
            canonical=[("marked",)] if failure=="consent_revoked" else [("terminal" if known_failure else "uncertain",)]
            assert db.execute("SELECT state FROM smartcampus_private.test_groq_personal_mark").fetchall()==canonical
            assert "never-log-this" not in caplog.text
            assert "When is the quiz?" not in caplog.text and "Quiz due Monday." not in caplog.text
            observed=_summary(db)
            assert observed["circuit"] == ("in_flight" if failure=="consent_revoked" else "frozen")
            assert observed["rolling_requests_left_60s"] is None
            if known_failure:
                assert observed["known_tokens_24h"] == 91
                assert observed["settled_success_24h"] == 0
                assert observed["recorded_protocol_rejections_24h"] == 1
            _clear_minute(db)
            local=pg_chat.send(request,thread,question,uuid4(),actor)["data"]
            assert local["citations"][0]["quote"] == "Quiz due Monday."
            assert len(calls) == (0 if failure in {"slow_commit","sdk_debug_after_mark"} else 1)
            assert db.execute("SELECT count(*) FROM ai_usage_ledger").fetchone() == (1,)
    finally:
        verified_claims.reset(token)

def test_native_distinct_actors_race_then_429_and_window_end(monkeypatch, synthetic_chat_cluster):
    from concurrent.futures import ThreadPoolExecutor
    from queue import Queue
    from backend.app.data.workspace_pg import transaction
    import psycopg
    dsn=synthetic_chat_cluster
    _, _, actor, _, _, _, _, first_token=_seed_chat(monkeypatch,dsn)
    _production_config(monkeypatch,dsn)
    writer=pg_chat._ordinary_groq_writer()
    first_id,blocked_id,second_session=uuid4(),uuid4(),uuid4()
    ready=Queue()
    def second(second_actor,second_claims,op,notify=False):
        token=verified_claims.set(second_claims)
        try:
            with transaction(second_actor) as db:
                if notify:
                    ready.put(db.execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"])
                pg_chat.admit(db,second_actor,op,1500,writer,_fictional_pin())
        except HTTPException as exc:
            return exc.detail
        finally:
            verified_claims.reset(token)
        return "admitted"
    try:
        with psycopg.connect(dsn,autocommit=True) as control, ThreadPoolExecutor(max_workers=1) as pool:
            _arm(control)
            assert control.execute("""SELECT has_function_privilege('smartcampus_workspace_api',
                'smartcampus_private.ordinary_groq_writer_ready(smartcampus_private.ordinary_groq_policy)','EXECUTE')
                """).fetchone() == (False,)
            assert control.execute("""SELECT has_table_privilege('smartcampus_workspace_api',
                'smartcampus_private.ordinary_groq_policy','SELECT')""").fetchone() == (False,)
            second_actor=str(control.execute("""SELECT owner_key FROM auth_profiles
                WHERE owner_key<>%s AND NOT is_admin LIMIT 1""",(actor,)).fetchone()[0])
            control.execute("INSERT INTO auth.sessions VALUES (%s,%s,now()+interval '1 hour')",(second_session,second_actor))
            control.execute("""UPDATE auth_profiles SET verified_consent=true,consent_accepted_at=now(),
                consent_version=(SELECT current_version FROM public.consent_policy) WHERE owner_key=%s""",(second_actor,))
            second_claims=dict(verified_claims.get(),sub=second_actor,session_id=str(second_session))
            with transaction(actor) as one:
                pg_chat.admit(one,actor,first_id,1500,writer,_fictional_pin())
                future=pool.submit(second,second_actor,second_claims,blocked_id,True)
                pid=ready.get(timeout=2)
                start=time.monotonic()
                while time.monotonic()-start < 2:
                    lock=control.execute("SELECT wait_event_type FROM pg_stat_activity WHERE pid=%s",(pid,)).fetchone()
                    if lock == ("Lock",):
                        break
                    time.sleep(.02)
                else:
                    pytest.fail("exact second native backend never blocked on the admission lock")
                assert not future.done()
            assert future.result(timeout=4) == "chat_limit"
            assert control.execute("SELECT count(*) FROM ai_usage_ledger").fetchone() == (1,)
            with transaction(actor) as one:
                pg_chat.settle(one,first_id,None,"provider_rate_limit")
            assert second(second_actor,second_claims,uuid4()) == "chat_limit"
            control.execute("""UPDATE ai_usage_ledger SET
                send_started_at=now()-interval '25 hours',settled_at=now()-interval '25 hours',
                almaty_day=(now() AT TIME ZONE 'Asia/Almaty')::date-2,
                dispatch_almaty_day=(now() AT TIME ZONE 'Asia/Almaty')::date-2
                WHERE operation_id=%s""",(first_id,))
            assert second(second_actor,second_claims,uuid4()) == "admitted"
    finally:
        verified_claims.reset(first_token)

def test_body_fence_rechecks_after_connect_and_withholds_prompt(monkeypatch):
    fake_time=[200.0]
    monkeypatch.setattr(pg_chat,"monotonic",lambda:fake_time[0])
    events=[]
    class DelayedNativeShape(httpx.BaseTransport):
        def handle_request(self,request):
            assert request.url == "https://api.groq.com/openai/v1/chat/completions"
            events.append("transport_entered")
            # Simulate an OS/TLS wait between the request hook and the
            # HTTP/1.1 transport's iteration immediately before body write.
            fake_time[0]+=6
            for data in request.stream:
                events.append("body_yielded")
            pytest.fail("expired body could be sent")
    def client(**options):
        options.pop("transport").close()
        return httpx.Client(transport=DelayedNativeShape(),**options)
    monkeypatch.setattr(pg_chat,"HttpClient",client)
    with pytest.raises(HTTPException,match="provider_dispatch_expired"):
        pg_chat.select_answer(pg_chat.Question(question="When is the quiz?"),
                              [{"chunk_id":"fixture","quote":"Quiz due Monday."}],
                              KEY,lambda:events.append("mark_committed"))
    assert events==["mark_committed","transport_entered"]


@pytest.mark.parametrize(("outside","earlier","later"),[
    ("external_rpm_bound=3","70 seconds","85 seconds"),
    ("external_tpm_bound=4500","70 seconds","85 seconds"),
    ("external_rpd_bound=89","24 hours 10 seconds","24 hours 25 seconds"),
    ("external_tpd_bound=163500","24 hours 10 seconds","24 hours 25 seconds"),
])
def test_native_rolling_lag_retains_earlier_marker(monkeypatch,synthetic_chat_cluster,outside,earlier,later):
    import psycopg
    from backend.app.data.workspace_pg import transaction

    dsn=synthetic_chat_cluster
    _, _, actor, _, _, _, _, token=_seed_chat(monkeypatch,dsn)
    _production_config(monkeypatch,dsn)
    writer=pg_chat._ordinary_groq_writer()
    seed=uuid4()
    try:
        with psycopg.connect(dsn,autocommit=True) as control:
            _arm(control)
            control.execute("""UPDATE smartcampus_private.ordinary_groq_policy SET external_rpd_bound=0,
                 external_rpm_bound=0,external_tpd_bound=0,external_tpm_bound=0""")
            control.execute("UPDATE smartcampus_private.ordinary_groq_policy SET "+outside)
            control.execute("""
                INSERT INTO ai_usage_ledger(operation_id,actor_class,subject_key,almaty_day,
                reserved_tokens,state,send_started_at,charged_tokens,outcome_code,dispatch_almaty_day)
                VALUES (%s,'registered',%s,(now() at time zone 'Asia/Almaty')::date-2,
                  1500,'settled',now()-%s::interval,91,'groq',(now() at time zone 'Asia/Almaty')::date-2)
                """,(seed,uuid4(),earlier))
            with pytest.raises(HTTPException,match="chat_limit"):
                with transaction(actor) as db:
                    pg_chat.admit(db,actor,uuid4(),1500,writer,_fictional_pin())
            assert control.execute("SELECT count(*) FROM ai_usage_ledger").fetchone()==(1,)
            control.execute("UPDATE ai_usage_ledger SET send_started_at=now()-%s::interval WHERE operation_id=%s",
                            (later,seed))
            with transaction(actor) as db:
                pg_chat.admit(db,actor,uuid4(),1500,writer,_fictional_pin())
            assert control.execute("SELECT count(*) FROM ai_usage_ledger").fetchone()==(2,)
    finally:
        verified_claims.reset(token)

@pytest.mark.parametrize("debug_from",["sdk_env","direct_level","inherited_level"])
def test_debug_logging_blocks_before_key_client_mark_or_wire(monkeypatch,caplog,debug_from):
    _production_config(monkeypatch)
    if debug_from=="sdk_env":
        monkeypatch.setenv("OPENAI_LOG"," DEBUG ")
        caplog.set_level(logging.WARNING,logger="openai._base_client")
    elif debug_from=="direct_level":
        caplog.set_level(logging.DEBUG,logger="openai._base_client")
    else:
        caplog.set_level(logging.NOTSET,logger="openai._base_client")
        caplog.set_level(logging.DEBUG,logger="openai")
    read=pg_chat.os.getenv
    def no_key(name,*args):
        assert name not in ("GROQ_API_KEY","SMARTCAMPUS_GROQ_PRODUCTION_KEY"),"must not load credential when logs are unsafe"
        return read(name,*args)
    monkeypatch.setattr(pg_chat.os,"getenv",no_key)
    def no_sdk(*args,**kwargs):
        pytest.fail("must not instantiate a client, mark an attempt, or send")
    monkeypatch.setattr(pg_chat,"HttpClient",no_sdk)
    monkeypatch.setattr(openai,"OpenAI",no_sdk)
    assert pg_chat._ordinary_groq_writer() is None
    q="Private synthetic question, must never enter logs."
    passage="Quiz private synthetic excerpt, must never enter logs."
    with pytest.raises(HTTPException,match="provider_unavailable"):
        pg_chat.select_answer(pg_chat.Question(question=q),
                              [{"chunk_id":"fixture","quote":passage}],KEY,no_sdk)
    assert all(value not in caplog.text for value in (q,passage,KEY))


def test_native_sdk_debug_misconfiguration_leaves_ordinary_local_without_ledger(
        monkeypatch,synthetic_chat_cluster,caplog):
    import psycopg

    dsn=synthetic_chat_cluster
    request,question,actor,thread,_,_,_,token=_seed_chat(monkeypatch,dsn)
    _production_config(monkeypatch,dsn)
    def forbidden(*args,**kwargs):
        pytest.fail("local fall back must not instantiate Groq or mark")
    monkeypatch.setenv("OPENAI_LOG","debug")
    monkeypatch.setattr(pg_chat,"HttpClient",forbidden)
    monkeypatch.setattr(pg_chat,"admit",forbidden)
    try:
        with psycopg.connect(dsn,autocommit=True) as db:
            _arm(db)
            result=pg_chat.send(request,thread,question,uuid4(),actor)["data"]
            assert result["citations"][0]["quote"]=="Quiz due Monday."
            assert db.execute("SELECT count(*) FROM ai_usage_ledger").fetchone()==(0,)
            assert "When is the quiz?" not in caplog.text and "Quiz due Monday." not in caplog.text
    finally:
        verified_claims.reset(token)

def test_direct_groq_has_no_sdk_request_logging_surface_even_with_in_build_toggle(monkeypatch,caplog):
    from openai._base_client import SyncAPIClient
    calls=[]
    def never_sdk(*args,**kwargs):
        pytest.fail("ordinary Groq may not enter the SDK request logger")
    monkeypatch.setattr(SyncAPIClient,"_build_request",never_sdk)
    monkeypatch.setattr(openai,"OpenAI",never_sdk)
    build=httpx.Client.build_request
    def http_build(self,*args,**kwargs):
        # Reproduce logger changing inside request construction. This
        # is HTTPX construction, not the SDK path that logs json_data.
        caplog.set_level(logging.DEBUG,logger="openai._base_client")
        return build(self,*args,**kwargs)
    monkeypatch.setattr(httpx.Client,"build_request",http_build)
    clients=_mock_http_client(monkeypatch,lambda req:pytest.fail("unexpected wire"))
    q="When is the quiz?"
    quote="Quiz due Monday. Synthetic excerpt with private sentinel."
    with pytest.raises(HTTPException,match="provider_unavailable"):
        pg_chat.select_answer(pg_chat.Question(question=q),[{"chunk_id":"test","quote":quote}],
                              KEY,lambda:calls.append("committed"))
    assert calls==["committed"] and len(clients)==1 and clients[0].is_closed
    assert all(v not in caplog.text for v in (q,quote,KEY))


@pytest.mark.parametrize("mode",["redirect","oversize","encoded"])
def test_direct_wire_response_body_is_bounded_not_retried(monkeypatch,mode):
    calls=[]
    def transport(req):
        calls.append(req)
        assert req.url == "https://api.groq.com/openai/v1/chat/completions"
        if mode=="redirect":
            return httpx.Response(307,headers={"location":"https://forbidden.invalid/"})
        if mode=="encoded":
            # Do not access/parse the response body under foreign encoding.
            return httpx.Response(200,headers={"content-type":"application/json","content-encoding":"identity, br"},content=b"{}")
        return httpx.Response(200,headers={"content-type":"application/json"},content=b"{" + b" " * 131073 + b"}")
    _mock_http_client(monkeypatch,transport)
    expected="provider_unavailable" if mode=="redirect" else "provider_invalid_response"
    with pytest.raises(HTTPException,match=expected):
        pg_chat.select_answer(pg_chat.Question(question="When is quiz?"),
                              [{"chunk_id":"fixture","quote":"Quiz due Monday."}],KEY,lambda:None)
    assert len(calls)==1

def test_native_canonical_missing_denied_expired_and_paired_settle_fail_closed(monkeypatch,synthetic_chat_cluster):
    import psycopg

    dsn=synthetic_chat_cluster
    request,question,actor,thread,chunk,document,_,token=_seed_chat(monkeypatch,dsn)
    _production_config(monkeypatch,dsn)
    calls=[]
    def transport(req):
        calls.append(req)
        return _wire(req,dsn,actor,chunk,document)
    _mock_http_client(monkeypatch,transport)
    def local():
        result=pg_chat.send(request,thread,question,uuid4(),actor)["data"]
        assert result["citations"][0]["quote"]=="Quiz due Monday."
    try:
        with psycopg.connect(dsn,autocommit=True) as db:
            _arm(db)
            db.execute("DROP FUNCTION smartcampus_private.ordinary_settle_with_personal(uuid,text)")
            local()
            _clear_minute(db)
            _install_canonical_contract_double(db)
            for setting in ("deny='assistant_daily_limit'","deny='assistant_rate_limit'","lease_ms=-10"):
                db.execute("UPDATE smartcampus_private.test_groq_personal_settings SET deny=NULL,lease_ms=5000")
                db.execute("UPDATE smartcampus_private.test_groq_personal_settings SET "+setting)
                local()
                _clear_minute(db)
            assert not calls
            assert db.execute("SELECT count(*) FROM ai_usage_ledger").fetchone()==(0,)
            assert db.execute("SELECT count(*) FROM smartcampus_private.test_groq_personal_mark").fetchone()==(0,)
            db.execute("UPDATE smartcampus_private.test_groq_personal_settings SET deny=NULL,lease_ms=5000,fail_settle=true")
            key=uuid4()
            with pytest.raises(HTTPException,match="provider_unavailable"):
                pg_chat.send(request,thread,question,key,actor)
            assert len(calls)==1
            assert db.execute("SELECT state,charged_tokens FROM ai_usage_ledger").fetchone()==("sending",0)
            assert db.execute("SELECT state FROM smartcampus_private.test_groq_personal_mark").fetchone()==("marked",)
            assert db.execute("SELECT count(*) FROM messages").fetchone()==(8,)
            with pytest.raises(HTTPException,match="send_pending"):
                pg_chat.send(request,thread,question,key,actor)
            assert len(calls)==1
    finally:
        verified_claims.reset(token)

@pytest.mark.parametrize("durable",[True,False])
def test_native_ambiguous_commit_preserves_pending_without_reuse_or_wire(monkeypatch,synthetic_chat_cluster,
                                                                          durable,caplog):
    import psycopg

    dsn=synthetic_chat_cluster
    request,question,actor,thread,_,_,_,token=_seed_chat(monkeypatch,dsn)
    _production_config(monkeypatch,dsn)
    marked_connection=None
    ack_lost=False
    commit_attempts=0
    original_admit=pg_chat.admit
    original_commit=psycopg.Connection.commit
    original_execute=psycopg.Connection.execute
    original_rollback=psycopg.Connection.rollback

    def record_admission(db,*args):
        nonlocal marked_connection
        result=original_admit(db,*args)
        marked_connection=db
        return result

    def ambiguous_commit(db):
        nonlocal ack_lost,commit_attempts
        if db is not marked_connection:
            return original_commit(db)
        assert not ack_lost,"must not commit again on the ambiguous connection"
        commit_attempts+=1
        if durable:
            original_commit(db)
        ack_lost=True
        raise psycopg.OperationalError("synthetic private commit ACK failure")

    def no_reuse(db,*args,**kwargs):
        assert not (ack_lost and db is marked_connection),"must not query the ambiguous connection"
        return original_execute(db,*args,**kwargs)

    def no_rollback(db,*args,**kwargs):
        assert not (ack_lost and db is marked_connection),"must close, not reuse the ambiguous connection"
        return original_rollback(db,*args,**kwargs)

    def no_wire(*args,**kwargs):
        pytest.fail("unacknowledged mark must never reach the transport")
    clients=_mock_http_client(monkeypatch,no_wire)
    monkeypatch.setattr(pg_chat,"admit",record_admission)
    monkeypatch.setattr(psycopg.Connection,"commit",ambiguous_commit)
    monkeypatch.setattr(psycopg.Connection,"execute",no_reuse)
    monkeypatch.setattr(psycopg.Connection,"rollback",no_rollback)
    try:
        with psycopg.connect(dsn,autocommit=True) as observer:
            _arm(observer)
            key=uuid4()
            for _ in range(2):
                with pytest.raises(HTTPException,match="send_pending") as pending:
                    pg_chat.send(request,thread,question,key,actor)
                assert pending.value.status_code==409
            assert ack_lost and commit_attempts==1 and marked_connection.closed
            assert len(clients)==1 and clients[0].is_closed
            assert observer.execute("""SELECT result FROM smartcampus_private.workspace_requests
                    WHERE owner_key=%s AND operation_id=%s""",(actor,key)).fetchone()==({"pending":True},)
            assert observer.execute("SELECT count(*) FROM messages").fetchone()==(0,)
            vendor=observer.execute("""SELECT state,reserved_tokens,charged_tokens,settled_at IS NULL,
                    send_started_at IS NOT NULL FROM ai_usage_ledger""").fetchall()
            canonical=observer.execute("SELECT state FROM smartcampus_private.test_groq_personal_mark").fetchall()
            assert vendor==([("sending",1500,0,True,True)] if durable else [])
            assert canonical==([("marked",)] if durable else [])
            assert "synthetic private commit ACK failure" not in caplog.text
    finally:
        verified_claims.reset(token)

def test_groq_requests_verified_base_production_resolver_and_matches_its_pin(monkeypatch):
    from backend.app.services.assistant import production_bootstrap
    _production_config(monkeypatch)
    writer=pg_chat._ordinary_groq_writer()
    actor=str(uuid4())
    calls=[]
    class Resolver:
        def personal_marker_pin(self,verified_actor):
            assert verified_actor==actor
            return answer[0]
    def load(env,verified_actor,*,ordinary_only):
        assert verified_actor==actor and ordinary_only is True
        assert env["VERCEL_DEPLOYMENT_ID"]==DEPL
        calls.append(1)
        return Resolver()
    monkeypatch.setattr(production_bootstrap,"resolve_production",load)
    answer=[_fictional_pin()]
    assert pg_chat._ordinary_release_pin(actor,writer)==answer[0]
    answer[0]=pg_chat.ReleaseSequencePin("dpl_different1234",11,12,int(time.time())+300)
    assert pg_chat._ordinary_release_pin(actor,writer) is None
    answer[0]=pg_chat.ReleaseSequencePin(DEPL,11,12,int(time.time())-1)
    assert pg_chat._ordinary_release_pin(actor,writer) is None
    assert len(calls)==3


def test_signed_recheck_after_connect_withholds_body(monkeypatch):
    events=[]
    allowed=[True]
    def live():
        events.append("proof_check")
        return allowed[0]
    class ConnectThenRevoked(httpx.BaseTransport):
        def handle_request(self,req):
            allowed[0]=False
            for _ in req.stream:
                pytest.fail("revoked capsule yielded any request body")
            pytest.fail("expected a recheck after simulated TLS connect")
    def client(**kw):
        kw.pop("transport").close()
        return httpx.Client(transport=ConnectThenRevoked(),**kw)
    monkeypatch.setattr(pg_chat,"HttpClient",client)
    with pytest.raises(HTTPException,match="provider_unavailable"):
        pg_chat.select_answer(pg_chat.Question(question="When is the quiz?"),
                              [{"chunk_id":"fixture","quote":"Quiz due Monday."}],KEY,
                              lambda:events.append("marked"),release_live=live)
    assert events==["marked","proof_check","proof_check"]


def test_native_unsigned_or_revoked_release_cannot_dispatch(monkeypatch,synthetic_chat_cluster):
    import psycopg
    dsn=synthetic_chat_cluster
    request,question,actor,thread,_,_,_,token=_seed_chat(monkeypatch,dsn)
    _production_config(monkeypatch,dsn)
    def unexpected(*args,**kw):
        pytest.fail("a missing/revoked signed proof must not reach Groq")
    _mock_http_client(monkeypatch,unexpected)
    try:
        with psycopg.connect(dsn,autocommit=True) as db:
            _arm(db)
            with monkeypatch.context() as before:
                before.setattr(pg_chat,"_ordinary_release_pin",lambda actor,writer:None)
                grounded=pg_chat.send(request,thread,question,uuid4(),actor)["data"]
                assert grounded["citations"][0]["quote"]=="Quiz due Monday."
                assert db.execute("SELECT count(*) FROM ai_usage_ledger").fetchone()==(0,)
            with monkeypatch.context() as late:
                late.setattr(pg_chat,"_ordinary_release_still_live",lambda actor,operation,writer,pin,approved:False)
                key=uuid4()
                for _ in range(2):
                    with pytest.raises(HTTPException,match="provider_unavailable"):
                        pg_chat.send(request,thread,question,key,actor)
                assert db.execute("SELECT state,charged_tokens FROM ai_usage_ledger").fetchone()==("uncertain",1500)
                assert db.execute("SELECT state FROM smartcampus_private.test_groq_personal_mark").fetchone()==("uncertain",)
                assert db.execute("SELECT count(*) FROM messages").fetchone()==(2,)
    finally:
        verified_claims.reset(token)

def test_private_transport_drops_echoed_header_and_reason_logs_but_restores_other_work(monkeypatch,caplog):
    caplog.set_level(logging.DEBUG,logger="httpx")
    caplog.set_level(logging.DEBUG,logger="httpcore.http11")
    bait=("SECRET_SYNTHETIC_VALUE","PRIVATE_QUESTION_SENTINEL","PRIVATE_EXCERPT_SENTINEL")
    raw_logger=logging.getLogger("httpcore.http11")
    def fake_vendor(request):
        raw_logger.debug("provider response headers simulated: %r",bait)
        return httpx.Response(503,extensions={"reason_phrase":" ".join(bait).encode()})
    _mock_http_client(monkeypatch,fake_vendor)
    with pytest.raises(HTTPException,match="provider_unavailable"):
        pg_chat.select_answer(pg_chat.Question(question="When is the quiz?"),
                                 [{"chunk_id":"test","quote":"Quiz due Monday."}],KEY,lambda:None)
    raw_logger.debug("unrelated diagnostics still available")
    assert all(x not in caplog.text for x in bait)
    assert "unrelated diagnostics still available" in caplog.text

@pytest.mark.parametrize("mode",["expired_tls","revoked_tls","allowed"])
def test_real_httpcore_groq_first_physical_write_is_fenced(monkeypatch,mode,caplog):
    import httpcore
    import ssl
    fake_time=[200.0]
    monkeypatch.setattr(pg_chat,"monotonic",lambda:fake_time[0])
    live=[True]
    events=[]
    wire=[]
    content=json.dumps({"model":"openai/gpt-oss-20b","usage":{"prompt_tokens":80,"completion_tokens":11,"total_tokens":91},
       "choices":[{"finish_reason":"stop","message":{"role":"assistant","content":json.dumps({"chunk_id":"source_1"})}}]}).encode()
    incoming=b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "+str(len(content)).encode()+b"\r\n\r\n"+content
    class PrivateNativeStream(httpcore.NetworkStream):
        def start_tls(self,ssl_context,server_hostname=None,timeout=None):
            assert server_hostname=="api.groq.com" and ssl_context.check_hostname and ssl_context.verify_mode==ssl.CERT_REQUIRED
            assert 0 < timeout <= 5
            events.append("tls")
            if mode=="expired_tls": fake_time[0]+=6
            if mode=="revoked_tls": live[0]=False
            return self
        def write(self,buffer,timeout=None):
            assert mode=="allowed","no physical header or body write when proof expires or is revoked in TLS"
            assert 0 < timeout <= 5
            wire.append(buffer)
        def read(self,max_bytes,timeout=None):
            assert mode=="allowed"
            return incoming
        def close(self):
            events.append("closed")
    class PrivateNativeBackend(httpcore.NetworkBackend):
        def connect_tcp(self,host,port,timeout=None,local_address=None,socket_options=None):
            assert (host,port)==("api.groq.com",443) and 0 < timeout <= 5 and local_address is None
            events.append("tcp")
            return PrivateNativeStream()
    monkeypatch.setattr(httpcore,"SyncBackend",PrivateNativeBackend)
    invoke=lambda:pg_chat.select_answer(pg_chat.Question(question="When is the quiz?"),
        [{"chunk_id":"fixture","quote":"Quiz due Monday."}],KEY,lambda:events.append("committed"),
        release_live=lambda:live[0])
    if mode=="allowed":
        answer,tokens=invoke()
        assert (answer["citations"][0]["quote"],tokens)==("Quiz due Monday.",91)
        joined=b"".join(wire)
        assert b"authorization: bearer " in joined.lower()
        assert b"Quiz due Monday." in joined
    else:
        expected="provider_dispatch_expired" if mode=="expired_tls" else "provider_unavailable"
        with pytest.raises(HTTPException,match=expected):
            invoke()
        assert wire==[]
    assert events[:3]==["committed","tcp","tls"] and events[-1]=="closed"
    assert KEY not in caplog.text and "Quiz due Monday." not in caplog.text
