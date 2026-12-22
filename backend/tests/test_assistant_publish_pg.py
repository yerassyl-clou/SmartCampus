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


def test_real_pg_success_atomic_rollback_and_duplicate(monkeypatch, synthetic_chat_cluster):
    """New additive migrations; no HTTP or real student data."""
    import json
    from time import time
    import psycopg
    from backend.app.data.assistant_pg import RecipientNotice, _notice, _write_consent, prepare_request
    from backend.app.routes.session import verified_claims
    from backend.app.routes.v2.assistant import ConsentWrite
    from backend.app.routes.v2.pg_chat import messages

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
        payload = AssistantQuestion(question="Please summarize this syllabus.",
                                    locale="en", document_id=str(doc))
        with pub.transaction(actor, consent=False) as db:
            notice = _notice(db, actor, model_policy)
            result = _write_consent(db, actor=actor, key=uuid4(),
                                    payload=ConsentWrite(accepted=True, notice_version=notice.version),
                                    approved_notices=model_policy, dispatch_ready=True)
            assert result.consent.accepted
        prepared = prepare_request(actor=actor, key=key, thread_id=thread, payload=payload,
                                   approved_notices=model_policy, dispatch_ready=True)
        assert prepared.source.full_text == "\n".join(source_rows)
        operation, state, first = pub.claim_prepared(actor=actor,key=key,thread=thread,
            payload=payload,prepared=prepared,approved_notices=model_policy)
        assert (state, first) == ("pending", True)
        assert pub.claim_prepared(actor=actor,key=key,thread=thread,payload=payload,
            prepared=prepared,approved_notices=model_policy) == (operation,"pending",False)
        with pub.transaction(actor, consent=True) as db:
            assert db.execute("""
                SELECT smartcampus_private.assistant_reserve_external(%s,'openrouter',%s,%s,%s,200,50) AS how
                """, (operation,MODEL,prepared.notice_version,prepared.source.fingerprint)).fetchone()["how"] == "ok"
            expected = db.execute("""
                SELECT smartcampus_private.assistant_mark_external_dispatch(%s,'openrouter',%s,%s) AS how
                """, (operation,prepared.notice_version,prepared.source.fingerprint)).fetchone()
            assert expected["how"] == "ok"
        content = json.dumps({"status":"grounded","claims":[
            {"text":source_rows[0],"quotes":[source_rows[0]]},
            {"text":source_rows[1],"quotes":[source_rows[1]]},
        ],"note":""})
        checked = pub.validate_delivery(prepared, payload, ProviderResult(
            "openrouter",MODEL,finish_reason="stop",content=content,input_tokens=190,output_tokens=40,usage_known=True,
        ))

        def publish():
            return pub.publish_external(actor=actor,key=key,operation=operation,thread=thread,payload=payload,
                prepared=prepared,checked=checked,approved_notices=model_policy,latency_ms=12,countdown_timeout_ms=3000)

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
        assert receipt == {"id":str(first.id),"assistant":True,"outcome":"grounded","provider":"openrouter","model":MODEL}
        with pub.transaction(actor, consent=True) as db:
            history = messages(db, actor, thread, limit=10)["items"]
        assert len(history) == 2 and history[0]["text"] == payload.question
        assert [c["quote"] for c in history[1]["citations"]] == list(source_rows)
        assert history[0] == {"id":history[0]["id"],"role":"user","text":payload.question}
        assert history[1] == first.model_dump(mode="json")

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

        with psycopg.connect(dsn) as db:
            db.execute("UPDATE public.documents SET deleted_at=now() WHERE id=%s",(doc,))
        with pub.transaction(actor, consent=True) as db:
            hidden = messages(db, actor, thread, limit=10)["items"][1]
        assert hidden == {"id":str(first.id),"role":"assistant","text":"[Source removed]",
                          "locale":"en","kind":"insufficient","citations":[]}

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
