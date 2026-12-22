"""Consent and preparation on the actual migrated Unix-socket workspace, without providers."""
from contextlib import contextmanager
from time import time
from uuid import uuid4

import psycopg
import pytest

from backend.app.data.assistant_pg import (
    PostgresAssistant, RecipientNotice, _notice, _write_consent, prepare_request,
)
from backend.app.data.workspace_pg import transaction
from backend.app.routes.session import verified_claims
from backend.app.routes.v2.assistant import AssistantFailure, AssistantQuestion, ConsentWrite
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401


MODEL = "z-ai/glm-5.3:free"
OWNER = "22222222-2222-4222-8222-222222222222"
OTHER = "44444444-4444-4444-8444-444444444444"
POLICY = {"verified-test": RecipientNotice("openrouter", MODEL, "Test Operator", "Synthetic policy summary.")}


def assert_code(fn, code):
    with pytest.raises(AssistantFailure) as caught:
        fn()
    assert caught.value.code == code



def test_disabled_acceptance_and_changed_key_have_zero_writes():
    class Cursor:
        def __init__(self, value):
            self.value = value

        def fetchone(self):
            return self.value

    class ReadOnly:
        def __init__(self, receipt=None):
            self.receipt = receipt

        def execute(self, sql, args):
            assert sql.strip().startswith("SELECT fingerprint,result")
            return Cursor(self.receipt)

    request = ConsentWrite(accepted=True, notice_version="version-1", include_tasks=False)
    assert_code(lambda: _write_consent(ReadOnly(), actor=OWNER, key=uuid4(), payload=request,
                                      approved_notices=POLICY, dispatch_ready=False), "assistant_disabled")
    assert_code(lambda: _write_consent(ReadOnly({"fingerprint":"previous","result":{}}), actor=OWNER,
                                      key=uuid4(), payload=request, approved_notices=POLICY,
                                      dispatch_ready=False), "idempotency_conflict")


def test_notice_binds_ordered_verified_recipients_and_versions():
    class Rows:
        def __init__(self, sequence):
            self.sequence = sequence

        def fetchone(self):
            return self.sequence[0]

        def fetchall(self):
            return self.sequence

    class KnownProviders:
        def execute(self, sql, args=()):
            if "assistant_config" in sql:
                return Rows([{"rollout":"all","notice_version":"base-v1"}])
            assert "NOT synthetic_only" in sql and "valid_until>statement_timestamp()" in sql
            return Rows([
                {"provider":"cloudflare","model":"@cf/zai-org/glm-4.7-flash","operator":"CF","recipient_id":"cf"},
                {"provider":"openrouter","model":MODEL,"operator":"Test Operator","recipient_id":"verified-test"},
                {"provider":"groq","model":"openai/gpt-oss-120b","operator":"Undisclosed","recipient_id":"g"},
            ])

    from dataclasses import replace
    cf = RecipientNotice("cloudflare","@cf/zai-org/glm-4.7-flash","CF","Verified here.")
    valid = {**POLICY, "cf": cf}
    original = _notice(KnownProviders(), OWNER, valid)
    assert original.recipient_ids == ("verified-test", "cf")
    assert original.version == _notice(KnownProviders(), OWNER, dict(reversed(list(valid.items())))).version
    assert original.version != _notice(KnownProviders(), OWNER, {**valid, "cf": replace(cf, summary="New terms")}).version
    assert _notice(KnownProviders(), OWNER, {**valid, "cf": replace(cf, operator="Wrong")}).recipient_ids == ("verified-test",)


