from dataclasses import replace
from uuid import uuid4

import pytest

from backend.app.data import assistant_publish_pg as pub
from backend.app.data.assistant_pg import PreparedRequest, _hash
from backend.app.routes.v2.assistant import AssistantFailure, AssistantQuestion
from backend.app.services.assistant.context import assemble_context
from backend.app.services.assistant.contracts import ProviderResult
from backend.app.services.assistant.validate import Citation, ValidatedAnswer
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401

MODEL = "z-ai/glm-5.3:free"


def fixture():
    ids = [uuid4() for _ in range(5)]
    actor, key, thread, doc, chunk_a = ids
    chunk_b = uuid4()
    source = assemble_context(doc, [
        {"id":chunk_a, "chunk_index":0, "locator":"p. 2", "excerpt":"Score is 20. Score is 20."},
        {"id":chunk_b, "chunk_index":1, "locator":"p. 6", "excerpt":"A final weight is 40%."},
    ])
    payload = AssistantQuestion(document_id=str(doc), question="Explain the score", locale="en")
    fingerprint = _hash(["POST", "/api/v2/threads/" + str(thread) + "/assistant/messages",
                         payload.model_dump(mode="json")])
    prepared = PreparedRequest("a-v1", ("test",), False, False, fingerprint, source)
    return actor, key, thread, payload, prepared


def test_known_success_has_validated_answer_without_raw_content():
    _, _, _, payload, prepared = fixture()
    result = ProviderResult("openrouter", MODEL, finish_reason="stop",
                            content='{"status":"social","claims":[],"note":"discard me"}',
                            input_tokens=23, output_tokens=4, usage_known=True)
    verified = pub.validate_delivery(prepared, payload, result)
    assert verified.input_tokens == 23 and verified.output_tokens == 4
    assert verified.body.kind == "insufficient" and "discard me" not in verified.body.text
    assert "Explain the score" not in repr(verified)
    for broken in (replace(result, delivery_uncertain=True), replace(result, provider="groq"),
                   replace(result, output_tokens=-1), replace(result, finish_reason="length")):
        with pytest.raises(AssistantFailure):
            pub.validate_delivery(prepared, payload, broken)


def test_exact_offsets_and_scope_metrics_use_existing_receipt(monkeypatch):
    actor, key, thread, payload, prepared = fixture()
    source = prepared.source
    record_calls = []
    db_calls = []
    message = str(uuid4())

    class FakeDB:
        def execute(self, sql, args):
            db_calls.append((sql, args))
            return self

        def fetchone(self):
            return {"id": message}

    monkeypatch.setattr(pub, "record", lambda *args: record_calls.append(args[1:]))
    first, second = source.spans
    checked = pub.CheckedDelivery("openrouter", MODEL, 23, 4, source.fingerprint, prepared.request_fingerprint,
        ValidatedAnswer("grounded","grounded","The course sets these scores.", (
            Citation(first.chunk_id, first.locator, 13, 25, pub.digest(first.locator, first.excerpt[13:25])),
            Citation(second.chunk_id, second.locator, 2, 22, pub.digest(second.locator, second.excerpt[2:22])),
        )))
    result = pub._persist_verified(FakeDB(), actor=actor, key=key, thread=thread, payload=payload,
                                   source=source, checked=checked)
    assert result == {"id":message,"assistant":True,"outcome":"grounded","provider":"openrouter","model":MODEL}
    assert len(db_calls) == 5
    assert db_calls[-1][1] == (message, actor, thread, payload.document_id, "openrouter", MODEL, "grounded")
    values = [args for sql, args in db_calls if "message_citations" in sql]
    assert [(v[3],v[4],v[5],v[6]) for v in values] == [
        (first.chunk_id,1,13,25),(second.chunk_id,2,2,22)]
    assert record_calls == [(actor,key,"user_messages"),(actor,key,"assistant_messages"),(actor,message,"grounded_chat")]
    broken = replace(checked, body=replace(checked.body, citations=(
        replace(checked.body.citations[0], digest="0" * 64), checked.body.citations[1])))
    db_calls.clear()
    record_calls.clear()
    with pytest.raises(AssistantFailure):
        pub._persist_verified(FakeDB(), actor=actor, key=key, thread=thread, payload=payload,
                              source=source, checked=broken)
    assert not db_calls and not record_calls


