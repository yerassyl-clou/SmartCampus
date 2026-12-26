"""Fresh production votes must commit under the exact release authority."""
from contextlib import contextmanager
import time
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import pytest

from backend.app.data import assistant_pg as consent
from backend.app.data.assistant_release_pg import ReleaseSequencePin
from backend.app.routes.session import verified_claims
from backend.app.routes.v2.assistant import AssistantFailure, ConsentWrite
from backend.app.services.assistant import service
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401


DEPLOYMENT = "dpl_SyntheticConsent2026"
PIN = ReleaseSequencePin(DEPLOYMENT, 8, 3, 4_100_000_000)
ACCEPT = ConsentWrite(accepted=True, notice_version="reviewed-v1")
WITHDRAW = ConsentWrite(accepted=False, notice_version="old-notice")
NOTICE = SimpleNamespace(rollout="allowlist", version=ACCEPT.notice_version, recipient_ids=("reviewed-cf",))
EXPECTED_GUARD = ("guard", (DEPLOYMENT, 8, 3, PIN.expires_at))


class Journal:
    def __init__(self, *, rollout="allowlist", latest=(8, 3), locked_fresh=True, vote_fresh=True, replay=False):
        self.rollout = rollout
        self.latest = latest
        self.locked_fresh = locked_fresh
        self.vote_fresh = vote_fresh
        self.replay = replay
        self.events = []
        self.pending = []
        self.committed = []

    @contextmanager
    def transaction(self, _actor, *, consent):
        assert consent is False  # Withdrawal still works without base consent.
        self.events.append("begin")
        try:
            yield self
        except Exception:
            self.pending.clear()
            self.events.append("rollback")
            raise
        else:
            self.committed.extend(self.pending)
            self.pending.clear()
            self.events.append("commit")

    def execute(self, query, args):
        if "SELECT fingerprint,result" in query:
            event = "existing receipt"
            fingerprint = consent._hash(["POST", "/api/v2/assistant/consent", ACCEPT.model_dump(mode="json")])
            row = {"fingerprint": fingerprint, "result": {"assistant_consent": True}} if self.replay else None
        elif "assistant_lock_release_approvals" in query:
            assert "WITH locked AS MATERIALIZED" in query and "clock_timestamp() <" in query
            event = ("guard", args)
            row = {"admitted": self.rollout != "off" and self.locked_fresh and args[1:3] == self.latest}
        elif "INSERT INTO smartcampus_private.assistant_consents" in query:
            assert "RETURNING clock_timestamp() <" in query
            event = ("vote", args[-1])
            self.pending.append("vote")
            row = {"release_fresh": self.vote_fresh}
        elif "UPDATE smartcampus_private.assistant_consents" in query:
            event, row = "withdraw", None
            self.pending.append("withdraw")
        elif "INSERT INTO smartcampus_private.workspace_requests" in query:
            event, row = "receipt", None
            self.pending.append("receipt")
        else:
            pytest.fail("Unexpected consent query")
        self.events.append(event)
        return SimpleNamespace(fetchone=lambda: row)


def subject(monkeypatch, journal, *, production=True, pin=PIN):
    def notice(db, *_args):
        assert db is journal
        journal.events.append("fresh notice")
        return NOTICE

    monkeypatch.setattr(consent, "_notice", notice)
    monkeypatch.setattr(consent, "_primary_consent", lambda *_: True)
    monkeypatch.setattr(consent, "_status", lambda *_args, **_kw: "current status")
    monkeypatch.setattr(service, "transaction", journal.transaction)
    return service.SynchronousAssistant({"reviewed-cf": object()}, None, hooks_factory=None,
                                        enabled=True, production_scope=production, release_pin=pin)


def write(sut, payload=ACCEPT):
    return sut.consent(actor=str(uuid4()), key=uuid4(), payload=payload)


def test_valid_positive_authority_locks_before_the_vote_and_receipt(monkeypatch):
    journal = Journal()
    assert write(subject(monkeypatch, journal)) == "current status"
    assert journal.events == ["begin", "existing receipt", EXPECTED_GUARD, "fresh notice",
                              ("vote", PIN.expires_at), "receipt", "commit"]
    assert journal.committed == ["vote", "receipt"]


