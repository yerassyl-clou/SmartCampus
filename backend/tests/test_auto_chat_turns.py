"""Auto v1 API + local PostgreSQL without any provider HTTP."""
import json
from hashlib import sha256
from time import time
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.data import auto_chat_assessment_pg as assess
from backend.app.routes.v2 import auto_turns, pg_chat
from backend.app.routes.v2.assistant import AssistantFailure
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401


def test_strict_complete_clause_requirements():
    assert assess._exact_requirements("How many ECTS credits? What is the grade breakdown?") == ("ects", "grading")
    assert assess._exact_requirements("Какая разбалловка? Сколько кредитов?") == ("grading", "credits")
    assert assess._exact_requirements("Бұл курста қанша кредит?") == ("credits",)
    assert assess._exact_requirements("What is the grade breakdown and the history of the course?") == ()
    assert assess._exact_requirements("What is the grade breakdown? Tell me the wifi password") == ()
    assert assess._exact_requirements("What is the topic for week 03?") == ("week:3",)
    assert assess._exact_requirements("Кратко опиши структуру курса, основные темы и чему научусь.") == ()


def test_versioned_question_strictness():
    for body in (
        {"question": "x", "locale": "ru", "local_only": "true"},
        {"question": "x", "locale": "kk", "provider": "cloudflare"},
        {"question": "x", "locale": "en", "local_only": True, "include_recent_context": True},
        {"question": " \x00 ", "locale": "en"},
    ):
        with pytest.raises(ValueError):
            auto_turns.AutoQuestion(**body)
    assert auto_turns.AutoQuestion(question="  Question?  ", locale="en").question == "Question?"