@pytest.mark.parametrize("expected_outcome", ["grounded", "partial", "uncertain", "invalid_output"])
def test_real_pg_success_atomic_rollback_and_duplicate(monkeypatch, synthetic_chat_cluster, expected_outcome):
    """New additive migrations; no HTTP or real student data."""
    import json
    from datetime import timedelta
    from hashlib import sha256
    from time import time
    import psycopg
    from backend.app.data.assistant_follow_up_pg import check_references, find_references
    from backend.app.data.assistant_pg import RecipientNotice, _notice, _write_consent, prepare_request
    from backend.app.data.assistant_release_pg import ReleaseSequencePin, lock_production_release
    from backend.app.data.assistant_runtime_pg import ExternalAttempt, ExternalRuntime
    from backend.app.services.assistant.contracts import WireRequest
    from backend.app.services.assistant.service import _replay_checked
    from backend.app.routes.v2.pg_chat import history as get_page
    from starlette.requests import Request
    from backend.app.routes.session import verified_claims
    from backend.app.routes.v2.assistant import ConsentWrite
    from backend.app.routes.v2.pg_chat import messages
    from backend.app.services.assistant.orchestrator import RoutingStop

    dsn = synthetic_chat_cluster
    actor = "22222222-2222-4222-8222-222222222222"
    session, course, thread, doc, key, operation = (uuid4() for _ in range(6))
    model_policy = {"local-or": RecipientNotice("openrouter", MODEL, "Synthetic Operator", "No external data sent.")}
    source_rows = ("Course covers data project workflows.", "The final exam weight is 40%.")
    monkeypatch.setenv("SMARTCAMPUS_DATABASE_URL", psycopg.conninfo.make_conninfo(dsn, user="sc_preview_login"))
    monkeypatch.setenv("SMARTCAMPUS_METRICS_WORKSPACE_ID", "33333333-3333-4333-8333-333333333333")
    monkeypatch.setenv("SMARTCAMPUS_METRICS_RELEASE_ID", "closed-rc")
    monkeypatch.delenv("VERCEL", raising=False)
    with psycopg.connect(dsn) as db:
        db.execute("SELECT smartcampus_private.configure_assistant_api_grants()")
        db.execute("SELECT smartcampus_private.configure_assistant_quota_grants()")
        db.execute("SELECT smartcampus_private.configure_assistant_history_grants()")
        db.execute("SELECT smartcampus_private.configure_document_text_manifest_grants()")
        db.execute("SELECT smartcampus_private.configure_assistant_production_audience_grants()")
        db.execute("SELECT smartcampus_private.configure_assistant_release_lock_grants()")
        for role in ('anon','authenticated','service_role'):
            assert not db.execute("""SELECT has_table_privilege(%s,
                    'smartcampus_private.assistant_message_metadata','SELECT')""", (role,)).fetchone()[0]
        assert not db.execute("""SELECT has_table_privilege('smartcampus_workspace_api',
                    'smartcampus_private.assistant_message_metadata','UPDATE')""").fetchone()[0]
        db.execute("INSERT INTO auth.sessions VALUES (%s,%s,now()+interval '1 hour')", (session, actor))
        db.execute("""
            UPDATE public.auth_profiles SET verified_consent=true,consent_accepted_at=now(),
            consent_version=(SELECT current_version FROM public.consent_policy) WHERE owner_key=%s
            """, (actor,))
        db.execute("INSERT INTO public.courses(id,owner_key,title) VALUES (%s,%s,'Fixture')", (course,actor))
        db.execute("INSERT INTO public.threads(id,owner_key,course_id,title) VALUES (%s,%s,%s,'Fixture')",
                   (thread,actor,course))
        db.execute("""
            INSERT INTO public.documents(id,owner_key,course_id,title,ingestion_status)
            VALUES (%s,%s,%s,'Fixture','ready')
            """, (doc,actor,course))
        for index, excerpt in enumerate(source_rows):
            db.execute("""
                INSERT INTO public.document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt)
                VALUES (%s,%s,%s,%s,%s,%s)
                """, (uuid4(),actor,doc,index,f"p{index+1}",excerpt))
        db.execute("""INSERT INTO smartcampus_private.document_text_manifests
             (owner_key,document_id,chunk_count,text_sha256) VALUES (%s,%s,%s,%s)""",
            (actor,doc,len(source_rows),sha256("\n".join(source_rows).encode()).hexdigest()))
        db.execute("""
            INSERT INTO smartcampus_private.assistant_provider_policy
            (provider,model,operator,recipient_id,approved,synthetic_only,verified_free,privacy_verified,
             account_verified,valid_until,quota_scope,max_input_tokens,context_tokens,max_output_tokens,
             requests_minute,requests_day)
            VALUES ('openrouter',%s,'Synthetic Operator','local-or',true,false,true,true,true,now()+interval '1 hour',
                    'local-fixture',24000,32000,2000,20,50)
            """, (MODEL,))
        db.execute("UPDATE smartcampus_private.assistant_config SET rollout='all'")

    now = int(time())
    token = verified_claims.set(dict(
        sub=actor,session_id=str(session),exp=now+3600,iat=now,role="authenticated",aud="authenticated",
        iss="https://staging.supabase.co/auth/v1",is_anonymous=False,amr=[{"method":"oauth","timestamp":now}],
    ))
    try:
        terminal_case = expected_outcome in ("uncertain", "invalid_output")
        payload = AssistantQuestion(question="What is the final exam weight?" if terminal_case else
                                    "Please summarize this syllabus.", locale="en", document_id=str(doc))
        from backend.app.data.assistant_local_fallback import close_before_dispatch, local_after_terminal, recovery_status
        from backend.app.data.assistant_provisional import provisional_excerpt
        from backend.app.routes.v2.assistant import ProvisionalQuestion

        path = f"/api/v2/threads/{thread}/assistant/local-answer"
        local_request = Request({"type":"http", "method":"POST", "path":path, "headers":[],
                                 "scheme":"http", "server":("fixture.invalid", 80), "query_string":b""})
        assert local_request.url.path == path
        with pub.transaction(actor, consent=False) as db:
            notice = _notice(db, actor, model_policy)
            result = _write_consent(db, actor=actor, key=uuid4(),
                                    payload=ConsentWrite(accepted=True, notice_version=notice.version, include_recent_context=True),
                                    approved_notices=model_policy, dispatch_ready=True)
            assert result.consent.accepted and result.follow_up_references
        prepared = prepare_request(actor=actor, key=key, thread_id=thread, payload=payload,
                                   approved_notices=model_policy, dispatch_ready=True)
        assert prepared.source.full_text == "\n".join(source_rows)
        assert prepared.source.coverage == "manifest_verified" and prepared.follow_up_refs is None
        assert not prepared.synthetic_approved

        if terminal_case:
            temp=ProvisionalQuestion.model_validate({**payload.model_dump(mode="json"),
                                                     "notice_version":prepared.notice_version})
            temp_key=uuid4()
            initial=provisional_excerpt(actor,thread,temp_key,temp,approved_notices=model_policy)
            assert initial["status"]=="provisional_excerpt"
            assert set(initial)=={"status","citations"}
            assert all(c["document_id"]==str(doc) and c["quote"] in source_rows[1] for c in initial["citations"])
            with psycopg.connect(dsn) as db:
                assert db.execute("SELECT count(*) FROM public.messages WHERE thread_id=%s",(thread,)).fetchone()==(0,)
                assert db.execute("SELECT count(*) FROM smartcampus_private.workspace_requests WHERE operation_id=%s",
                                  (temp_key,)).fetchone()==(0,)

        def remove_manifest():
            with psycopg.connect(dsn) as db:
                db.execute("DELETE FROM smartcampus_private.document_text_manifests WHERE document_id=%s", (doc,))

        def restore_manifest():
            with psycopg.connect(dsn) as db:
                db.execute("""INSERT INTO smartcampus_private.document_text_manifests
                    (owner_key,document_id,chunk_count,text_sha256) VALUES (%s,%s,%s,%s)""",
                    (actor,doc,len(source_rows),sha256("\n".join(source_rows).encode()).hexdigest()))

        remove_manifest()
        try:
            with pub.transaction(actor, consent=True) as db:
                without_proof = pub._fresh_source(db, actor, thread, doc)
            assert without_proof.fingerprint == prepared.source.fingerprint
            assert without_proof.coverage == "legacy_contiguous_only"
            with pytest.raises(AssistantFailure) as denied:
                pub.claim_prepared(actor=actor,key=key,thread=thread,
                    payload=payload,prepared=prepared,approved_notices=model_policy)
            assert denied.value.code == "text_incomplete"
        finally:
            restore_manifest()
        operation, state, first = pub.claim_prepared(actor=actor,key=key,thread=thread,
            payload=payload,prepared=prepared,approved_notices=model_policy)
        assert (state, first) == ("pending", True)
        if terminal_case:
            assert provisional_excerpt(actor,thread,key,temp,approved_notices=model_policy)==initial
        with pytest.raises(AssistantFailure) as pending:
            local_after_terminal(local_request, actor, thread, key, payload)
        assert pending.value.code == "assistant_operation_closed"
        assert pub.claim_prepared(actor=actor,key=key,thread=thread,payload=payload,
            prepared=prepared,approved_notices=model_policy) == (operation,"pending",False)
        runtime = ExternalRuntime(actor=actor,key=key,operation=operation,thread=thread,
            payload=payload,prepared=prepared,approved_notices=model_policy)
        remove_manifest()
        try:
            with pub.transaction(actor, consent=True) as db, pytest.raises(RoutingStop) as denied:
                runtime._check_current(db)
            assert str(denied.value) == "source_changed"
        finally:
            restore_manifest()
        with pub.transaction(actor, consent=True) as db:
            assert db.execute("""
                SELECT smartcampus_private.assistant_reserve_external(%s,'openrouter',%s,%s,%s,200,50) AS how
                """, (operation,MODEL,prepared.notice_version,prepared.source.fingerprint)).fetchone()["how"] == "ok"
            expected = db.execute("""
                SELECT smartcampus_private.assistant_mark_external_dispatch(%s,'openrouter',%s,%s) AS how
                """, (operation,prepared.notice_version,prepared.source.fingerprint)).fetchone()
            assert expected["how"] == "ok"
        def page(ident, cursor=0, request_key=key):
            request = Request({"type":"http", "headers":[(b"idempotency-key", str(request_key).encode())]})
            request.state.request_id = "synthetic"
            return get_page(request, ident, cursor=cursor, limit=1, actor=actor)["data"]

        if expected_outcome in ("uncertain", "invalid_output"):
            uncertain = expected_outcome == "uncertain"
            wire = WireRequest("openrouter", MODEL, "https://fixture.invalid", {}, {})
            attempt = ExternalAttempt(operation, "openrouter", MODEL, wire)
            runtime.settle_failed(attempt, ProviderResult(
                "openrouter", MODEL, error_class=expected_outcome, delivery_uncertain=uncertain,
                usage_known=not uncertain, input_tokens=190, output_tokens=40,
            ), latency_ms=10)
            runtime.terminal(expected_outcome)
            existing = prepare_request(actor=actor, key=key, thread_id=thread, payload=payload,
                                       approved_notices=model_policy, dispatch_ready=True)
            assert existing.state == ("uncertain" if uncertain else "failed")
            retry = ExternalRuntime(actor=actor,key=key,operation=None,thread=thread,
                                    payload=payload,prepared=None,approved_notices=model_policy)
            with pytest.raises(AssistantFailure) as closed:
                _replay_checked(retry, existing)
            expected = "assistant_delivery_uncertain" if uncertain else "assistant_invalid_output"
            assert closed.value.code == expected and closed.value.retry_after_seconds is None
            assert page(thread) == {"items":[], "next_cursor":None}
            with pytest.raises(AssistantFailure) as terminal_provisional:
                provisional_excerpt(actor,thread,key,temp,approved_notices=model_policy)
            assert terminal_provisional.value.code=="assistant_operation_closed"
            with psycopg.connect(dsn) as db:
                attempts = db.execute("""SELECT status,input_tokens,output_tokens
                    FROM smartcampus_private.assistant_attempts WHERE operation_id=%s""", (operation,)).fetchall()
                assert attempts == ([("uncertain", None, None)] if uncertain else [("invalid", 190, 40)])
                result = db.execute("""SELECT result FROM smartcampus_private.workspace_requests
                    WHERE owner_key=%s AND operation_id=%s""", (actor, key)).fetchone()[0]
                assert result == {"assistant":True, "pending":False, "state":existing.state, "error":expected_outcome}
                external_budget = db.execute("""
                    SELECT * FROM smartcampus_private.assistant_usage_daily ORDER BY 1,2,3
                    """).fetchall()
            for bad_key, bad_input in ((uuid4(), payload),
                (key, payload.model_copy(update={"question": "What is the midterm exam weight?"})),
                (key, payload.model_copy(update={"document_id": uuid4()}))):
                with pytest.raises(AssistantFailure) as wrong:
                    local_after_terminal(local_request, actor, thread, bad_key, bad_input)
                assert wrong.value.code == "assistant_operation_closed"
            remove_manifest()
            try:
                with pytest.raises(AssistantFailure) as missing_manifest:
                    local_after_terminal(local_request, actor, thread, key, payload)
                assert missing_manifest.value.code == "text_incomplete"
            finally:
                restore_manifest()
            # A changed source cannot inherit the old operation even after settlement.
            with psycopg.connect(dsn) as db:
                db.execute("UPDATE public.documents SET source_sha256=%s WHERE id=%s", ("a"*64,doc))
            with pytest.raises(AssistantFailure) as changed:
                local_after_terminal(local_request, actor, thread, key, payload)
            assert changed.value.code == "text_incomplete"
            with psycopg.connect(dsn) as db:
                db.execute("UPDATE public.documents SET source_sha256=NULL WHERE id=%s", (doc,))
            first_local = local_after_terminal(local_request, actor, thread, key, payload)
            assert "local search, no new AI request" in first_local["text"]
            assert "40%" in first_local["text"] and first_local["citations"] and "provider" not in first_local
            assert first_local == local_after_terminal(local_request, actor, thread, key, payload)
            assert all(c["document_id"] == str(doc) and c["quote"] in source_rows[1] for c in first_local["citations"])
            with psycopg.connect(dsn) as db:
                turns = db.execute("""SELECT role,content FROM public.messages WHERE thread_id=%s ORDER BY chat_seq""",
                                   (thread,)).fetchall()
                assert turns == [("user",payload.question),("assistant",first_local["text"])]
                assert db.execute("SELECT state,error_class FROM smartcampus_private.assistant_operations WHERE id=%s",
                                  (operation,)).fetchone() == (existing.state, expected_outcome)
                assert db.execute("""SELECT result FROM smartcampus_private.workspace_requests
                    WHERE owner_key=%s AND operation_id=%s""", (actor,key)).fetchone()[0] == result
                assert db.execute("""SELECT status,input_tokens,output_tokens FROM smartcampus_private.assistant_attempts
                    WHERE operation_id=%s""", (operation,)).fetchall() == attempts
                assert db.execute("SELECT * FROM smartcampus_private.assistant_usage_daily ORDER BY 1,2,3").fetchall() == external_budget
            # Exact native pre-claim 429/504/unavailable seals the original
            # idempotency key without ever claiming an external operation.
            pre_key=uuid4()
            pre_code="assistant_provider_limit" if uncertain else "assistant_timeout"
            assert recovery_status(actor, thread, pre_key) == {"state":"waiting"}
            close_before_dispatch(actor,thread,pre_key,payload,pre_code)
            assert recovery_status(actor, thread, pre_key) == {"state":"ready"}
            with pytest.raises(AssistantFailure) as rejected_external:
                pub.claim_prepared(actor=actor,key=pre_key,thread=thread,payload=payload,
                                   prepared=prepared,approved_notices=model_policy)
            assert rejected_external.value.code == "operation_conflict"
            local_pre=local_after_terminal(local_request,actor,thread,pre_key,payload)
            assert local_pre["citations"] == first_local["citations"] and local_pre["id"] != first_local["id"]
            assert recovery_status(actor,thread,pre_key) == {"state":"saved","id":local_pre["id"]}
            assert local_after_terminal(local_request,actor,thread,pre_key,payload) == local_pre
            with psycopg.connect(dsn) as db:
                assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_operations WHERE operation_key=%s",
                                  (pre_key,)).fetchone() == (0,)
                assert db.execute("SELECT * FROM smartcampus_private.assistant_usage_daily ORDER BY 1,2,3").fetchall() == external_budget
            with pub.transaction(actor, consent=False) as db:
                _write_consent(db,actor=actor,key=uuid4(),
                               payload=ConsentWrite(accepted=False,notice_version=prepared.notice_version),
                               approved_notices=model_policy,dispatch_ready=True)
            with pytest.raises(AssistantFailure) as revoked_provisional:
                provisional_excerpt(actor,thread,temp_key,temp,approved_notices=model_policy)
            assert revoked_provisional.value.code=="assistant_consent_required"
            return

        claims = [{"text":row, "quotes":[row]} for row in source_rows]
        if expected_outcome == "partial":
            claims.insert(0, {"text":"The midterm weight is 90%.", "quotes":[source_rows[1]]})
        content = json.dumps({"status":"grounded","claims":claims,"note":""})
        checked = pub.validate_delivery(prepared, payload, ProviderResult(
            "openrouter",MODEL,finish_reason="stop",content=content,input_tokens=190,output_tokens=40,usage_known=True,
        ))

        def publish(snapshot=None):
            return pub.publish_external(actor=actor,key=key,operation=operation,thread=thread,payload=payload,
                prepared=prepared if snapshot is None else snapshot,checked=checked,approved_notices=model_policy,
                latency_ms=12,countdown_timeout_ms=3000)

        def check_db(*, done):
            with psycopg.connect(dsn) as db:
                state = "succeeded" if done else "sending"
                assert db.execute("SELECT state FROM smartcampus_private.assistant_operations WHERE id=%s",
                                  (operation,)).fetchone() == (state,)
                assert db.execute("SELECT status FROM smartcampus_private.assistant_attempts WHERE operation_id=%s",
                                  (operation,)).fetchone() == (state,)
                assert db.execute("SELECT count(*) FROM public.messages WHERE thread_id=%s", (thread,)).fetchone() == (
                    2 if done else 0,)
                assert db.execute("SELECT count(*) FROM public.message_citations WHERE owner_key=%s",
                                  (actor,)).fetchone() == (2 if done else 0,)
                assert db.execute("SELECT count(*) FROM smartcampus_private.activity_receipts WHERE owner_key=%s",
                                  (actor,)).fetchone() == (3 if done else 0,)
                return db.execute("""
                    SELECT result FROM smartcampus_private.workspace_requests WHERE owner_key=%s AND operation_id=%s
                    """, (actor,key)).fetchone()[0]

        remove_manifest()
        try:
            with pytest.raises(AssistantFailure) as denied:
                publish()
            assert denied.value.code == "text_incomplete"
            assert check_db(done=False) == {"pending":True,"assistant":True}
        finally:
            restore_manifest()

        # Real SQL + application composition in the disposable fixture. The
        # rows model already-verified synthetic grants, not provider traffic.
        deployment = "dpl_" + "D"*24
        with psycopg.connect(dsn) as db:
            db.execute("UPDATE public.documents SET is_syllabus=true WHERE id=%s", (doc,))
            for purpose in ("issue","revoke"):
                db.execute("""INSERT INTO smartcampus_private.assistant_release_approvals
                    (deployment_id,purpose,sequence,capsule) VALUES (%s,%s,1,'test.local.fixture')""",
                    (deployment,purpose))
        staged = replace(prepared, production_scope=True, declared_syllabus=True,
                         rollout="all", release_pin=ReleaseSequencePin(deployment,1,1,int(time())+300))
        with pub.transaction(actor, consent=True) as db:
            lock_production_release(db, staged)
        expired = replace(staged, release_pin=replace(staged.release_pin, expires_at=int(time())-1))
        with pytest.raises(AssistantFailure) as denied_expired:
            publish(expired)
        assert denied_expired.value.code == "assistant_disabled"
        assert check_db(done=False) == {"pending":True,"assistant":True}
        with psycopg.connect(dsn) as db:
            db.execute("""INSERT INTO smartcampus_private.assistant_release_approvals
                (deployment_id,purpose,sequence,disabled) VALUES (%s,'issue',2,true)""", (deployment,))
        with pytest.raises(AssistantFailure) as denied:
            publish(staged)
        assert denied.value.code == "assistant_disabled"
        assert check_db(done=False) == {"pending":True,"assistant":True}

        with monkeypatch.context() as m:
            def interrupt(*args):
                raise RuntimeError("synthetic fail before success receipt readback")
            m.setattr(pub, "_load_saved", interrupt)
            with pytest.raises(RuntimeError):
                publish()
        assert check_db(done=False) == {"pending":True,"assistant":True}
        first = publish()
        assert first == publish()  # No count delta or duplicate writes.
        assert [c.quote for c in first.citations] == list(source_rows)
        receipt = check_db(done=True)
        assert first.outcome == expected_outcome and "90%" not in first.text
        assert receipt == {"id":str(first.id),"assistant":True,"outcome":expected_outcome,
                           "provider":"openrouter","model":MODEL}
        with pub.transaction(actor, consent=True) as db:
            history = messages(db, actor, thread, limit=10)["items"]
        assert len(history) == 2 and history[0]["text"] == payload.question
        assert [c["quote"] for c in history[1]["citations"]] == list(source_rows)
        assert history[0] == {"id":history[0]["id"],"role":"user","text":payload.question}
        assert history[1] == first.model_dump(mode="json")

        question_page = page(thread)
        assert "acknowledged_id" not in question_page and question_page["items"] == history[:1]
        cursor = int(question_page["next_cursor"])
        answer_page = page(thread, cursor)
        assert answer_page == {"items":history[1:], "next_cursor":None, "acknowledged_id":str(first.id)}
        assert "acknowledged_id" not in page(thread, cursor, uuid4())

        follow_up = AssistantQuestion(question="And what about it?", locale="en", document_id=str(doc),
                                      include_recent_context=True)
        def prepare_follow_up(query=follow_up, selected_thread=thread):
            return prepare_request(actor=actor, key=uuid4(), thread_id=selected_thread, payload=query,
                                   approved_notices=model_policy, dispatch_ready=True)
        with_context = prepare_follow_up()
        assert with_context.follow_up_refs.message_id == first.id
        assert with_context.follow_up_refs.lines == ((1, 1), (2, 2))
        assert prepare_follow_up(follow_up.model_copy(update={"include_recent_context":False})).follow_up_refs is None
        with pub.transaction(actor, consent=True) as db:
            check_references(db, actor, thread, with_context.source, with_context)
            assert find_references(db, actor, thread, with_context.source, "older-notice", with_context.consent_epoch) is None
            assert find_references(db, actor, thread, with_context.source, with_context.notice_version,
                                   with_context.consent_epoch + timedelta(microseconds=1)) is None
            assert find_references(db, actor, thread, replace(with_context.source, fingerprint="0" * 64),
                                   with_context.notice_version, with_context.consent_epoch) is None

        # The same document's previous citations do not cross thread boundaries.
        # Even byte-identical content in a sibling syllabus is a different source.
        other_thread, other_doc = uuid4(), uuid4()
        with psycopg.connect(dsn) as db:
            db.execute("INSERT INTO public.threads(id,owner_key,course_id,title) VALUES (%s,%s,%s,'Other thread')",
                       (other_thread,actor,course))
            db.execute("""INSERT INTO public.documents(id,owner_key,course_id,title,ingestion_status)
                VALUES (%s,%s,%s,'Other syllabus','ready')""",(other_doc,actor,course))
            db.execute("""INSERT INTO public.document_chunks(owner_key,document_id,chunk_index,locator,excerpt)
                SELECT owner_key,%s,chunk_index,locator,excerpt FROM public.document_chunks WHERE document_id=%s""",
                (other_doc,doc))
            db.execute("""INSERT INTO smartcampus_private.document_text_manifests(owner_key,document_id,chunk_count,text_sha256)
                SELECT owner_key,%s,chunk_count,text_sha256 FROM smartcampus_private.document_text_manifests WHERE document_id=%s""",
                (other_doc,doc))
        assert "acknowledged_id" not in page(other_thread)
        assert prepare_follow_up(selected_thread=other_thread).follow_up_refs is None
        assert prepare_follow_up(follow_up.model_copy(update={"document_id":other_doc})).follow_up_refs is None

        with psycopg.connect(dsn) as db:
            other = db.execute("SELECT id FROM auth.users WHERE email='operator@example.test'").fetchone()[0]
            other_session = uuid4()
            db.execute("INSERT INTO auth.sessions VALUES (%s,%s,now()+interval '1 hour')",(other_session,other))
            db.execute("""UPDATE public.auth_profiles SET verified_consent=true,consent_accepted_at=now(),
                consent_version=(SELECT current_version FROM public.consent_policy) WHERE owner_key=%s""",(other,))
        other_token = verified_claims.set({**verified_claims.get(),"sub":str(other),"session_id":str(other_session)})
        try:
            with pub.transaction(str(other), consent=True) as db:
                assert messages(db, str(other), thread, limit=10)["items"] == []
                assert db.execute("""SELECT provider FROM smartcampus_private.assistant_message_metadata
                    WHERE message_id=%s""",(first.id,)).fetchall() == []
        finally:
            verified_claims.reset(other_token)

        # History outlives deletion of the idempotency receipt and its ledger.
        with psycopg.connect(dsn) as db:
            db.execute("DELETE FROM smartcampus_private.workspace_requests WHERE owner_key=%s AND operation_id=%s",
                       (actor,key))
            db.execute("""INSERT INTO public.messages(owner_key,thread_id,role,content,locale,answer_kind,citation_count)
                VALUES (%s,%s,'assistant','Legacy answer','en','insufficient',0)""",(actor,thread))
        with pub.transaction(actor, consent=True) as db:
            mixed = messages(db, actor, thread, limit=10)["items"]
        assert mixed[1] == first.model_dump(mode="json")
        assert set(mixed[2]) == {"id","role","text","locale","kind","citations"}
        with pub.transaction(actor, consent=True) as db:
            with pytest.raises(AssistantFailure) as exc:
                check_references(db, actor, thread, with_context.source, with_context)
            assert exc.value.code == "assistant_follow_up_changed"
        assert prepare_follow_up().follow_up_refs is None

        with psycopg.connect(dsn) as db:
            db.execute("UPDATE public.documents SET deleted_at=now() WHERE id=%s",(doc,))
        with pub.transaction(actor, consent=True) as db:
            hidden = messages(db, actor, thread, limit=10)["items"][1]
        assert hidden == {"id":str(first.id),"role":"assistant","text":"[Source removed]",
                          "locale":"en","kind":"insufficient","citations":[]}

        # Scope is checked within the same database transaction as the
        # operation checkpoint, not inferred from a client-selected document.
        def can_enter(document_id, mode):
            with pub.transaction(actor, consent=True) as db:
                return db.execute("""SELECT smartcampus_private.assistant_production_audience(%s,%s) AS ok""",
                                  (document_id, mode)).fetchone()["ok"]

        assert not can_enter(other_doc, "all")  # Uploaded but not a declared syllabus.
        fixture_hash = "a" * 64
        with psycopg.connect(dsn) as db:
            db.execute("UPDATE public.documents SET is_syllabus=true,source_sha256=%s WHERE id=%s",
                       (fixture_hash, other_doc))
        assert can_enter(other_doc, "all")
        assert not can_enter(doc, "all")  # Removed, with an old manifest.
        assert not can_enter(other_doc, "allowlist")  # An all request never becomes a canary silently.
        with psycopg.connect(dsn) as db:
            db.execute("UPDATE smartcampus_private.assistant_config SET rollout='allowlist'")
            db.execute("INSERT INTO smartcampus_private.assistant_allowlist VALUES (%s, now()+interval '1 hour',true)", (actor,))
        assert not can_enter(other_doc, "allowlist")  # Eligible account alone isn't enough.
        with psycopg.connect(dsn) as db:
            db.execute("""INSERT INTO smartcampus_private.assistant_synthetic_documents
                (owner_key,document_id,expires_at,source_sha256) VALUES (%s,%s,now()+interval '1 hour',%s)""",
                (actor,other_doc,fixture_hash))
        assert can_enter(other_doc, "allowlist")
        with psycopg.connect(dsn) as db:
            db.execute("UPDATE smartcampus_private.assistant_synthetic_documents SET source_sha256=%s WHERE document_id=%s",
                       ("b" * 64, other_doc))
        assert not can_enter(other_doc, "allowlist")

        # Application-first rollout and reverse rollback both retain legacy
        # chat when the grants are not installed or when the table is absent.
        for remove in (
            "REVOKE SELECT ON smartcampus_private.assistant_message_metadata FROM smartcampus_workspace_api",
            "DROP TABLE smartcampus_private.assistant_message_metadata",
        ):
            with psycopg.connect(dsn) as db:
                db.execute(remove)
            with pub.transaction(actor, consent=True) as db:
                before_grant = messages(db, actor, thread, limit=10)["items"]
            assert before_grant == [history[0],hidden,mixed[2]]
    finally:
        verified_claims.reset(token)


