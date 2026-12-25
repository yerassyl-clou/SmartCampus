"""Native exact phase-2 Groq + canonical operations; no provider sockets."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from time import time
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import HTTPException

from backend.app.data.workspace_pg import transaction
from backend.app.routes.session import verified_claims
from backend.app.routes.v2 import pg_chat
from backend.app.services.assistant import production_bootstrap, release_resolver
from backend.app.services.assistant.release_capsule import AUDIENCES, HEADER_TYPES, PinnedPublicKey
from backend.app.services.ordinary_groq_authority import FIXED,NOTICE_SHA256,PURPOSE,canonical
from backend.tests.test_assistant_release_capsule import Ed25519PrivateKey,jwt
from backend.tests.test_assistant_release_resolver import lab  # noqa: F401
from backend.tests.test_groq_chat import KEY, _clear_minute, _mock_http_client, _production_config, _seed_chat, _wire
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401

ROOT=Path(__file__).resolve().parents[2]
OPS=ROOT/"database/supabase/operations"


def digest(value):
    return sha256(value.encode()).hexdigest()


def join_phase2(monkeypatch,dsn,lab):
    import psycopg

    # Restore the real API seam: older isolated unit fixtures inject contract
    # doubles, while this pass uses actual candidate SQL and signature logic.
    verify=pg_chat._ordinary_release_pin
    live=pg_chat._ordinary_release_still_live
    able=pg_chat._ordinary_payload_is_eligible
    original={name:getattr(pg_chat,name) for name in (
        "_ordinary_recipient_grant","_find_recipient_epoch","_bind_recipient_receipt",
        "_recipient_live","lock_release_pin","_settle_recipient_only")}
    seeded=_seed_chat(monkeypatch,dsn)
    request,question,actor,thread,chunk,document,_,token=seeded
    _production_config(monkeypatch,dsn)
    monkeypatch.setattr(pg_chat,"_ordinary_release_pin",verify)
    monkeypatch.setattr(pg_chat,"_ordinary_release_still_live",live)
    monkeypatch.setattr(pg_chat,"_ordinary_payload_is_eligible",able)
    for name,real in original.items():
        monkeypatch.setattr(pg_chat,name,real)
    target=lab.tokens.target
    monkeypatch.setenv("VERCEL_DEPLOYMENT_ID",target.vercel_deployment_id)
    monkeypatch.setenv("VERCEL_GIT_COMMIT_SHA",target.git_sha)
    monkeypatch.setenv("SMARTCAMPUS_PRODUCTION_SUPABASE_REF",target.production_supabase_ref)
    monkeypatch.setenv("SMARTCAMPUS_PREVIEW_SUPABASE_REF",target.preview_supabase_ref)
    monkeypatch.setenv("SMARTCAMPUS_SUPABASE_URL",f"https://{target.production_supabase_ref}.supabase.co")
    writer=pg_chat._ordinary_groq_writer()
    assert writer.secret==KEY
    def choose_base(env,current_actor,*,ordinary_only):
        # Platform identity ingress is separately tested with real fixture JWT
        # in production_bootstrap tests. Here the base resolver verifies actual
        # Ed25519 capsules from the restricted real PG latest-row function.
        assert env["VERCEL_DEPLOYMENT_ID"]==target.vercel_deployment_id and current_actor==actor and ordinary_only
        return lab.svc
    monkeypatch.setattr(production_bootstrap,"resolve_production",choose_base)
    lab.svc._read_approval=release_resolver.read_latest_release_approval
    # Exercise the old native receipts in this synthetic, historical
    # compatibility fixture only. The real R2 production entry rejects this
    # legacy recipient; its negative verification is separately tested.
    def historical_recipient(actor,writer):
        grant=lab.svc.ordinary_recipient_pin(actor,writer.tag,writer.key_digest)
        return grant if pg_chat._ordinary_recipient_matches(writer,grant) else None
    monkeypatch.setattr(pg_chat,"_ordinary_recipient_grant",historical_recipient)
    try:
        with psycopg.connect(dsn,autocommit=True) as owner:
            assert owner.info.host.startswith(("/private/tmp/sc-chat.","/tmp/sc-chat."))
            assert owner.execute("SHOW listen_addresses").fetchone()==("",)
            # Fresh closed-stage orders local workspace role after migrations.
            # Run the exact existing reconciler as the owner, like the
            # admission preflight; do not broaden the fixture's role grants.
            owner.execute("SELECT smartcampus_private.configure_assistant_release_approval_grants()")
            owner.execute("SELECT smartcampus_private.configure_assistant_release_lock_grants()")
            for path in ("personal_external_meter_candidate.sql","ordinary_groq_public_eligibility.sql",
                         "ordinary_groq_recipient_scope.sql"):
                owner.execute((OPS/path).read_text(),prepare=False)
            assert owner.execute("SELECT phase FROM smartcampus_personal.activation").fetchone()==("dormant",)
            assert owner.execute("SELECT count(*) FROM smartcampus_private.ordinary_groq_payload_permits").fetchone()==(0,)
            owner.execute("UPDATE smartcampus_private.assistant_config SET rollout='all'")
            for purpose,row in lab.reader.rows.items():
                owner.execute("""INSERT INTO smartcampus_private.assistant_release_approvals
                      (deployment_id,purpose,sequence,capsule) VALUES(%s,%s,%s,%s)""",
                      (target.vercel_deployment_id,purpose,row["sequence"],row["capsule"]))
            owner.execute("""UPDATE smartcampus_private.ordinary_groq_policy SET enforced=true,
                free_no_paid_verified=true,ordinary_privacy_verified=true,account_tag=%s,
                production_deployment_id=%s,production_git_sha=%s,production_ref=%s,production_key_sha256=%s,
                evidence_sha256=repeat('e',64),verified_at=clock_timestamp()-interval '20 seconds',
                valid_until=clock_timestamp()+interval '40 minutes',
                verified_rpd=100,verified_rpm=10,verified_tpd=200000,verified_tpm=8000,
                external_rpd_bound=1,external_rpm_bound=1,external_tpd_bound=1500,external_tpm_bound=1500""",
                (writer.tag,writer.deployment_id,writer.git_sha,writer.production_ref,writer.key_digest))
            # The private third purpose uses a truly separate fixture key.
            # Generic issue/revoke approval remains necessary for the host seal.
            sign=Ed25519PrivateKey.generate()
            now=int(time())
            lab.svc._keyring[PURPOSE]=PinnedPublicKey(PURPOSE,sign.public_key(),now-3600,now+7200)
            manifest=canonical({**FIXED,"notice_sha256":NOTICE_SHA256,"proof_class":"synthetic_nonpersonal",
                "evidence_sha256":"e"*64,"account_tag":writer.tag,"key_sha256":writer.key_digest})
            claims={**lab.tokens.claims("issue"),"purpose":PURPOSE,"aud":AUDIENCES[PURPOSE],
                    "sequence":9,"attestation_sha256":digest(manifest)}
            token_jwt=jwt.encode(claims,sign,algorithm="EdDSA",headers={"kid":PURPOSE,"typ":HEADER_TYPES[PURPOSE]})
            owner.execute("""INSERT INTO smartcampus_private.ordinary_groq_recipient_approvals
                         VALUES(%s,9,false,%s,%s)""",(writer.deployment_id,token_jwt,manifest))
            historic=uuid4()
            owner.execute("""INSERT INTO public.ai_usage_ledger(operation_id,actor_class,subject_key,almaty_day,
                    reserved_tokens,state,send_started_at,dispatch_almaty_day,charged_tokens,outcome_code)
                VALUES(%s,'registered',%s,(now() at time zone 'Asia/Almaty')::date,
                    1500,'settled',now()-interval '90 seconds',(now() at time zone 'Asia/Almaty')::date,91,'groq')""",
                (historic,actor))
            # An old local receipt earns no external unit during backfill.
            owner.execute("""INSERT INTO public.ai_usage_ledger(operation_id,actor_class,subject_key,almaty_day,
                    reserved_tokens,state,send_started_at,dispatch_almaty_day,charged_tokens,outcome_code)
                VALUES(%s,'registered',%s,(now() at time zone 'Asia/Almaty')::date,
                    100,'settled',now()-interval '90 seconds',(now() at time zone 'Asia/Almaty')::date,0,'local_extractive')""",
                (uuid4(),actor))
            cfg=(writer.deployment_id,writer.git_sha,writer.production_ref,7,7)
            assert owner.execute("""SELECT smartcampus_personal.activate_first(
                %s,%s,%s,%s,%s,clock_timestamp()+interval '20 minutes',true,true)""", cfg).fetchone()==(1,)
            assert owner.execute("""SELECT has_table_privilege('smartcampus_workspace_api',
                'smartcampus_private.ordinary_groq_payload_permits','INSERT')""").fetchone()==(False,)
            assert owner.execute("""SELECT operation_id FROM smartcampus_personal.operation
               WHERE actor=%s AND origin='ordinary'""",(actor,)).fetchall()==[(historic,)]
    except Exception:
        verified_claims.reset(token)
        raise
    return seeded,writer,cfg


def approve(owner,seeded,writer):
    _,question,actor,_,chunk,document,_,_=seeded
    full,=owner.execute("SELECT excerpt FROM document_chunks WHERE id=%s",(chunk,)).fetchone()
    owner.execute("""INSERT INTO smartcampus_private.ordinary_groq_payload_permits(
      actor,document_id,chunk_id,locale,question_sha256,quote_sha256,chunk_sha256,
      deployment_id,git_sha,production_ref,proof_class,evidence_sha256,approved_at,expires_at)
    VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'synthetic_nonpersonal',repeat('f',64),
      clock_timestamp(),clock_timestamp()+interval '10 minutes')""",
      (actor,document,chunk,question.locale,digest(question.question),digest("Quiz due Monday."),digest(full),
       writer.deployment_id,writer.git_sha,writer.production_ref))


def grant_recipient(actor,accepted=True,key=None):
    request=SimpleNamespace(method="POST",url=SimpleNamespace(path="/chat/privacy/groq"),
                            state=SimpleNamespace(request_id="recipient-test"))
    body=pg_chat.OrdinaryGroqConsent(accepted=accepted,
       notice_version=pg_chat.GROQ_NOTICE if accepted else None,
       notice_sha256=pg_chat.GROQ_NOTICE_SHA256 if accepted else None)
    return pg_chat.write_ordinary_groq_privacy(request,body,key or uuid4(),actor)["data"]



def test_native_groq_offer_requires_current_grant_lane_policy_and_owned_source(monkeypatch,synthetic_chat_cluster,lab):
    import psycopg
    dsn=synthetic_chat_cluster
    seeded,writer,cfg=join_phase2(monkeypatch,dsn,lab)
    request,_,actor,_,_,_,_,token=seeded
    closed={"configured":False,"available":False,"accepted":False,"withdrawable":False}
    held=[]
    _mock_http_client(monkeypatch,lambda req: held.append(req))
    def status():
        return pg_chat.ordinary_groq_privacy(request,actor)["data"]
    try:
        assert status()==closed # valid signatures/lane, but no approved source yet
        with pytest.raises(HTTPException,match="provider_unavailable"):
            grant_recipient(actor)
        with psycopg.connect(dsn,autocommit=True) as owner:
            approve(owner,seeded,writer)
            assert status()["available"] is True
            request_key=uuid4()
            opt_in=grant_recipient(actor,key=request_key)
            assert opt_in["available"] is opt_in["accepted"] is opt_in["withdrawable"] is True
            # Active database proof is insufficient for a different runtime key.
            with monkeypatch.context() as scoped:
                scoped.setenv("SMARTCAMPUS_GROQ_PRODUCTION_KEY","gsk_"+"W"*64)
                wrong=status()
                assert wrong["available"] is wrong["accepted"] is False and wrong["withdrawable"] is True
                with pytest.raises(HTTPException,match="provider_unavailable"):
                    grant_recipient(actor)
            owner.execute("SELECT smartcampus_personal.set_lane_pause('groq',true)")
            paused=status()
            assert paused["available"] is paused["accepted"] is False and paused["withdrawable"] is True
            with pytest.raises(HTTPException,match="provider_unavailable"):
                grant_recipient(actor)
            assert grant_recipient(actor,False)==closed
            assert grant_recipient(actor,key=request_key)==closed
            with transaction(actor) as db:
                direct=db.execute("""SELECT smartcampus_private.ordinary_groq_write_consent(%s,%s,%s)
                  AS result""",(True,pg_chat.GROQ_NOTICE,pg_chat.GROQ_NOTICE_SHA256)).fetchone()
                assert direct["result"]=="unavailable"
            assert not held
    finally:
        verified_claims.reset(token)


def test_native_real_signed_groq_accepts_only_approved_exact_payload_and_charges_once(monkeypatch,synthetic_chat_cluster,lab):
    import psycopg
    dsn=synthetic_chat_cluster
    seeded,writer,_=join_phase2(monkeypatch,dsn,lab)
    request,question,actor,thread,chunk,document,_,token=seeded
    calls=[]
    def fake_wire(req):
        payload=b"".join(req.stream)   # Force real body fence even under MockTransport.
        assert payload==req.content
        calls.append(req)
        with psycopg.connect(dsn) as db:
            assert db.execute("SELECT state FROM smartcampus_personal.attempt WHERE origin='ordinary'").fetchall()==[("marked",)]
        return _wire(req,dsn,actor,chunk,document)
    _mock_http_client(monkeypatch,fake_wire)

    def grounded(q=None,key=None):
        res=pg_chat.send(request,thread,q or question,key or uuid4(),actor)["data"]
        assert res["citations"][0]["quote"]=="Quiz due Monday."
        return res

    try:
        with psycopg.connect(dsn,autocommit=True) as owner:
            grounded()  # Empty registry never sends.
            approve(owner,seeded,writer)
            _clear_minute(owner)
            grounded()  # Base workspace consent is not recipient consent.
            assert not calls
            assert grant_recipient(actor)["accepted"] is True
            _clear_minute(owner)
            owner.execute("UPDATE document_chunks SET excerpt=excerpt || ' Changed.' WHERE id=%s",(chunk,))
            grounded()  # Same selected quote but underlying source was changed.
            assert not calls
            owner.execute("UPDATE document_chunks SET excerpt='Quiz due Monday. Week 3' WHERE id=%s",(chunk,))
            _clear_minute(owner)
            key=uuid4()
            assert grounded(key=key)==grounded(key=key)
            assert len(calls)==1
            with transaction(actor) as db:
                own=db.execute("SELECT * FROM smartcampus_private.personal_usage()").fetchone()
                assert (own["daily_used"],own["daily_limit"],own["rolling_limit"])==(2,15,5)
            status=pg_chat.chat_usage(request,actor)["data"]
            assert (status["used"],status["daily_limit"])==(2,15)
            assert status["resets_at"].timestamp()%86400==19*3600
            assert owner.execute("""SELECT state,charged_tokens FROM ai_usage_ledger
                WHERE operation_id in (SELECT operation_id FROM smartcampus_personal.mark_binding WHERE origin='ordinary')""").fetchall()==[("settled",91)]
            assert owner.execute("SELECT state FROM smartcampus_personal.attempt WHERE origin='ordinary'").fetchall()==[("terminal",)]
            pin=pg_chat._ordinary_release_pin(actor,writer)
            assert pin.issue_sequence==pin.revoke_sequence==7
            legacy=uuid4()
            with pytest.raises(HTTPException,match="access_denied"):
                with transaction(actor) as stale:
                    pg_chat._bind_ordinary_marker_context(stale,writer,pin)
                    assert stale.execute("SELECT created FROM smartcampus_private.reserve_ai(%s,'registered',%s,1500)",
                                        (legacy,actor)).fetchone()["created"] is True
                    assert stale.execute("SELECT smartcampus_private.begin_ai_send(%s) AS ok",(legacy,)).fetchone()["ok"] is True
            assert owner.execute("SELECT count(*) FROM ai_usage_ledger WHERE operation_id=%s",(legacy,)).fetchone()==(0,)
    finally:
        verified_claims.reset(token)


@pytest.mark.parametrize("withdraw",["pause","lane_pause","permit","revoked_capsule","provider_policy"])
def test_native_real_groq_postcommit_withdrawal_before_body_is_held(monkeypatch,synthetic_chat_cluster,lab,withdraw):
    import httpcore
    import psycopg
    dsn=synthetic_chat_cluster
    seeded,writer,cfg=join_phase2(monkeypatch,dsn,lab)
    request,question,actor,thread,_,_,_,token=seeded
    hits=[]
    class NativeTLS(httpcore.NetworkStream):
        def start_tls(self,ssl_context,server_hostname=None,timeout=None):
            assert server_hostname=="api.groq.com" and ssl_context.check_hostname
            hits.append(1)
            with psycopg.connect(dsn,autocommit=True) as owner:
                assert owner.execute("SELECT state FROM smartcampus_personal.attempt").fetchall()==[("marked",)]
                if withdraw=="pause":
                    owner.execute("SELECT smartcampus_personal.pause()")
                elif withdraw=="lane_pause":
                    owner.execute("SELECT smartcampus_personal.set_lane_pause('groq',true)")
                elif withdraw=="permit":
                    owner.execute("UPDATE smartcampus_private.ordinary_groq_payload_permits SET revoked_at=clock_timestamp()")
                elif withdraw=="provider_policy":
                    owner.execute("UPDATE smartcampus_private.ordinary_groq_policy SET free_no_paid_verified=false")
                else:
                    owner.execute("""INSERT INTO smartcampus_private.assistant_release_approvals
                       (deployment_id,purpose,sequence,disabled,capsule) VALUES(%s,'issue',8,true,NULL)""",(cfg[0],))
            return self
        def write(self,buffer,timeout=None):
            pytest.fail("post-TLS withdrawal must not write Authorization headers or body")
        def read(self,max_bytes,timeout=None):
            pytest.fail("no response should be read for a denied network write")
        def close(self):
            pass
    class NativeBackend(httpcore.NetworkBackend):
        def connect_tcp(self,host,port,timeout=None,local_address=None,socket_options=None):
            assert (host,port)==("api.groq.com",443)
            return NativeTLS()
    monkeypatch.setattr(httpcore,"SyncBackend",NativeBackend)
    try:
        with psycopg.connect(dsn,autocommit=True) as owner:
            approve(owner,seeded,writer)
            assert grant_recipient(actor)["accepted"] is True
            key=uuid4()
            for _ in range(2):
                with pytest.raises(HTTPException,match="provider_unavailable"):
                    pg_chat.send(request,thread,question,key,actor)
            assert hits==[1]
            assert owner.execute("""SELECT state,charged_tokens FROM public.ai_usage_ledger
                WHERE operation_id in (SELECT operation_id FROM smartcampus_personal.mark_binding)""").fetchall()==[("uncertain",1500)]
            assert owner.execute("select state from smartcampus_personal.attempt").fetchall()==[("uncertain",)]
            assert owner.execute("select count(*) from messages").fetchone()==(0,)
    finally:
        verified_claims.reset(token)

@pytest.mark.parametrize("withdraw",["recipient","base","recipient_capsule","permit","permit_reenable","source","epoch_reaccept","lane_pause"])
def test_native_late_privacy_change_holds_result_but_settles_actual_usage(monkeypatch,synthetic_chat_cluster,lab,withdraw):
    import psycopg

    dsn=synthetic_chat_cluster
    seeded,writer,_=join_phase2(monkeypatch,dsn,lab)
    request,question,actor,thread,chunk,document,_,token=seeded
    calls=[]
    class ReplyAfterWithdrawal(httpx.BaseTransport):
        def handle_request(self,req):
            assert b"".join(req.stream)==req.content    # No mutation until after request body boundary.
            calls.append(1)
            answer=_wire(req,dsn,actor,chunk,document)
            with psycopg.connect(dsn,autocommit=True) as owner:
                if withdraw=="base":
                    owner.execute("""UPDATE auth_profiles SET verified_consent=false,consent_version=NULL,
                        consent_accepted_at=NULL WHERE owner_key=%s""",(actor,))
                elif withdraw=="recipient_capsule":
                    owner.execute("""INSERT INTO smartcampus_private.ordinary_groq_recipient_approvals
                        VALUES(%s,10,true,NULL,NULL)""",(writer.deployment_id,))
                elif withdraw=="lane_pause":
                    owner.execute("SELECT smartcampus_personal.set_lane_pause('groq',true)")
                elif withdraw in ("permit","permit_reenable"):
                    owner.execute("""UPDATE smartcampus_private.ordinary_groq_payload_permits
                                      SET revoked_at=clock_timestamp()""")
                    if withdraw=="permit_reenable":
                        owner.execute("UPDATE smartcampus_private.ordinary_groq_payload_permits SET revoked_at=NULL")
                elif withdraw=="source":
                    owner.execute("UPDATE document_chunks SET excerpt=excerpt || ' Changed.' WHERE id=%s",(chunk,))
                else:
                    assert grant_recipient(actor,False)["accepted"] is False
                    if withdraw=="epoch_reaccept":
                        assert grant_recipient(actor)["accepted"] is True
            return answer
    def client_for_fake_response(**options):
        options.pop("transport").close()
        return httpx.Client(transport=ReplyAfterWithdrawal(),**options)
    monkeypatch.setattr(pg_chat,"HttpClient",client_for_fake_response)
    try:
        with psycopg.connect(dsn,autocommit=True) as owner:
            approve(owner,seeded,writer)
            initial=uuid4()
            assert grant_recipient(actor,True,initial)["accepted"] is True
            key=uuid4()
            with pytest.raises(HTTPException,match="provider_privacy_revoked"):
                pg_chat.send(request,thread,question,key,actor)
            with pytest.raises(HTTPException,match="consent_required" if withdraw=="base" else "provider_privacy_revoked"):
                pg_chat.send(request,thread,question,key,actor)
            assert calls==[1]
            assert owner.execute("SELECT count(*) FROM messages").fetchone()==(0,)
            assert owner.execute("""SELECT l.state,l.reserved_tokens,l.charged_tokens FROM public.ai_usage_ledger l
                    JOIN smartcampus_private.ordinary_groq_dispatch_scope s USING(operation_id)""").fetchall()==[("settled",1500,91)]
            assert owner.execute("SELECT state FROM smartcampus_personal.attempt").fetchall()==[("terminal",)]
            assert owner.execute("""SELECT result FROM smartcampus_private.workspace_requests WHERE operation_id=%s""",
                                 (key,)).fetchone()==({"status":409,"error":"provider_privacy_revoked"},)
            if withdraw=="recipient":
                assert grant_recipient(actor,True,initial)["accepted"] is False  # replay never reaccepts
    finally:
        verified_claims.reset(token)

def test_native_groq_ignores_shared_issue_capsule_and_erases_soft_deleted_permit(monkeypatch,synthetic_chat_cluster,lab):
    import psycopg
    dsn=synthetic_chat_cluster
    seeded,writer,_=join_phase2(monkeypatch,dsn,lab)
    request,question,actor,thread,chunk,_,_,token=seeded
    def no_wire(*args,**kwargs):
        pytest.fail("an ordinary Cloudflare issue capsule must not authorize Groq egress")
    _mock_http_client(monkeypatch,no_wire)
    try:
        with psycopg.connect(dsn,autocommit=True) as owner:
            approve(owner,seeded,writer)
            assert grant_recipient(actor)["accepted"] is True
            manifest,=owner.execute("""SELECT manifest FROM smartcampus_private.ordinary_groq_recipient_approvals
                      WHERE deployment=%s AND sequence=9""",(writer.deployment_id,)).fetchone()
            wrong=lab.tokens.sign("issue",changes={"sequence":10,"attestation_sha256":digest(manifest)})
            owner.execute("""INSERT INTO smartcampus_private.ordinary_groq_recipient_approvals
               VALUES(%s,10,false,%s,%s)""",(writer.deployment_id,wrong,manifest))
            assert pg_chat._ordinary_recipient_grant(actor,writer) is None
            local=pg_chat.send(request,thread,question,uuid4(),actor)["data"]
            assert local["citations"][0]["quote"]=="Quiz due Monday."
            assert owner.execute("select count(*) from smartcampus_private.ordinary_groq_dispatch_scope").fetchone()==(0,)
            owner.execute("UPDATE public.document_chunks SET deleted_at=clock_timestamp() WHERE id=%s",(chunk,))
            assert owner.execute("SELECT count(*) FROM smartcampus_private.ordinary_groq_payload_permits").fetchone()==(0,)
    finally:
        verified_claims.reset(token)