@pytest.fixture
def stage(monkeypatch, synthetic_chat_cluster):
    import psycopg
    from backend.app.routes.session import verified_claims

    dsn = synthetic_chat_cluster
    owner = "22222222-2222-4222-8222-222222222222"
    actor = [owner]
    course, ident, other_thread, doc = (uuid4() for i in range(4))
    sections = ("Course objectives: Model and analyze assessment data in a lab.",
                "Credits: 3", "The final exam weight is 40%.")
    monkeypatch.setenv("SMARTCAMPUS_DATABASE_URL", psycopg.conninfo.make_conninfo(dsn, user="sc_preview_login"))
    monkeypatch.setenv("SMARTCAMPUS_AUTO_TURNS", "1")
    monkeypatch.delenv("SMARTCAMPUS_METRICS_RELEASE_ID", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    with psycopg.connect(dsn) as db:
        (other,) = db.execute("SELECT id::text FROM auth.users WHERE email='operator@example.test'").fetchone()
        sessions = {user: str(uuid4()) for user in (owner, other)}
        for user in sessions:
            db.execute("INSERT INTO auth.sessions VALUES (%s,%s,now()+interval '1 hour')", (sessions[user],user))
            db.execute("""UPDATE auth_profiles SET verified_consent=true,consent_accepted_at=now(),
                consent_version=(SELECT current_version FROM consent_policy) WHERE owner_key=%s""", (user,))
        for helper in ("configure_auto_chat_turn_grants", "configure_assistant_api_grants",
                       "configure_assistant_quota_grants", "configure_assistant_history_grants",
                       "configure_document_text_manifest_grants", "configure_assistant_production_audience_grants",
                       "configure_assistant_release_lock_grants"):
            db.execute(f"SELECT smartcampus_private.{helper}()")
        for role in ("anon", "authenticated", "service_role"):
            assert not db.execute("""SELECT has_table_privilege(%s,
                'smartcampus_private.auto_chat_turns','SELECT,INSERT,UPDATE')""", (role,)).fetchone()[0]
        db.execute("INSERT INTO public.courses(id,owner_key,title) VALUES (%s,%s,'Data')", (course,owner))
        for thread in (ident, other_thread):
            db.execute("INSERT INTO public.threads(id,owner_key,course_id,title) VALUES (%s,%s,%s,'Data')",
                       (thread,owner,course))
        db.execute("""INSERT INTO public.documents(id,owner_key,course_id,title,ingestion_status,is_syllabus)
                       VALUES (%s,%s,%s,'Data.pdf','ready',true)""", (doc,owner,course))
        for n, excerpt in enumerate(sections):
            db.execute("""INSERT INTO public.document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt)
                        VALUES (%s,%s,%s,%s,%s,%s)""", (uuid4(),owner,doc,n,f"p{n+1}",excerpt))
        db.execute("""INSERT INTO smartcampus_private.document_text_manifests
            (owner_key,document_id,chunk_count,text_sha256) VALUES (%s,%s,%s,%s)""",
            (owner,doc,len(sections),sha256("\n".join(sections).encode()).hexdigest()))

    app = FastAPI()
    app.include_router(auto_turns.router)
    app.include_router(pg_chat.router)

    async def signed_actor():
        subject = actor[0]
        now = int(time())
        verified_claims.set(dict(sub=subject, session_id=sessions[subject], exp=now+3600, iat=now,
            role="authenticated", aud="authenticated", iss="https://staging.supabase.co/auth/v1",
            is_anonymous=False, amr=[{"method":"oauth", "timestamp":now}]))
        return subject
    app.dependency_overrides[auto_turns.require_actor] = signed_actor

    @app.middleware("http")
    async def trace(request, call_next):
        request.state.request_id = "synthetic"
        return await call_next(request)

    return dsn, TestClient(app), owner, other, actor, ident, other_thread, doc, sections, sessions


def test_native_local_zero_replay_status_and_legacy(monkeypatch, stage):
    import psycopg

    dsn, client, owner, other, actor, ident, sibling, doc, _, _ = stage
    monkeypatch.setattr(auto_turns, "get_assistant_service", lambda *_: pytest.fail("unexpected sender resolution"))
    endpoint, key = f"/threads/{ident}/turns", str(uuid4())
    query = {"question":"How many credits?", "locale":"en"}
    first = client.post(endpoint, json=query, headers={"Idempotency-Key":key})
    assert first.status_code == 200, first.text
    data = first.json()["data"]
    assert data["state"] == "completed" and data["budget"] == "local_zero", data
    assert data["question"] is None and data["route"] == "local"
    assert first.headers["Cache-Control"] == "private, no-store"
    assert client.get(endpoint, headers={"Idempotency-Key":key}).json()["data"] == data
    assert client.get(endpoint + "/" + data["turn_id"]).json()["data"] == data
    assert client.post(endpoint,json=query,headers={"Idempotency-Key":key}).json()["data"] == data
    assert client.post(endpoint,json={**query,"question":"changed"},headers={"Idempotency-Key":key}).status_code == 409
    assert client.post(f"/threads/{sibling}/turns",json=query,headers={"Idempotency-Key":key}).status_code == 409
    history = client.get(f"/threads/{ident}/messages").json()["data"]["items"]
    assert [item["id"] for item in history] == [data["user_message_id"],data["assistant_message_id"]]
    assert history[-1]["citations"][0]["quote"] == "Credits: 3"
    assert "local search, no external AI" in history[-1]["text"]
    actor[0] = other
    assert client.get(endpoint + "/" + data["turn_id"]).status_code == 404
    actor[0] = owner
    with psycopg.connect(dsn) as db:
        db.execute("DELETE FROM smartcampus_private.document_text_manifests WHERE document_id=%s", (doc,))
    legacy = client.post(endpoint,json={"question":"How many ECTS credits?","locale":"en"},
                         headers={"Idempotency-Key":str(uuid4())}).json()["data"]
    assert (legacy["error_code"],legacy["next_action"],legacy["budget"]) == ("text_incomplete","upload_original","none")
    legacy_overview = client.post(endpoint,json={"question":"Please summarize this syllabus.", "locale":"en"},
                                  headers={"Idempotency-Key":str(uuid4())}).json()["data"]
    assert (legacy_overview["state"],legacy_overview["error_code"],legacy_overview["next_action"],
            legacy_overview["budget"],legacy_overview["assistant_message_id"]) == (
                "needs_input","text_incomplete","upload_original","none",None)
    legacy_headers = {"Idempotency-Key":str(uuid4())}
    legacy_body = {"question":"How many credits? How many ECTS credits?", "locale":"en"}
    legacy_result = client.post(endpoint,json=legacy_body,headers=legacy_headers).json()["data"]
    assert (legacy_result["state"], legacy_result["route"], legacy_result["budget"],
            legacy_result["error_code"], legacy_result["next_action"], legacy_result["question"]) == (
                "completed", "local", "local_zero", "text_incomplete", "upload_original", None), legacy_result
    assert legacy_result == client.get(endpoint, headers=legacy_headers).json()["data"]
    assert legacy_result == client.post(endpoint,json=legacy_body,headers=legacy_headers).json()["data"]
    history = client.get(f"/threads/{ident}/messages").json()["data"]["items"]
    assert [h["id"] for h in history[-2:]] == [legacy_result["user_message_id"],legacy_result["assistant_message_id"]]
    assert "The full extracted text is not verified" in history[-1]["text"]
    assert "Upload the original document again" not in history[-1]["text"]
    assert history[-1]["citations"]
    with psycopg.connect(dsn) as db:
        db.execute("DELETE FROM public.messages WHERE id=%s", (legacy_result["assistant_message_id"],))
    removed = client.get(endpoint,headers=legacy_headers).json()["data"]
    assert (removed["state"], removed["route"], removed["error_code"], removed["next_action"],
            removed["question"],removed["user_message_id"],removed["assistant_message_id"],removed["budget"]) == (
                "rejected","none","resource_missing","new_question",None,None,None,"local_zero")
    assert removed == client.get(endpoint+"/"+legacy_result["turn_id"]).json()["data"]
    assert removed == client.post(endpoint,json=legacy_body,headers=legacy_headers).json()["data"]
    with psycopg.connect(dsn) as db:
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_attempts").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_operations").fetchone() == (0,)
    monkeypatch.delenv("SMARTCAMPUS_AUTO_TURNS")
    assert client.get(endpoint).json()["data"]["enabled"] is False
    assert client.get(endpoint + "/" + data["turn_id"]).status_code == 200
    assert client.post(endpoint,json=query,headers={"Idempotency-Key":str(uuid4())}).status_code == 404


def _replace_test_source(dsn, doc, sections):
    import psycopg
    with psycopg.connect(dsn) as db:
        for n, excerpt in enumerate(sections):
            db.execute("""UPDATE public.document_chunks SET excerpt=%s,locator=%s
                          WHERE document_id=%s AND chunk_index=%s""", (excerpt,f"page:{n+1}",doc,n))
        db.execute("""UPDATE smartcampus_private.document_text_manifests SET text_sha256=%s
                      WHERE document_id=%s""", (sha256("\n".join(sections).encode()).hexdigest(),doc))