def test_pg_groundwork_isolated_and_idempotent(monkeypatch, synthetic_chat_cluster):
    dsn = synthetic_chat_cluster
    # Test fixture DSN is a temporary Unix socket; application uses actual API role.
    monkeypatch.setenv("SMARTCAMPUS_DATABASE_URL", psycopg.conninfo.make_conninfo(dsn, user="sc_preview_login"))
    monkeypatch.delenv("VERCEL", raising=False)
    session = {owner: str(uuid4()) for owner in (OWNER, OTHER)}
    course, other_course, thread, doc, other_doc = (uuid4() for _ in range(5))
    with psycopg.connect(dsn) as db:
        db.execute("SELECT smartcampus_private.configure_assistant_api_grants()")
        db.execute("SELECT smartcampus_private.configure_document_text_manifest_grants()")
        for account, sid in session.items():
            db.execute("INSERT INTO auth.sessions VALUES (%s,%s,now()+interval '1 hour')", (sid, account))
            db.execute("""
                UPDATE public.auth_profiles SET verified_consent=true,consent_accepted_at=now(),
                consent_version=(SELECT current_version FROM public.consent_policy) WHERE owner_key=%s
                """, (account,))
        db.execute("INSERT INTO public.courses(id,owner_key,title) VALUES (%s,%s,'Test'),(%s,%s,'Neighbor')",
                   (course, OWNER, other_course, OTHER))
        db.execute("INSERT INTO public.threads(id,owner_key,course_id,title) VALUES (%s,%s,%s,'Chat')",
                   (thread, OWNER, course))
        db.execute("""
            INSERT INTO public.documents(id,owner_key,course_id,title,ingestion_status)
            VALUES (%s,%s,%s,'Synthetic','ready'),(%s,%s,%s,'Neighbor','ready')
            """, (doc, OWNER, course, other_doc, OTHER, other_course))
        for index, chunk in enumerate(("First Cyrillic: Баллы", "End of the actual table: final is 40%.")):
            db.execute("""
                INSERT INTO public.document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt)
                VALUES (%s,%s,%s,%s,%s,%s)
                """, (uuid4(), OWNER, doc, index, f"p{index+1}", chunk))
        db.execute("""
            INSERT INTO smartcampus_private.assistant_provider_policy
            (provider,model,operator,recipient_id,approved,synthetic_only,verified_free,privacy_verified,
             account_verified,valid_until,quota_scope,max_input_tokens,context_tokens,max_output_tokens)
            VALUES ('openrouter',%s,'Test Operator','verified-test',true,false,true,true,true,now()+interval '1 hour',
                    'test',24000,32000,2000)
            """, (MODEL,))
        db.execute("UPDATE smartcampus_private.assistant_config SET rollout='all'")

    @contextmanager
    def auth(actor):
        now = int(time())
        token = verified_claims.set(dict(sub=actor, session_id=session[actor], exp=now+3600, iat=now,
            role="authenticated", aud="authenticated", iss="https://staging.supabase.co/auth/v1",
            is_anonymous=False, amr=[{"method":"oauth","timestamp":now}]))
        try:
            yield
        finally:
            verified_claims.reset(token)

    service = PostgresAssistant(POLICY)
    accept_key, revoke_key, send_key = uuid4(), uuid4(), uuid4()
    doc_body = AssistantQuestion.model_validate(dict(question="How many points?", locale="en", document_id=str(doc)))

    def prepare(overrides=None, actor=OWNER):
        return prepare_request(actor=actor, key=send_key, thread_id=thread, payload=overrides or doc_body,
                               approved_notices=POLICY, dispatch_ready=True)

    with auth(OWNER):
        advertised = service.status(actor=OWNER)
        assert advertised.available is False and not advertised.consent.accepted and advertised.used == 0
        assert advertised.recipients[0].operator == "Test Operator"
        payload = ConsentWrite(accepted=True, notice_version=advertised.notice_version, include_recent_context=True)
        assert_code(lambda: service.consent(actor=OWNER, key=accept_key, payload=payload), "assistant_disabled")
        assert_code(prepare, "assistant_consent_required")
        with transaction(OWNER, consent=False) as db:
            result = _write_consent(db, actor=OWNER, key=accept_key, payload=payload,
                                    approved_notices=POLICY, dispatch_ready=True)
        assert result.consent.accepted and result.available
        first = prepare()
        assert first.source.full_text == "First Cyrillic: Баллы\nEnd of the actual table: final is 40%."
        assert first.include_recent_context is False and first.source.coverage == "legacy_contiguous_only"
        assert all(x not in repr(first) for x in ("How many", "Баллы", "Last line"))
        assert_code(lambda: prepare(doc_body.model_copy(update={"document_id": other_doc})), "resource_missing")
        changed_prose = {"verified-test": RecipientNotice("openrouter", MODEL, "Test Operator", "New terms.")}
        with transaction(OWNER, consent=False) as db:
            assert _notice(db, OWNER, changed_prose).version != first.notice_version
    with auth(OTHER):
        assert not service.status(actor=OTHER).consent.accepted
        assert_code(lambda: prepare(actor=OTHER), "resource_missing")

    with psycopg.connect(dsn) as db:
        db.execute("UPDATE smartcampus_private.assistant_config SET rollout='off'")
        db.execute("UPDATE public.auth_profiles SET verified_consent=false,consent_version=NULL,consent_accepted_at=NULL WHERE owner_key=%s",
                   (OWNER,))

    from backend.app.services.assistant.production_binding import production_revoke_only_assistant
    from backend.tests.test_assistant_production_binding import revocation_fixture

    environment, revocation_pin = revocation_fixture()
    cold = production_revoke_only_assistant(environment, authorization=revocation_pin)
    assert cold is not None
    with auth(OWNER):
        stale_status = cold.status(actor=OWNER)
        assert stale_status.available is False and stale_status.consent.has_unrevoked
        assert not stale_status.recipients and stale_status.used is None
        revoke = ConsentWrite(accepted=False, notice_version="previous-client-v1")
        status = cold.consent(actor=OWNER, key=revoke_key, payload=revoke)
        assert status.available is False and not status.consent.accepted and status.used is None
        assert not cold.consent(actor=OWNER, key=revoke_key, payload=revoke).consent.accepted
        assert_code(lambda: cold.consent(actor=OWNER, key=accept_key, payload=revoke), "idempotency_conflict")
        # The old acceptance key cannot revive the now-invalid, revoked consent.
        with transaction(OWNER, consent=False) as db:
            assert not _write_consent(db, actor=OWNER, key=accept_key, payload=payload,
                                      approved_notices=POLICY, dispatch_ready=True).consent.accepted

    with psycopg.connect(dsn) as db:
        assert db.execute("SELECT count(*) FROM smartcampus_private.workspace_requests").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_consents WHERE revoked_at IS NOT NULL"
                          ).fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_operations").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_attempts").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM public.messages").fetchone()[0] == 0