@pytest.mark.parametrize("denied", [{"rollout": "off"}, {"latest": (9, 3)}, {"latest": (8, 4)},
                                      {"locked_fresh": False}])
def test_off_sequence_change_or_expiry_after_release_lock_denies_before_any_write(monkeypatch, denied):
    journal = Journal(**denied)
    with pytest.raises(AssistantFailure) as error:
        write(subject(monkeypatch, journal))
    assert error.value.code == "assistant_disabled"
    assert journal.events == ["begin", "existing receipt", EXPECTED_GUARD, "rollback"]
    assert not journal.committed


def test_expiry_while_upsert_waits_rolls_back_vote_without_receipt(monkeypatch):
    journal = Journal(vote_fresh=False)
    with pytest.raises(AssistantFailure) as error:
        write(subject(monkeypatch, journal))
    assert error.value.code == "assistant_disabled"
    assert journal.events == ["begin", "existing receipt", EXPECTED_GUARD, "fresh notice",
                              ("vote", PIN.expires_at), "rollback"]
    assert not journal.committed


def test_unpinned_production_never_records_a_vote(monkeypatch):
    journal = Journal()
    with pytest.raises(AssistantFailure) as error:
        write(subject(monkeypatch, journal, pin=None))
    assert error.value.code == "assistant_disabled"
    assert journal.events == ["begin", "existing receipt", "rollback"]
    assert not journal.committed


def test_withdrawal_and_idempotent_readback_never_require_issue_authority(monkeypatch):
    journal = Journal(rollout="off", locked_fresh=False)
    assert write(subject(monkeypatch, journal), WITHDRAW) == "current status"
    assert journal.events == ["begin", "existing receipt", "withdraw", "receipt", "commit"]
    assert journal.committed == ["withdraw", "receipt"]

    already_voted = Journal(replay=True, locked_fresh=False, latest=(12, 9))
    assert write(subject(monkeypatch, already_voted)) == "current status"
    assert already_voted.events == ["begin", "existing receipt", "commit"]
    assert not already_voted.committed


def test_preview_vote_remains_unbound_from_the_production_ledger(monkeypatch):
    journal = Journal(locked_fresh=False, vote_fresh=False)
    assert write(subject(monkeypatch, journal, production=False, pin=None)) == "current status"
    assert journal.events == ["begin", "existing receipt", "fresh notice", ("vote", None), "receipt", "commit"]
    assert journal.committed == ["vote", "receipt"]