@pytest.mark.parametrize("subordinate", [
    "Appendix A: Obsolete course syllabus",
    "Appendix A: Supplemental material",
    "Week 4: Example Lab",
    "Section B: Prerequisite module",
])
def test_native_auto_generic_overview_never_attributes_foreign_sections(monkeypatch, stage, subordinate):
    import psycopg
    dsn, client, _, _, _, ident, _, doc, _, _ = stage
    foreign = "Course objectives: classify endangered ocean corals."
    _replace_test_source(dsn,doc,("Course: Rainfall Mapping",subordinate,foreign))
    monkeypatch.setattr(auto_turns,"get_assistant_service",lambda *_: pytest.fail("foreign scope resolved sender"))
    endpoint = f"/threads/{ident}/turns"
    questions = (
        ("en","Please summarize this syllabus."),
        ("ru","Расскажи о содержании курса."),
        ("kk","Пәннің мазмұнын түсіндір"),
    )
    for locale, question in questions:
        for local_only in (False, True):
            headers = {"Idempotency-Key":str(uuid4())}
            body = dict(question=question,locale=locale,local_only=local_only)
            outcome = client.post(endpoint,json=body,headers=headers)
            assert outcome.status_code == 200, outcome.text
            data = outcome.json()["data"]
            assert data["state"] == "needs_input" and data["route"] == "none" and data["budget"] == "none", data
            assert data["error_code"] in {"auto_source_conflict","auto_source_ambiguous","auto_no_evidence"}
            assert data["assistant_message_id"] is None and data["user_message_id"] is None
            assert "corals" not in outcome.text
            assert client.get(endpoint,headers=headers).json()["data"] == data
            assert client.post(endpoint,json=body,headers=headers).json()["data"] == data
    assert not client.get(f"/threads/{ident}/messages").json()["data"]["items"]
    with psycopg.connect(dsn) as db:
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_attempts").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_operations").fetchone() == (0,)


def test_auto_overview_citation_cannot_cross_positive_scope_boundary():
    from backend.app.services.assistant.context import assemble_context
    from backend.app.services.assistant.validate import local_course_overview_scope_end
    doc, chunk = uuid4(), uuid4()
    heading = "Course objectives: Map seasonal rainfall and analyze records."
    text = chr(10).join(("Course: Rainfall Mapping",heading,"Appendix A: Supplemental material",
                        "Example lab: classify endangered ocean corals."))
    source = assemble_context(doc,[{"chunk_id":str(chunk),"document_id":str(doc),"chunk_index":0,
                                    "locator":"page:1","excerpt":text}],
                              expected_chunk_count=1,expected_text_sha256=sha256(text.encode()).hexdigest())
    end = local_course_overview_scope_end(source)
    assert end is not None and 0 < end < len(text)
    row = dict(document_id=str(doc),chunk_id=str(chunk),page_or_section="page:1",quote=text)
    safe = dict(kind="grounded",text=heading+" [1]",locale="en",citations=[dict(row,quote=heading)])
    crosses = dict(safe,citations=[dict(row,quote=text[text.index(heading):])])
    assert assess._verified_local(safe,(row,),source=source,scope_end=end)
    assert not assess._verified_local(crosses,(row,),source=source,scope_end=end)


def test_native_auto_shared_generic_alias_cannot_use_lexical_foreign_source(monkeypatch, stage):
    import psycopg
    dsn, client, _, _, _, ident, _, doc, _, _ = stage
    _replace_test_source(dsn,doc,("Course: Rainfall Mapping","Appendix A: Supplemental material",
                                 "Course objectives: classify endangered ocean corals."))
    monkeypatch.setattr(auto_turns,"get_assistant_service",lambda *_: pytest.fail("foreign alias resolved sender"))
    endpoint = f"/threads/{ident}/turns"
    for locale, question in (("en","what is this course about"),("ru","Привет, о чём этот курс?"),
                             ("kk","бұл пән не туралы")):
        for local_only in (True,False):
            result = client.post(endpoint,json=dict(question=question,locale=locale,local_only=local_only),
                                 headers={"Idempotency-Key":str(uuid4())})
            assert result.status_code == 200, result.text
            data = result.json()["data"]
            assert data["route"] == "none" and data["state"] == "needs_input" and data["budget"] == "none", data
            assert not data["user_message_id"] and not data["assistant_message_id"]
    assert not client.get(f"/threads/{ident}/messages").json()["data"]["items"]
    with psycopg.connect(dsn) as db:
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_operations").fetchone() == (0,)


def test_native_auto_generic_literal_and_structured_scope_positive_and_compound(monkeypatch, stage):
    import psycopg
    dsn, client, _, _, _, ident, _, doc, _, _ = stage
    text = "Course objectives: Map seasonal rainfall and analyze records."
    _replace_test_source(dsn,doc,("Course: Rainfall Mapping\n"+text,"Credits: 3","Prerequisites: basic math"))
    monkeypatch.setattr(auto_turns,"get_assistant_service",lambda *_: pytest.fail("local scope resolved sender"))
    endpoint = f"/threads/{ident}/turns"
    # Each recognized locale, a shared R4 exact phrase, and a structured
    # compound question, all supported by the same exact early scope.
    questions = (
        ("en","Please summarize this syllabus."),
        ("ru","Расскажи о содержании курса."),
        ("kk","Пәннің мазмұнын түсіндір"),
        ("kk","бұл пән не туралы"),
        ("en","Course overview? How many credits?"),
    )
    pairs=[]
    for locale, question in questions:
        headers = {"Idempotency-Key":str(uuid4())}
        body = dict(question=question,locale=locale,local_only=True)
        outcome = client.post(endpoint,json=body,headers=headers)
        assert outcome.status_code == 200, outcome.text
        data = outcome.json()["data"]
        assert (data["state"],data["route"],data["budget"]) == ("completed","local","local_zero"), data
        assert data["user_message_id"] and data["assistant_message_id"]
        pairs.extend((data["user_message_id"],data["assistant_message_id"]))
        assert client.get(endpoint,headers=headers).json()["data"] == data
        assert client.post(endpoint,json=body,headers=headers).json()["data"] == data
    history = client.get(f"/threads/{ident}/messages").json()["data"]["items"]
    assert [row["id"] for row in history] == pairs
    for row in history[1::2]:
        assert any(cite["quote"] in text for cite in row["citations"])
        assert all(cite["document_id"] == str(doc) and cite["page_or_section"] in {"page:1","page:2"}
                   for cite in row["citations"])
        assert "Prerequisites" not in row["text"]
    assert any(cite["quote"] == "Credits: 3" for cite in history[-1]["citations"])
    with psycopg.connect(dsn) as db:
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_attempts").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_operations").fetchone() == (0,)