@pytest.mark.parametrize("withheld",[False,True])
def test_exact_metered_missing_local_focus_publication_guard(monkeypatch,withheld):
    import json
    import sys
    import types
    from datetime import datetime,timezone
    from hashlib import sha256
    from backend.app.data.assistant_release_pg import ReleaseSequencePin
    from backend.app.services.assistant.providers.cloudflare import MODEL as CF
    from backend.app.services.assistant.validate import AnswerRejection,ValidationError
    body_text="Course description: This course introduces rainfall mapping."
    doc=uuid4();chunk=uuid4();source=assemble_context(doc,[dict(chunk_id=chunk,chunk_index=0,locator="page:1",excerpt=body_text)],
        expected_chunk_count=1,expected_text_sha256=sha256(body_text.encode()).hexdigest())
    q="Привет, что ты можешь вкратце сказать о предмете?"
    payload=AssistantQuestion(document_id=str(doc),question=q,locale="ru")
    prep=PreparedRequest("fixture",("cf",),False,False,"f"*64,source,datetime.now(timezone.utc),
                         declared_syllabus=True,production_scope=True,release_pin=ReleaseSequencePin("dpl_fixture123",1,1,2000000000))
    candidate=ValidatedAnswer("grounded","grounded","«"+body_text+"» [1]",(Citation(chunk,"page:1",0,len(body_text),pub.digest("page:1",body_text)),))
    calls=[];module=types.ModuleType("backend.app.services.assistant.local_focus")
    def local_focus(s,*,question,locale):
        assert s is source and question==q and locale=="ru"
        calls.append(True);return candidate
    module.local_focused_answer=local_focus
    monkeypatch.setitem(sys.modules,module.__name__,module)
    content=(json.dumps(dict(status="grounded",claims=[dict(text="Неподтверждённое объяснение.",quotes=[body_text])],note=""),ensure_ascii=False)
             if withheld else '{"status":"missing","claims":[],"note":""}')
    result=ProviderResult("cloudflare",CF,finish_reason="stop",content=content,input_tokens=100,output_tokens=20,usage_known=True)
    verified=pub.validate_delivery(prep,payload,result)
    assert len(calls)==1 and verified.body.status=="partial" and verified.body.citations==candidate.citations
    assert verified.body.withheld==(AnswerRejection.SEMANTIC if withheld else None)
    assert "Локальные точные выдержки" in verified.body.text and "Неподтверждённое" not in verified.body.text
    assert verified.provider=="cloudflare" and verified.input_tokens==100 and verified.output_tokens==20
    for wrong in (replace(prep,production_scope=False),replace(prep,release_pin=None),replace(prep,declared_syllabus=False),
                  replace(prep,include_tasks=True),replace(prep,include_recent_context=True),replace(prep,consent_epoch=None)):
        assert pub.validate_delivery(wrong,payload,result).body.status=="missing"
    assert pub.validate_delivery(prep,payload,replace(result,provider="gemini",model="gemini-fixture")).body.status=="missing"
    assert pub.validate_delivery(prep,payload,replace(result,usage_known=False)).body.status=="missing"
    assert len(calls)==1
    for broken in (replace(result,finish_reason="length"),replace(result,delivery_uncertain=True)):
        with pytest.raises(AssistantFailure):pub.validate_delivery(prep,payload,broken)
    # Location-only misses now have their own independently guarded local
    # proof. This earlier recovery must still never handle unsafe quotes.
    for invalid in ('{"status":"grounded","claims":[{"text":"fabricated","quotes":["https://fixture.invalid"]}],"note":""}',
                    '{"status":"grounded","claims":[{"text":"bad","quotes":["one","two","three","four","five","six","seven"]}],"note":""}',
                    '{"status":"grounded",'):
        with pytest.raises(ValidationError):pub.validate_delivery(prep,payload,replace(result,content=invalid),allow_compact_quote_overflow=True)
    assert len(calls)==1