def test_database_authority_applies_to_fresh_votes_but_never_withdrawal(monkeypatch, synthetic_chat_cluster):
    # Real migrated disposable DB; capsules are deliberately opaque test
    # strings because the composition supplies the independently verified pin.
    dsn = synthetic_chat_cluster
    monkeypatch.setenv("SMARTCAMPUS_DATABASE_URL", psycopg.conninfo.make_conninfo(dsn, user="sc_preview_login"))
    monkeypatch.delenv("VERCEL", raising=False)
    actor, session = "22222222-2222-4222-8222-222222222222", str(uuid4())
    model = "@cf/zai-org/glm-4.7-flash"
    notices = {"reviewed-cf": consent.RecipientNotice("cloudflare", model, "cloudflare", "Fixture only")}
    with psycopg.connect(dsn) as db:
        db.execute("SELECT smartcampus_private.configure_assistant_api_grants()")
        db.execute("SELECT smartcampus_private.configure_assistant_release_lock_grants()")
        db.execute("INSERT INTO auth.sessions VALUES (%s,%s,now()+interval '1 hour')", (session, actor))
        db.execute("""
            UPDATE public.auth_profiles SET verified_consent=true,consent_accepted_at=now(),
              consent_version=(SELECT current_version FROM public.consent_policy) WHERE owner_key=%s
        """, (actor,))
        db.execute("""
            INSERT INTO smartcampus_private.assistant_provider_policy
              (provider,model,operator,recipient_id,approved,synthetic_only,verified_free,privacy_verified,
               account_verified,valid_until,quota_scope,max_input_tokens,context_tokens,max_output_tokens)
            VALUES ('cloudflare',%s,'cloudflare','reviewed-cf',true,false,true,true,true,
                    now()+interval '1 hour','fixture',80000,131072,2000)
        """, (model,))
        db.execute("UPDATE smartcampus_private.assistant_config SET rollout='all'")
        db.execute("""
            INSERT INTO smartcampus_private.assistant_release_approvals VALUES
              (%s,'issue',8,false,'fixture.issue.allow'),(%s,'revoke',3,false,'fixture.revoke.allow')
        """, (DEPLOYMENT, DEPLOYMENT))

    def sut(pin):
        return service.SynchronousAssistant(notices, None, hooks_factory=None, enabled=True,
                                            production_scope=True, release_pin=pin)

    now = int(time.time())
    claims = verified_claims.set(dict(sub=actor, session_id=session, exp=now+3600, iat=now,
        role="authenticated", aud="authenticated", iss="https://staging.supabase.co/auth/v1",
        is_anonymous=False, amr=[{"method": "oauth", "timestamp": now}]))
    try:
        live_pin = ReleaseSequencePin(DEPLOYMENT, 8, 3, now+3600)
        svc = sut(live_pin)
        proposed = ConsentWrite(accepted=True, notice_version=svc.status(actor=actor).notice_version)
        with pytest.raises(AssistantFailure, match="assistant_disabled"):
            sut(ReleaseSequencePin(DEPLOYMENT, 8, 3, now-1)).consent(actor=actor, key=uuid4(), payload=proposed)
        accepted_key = uuid4()
        assert svc.consent(actor=actor, key=accepted_key, payload=proposed).consent.accepted
        with psycopg.connect(dsn) as db:
            db.execute("""
                INSERT INTO smartcampus_private.assistant_release_approvals VALUES (%s,'issue',9,true,NULL)
            """, (DEPLOYMENT,))
        with pytest.raises(AssistantFailure, match="assistant_disabled"):
            svc.consent(actor=actor, key=uuid4(), payload=proposed)
        with psycopg.connect(dsn) as db:
            db.execute("UPDATE smartcampus_private.assistant_config SET rollout='off'")
            db.execute("""
                UPDATE public.auth_profiles SET verified_consent=false,consent_version=NULL,consent_accepted_at=NULL
                WHERE owner_key=%s
            """, (actor,))
        assert not svc.consent(actor=actor, key=uuid4(), payload=WITHDRAW).consent.has_unrevoked
        assert not svc.consent(actor=actor, key=accepted_key, payload=proposed).consent.has_unrevoked
    finally:
        verified_claims.reset(claims)

    with psycopg.connect(dsn) as db:
        assert db.execute("SELECT count(*) FROM smartcampus_private.workspace_requests").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_consents WHERE revoked_at IS NOT NULL"
                          ).fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_attempts").fetchone()[0] == 0


def test_shared_pause_guard_runs_under_existing_release_locks_before_vote(monkeypatch):
    journal = Journal()
    subject(monkeypatch, journal)

    def denied(db):
        assert db is journal
        journal.events.append("signed lane paused")
        return False

    with pytest.raises(AssistantFailure), journal.transaction(str(uuid4()), consent=False):
        consent._write_consent(journal, actor=str(uuid4()), key=uuid4(), payload=ACCEPT,
            approved_notices={"reviewed-cf": object()}, dispatch_ready=True, production_scope=True,
            release_pin=PIN, positive_guard=denied)

    assert journal.events == ["begin", "existing receipt", EXPECTED_GUARD, "signed lane paused", "rollback"]
    assert not journal.committed


def test_shared_pause_guard_does_not_restrict_withdrawal(monkeypatch):
    journal = Journal()
    subject(monkeypatch, journal)
    with journal.transaction(str(uuid4()), consent=False):
        consent._write_consent(journal, actor=str(uuid4()), key=uuid4(), payload=WITHDRAW,
            approved_notices={"reviewed-cf": object()}, dispatch_ready=False, production_scope=True,
            release_pin=PIN, positive_guard=lambda db: pytest.fail("revocation consulted optional lane"))
    assert journal.committed == ["withdraw", "receipt"]