def test_native_partial_no_consent_timeout_and_no_replay(monkeypatch, stage):
    import psycopg
    dsn, client, _, _, _, ident, _, doc, _, _ = stage
    seen = []

    class Sender:
        def ask(self, *, actor, key, thread_id, payload):
            seen.append(key)
            assert payload.document_id == doc and thread_id == ident
            raise AssistantFailure("assistant_consent_required" if len(seen) == 1 else "assistant_delivery_uncertain")

    monkeypatch.setattr(auto_turns, "get_assistant_service", lambda *_: Sender())
    endpoint = f"/threads/{ident}/turns"
    question = {"question":"Please summarize this syllabus.", "locale":"en"}
    key = str(uuid4())
    result = client.post(endpoint,json=question,headers={"Idempotency-Key":key}).json()["data"]
    assert result["state"] == "needs_input" and result["next_action"] == "grant_consent"
    assert result["budget"] == "none" and str(seen[0]) != key
    for _ in range(2):
        assert client.get(endpoint,headers={"Idempotency-Key":key}).json()["data"] == result
        assert client.post(endpoint,json=question,headers={"Idempotency-Key":key}).json()["data"] == result
    assert len(seen) == 1
    key2 = str(uuid4())
    unknown = client.post(endpoint,json=question,headers={"Idempotency-Key":key2}).json()["data"]
    assert unknown["state"] == "uncertain" and unknown["budget"] == "unknown"
    assert client.post(endpoint,json=question,headers={"Idempotency-Key":key2}).json()["data"] == unknown
    assert client.get(endpoint + "/" + unknown["turn_id"]).json()["data"] == unknown
    assert len(seen) == 2 and seen[0] != seen[1]
    with psycopg.connect(dsn) as db:
        assert db.execute("SELECT count(*) FROM public.messages WHERE thread_id=%s", (ident,)).fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_attempts").fetchone() == (0,)


@pytest.mark.parametrize("denial", [
    "assistant_provider_limit", "assistant_provider_minute_limit", "assistant_provider_daily_limit",
    "assistant_personal_budget_limit", "assistant_unavailable", "assistant_timeout",
    "assistant_disabled", "context_too_large",
])
def test_native_auto_pre_wire_local_recovery_preserves_single_parent(monkeypatch, stage, denial):
    import psycopg
    dsn, client, owner, _, _, ident, _, _, _, _ = stage
    called = []

    class Sender:
        def ask(self, *, actor, key, thread_id, payload):
            called.append(key)
            raise AssistantFailure(denial)

    monkeypatch.setattr(auto_turns, "get_assistant_service", lambda *_: Sender())
    endpoint, headers = f"/threads/{ident}/turns", {"Idempotency-Key":str(uuid4())}
    question = {"question":"Please summarize this syllabus.", "locale":"en"}
    response = client.post(endpoint,json=question,headers=headers)
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    assert (result["state"],result["route"],result["budget"],result["question"]) == (
        "completed","local","local_zero",None), result
    assert client.get(endpoint,headers=headers).json()["data"] == result
    assert client.post(endpoint,json=question,headers=headers).json()["data"] == result
    assert len(called) == 1
    history = client.get(f"/threads/{ident}/messages").json()["data"]["items"]
    assert [h["id"] for h in history] == [result["user_message_id"],result["assistant_message_id"]]
    assert "no new AI request" in history[-1]["text"]
    assert history[-1]["citations"]
    with psycopg.connect(dsn) as db:
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_operations").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_attempts").fetchone() == (0,)
        assert db.execute("""SELECT child_key,child_fingerprint IS NOT NULL,source_fingerprint IS NOT NULL
            FROM smartcampus_private.auto_chat_turns WHERE owner_key=%s""", (owner,)).fetchone() == (
                called[0],True,True)
        assert db.execute("""SELECT result->>'kind' FROM smartcampus_private.workspace_requests
            WHERE owner_key=%s AND operation_id=%s""", (owner,called[0])).fetchone() == (
                "assistant_local_pre_send_v1",)
    # A requested ECTS value absent from the source must not be replaced by
    # a merely lexical "Credits: 3" hit after the provider quota failure.
    no_evidence_key = {"Idempotency-Key":str(uuid4())}
    no_evidence = client.post(endpoint,json={"question":"How many ECTS credits?", "locale":"en"},
                              headers=no_evidence_key).json()["data"]
    assert no_evidence["state"] == "needs_input" and no_evidence["budget"] == "none", no_evidence
    assert not no_evidence["user_message_id"] and not no_evidence["assistant_message_id"]
    assert len(client.get(f"/threads/{ident}/messages").json()["data"]["items"]) == 2


@pytest.mark.parametrize("scenario", ["succeeded", "uncertain", "source_changed", "failed_metered",
                                     "failed_unknown_usage", "blocked", "prewire_claimed", "prewire_context", "failed_metered_source_changed"])
def test_native_external_child_has_one_durable_dispatch_and_atomic_pair(monkeypatch, stage, scenario):
    """Use actual claim/reserve/mark/settle; provider sends are synthetic."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    import psycopg
    from backend.app.data.assistant_auto_pin import auto_source_pin
    from backend.app.data.assistant_pg import RecipientNotice, _notice, _write_consent, prepare_request
    from backend.app.data.assistant_publish_pg import claim_prepared, publish_external, validate_delivery
    from backend.app.data.assistant_runtime_pg import ExternalAttempt, ExternalRuntime
    from backend.app.data.workspace_pg import transaction
    from backend.app.routes.session import verified_claims
    from backend.app.routes.v2.assistant import ConsentWrite
    from backend.app.services.assistant.contracts import ProviderResult, WireRequest

    dsn, client, owner, _, _, ident, _, doc, sections, sessions = stage
    model = "z-ai/glm-5.3:free"
    notices = {"local-or": RecipientNotice("openrouter", model, "Synthetic Operator", "Local test only.")}
    with psycopg.connect(dsn) as db:
        db.execute("""INSERT INTO smartcampus_private.assistant_provider_policy
            (provider,model,operator,recipient_id,approved,synthetic_only,verified_free,privacy_verified,
             account_verified,valid_until,quota_scope,max_input_tokens,context_tokens,max_output_tokens,
             requests_minute,requests_day)
            VALUES ('openrouter',%s,'Synthetic Operator','local-or',true,false,true,true,true,now()+interval '1 hour',
                    'local-fixture',24000,32000,2000,20,50)
            """, (model,))
        db.execute("UPDATE smartcampus_private.assistant_config SET rollout='all'")
    now = int(time())
    claims = verified_claims.set(dict(sub=owner,session_id=sessions[owner],exp=now+3600,iat=now,
        role="authenticated",aud="authenticated",iss="https://staging.supabase.co/auth/v1",
        is_anonymous=False,amr=[{"method":"oauth","timestamp":now}]))
    try:
        with transaction(owner, consent=False) as db:
            notice = _notice(db, owner, notices)
            _write_consent(db,actor=owner,key=uuid4(),payload=ConsentWrite(accepted=True,notice_version=notice.version),
                           approved_notices=notices,dispatch_ready=True)
    finally:
        verified_claims.reset(claims)

    entered, proceed = Event(), Event()
    invoked, synthetic_wires = [], []

    class Sender:
        def ask(self, *, actor, key, thread_id, payload):
            invoked.append(key)
            pin = auto_source_pin.get()
            assert pin is not None and pin.child == key and pin.thread == thread_id and pin.document == doc
            entered.set()
            assert proceed.wait(10)
            prepared = prepare_request(actor=actor,key=key,thread_id=thread_id,payload=payload,
                                       approved_notices=notices,dispatch_ready=True)
            assert prepared.source.fingerprint == pin.source_fingerprint
            operation, state, created = claim_prepared(actor=actor,key=key,thread=thread_id,payload=payload,
                                                        prepared=prepared,approved_notices=notices)
            assert state == "pending" and created
            runtime = ExternalRuntime(actor=actor,key=key,operation=operation,thread=thread_id,
                payload=payload,prepared=prepared,approved_notices=notices)
            if scenario == "prewire_context":
                runtime.terminal("provider_context_limit")
                raise AssistantFailure("context_too_large")
            if scenario == "prewire_claimed":
                runtime.terminal("provider_limit")
                raise AssistantFailure("assistant_provider_limit")
            with transaction(actor) as db:
                reserve = db.execute("""
                    SELECT smartcampus_private.assistant_reserve_external(%s,'openrouter',%s,%s,%s,300,60) AS how
                    """, (operation,model,prepared.notice_version,prepared.source.fingerprint)).fetchone()
                assert reserve["how"] == "ok"
                mark = db.execute("""
                    SELECT smartcampus_private.assistant_mark_external_dispatch(%s,'openrouter',%s,%s) AS how
                    """, (operation,prepared.notice_version,prepared.source.fingerprint)).fetchone()
                assert mark["how"] == "ok"
            synthetic_wires.append(operation)
            if scenario == "uncertain":
                runtime.settle_failed(ExternalAttempt(operation,"openrouter",model,
                    WireRequest("openrouter",model,"https://fixture.invalid",{},{})),
                    ProviderResult("openrouter",model,error_class="uncertain",delivery_uncertain=True),
                    latency_ms=50)
                runtime.terminal("uncertain")
                raise AssistantFailure("assistant_delivery_uncertain")
            if scenario in {"failed_metered", "failed_unknown_usage", "blocked", "failed_metered_source_changed"}:
                metered = scenario != "failed_unknown_usage"
                error_class = "provider_blocked" if scenario == "blocked" else "invalid_output"
                runtime.settle_failed(ExternalAttempt(operation,"openrouter",model,
                    WireRequest("openrouter",model,"https://fixture.invalid",{},{})),
                    ProviderResult("openrouter",model,error_class=error_class,
                        input_tokens=190 if metered else None,output_tokens=40 if metered else None,usage_known=metered),
                    latency_ms=50)
                runtime.terminal(error_class)
                if scenario=="failed_metered_source_changed":
                    with psycopg.connect(dsn) as db:
                        db.execute("UPDATE public.documents SET source_sha256=%s WHERE id=%s", ("b"*64,doc))
                raise AssistantFailure("assistant_invalid_output")
            content = json.dumps({"status":"grounded","claims":[{"text":s,"quotes":[s]} for s in sections],"note":""})
            checked = validate_delivery(prepared,payload,ProviderResult("openrouter",model,
                finish_reason="stop",content=content,input_tokens=190,output_tokens=40,usage_known=True))
            return publish_external(actor=actor,key=key,operation=operation,thread=thread_id,payload=payload,
                prepared=prepared,checked=checked,approved_notices=notices,latency_ms=50,countdown_timeout_ms=3000)

    monkeypatch.setattr(auto_turns,"get_assistant_service",lambda *_: Sender())
    endpoint, key = f"/threads/{ident}/turns", str(uuid4())
    body = {"question":"Please summarize this syllabus.", "locale":"en"}
    headers = {"Idempotency-Key":key}
    with ThreadPoolExecutor(1) as pool:
        sent = pool.submit(client.post,endpoint,json=body,headers=headers)
        try:
            assert entered.wait(10), "no child started"
            active = client.get(endpoint,headers=headers)
            assert active.status_code == 202 and active.json()["data"]["state"] == "generating", active.text
            assert client.post(endpoint,json=body,headers=headers).status_code == 202
            assert client.post(endpoint,json=body,headers={"Idempotency-Key":str(uuid4())}).status_code == 429
            if scenario == "source_changed":
                with psycopg.connect(dsn) as db:
                    db.execute("UPDATE public.documents SET source_sha256=%s WHERE id=%s", ("a"*64,doc))
        finally:
            proceed.set()
        result = sent.result(10).json()["data"]
    assert len(invoked) == 1 and str(invoked[0]) != key
    assert client.get(endpoint + "/" + result["turn_id"]).json()["data"] == result
    assert client.post(endpoint,json=body,headers=headers).json()["data"] == result
    history = client.get(f"/threads/{ident}/messages").json()["data"]["items"]
    with psycopg.connect(dsn) as db:
        attempts = db.execute("SELECT status FROM smartcampus_private.assistant_attempts").fetchall()
    if scenario == "succeeded":
        assert result["state"] == "completed" and result["route"] == "external", result
        assert result["budget"] == "external_metered" and result["question"] is None
        assert [r["id"] for r in history] == [result["user_message_id"],result["assistant_message_id"]]
        assert all(c["quote"] in sections for c in history[-1]["citations"])
        assert attempts == [("succeeded",)]
    elif scenario == "uncertain":
        assert result["state"] == "uncertain" and result["budget"] == "unknown", result
        assert not history and attempts == [("uncertain",)]
    elif scenario in {"failed_metered", "prewire_claimed", "prewire_context"}:
        assert result["state"] == "completed" and result["route"] == "local", result
        assert result["budget"] == ("local_zero" if scenario.startswith("prewire_") else "external_metered")
        assert result["question"] is None and result["error_code"] is None and result["next_action"] is None
        assert [r["id"] for r in history] == [result["user_message_id"],result["assistant_message_id"]]
        assert "no new AI request" in history[-1]["text"] and history[-1]["citations"]
        assert attempts == ([] if scenario.startswith("prewire_") else [("invalid",)])
        with psycopg.connect(dsn) as db:
            assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_operations").fetchone() == (1,)
            assert db.execute("SELECT state FROM smartcampus_private.assistant_operations").fetchone() == ("failed",)
    elif scenario in {"failed_unknown_usage", "blocked", "failed_metered_source_changed"}:
        assert result["state"] == "rejected" and result["error_code"] == "assistant_invalid_output", result
        assert result["budget"] == ("unknown" if scenario=="failed_unknown_usage" else "external_metered"), result
        assert not history and attempts == [("blocked" if scenario=="blocked" else "invalid",)]
    else:
        assert result["state"] == "needs_input" and result["error_code"] == "text_incomplete", result
        assert not history and not attempts
    assert len(synthetic_wires) == (0 if scenario in {"source_changed","prewire_claimed", "prewire_context"} else 1)


@pytest.mark.parametrize("encoded", [False, True])
def test_native_compact_overflow_auto_child_persists_partial_and_meter_once(monkeypatch,stage,encoded):
    """Synthetic compact validation admission + actual local PG receipt/history.

    The native lab is not the production release. Mock the signed admission
    only for validating the already-metered provider result, then exercise
    real local reserve, mark, publish, replay and receipt accounting.
    """
    from dataclasses import replace
    import psycopg
    from backend.app.data.assistant_auto_pin import auto_source_pin
    from backend.app.data.assistant_pg import prepare_request
    from backend.app.data.assistant_publish_pg import claim_prepared,publish_external,validate_delivery
    from backend.app.data.assistant_release_pg import ReleaseSequencePin
    from backend.app.data.workspace_pg import transaction
    from backend.app.services.assistant import auto_broad_cf
    from backend.app.services.assistant.contracts import ProviderResult
    from backend.app.services.assistant.providers.cloudflare import MODEL
    from backend.tests.test_auto_compose import _replace_source,_history,ROWS,_source
    from backend.tests.test_auto_natural import _cf_consent,ARBITRARY
    from backend.tests.test_assistant_cf_compact_claim_overflow import LINES,reply,claim

    dsn,client,owner,_,_,ident,_,doc,_,_=stage
    rows=(*ROWS,*LINES[:13])
    assert assess._broad_source_clear(_source(rows),"Data")
    _replace_source(stage,rows)
    notices=_cf_consent(stage)
    monkeypatch.setenv("SMARTCAMPUS_AUTO_BROAD_CF","1")
    monkeypatch.setattr(auto_turns,"get_assistant_service",lambda *_:pytest.fail("optional sender"))
    invoked=[]
    def sender(_request,*,actor,key,thread_id,payload):
        pin=auto_source_pin.get()
        assert pin and pin.broad_cf_only is True and pin.document==doc and pin.child==key
        assert payload.question==ARBITRARY
        invoked.append(key)
        prep=prepare_request(actor=actor,key=key,thread_id=thread_id,payload=payload,
                             approved_notices=notices,dispatch_ready=True)
        op,state,created=claim_prepared(actor=actor,key=key,thread=thread_id,payload=payload,
                                       prepared=prep,approved_notices=notices)
        assert state=="pending" and created
        with transaction(actor) as db:
            reserve=db.execute("""SELECT smartcampus_private.assistant_reserve_external(
                %s,'cloudflare',%s,%s,%s,300,60) AS how""",
                (op,MODEL,prep.notice_version,prep.source.fingerprint)).fetchone()
            assert reserve["how"]=="ok",reserve
            mark=db.execute("""SELECT smartcampus_private.assistant_mark_external_dispatch(
                %s,'cloudflare',%s,%s) AS how""",
                (op,prep.notice_version,prep.source.fingerprint)).fetchone()
            assert mark["how"]=="ok",mark
        result=ProviderResult("cloudflare",MODEL,finish_reason="stop",usage_known=True,
            input_tokens=190,output_tokens=40,content=reply(list(map(claim,LINES[:13]))))
        if encoded:
            content = json.dumps(reply([claim(LINES[0])], status="partial"))
            result = replace(result, content=content)
        # Native fixture simulates a metered authorized compact CF result.
        # Use the exact gate shape for validation only, never install or
        # impersonate a live release in the native workspace.
        admitted=replace(prep,production_scope=True,
                          release_pin=ReleaseSequencePin("dpl_UnitOnly123",1,1,int(time())+600))
        checked=validate_delivery(admitted,payload,result,allow_compact_quote_overflow=True)
        assert checked.body.status=="partial" and len(checked.body.citations)==(1 if encoded else 12)
        return publish_external(actor=actor,key=key,operation=op,thread=thread_id,payload=payload,
            prepared=prep,checked=checked,approved_notices=notices,latency_ms=50,countdown_timeout_ms=3000)

    monkeypatch.setattr(auto_broad_cf,"ask_auto_cf_only",sender)
    path=f"/threads/{ident}/turns"
    headers={"Idempotency-Key":str(uuid4())}
    query=dict(question=ARBITRARY,locale="en",document_id=str(doc))
    first=client.post(path,json=query,headers=headers)
    assert first.status_code==200,first.text
    saved=first.json()["data"]
    assert (saved["state"],saved["route"],saved["budget"])==("completed","external","external_metered"),saved
    history=_history(stage)
    assert len(invoked)==1 and len(history)==2
    assert [m["id"] for m in history]==[saved["user_message_id"],saved["assistant_message_id"]]
    assert history[0]["text"]==ARBITRARY and history[-1]["outcome"]=="partial"
    count = 1 if encoded else 12
    assert len(history[-1]["citations"]) == count
    assert all(line in history[-1]["text"] for line in LINES[:count])
    if encoded:
        assert history[-1]["citations"][0]["quote"] == LINES[0]
    assert LINES[12] not in history[-1]["text"]
    assert all(c["document_id"]==str(doc) for c in history[-1]["citations"])
    with psycopg.connect(dsn) as db:
        before=db.execute("SELECT * FROM smartcampus_private.assistant_usage_daily ORDER BY 1,2,3,4").fetchall()
        attempt=db.execute("""SELECT status,input_tokens,output_tokens,reserved_units,actual_units
            FROM smartcampus_private.assistant_attempts""").fetchall()
        assert len(attempt)==1 and attempt[0][:3]==("succeeded",190,40)
        assert attempt[0][3]>=attempt[0][4]>0
        assert db.execute("SELECT state FROM smartcampus_private.assistant_operations").fetchall()==[("succeeded",)]
        assert db.execute("""SELECT reserved_units FROM smartcampus_private.assistant_usage_daily
            WHERE provider='cloudflare' AND resource='requests'""").fetchall()==[(1,)]
    assert client.get(path,headers=headers).json()["data"]==saved
    assert client.get(path+"/"+saved["turn_id"]).json()["data"]==saved
    assert client.post(path,json=query,headers=headers).json()["data"]==saved
    assert _history(stage)==history and len(invoked)==1
    with psycopg.connect(dsn) as db:
        assert db.execute("SELECT * FROM smartcampus_private.assistant_usage_daily ORDER BY 1,2,3,4").fetchall()==before
        assert db.execute("""SELECT status,input_tokens,output_tokens,reserved_units,actual_units
            FROM smartcampus_private.assistant_attempts""").fetchall()==attempt
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_operations").fetchone()==(1,)


def test_native_owner_declaration_preserves_existing_ready_source_and_receipts(monkeypatch,stage):
    """No upload or provider: promote an intact Ready Material in its own course."""
    import psycopg
    from backend.app.routes.v2 import files
    from backend.tests.test_auto_compose import _replace_source,ROWS
    dsn,client,owner,other,actor,ident,_,doc,_,sessions=stage
    client.app.include_router(files.router)
    _replace_source(stage,ROWS)
    with psycopg.connect(dsn) as db:
        db.execute("UPDATE public.documents SET is_syllabus=false,source_sha256=%s,source_format='docx' WHERE id=%s", ("a"*64,doc))
        # Keep a prior historical message untouched when reclassifying.
        db.execute("INSERT INTO public.messages(owner_key,thread_id,role,content,locale) VALUES (%s,%s,'user','Previous local question','en')",(owner,ident))
    monkeypatch.setenv("SMARTCAMPUS_AUTO_BROAD_CF","1")
    monkeypatch.setattr(auto_turns,"get_assistant_service",lambda *_:pytest.fail("unexpected sender"))
    from backend.app.services.assistant import auto_broad_cf
    monkeypatch.setattr(auto_broad_cf,"ask_auto_cf_only",lambda *_a,**_kw:pytest.fail("unexpected wire"))
    path=f"/threads/{ident}/turns"
    question=dict(question="How is the final grade calculated?",locale="en",document_id=str(doc))
    old_key={"Idempotency-Key":str(uuid4())}
    denied=client.post(path,json=question,headers=old_key).json()["data"]
    assert denied["state"]=="needs_input" and denied["next_action"]=="choose_source"
    assert denied["budget"]=="none" and denied["route"]=="none"

    endpoint=f"/documents/{doc}/syllabus"
    key={"Idempotency-Key":str(uuid4())}
    def mark(body=None,headers=None):
        return client.patch(endpoint,json={"syllabus":True} if body is None else body,headers=headers or key)
    assert mark({"syllabus":False}).status_code==422
    assert mark({"syllabus":"true"}).status_code==422
    assert mark({"syllabus":True,"owner":owner}).status_code==422
    actor[0]=other
    assert mark().status_code==404
    actor[0]=owner
    with psycopg.connect(dsn) as db:
        db.execute("UPDATE public.auth_profiles SET consent_version='stale-fixture' WHERE owner_key=%s",(owner,))
    assert mark().status_code==403
    with psycopg.connect(dsn) as db:
        db.execute("""UPDATE public.auth_profiles SET consent_version=(SELECT current_version FROM public.consent_policy)
                      WHERE owner_key=%s""",(owner,))
        manifest=db.execute("""SELECT chunk_count,text_sha256 FROM smartcampus_private.document_text_manifests
                               WHERE document_id=%s""",(doc,)).fetchone()
        db.execute("DELETE FROM smartcampus_private.document_text_manifests WHERE document_id=%s",(doc,))
    assert mark().status_code==409
    with psycopg.connect(dsn) as db:
        db.execute("""INSERT INTO smartcampus_private.document_text_manifests
            (owner_key,document_id,chunk_count,text_sha256) VALUES (%s,%s,%s,%s)""",(owner,doc,*manifest))
        db.execute("UPDATE public.documents SET ingestion_status='processing' WHERE id=%s",(doc,))
    assert mark().status_code==409
    with psycopg.connect(dsn) as db:
        db.execute("UPDATE public.documents SET ingestion_status='ready' WHERE id=%s",(doc,))
        # Owner profile lock, exact Auto/assistant advisory locks and busy
        # check prevent classification changing under a generating turn.
        pending=uuid4()
        db.execute("""INSERT INTO smartcampus_private.auto_chat_turns
            (owner_key,thread_id,request_key,fingerprint,document_id,question,locale,state,route,budget)
            VALUES (%s,%s,%s,%s,%s,'Pending fixture','en','generating','none','none')""",
            (owner,ident,pending,"b"*64,doc))
    assert mark().status_code==409
    with psycopg.connect(dsn) as db:
        db.execute("UPDATE smartcampus_private.auto_chat_turns SET state='rejected' WHERE request_key=%s",(pending,))
        def preserved(db):
            return [db.execute(sql).fetchall() for sql in (
                "SELECT * FROM smartcampus_private.document_text_manifests",
                "SELECT * FROM public.document_chunks ORDER BY id",
                "SELECT * FROM public.messages ORDER BY id",
                "SELECT * FROM public.upload_intents ORDER BY id",
                "SELECT * FROM public.upload_processing_attempts",
                "SELECT * FROM public.ai_usage_ledger",
                "SELECT * FROM smartcampus_private.assistant_usage_daily",
                "SELECT * FROM smartcampus_private.activity_receipts",
                "SELECT * FROM smartcampus_private.assistant_consents")]
        before=preserved(db)
    saved=mark()
    assert saved.status_code==200,saved.text
    expected={"id":str(doc),"version":1,"status":"ready","is_syllabus":True}
    assert saved.json()["data"]==expected
    assert mark().json()["data"]==expected
    assert mark(headers={"Idempotency-Key":str(uuid4())}).json()["data"]==expected
    with psycopg.connect(dsn) as db:
        assert preserved(db)==before
        assert db.execute("SELECT is_syllabus,source_sha256,ingestion_status FROM public.documents WHERE id=%s",(doc,)).fetchone()==(True,"a"*64,"ready")
    # Old failed turn stays failed; a new explicitly asked question succeeds
    # under the same selected document without silently replaying old input.
    assert client.post(path,json=question,headers=old_key).json()["data"]==denied
    fresh=client.post(path,json=question,headers={"Idempotency-Key":str(uuid4())}).json()["data"]
    assert (fresh["state"],fresh["route"],fresh["budget"])==("completed","local","local_zero"),fresh
    history=client.get(f"/threads/{ident}/messages").json()["data"]["items"]
    assert len(history)==3 and history[0]["text"]=="Previous local question"
    assert all(x+"%" in history[-1]["text"] for x in ("20","35","45"))
    assert len(history[-1]["citations"])>=3
    with psycopg.connect(dsn) as db:
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_attempts").fetchone()==(0,)
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_operations").fetchone()==(0,)
        # Real session is still required even to replay a valid declaration.
        db.execute("DELETE FROM auth.sessions WHERE id=%s",(sessions[owner],))
    assert mark().status_code in (401,403)
