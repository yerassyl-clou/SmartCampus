"""Disposable PostgreSQL main Gemini Auto meter and local recovery. No provider."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
import secrets
import socket
from pathlib import Path
import subprocess
import sys
import time
import base64
from contextlib import contextmanager
import tempfile
from threading import Barrier
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb
import adult_audience as adult

ROOT,DB,PG=adult.ROOT,adult.DB,adult.PG
sys.path.insert(0,str(ROOT/"backend"))
from app.data.assistant_auto_pin import AutoSourcePin
from app.data.assistant_pg import _hash
from app.routes.v2.assistant import AssistantQuestion
from app.routes.v2.auto_turns import AutoQuestion
from app.data.auto_chat_turns_pg import _fp
from app.services.assistant.context import assemble_context
from app.services.assistant.contracts import ProviderResult
from app.services.assistant import gemini_main_auto as mainlane
from app.services.assistant import gemini_main_authority as ga
from app.services.assistant.release_capsule import DeploymentIdentity,PinnedPublicKey
from app.data.assistant_release_pg import ReleaseSequencePin
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import jwt
from uuid import UUID
PORT=55489
DEPLOY="dpl_MainGeminiFixture2026"
SRC,REF="a"*40,"productionlab0000001"
ORIG="b"*64
QUOTE="Course assessment includes laboratory exercises worth 35%."
LOC="paragraph:1"
TEXT=sha256(QUOTE.encode()).hexdigest()
QHASH=sha256((LOC+"\0"+QUOTE).encode()).hexdigest()
WIRE="d"*64
MODEL="gemini-3.1-flash-lite"


def role(db,claims):
    adult.login(db,claims,"smartcampus_workspace_api")
    db.execute("select set_config('request.jwt.claim.sub',%s,false)",(claims["sub"],))


def one(db,sql,args=()):
    return db.execute(sql,args).fetchone()[0]


def native(db,name,args):
    if name=="mark":
        return db.execute("select * from smartcampus_private.main_gemini_mark("+",".join(["%s"]*len(args))+")",args).fetchone()
    return one(db,"select smartcampus_private.main_gemini_"+name+"("+",".join(["%s"]*len(args))+")",args)


def standing_fixture(db,expected,owner_static=False):
    """Independent synthetic static registration + actual short CF day."""
    from app.services.assistant import release_scope_v2 as v2
    ops=DB/"operations"
    db.execute("set smartcampus.personal_mark_lease_install_ref='xfixvobhhzdvxajjwjlj'")
    db.execute((ops/"personal_external_mark_minimum_lease.sql").read_text())
    db.execute("set smartcampus.standing_cf_v2_install_ref='xfixvobhhzdvxajjwjlj'")
    db.execute((ops/"assistant_standing_cf_day_v2.sql").read_text())
    db.execute((ops/"assistant_standing_cf_runtime_v2.sql").read_text())
    proof='{"schema":"ordinary-v2-standing-cf","synthetic":true}'
    digest=lambda v:sha256(v.encode()).hexdigest()
    now=int(time.time())-1
    issue=Ed25519PrivateKey.generate();revoke=Ed25519PrivateKey.generate()
    keys={"fixture-issue":PinnedPublicKey("issue",issue.public_key(),now-(3*86400 if owner_static else 20),now+(30*86400 if owner_static else 1800)),
          "fixture-revoke":PinnedPublicKey("revoke",revoke.public_key(),now-20,now+1800)}
    def signed(purpose,key):
        claim=dict(schema=2,purpose=purpose,iss=v2.ISSUER,aud=v2._AUD[purpose],sub=expected.subject,
                   sequence=1,iat=now,nbf=now,accept_by=now+500,jti=str(uuid4()),target=expected.target_claim(),review_ref="fixture")
        if purpose=="issue":claim["attestation_sha256"]=digest(proof)
        enc=lambda b:base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")
        header=dict(alg="EdDSA",typ=v2._TYP[purpose],kid="fixture-"+purpose)
        body=enc(v2._canon(header))+"."+enc(v2._canon(claim))
        return body+"."+enc(key.sign(body.encode("ascii")))
    i,r=signed("issue",issue),signed("revoke",revoke)
    static=ga.StandingHostRelease(DEPLOY,SRC,REF,1,1,digest(i),digest(r),digest(proof),"fixture-issue","fixture-revoke")
    db.execute("update smartcampus_private.assistant_config set rollout='off'")
    db.execute("insert into smartcampus_private.assistant_release_approvals(deployment_id,purpose,sequence,capsule) values(%s,'issue',1,%s),(%s,'revoke',1,%s)",(DEPLOY,i,DEPLOY,r))
    db.execute("insert into smartcampus_private.assistant_release_evidence(deployment_id,sequence,proof) values(%s,1,%s)",(DEPLOY,proof))
    assert one(db,"select smartcampus_personal.activate_first(%s,%s,%s,1,1,now()+interval '10 minutes',true,false)",(DEPLOY,SRC,REF))==0
    db.execute("insert into smartcampus_private.standing_cf_v2_keys values('fixture-issue','issue','active'),('fixture-revoke','revoke','active')")
    record=dict(deployment_id=DEPLOY,source_sha=SRC,prod_ref=REF,preview_ref=expected.preview_supabase_ref,
        issue_sequence=1,revoke_sequence=1,account_id="b"*32,credential_fingerprint="c"*64,
        static_proof_sha256=static.static_proof_sha,issue_capsule_sha256=static.issue_capsule_sha,revoke_capsule_sha256=static.revoke_capsule_sha,
        issue_kid=static.issue_kid,revoke_kid=static.revoke_kid,issue_not_before=now,issue_accept_by=now+500,
        revoke_not_before=now,revoke_accept_by=now+500,writer_fence_id="synthetic-gemini-cf-fence",
        free_dashboard_sha256=digest("synthetic-free-fixture"),dashboard_checked_at=now-10,
        exclusive_until=now+900,prior_prod_carry_floor=927,prior_preview_carry_floor=0)
    one(db,"select smartcampus_private.register_standing_cf_v2(%s)",(Jsonb(record),))
    one(db,"select smartcampus_private.bind_standing_cf_runtime_v2(%s,1,1)",(DEPLOY,))
    db.execute("""insert into smartcampus_private.assistant_provider_policy
        (provider,model,operator,recipient_id,approved,synthetic_only,verified_free,privacy_verified,account_verified,
        valid_until,quota_scope,max_input_tokens,context_tokens,max_output_tokens,requests_minute,requests_day,input_tokens_minute,units_day)
        values('cloudflare','@cf/zai-org/glm-4.7-flash','cloudflare','cloudflare.glm47.flash.production-v1',true,false,true,true,true,
            now()+interval '30 minutes','cloudflare-free',80000,131072,2000,5,100,250000,7000)""")
    observed=int(time.time())-1;expiry=observed+9
    day={k:record[k] for k in ("deployment_id","source_sha","prod_ref","preview_ref","issue_sequence","revoke_sequence",
         "account_id","credential_fingerprint","static_proof_sha256","writer_fence_id")}
    day.update(utc_day=datetime.fromtimestamp(observed,timezone.utc).strftime("%Y-%m-%d"),observed_at=observed,expires_at=expiry,
      proof_sha256=digest("synthetic-day"),subscriptions_sha256=digest("synthetic-no-subscriptions"),preview_receipt_sha256=digest("synthetic-no-preview"),
      prod_gross=0,preview_gross=0,prod_carry=927,preview_carry=0,preview_total=0,external_upper=0,prod_total=7000,margin=300,generation=1,
      preview_off_verified=True,preview_expired_verified=True,preview_drained_verified=True,subscriptions_complete_empty=True)
    db.execute("set role smartcampus_cf_day_v2_writer")
    assert one(db,"select smartcampus_private.apply_standing_cf_day_v2(%s)",(Jsonb(day),))==1
    db.execute("reset role")
    db.execute("update smartcampus_private.assistant_config set rollout='all'")
    return static,issue,keys,expiry


def scenario(db,dsn,standing=False,owner_static=False,terminal_recovery=False,tcp_loopback=False,activate_cohort=None):
    global WIRE,REF,QUOTE,TEXT,QHASH
    assert not owner_static or standing
    if standing:
        QUOTE="COURSE ASSESSMENT CRITERIA\nQuizzes | 35%\nFinal examination: Project | 25%"
        if terminal_recovery:
            # The same synthetic edition/facts are reviewed and fingerprinted
            # before any mark; the actual later local assessment is complete.
            QUOTE="COURSE ASSESSMENT CRITERIA\nQuizzes | 35%\nFinal examination: Project | 65%\nTotal | 100%"
        TEXT=sha256(QUOTE.encode()).hexdigest();QHASH=sha256((LOC+"\0"+QUOTE).encode()).hexdigest()
    adult.install(db)
    db.execute((DB/"operations/personal_external_meter_candidate.sql").read_text())
    users=[adult.account(db,f"gemini-main-{i}") for i in range(29)]
    privacy=one(db,"select current_version from public.consent_policy")
    for c in users:
        db.execute("reset role")
        # Synthetic preexisting enrollment receipts, not 29 new signups in the
        # same minute. Exercise the actual idempotent signup gate on update.
        db.execute("insert into public.signup_admissions(identity_key,operation_id,almaty_day,admitted_at) values(%s,%s,(now() at time zone 'Asia/Almaty')::date,now()-interval '2 minutes')",(c["sub"],uuid4()))
        role(db,c)
        db.execute("update public.auth_profiles set verified_consent=true,consent_version=%s,consent_accepted_at=clock_timestamp() where owner_key=%s",(privacy,c["sub"]))
    db.execute("reset role")
    cutoff=one(db,"select clock_timestamp()")
    cohort=sha256(",".join(sorted(c["sub"] for c in users)).encode()).hexdigest()
    db.execute((DB/"operations/workspace_adult_audience_v1.sql").read_text())
    if activate_cohort is None:
        db.execute("select smartcampus_private.activate_workspace_adult_audience(%s,29,%s,%s)",(cutoff,cohort,"e"*64))
    else:
        db=activate_cohort(db,cutoff,cohort)
    static=None; signing_key=None; standing_keys=None; expected=None
    if standing:
        # Exact native Standing V2 installer requires production reference;
        # this is a disposable Unix-only cluster with synthetic identities
        # already seeded via the explicit fixture branch BEFORE changing it.
        assert one(db,"select host(inet_server_addr())") == ("127.0.0.1" if tcp_loopback else None)
        REF="xfixvobhhzdvxajjwjlj"; pre="tuzspnktaesibhpecrzo"
        issuer=f"https://{REF}.supabase.co/auth/v1"
        db.execute("update smartcampus_private.production_admission set issuer=%s",(issuer,))
        for c in users:c["iss"]=issuer
        expected=DeploymentIdentity("team_fixture123","prj_fixture123",DEPLOY,"smartcampus-backend-abcdefghi-yerassyl-clous-projects.vercel.app",
            "1234567","main",SRC,REF,pre,str(uuid4()),"fixture")
        static,signing_key,standing_keys,cf_expiry=standing_fixture(db,expected,owner_static=owner_static)
    else:
        db.execute("update smartcampus_private.assistant_config set rollout='all'")
        db.execute("insert into smartcampus_private.assistant_release_approvals(deployment_id,purpose,sequence,capsule) values(%s,'issue',1,'aw.Yg.Yw'),(%s,'revoke',1,'aw.Yg.Yw')",(DEPLOY,DEPLOY))
        assert one(db,"select smartcampus_personal.activate_first(%s,%s,%s,1,1,now()+interval '10 minutes',true,false)",(DEPLOY,SRC,REF))==0
    db.execute((DB/"operations/gemini_main_auto_held.sql").read_text())
    if standing:
        db.execute("set smartcampus.gemini_main_standing_v2_install_ref='xfixvobhhzdvxajjwjlj'")
        db.execute((DB/"operations/gemini_main_standing_v2_held.sql").read_text())
        db.execute("set smartcampus.gemini_owner_static_install_ref='xfixvobhhzdvxajjwjlj'")
        db.execute((DB/"operations/gemini_main_owner_static_held.sql").read_text())
        time.sleep(max(0,cf_expiry-time.time()+0.1))
        assert one(db,"select valid_until<=clock_timestamp() from smartcampus_personal.activation")
        role(db,users[0])
        assert not one(db,"select smartcampus_private.standing_cf_day_v2_current(%s,%s,%s,1,1,%s,1)",(DEPLOY,SRC,REF,cf_expiry))
        assert native(db,"standing_base",(Jsonb(static.native()),))
        assert not native(db,"standing_base",(Jsonb(dict(static.native(),static_proof="0"*64)),))
        db.execute("reset role")
        # Actual canonical registration signature verification and native
        # exact static mount, with only synthetic host/DB transport stubs.
        import app.data.workspace_pg as wsp
        from app.services.assistant.standing_runtime_v2 import StandingProductionResolver
        from psycopg.rows import dict_row
        previous=wsp.transaction
        @contextmanager
        def tx(actor,consent=True):
            assert actor==users[0]["sub"] and consent is True
            with db.transaction():
                role(db,users[0]); old=db.row_factory;db.row_factory=dict_row
                try:yield db
                finally:db.row_factory=old;db.execute("reset role")
        r=object.__new__(StandingProductionResolver)
        r._verified_host=lambda: True;r._expected=expected;r._keyring=standing_keys
        r._env={"SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE":ga.STANDING_MODE}
        wsp.transaction=tx
        try:assert ga.verify_main_host_release(r,users[0]["sub"])==static
        finally:wsp.transaction=previous
        print("PASS actual native expired CF day denies CF; independently signed static host scope remains eligible for separate Gemini; wrong static digest denied")
    assert one(db,"select count(*) from sc_gemini_main.project")==0
    for ts,expected_reset in (("2026-12-24T18:59:59Z","2026-12-24T19:00:00+00:00"),
                        ("2026-12-24T19:00:00Z","2026-12-25T19:00:00+00:00")):
        assert one(db,"select smartcampus_personal.next_reset(%s::timestamptz)",(ts,)).astimezone(timezone.utc).isoformat()==expected_reset
    for ts,expected_reset in (("2026-12-24T19:00:00Z","2026-12-25T08:00:00+00:00"),
                        ("2026-12-25T08:00:00Z","2026-12-26T08:00:00+00:00"),
                        ("2026-03-08T12:00:00Z","2026-03-09T07:00:00+00:00")):
        assert one(db,"select ends_at from sc_gemini_main.pacific_window(%s::timestamptz)",(ts,)).astimezone(timezone.utc).isoformat()==expected_reset
    print("PASS native independent Almaty/Pacific reset boundaries and DST")
    for r in ("anon","authenticated","service_role","smartcampus_workspace_api"):
        assert not one(db,"select has_table_privilege(%s,'sc_gemini_main.egress','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')",(r,))
        assert not one(db,"select has_table_privilege(%s,'sc_gemini_main.edition','SELECT,INSERT,UPDATE,DELETE')",(r,))
        assert not one(db,"select has_table_privilege(%s,'sc_gemini_main.consent_operation','SELECT,INSERT,UPDATE,DELETE')",(r,))
        assert not one(db,"select has_table_privilege(%s,'sc_gemini_main.consent_cursor','SELECT,INSERT,UPDATE,DELETE')",(r,))
        assert one(db,"select has_function_privilege(%s,'smartcampus_private.main_gemini_consent_receipt(text,boolean,uuid,bigint)','EXECUTE')",(r,))==(r=="smartcampus_workspace_api")
        assert one(db,"select has_function_privilege(%s,'smartcampus_private.main_gemini_scope(uuid,uuid,uuid,uuid,text,text,jsonb)','EXECUTE')",(r,))==(r=="smartcampus_workspace_api")
    now=one(db,"select floor(extract(epoch from clock_timestamp()))::bigint")
    expiry=now+(7*86400 if owner_static else 500)
    initial=now-(2*86400 if owner_static else 0)
    frontend="dpl_GeminiFrontendFixture1"; frontend_sha="c"*40
    original_projection=[dict(ordinal=1,topic="grading",chunk_index=0,locator=LOC,start=0,end=len(QUOTE),hash=QHASH)]
    projection=ga.projection_pin(original_projection)
    expected=expected or DeploymentIdentity("team_fixture123","prj_fixture123",DEPLOY,"smartcampus-backend-abcdefghi-yerassyl-clous-projects.vercel.app",
        "1234567","main",SRC,REF,adult.PREVIEW.split("//")[1].split(".")[0],str(uuid4()),"fixture")
    release=static if standing else ReleaseSequencePin(DEPLOY,1,1,expiry)
    manifest={**ga.FIXED, "project_pin":"1"*64,"credential_pin":"2"*64,
        "eligibility_evidence_pin":"3"*64,"quota_evidence_pin":"4"*64,"preview_fence_evidence_pin":"5"*64,
        "region_edge_evidence_pin":"6"*64,"region_key_pin":"7"*64,"frontend_deployment":frontend,
        "frontend_sha":frontend_sha,"cohort_authority":"e"*64,"opening_epoch":initial,
        "opening_day":datetime.fromtimestamp(initial,__import__("zoneinfo").ZoneInfo("America/Los_Angeles")).date().isoformat(),
        "opening_used_upper":0,"catalog":[dict(source_sha=ORIG,text_sha=TEXT,rights_pin="4"*64,projection_pin=projection)],
        "canonical_issue":1,"canonical_revoke":1}
    if standing:manifest.update(schema="gemini-main-free-public-excerpts-v3-standing",**static.manifest_fields())
    if owner_static:manifest.update(schema=ga.OWNER_STATIC_SCHEMA,**ga.OWNER_STATIC_FIXED,owner_scope_pin="b"*64,
        initial_checked_epoch=initial,static_valid_until_epoch=expiry)
    raw=ga.canonical(manifest);manifest_sha=sha256(raw.encode("ascii")).hexdigest()
    key=signing_key or Ed25519PrivateKey.generate();keys=standing_keys or {"fixture-issue":PinnedPublicKey("issue",key.public_key(),now-10,now+600)}
    claims=dict(iss=ga.ISSUER,aud=ga.OWNER_STATIC_AUDIENCE if owner_static else ga.STANDING_AUDIENCE if standing else ga.AUDIENCE,sub=expected.subject,iat=initial,nbf=initial,exp=expiry,jti=str(uuid4()),schema=1,
        purpose=ga.PURPOSE,sequence=1,target=expected.target_claim(),review_ref="fixture",manifest_sha256=manifest_sha)
    capsule=jwt.encode(claims,key,algorithm="EdDSA",headers={"typ":ga.OWNER_STATIC_TYPE if owner_static else ga.STANDING_TYPE if standing else ga.TYPE,"kid":"fixture-issue"})
    capsule_sha=sha256(capsule.encode("ascii")).hexdigest()
    grant=ga.verify_grant(dict(sequence=1,disabled=False,capsule=capsule,manifest=raw),expected=expected,
                          release=release,public_keys=keys,now=now)
    assert grant
    db.execute("insert into sc_gemini_main.provider_authority values(true,%s,1,false,%s,%s,%s,%s,to_timestamp(%s))",
               (DEPLOY,capsule,raw,capsule_sha,manifest_sha,expiry))
    base_target=dict(deployment=DEPLOY,sha=SRC,db=REF,issue=1,revoke=1,expires=expiry,
                     provider_seq=1,provider_manifest=manifest_sha,provider_capsule=capsule_sha)
    if standing:base_target["standing"]=static.native()
    if owner_static:
        db.execute("""insert into sc_gemini_main.project(singleton,project_pin,credential_pin,approval_pin,deployment,source_sha,db_ref,issue_seq,revoke_seq,enabled,
        whole_client_adult_professional_verified,free_unbilled_verified,single_project_writer_verified,prior_usage_reconciled,terms_version,
        checked_at,valid_until,opened_at,opening_day,opening_used_upper,opening_65s_quiet_verified,owner_static_admission)
        values(true,%s,%s,%s,%s,%s,%s,1,1,true,true,true,true,true,'google-gemini-api-2026-03-23',
        to_timestamp(%s),to_timestamp(%s),to_timestamp(%s),(to_timestamp(%s) at time zone 'America/Los_Angeles')::date,0,true,true)""",
        ("1"*64,"2"*64,manifest_sha,DEPLOY,SRC,REF,initial,expiry,initial,initial))
        assert one(db,"select checked_at<now()-interval '24 hours' and valid_until>now()+interval '1 day' from sc_gemini_main.project")
        adult.bad(db,"update sc_gemini_main.project set owner_static_admission=false")
    else:
        db.execute("""insert into sc_gemini_main.project(singleton,project_pin,credential_pin,approval_pin,deployment,source_sha,db_ref,issue_seq,revoke_seq,enabled,
        whole_client_adult_professional_verified,free_unbilled_verified,single_project_writer_verified,prior_usage_reconciled,terms_version,
        checked_at,valid_until,opened_at,opening_day,opening_used_upper,opening_65s_quiet_verified)
        values(true,%s,%s,%s,%s,%s,%s,1,1,true,true,true,true,true,'google-gemini-api-2026-03-23',
        now(),now()+interval '9 minutes',to_timestamp(%s),(to_timestamp(%s) at time zone 'America/Los_Angeles')::date,0,true)""",
        ("1"*64,"2"*64,manifest_sha,DEPLOY,SRC,REF,now,now))
    if standing and not owner_static:
        adult.bad(db,"update sc_gemini_main.project set valid_until=checked_at+interval '25 hours'")
        adult.bad(db,"update sc_gemini_main.project set owner_static_admission=true")
    db.execute("insert into sc_gemini_main.edition values(%s,%s,%s,%s,true,to_timestamp(%s),null)",(ORIG,TEXT,"4"*64,projection,expiry if owner_static else now+540))
    db.execute("insert into sc_gemini_main.fact values(%s,%s,1,'grading',0,%s,0,%s,%s)",(ORIG,TEXT,LOC,len(QUOTE),QHASH))
    auth={"sequence":grant.sequence,"manifest":grant.manifest_sha,"capsule":grant.capsule_sha}
    if standing:auth["standing"]=static.native()
    auth_proof=Jsonb(auth)
    def consent_args(accepted,key,rev,proof=True):
        return ("workspace-gemini-free-v1",accepted,key,rev,auth_proof if accepted and proof else None)
    def choose(accepted,key,rev,proof=True):
        return native(db,"consent",consent_args(accepted,key,rev,proof))
    def revision():
        return native(db,"consent_state",())["revision"]
    requests=[]; payloads=[]; regions=[]; consent_keys=[]; auto_bodies=[]; parent_keys=[]; parent_fps=[]
    for c in users:
        actor=c["sub"]
        course,thread,doc,chunk,turn,key,child=[uuid4() for _ in range(7)]
        db.execute("insert into public.courses(id,owner_key,title) values(%s,%s,'Synthetic')",(course,actor))
        db.execute("insert into public.threads(id,owner_key,course_id,title) values(%s,%s,%s,'Synthetic')",(thread,actor,course))
        db.execute("insert into public.documents(id,owner_key,course_id,title,ingestion_status,is_syllabus,source_sha256) values(%s,%s,%s,'Synthetic','ready',true,%s)",(doc,actor,course,ORIG))
        db.execute("insert into public.document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt) values(%s,%s,%s,0,%s,%s)",(chunk,actor,doc,LOC,QUOTE))
        db.execute("insert into smartcampus_private.document_text_manifests values(%s,%s,1,%s)",(actor,doc,TEXT))
        source=assemble_context(doc,[dict(chunk_id=chunk,chunk_index=0,locator=LOC,excerpt=QUOTE)],
                                source_sha256=ORIG,expected_text_sha256=TEXT,expected_chunk_count=1)
        payload=AssistantQuestion(question="What is the grading breakdown?",locale="en",document_id=str(doc))
        fp=_hash(["POST",f"/api/v2/threads/{thread}/assistant/messages",payload.model_dump(mode="json")])
        body=AutoQuestion(question=payload.question,locale="en",document_id=None if len(requests)%2==0 else str(doc))
        parent_fp=_fp(thread,body)
        db.execute("""insert into smartcampus_private.auto_chat_turns(id,owner_key,thread_id,request_key,child_key,fingerprint,child_fingerprint,document_id,
          source_fingerprint,question,locale,state,route,next_action,budget) values(%s,%s,%s,%s,%s,%s,%s,%s,%s,
          'What is the grading breakdown?','en','generating','external','check_status','unknown')""",
          (turn,actor,thread,key,child,parent_fp,fp,doc,source.fingerprint))
        region=ga.Region(UUID(c["session_id"]),sha256(uuid4().bytes).hexdigest(),frontend,frontend_sha,"KZ",now,now+90)
        target=Jsonb({**base_target,"region_proof":region.evidence_pin})
        role(db,c)
        assert native(db,"consent_state",())=={"ready":True,"accepted":False,"notice":"workspace-gemini-free-v1","revision":0}
        accept_key=uuid4(); consent_keys.append(accept_key)
        assert choose(True,accept_key,0,False)=={"result":"denied"}
        assert choose(True,accept_key,0)["result"]=="applied"
        assert native(db,"consent_state",())=={"ready":True,"accepted":True,"notice":"workspace-gemini-free-v1","revision":1}
        args=(turn,thread,child,doc,source.fingerprint,fp,target)
        assert native(db,"bind_region",(*args,Jsonb(region.native())))
        assert native(db,"authority",())==dict(sequence=1,disabled=False,capsule=capsule,manifest=raw)
        scope=native(db,"scope",args)
        assert scope and scope["facts"][0]["hash"]==QHASH and scope["adult_basis"]=="owner_verified_existing",scope
        pin=AutoSourcePin(__import__("uuid").UUID(c["sub"]),turn,thread,child,doc,source.fingerprint,fp)
        compiled=mainlane.prepare(scope,source,pin,payload,now=int(time.time()),grant=grant)
        assert compiled
        actual_wire=sha256(compiled.wire.sealed).hexdigest()
        if not requests: WIRE=actual_wire
        assert WIRE==actual_wire
        input_bound=compiled.wire.prompt.input_tokens
        assert input_bound*13<225000
        replay=choose(True,accept_key,0,False)
        assert replay["result"]=="replayed" and replay["state"]["accepted"] is True and replay["state"]["revision"]==1
        assert native(db,"scope",args)==scope
        db.execute("reset role")
        requests.append((c,args,scope,sha256(uuid4().bytes).hexdigest()))
        payloads.append(payload);regions.append(region);auto_bodies.append(body);parent_keys.append(key);parent_fps.append(parent_fp)
    # Exact foreign parent, revoked Google notice, stale region, mismatched
    # target and wrong quote rights denied; no marker created.
    c,args,s,cap=requests[0]
    role(db,users[1]); assert native(db,"scope",args) is None
    role(db,c); assert native(db,"scope",(*args[:-1],Jsonb(dict(args[-1].obj,sha="0"*40)))) is None
    if standing:
        wrong=dict(args[-1].obj);wrong["standing"]=dict(static.native(),issue_capsule="0"*64)
        assert native(db,"scope",(*args[:-1],Jsonb(wrong))) is None
        unst=dict(args[-1].obj);del unst["standing"]
        assert native(db,"scope",(*args[:-1],Jsonb(unst))) is None
        db.execute("reset role");db.execute("begin")
        db.execute("select smartcampus_personal.pause()")
        role(db,c);assert native(db,"scope",args) is None
        db.execute("reset role");db.execute("rollback")
        db.execute("begin");db.execute("update smartcampus_private.assistant_config set rollout='off'")
        role(db,c);assert native(db,"scope",args) is None
        db.execute("reset role");db.execute("rollback")
        db.execute("begin");db.execute("update smartcampus_private.standing_cf_v2_keys set key_state='revoked' where kid='fixture-issue'")
        role(db,c);assert native(db,"scope",args) is None
        db.execute("reset role");db.execute("rollback");role(db,c)
        assert native(db,"scope",args)==s
        print("PASS native wrong static pin, absent V2 target, global pause, rollout OFF and revoked static key denied")
        if owner_static:
            for change in ("checked_at=checked_at+interval '1 second'","valid_until=valid_until+interval '1 second'"):
                db.execute("reset role");db.execute("begin")
                db.execute("update sc_gemini_main.project set "+change)
                role(db,c);assert native(db,"scope",args) is None
                db.execute("reset role");db.execute("rollback");role(db,c)
                assert native(db,"scope",args)==s
            print("PASS owner-static signed enrollment timestamp/expiry cannot be increased independently")
    withdrawal_key=uuid4()
    result=choose(False,withdrawal_key,1)
    assert result["result"]=="applied" and result["state"]["accepted"] is False and result["state"]["revision"]==2
    assert native(db,"scope",args) is None
    # Replay old accepted body/key after newer withdrawal, both receipt-only
    # and write API, must remain false with current revision. No new mark.
    old_read=native(db,"consent_receipt",("workspace-gemini-free-v1",True,consent_keys[0],0))
    assert old_read["result"]=="replayed" and old_read["state"]["accepted"] is False and old_read["state"]["revision"]==2
    assert choose(True,consent_keys[0],0,False)==old_read
    assert choose(False,consent_keys[0],0)=={"result":"conflict"}
    assert choose(True,uuid4(),1)=={"result":"conflict"}  # previously unseen delayed stale accept
    assert native(db,"mark",(*args,Jsonb(s),cap,WIRE,input_bound,512))[0]=="unverified"
    assert choose(True,uuid4(),2,False)=={"result":"denied"}  # no current provider proof
    new_key=uuid4()
    new_accept=choose(True,new_key,2)
    assert new_accept["result"]=="applied" and new_accept["state"]["accepted"] is True and new_accept["state"]["revision"]==3
    # Explicit withdrawal must also succeed from a stale UI revision,
    # e.g. the preceding acceptance ACK was lost. Unlike stale acceptance,
    # this is permission-reducing; its replay still never re-applies.
    stale_withdraw=uuid4()
    stale_no=choose(False,stale_withdraw,1)
    assert stale_no["result"]=="applied" and stale_no["state"]["revision"]==4 and stale_no["state"]["accepted"] is False
    assert native(db,"scope",args) is None
    latest_yes=choose(True,uuid4(),4)
    assert latest_yes["result"]=="applied" and latest_yes["state"]["revision"]==5
    assert choose(False,stale_withdraw,1)["state"]["accepted"] is True
    s=native(db,"scope",args);requests[0]=(c,args,s,cap)
    print("PASS ordered consent accept→withdraw→old accept replay false/current revision/no mark, key conflict, stale unseen accept deny, fresh stale withdrawal allowed, old withdrawal replay never reapplies, explicit reaccept")
    db.execute("reset role")
    db.execute("update sc_gemini_main.edition set revoked_at=now()")
    role(db,c); assert native(db,"scope",args) is None
    db.execute("reset role");db.execute("update sc_gemini_main.edition set revoked_at=null")
    db.execute("begin")
    db.execute("update sc_gemini_main.region set valid_until=now()-interval '1 second',checked_at=now()-interval '2 seconds' where actor=%s",(c["sub"],))
    role(db,c);assert native(db,"scope",args) is None
    db.execute("reset role");db.execute("rollback")
    other=uuid4()
    db.execute("insert into auth.sessions(id,user_id) values(%s,%s)",(other,c["sub"]))
    fake=dict(c,session_id=str(other))
    role(db,fake);assert native(db,"scope",args) is None
    assert not native(db,"bind_region",(*args,Jsonb(regions[0].native())))
    db.execute("reset role")
    role(db,c);s=native(db,"scope",args);requests[0]=(c,args,s,cap)
    db.execute("reset role")
    assert one(db,"select count(*) from sc_gemini_main.egress")==0
    print("PASS native dormant ACL and exact adult/recipient/region/rights/actor/host scope with 29 synthetic adults")
    print(f"SYNTHETIC ONLY: sealed_bytes={len(compiled.wire.sealed)} input_ceiling={input_bound} output_ceiling={compiled.wire.prompt.max_output_tokens}")
    barrier=Barrier(29)
    def click(rec):
        c,args,s,cap=rec
        with psycopg.connect(**dsn,autocommit=True) as b:
            role(b,c);barrier.wait()
            mark=native(b,"mark",(*args,Jsonb(s),cap,WIRE,input_bound,512))
            return mark
    with ThreadPoolExecutor(max_workers=29) as pool:
        results=list(pool.map(click,requests))
    accepted=[i for i,m in enumerate(results) if m[0]=="newly_marked"]
    denied=[m[0] for m in results if m[0]!="newly_marked"]
    assert len(accepted)==13 and denied==["project_limit"]*16,results
    assert one(db,"select count(*) from sc_gemini_main.egress")==13
    assert one(db,"select count(*) from smartcampus_personal.operation where origin='assistant'")==13
    # All 13 markers committed before separate claim; choose one definitive
    # prewire revocation and one unknown response. No HTTP/vendor at all.
    for pos,i in enumerate(accepted):
        c,args,s,cap=requests[i];receipt=results[i][1]
        role(db,c)
        local_args=(*args[:-1],parent_keys[i],parent_fps[i])
        assert native(db,"close_local",local_args) is None  # marked, not settled
        if pos==1:
            assert choose(False,uuid4(),revision())["result"]=="applied"
            assert native(db,"claim",(*args,Jsonb(s),receipt,cap,WIRE)) is None
            assert native(db,"settle",(args[0],receipt,cap,WIRE,"not_sent","a"*64))
        else:
            claim=native(db,"claim",(*args,Jsonb(s),receipt,cap,WIRE))
            assert claim is not None
            assert native(db,"live",(*args,Jsonb(s),receipt,cap,WIRE))
            assert native(db,"close_local",local_args) is None  # claimed, not settled
            phase="unknown" if pos==2 else "known"
            assert native(db,"settle",(args[0],receipt,cap,WIRE,phase,"a"*64))
        db.execute("reset role")
    assert one(db,"select count(*) from smartcampus_personal.attempt where provider='gemini' and state='terminal'")==12
    assert one(db,"select count(*) from smartcampus_personal.attempt where provider='gemini' and state='uncertain'")==1
    assert one(db,"select count(*) from sc_gemini_main.egress where phase='not_sent'")==1
    assert one(db,"select count(*) from sc_gemini_main.egress where phase='unknown'")==1
    not_marked=next(i for i in range(29) if i not in accepted)
    c,args,s,cap=requests[not_marked]; role(db,c)
    assert native(db,"mark",(*args,Jsonb(s),cap,WIRE,input_bound,512))[0]=="project_unresolved"
    db.execute("reset role")
    # Actual same-source terminal local recovery. Native proof distinguishes
    # no mark, marked/claimed in flight, known/no-wire and settled unknown.
    # Provider recipient revocation does not revoke first-party local rights.
    from copy import deepcopy
    from dataclasses import replace
    from psycopg.rows import dict_row
    from unittest.mock import patch
    from app.data import auto_chat_assessment_pg as assessment
    from app.routes.v2.pg_chat import thread as owned_thread, digest
    from app.data.assistant_local_fallback import _LABEL as local_label

    previous_transaction=mainlane.transaction
    @contextmanager
    def marked_tx(actor,consent=True):
        assert consent is True
        claims=next(u for u in users if u["sub"]==str(actor))
        with psycopg.connect(**dsn,autocommit=True,row_factory=dict_row) as b:
            with b.transaction():
                role(b,claims)
                # Deliberately no Python consent shortcut: the exact native
                # parent fence itself must deny base-consent withdrawal.
                yield b

    def repo_for(i):
        c,args,s,cap=requests[i]
        pin=AutoSourcePin(UUID(c["sub"]),args[0],args[1],args[2],args[3],args[4],args[5])
        return mainlane.Repository(c["sub"],pin,payloads[i],args[-1].obj,grant,regions[i],
                                    body=auto_bodies[i],parent_key=parent_keys[i])

    def local_open(i):
        c,args,s,cap=requests[i]
        assert one(db,"select count(*) from public.messages where owner_key=%s and thread_id=%s",(c["sub"],args[1]))==0
        assert one(db,"select state from smartcampus_private.auto_chat_turns where id=%s",(args[0],))=="generating"
        assert db.execute("select local_closed from sc_gemini_main.egress where turn=%s",(args[0],)).fetchone() in (None,(False,))

    # A definitive no mark may fall through the existing Auto path but cannot
    # itself manufacture a Gemini terminal local receipt.
    with patch.object(mainlane,"transaction",marked_tx):
        assert repo_for(not_marked).local() is False
    assert one(db,"select count(*) from sc_gemini_main.egress where turn=%s",(requests[not_marked][1][0],))==0
    local_open(not_marked)
    print("PASS actual repository premark/no receipt denies Gemini local publication, zero Gemini marker")

    # Known settled recipient drift after claim/settlement. The no-wire
    # terminal case already withdrew consent before claim. The project is
    # simultaneously frozen by a separately retained unknown charge.
    c,args,s,cap=requests[accepted[0]]
    role(db,c)
    assert choose(False,uuid4(),revision())["result"]=="applied"
    assert native(db,"scope",args) is None
    db.execute("reset role")
    local_cases=((accepted[2],"unknown"),(accepted[0],"external_metered"),(accepted[1],"external_metered"))
    for i,budget in local_cases:
        c,args,s,cap=requests[i];receipt=results[i][1]
        close_args=(*args[:-1],parent_keys[i],parent_fps[i])
        role(db,next(u for u in users if u is not c));assert native(db,"close_local",close_args) is None
        role(db,c)
        assert native(db,"close_local",(*args[:-1],uuid4(),parent_fps[i])) is None
        assert native(db,"close_local",(*args[:-1],parent_keys[i],"0"*64)) is None
        assert native(db,"mark",(*args,Jsonb(s),cap,WIRE,input_bound,512))[0]=="already_marked"
        assert native(db,"claim",(*args,Jsonb(s),receipt,cap,WIRE)) is None
        assert not native(db,"publishable",(*args,Jsonb(s),receipt,cap,WIRE))
        db.execute("reset role")
        with patch.object(mainlane,"transaction",marked_tx), patch.dict(os.environ,{
                mainlane.GATE:"","SMARTCAMPUS_AUTO_PUBLIC_ROUTING":"","SMARTCAMPUS_AUTO_BROAD_CF":"0"}):
            repo=repo_for(i)
            # Source origin drift must roll back the native close fence.
            db.execute("update public.documents set source_sha256=%s where id=%s",("f"*64,args[3]))
            try:repo.local()
            except RuntimeError as exc:assert str(exc)=="gemini_local_source_changed"
            else:raise AssertionError("source drift accepted")
            local_open(i)
            db.execute("update public.documents set source_sha256=%s where id=%s",(ORIG,args[3]))
            # Exact real fresh evaluator: no mocked source, result or writer.
            with marked_tx(c["sub"]) as b:
                fresh=repo._source(b)
                assessed=assessment.evaluate_local(b,c["sub"],owned_thread(b,c["sub"],args[1]),auto_bodies[i])
                assert fresh.fingerprint==args[4] and assessed.document_id==args[3]
            expected_outcome="complete" if terminal_recovery else ("partial" if standing else "not_found")
            assert assessed.outcome==expected_outcome,(assessed.outcome,assessed.external_eligible)
            if terminal_recovery:
                assert assessed.external_eligible is False and assessed.source_fingerprint is None
            if terminal_recovery and i==accepted[0]:
                # Native transaction rollback on every controlled corrupt
                # assessment, then actual renderer and writer proceed normally.
                r=assessed.result; cit=r["citations"][0]
                bad=(replace(assessed,document_id=uuid4()),replace(assessed,source_fingerprint="0"*64),
                     replace(assessed,rows=()),replace(assessed,outcome="conflict"),
                     replace(assessed,result=dict(r,locale="ru")),
                     replace(assessed,result=dict(r,citations=[dict(cit,document_id=str(uuid4()))])),
                     replace(assessed,result=dict(r,citations=[dict(cit,chunk_id=str(uuid4()))])),
                     replace(assessed,result=dict(r,citations=[dict(cit,page_or_section="page:99")])),
                     replace(assessed,result=dict(r,citations=[dict(cit,quote="fabricated quote")])),
                     replace(assessed,result=dict(r,citations=[deepcopy(cit),deepcopy(cit)])),
                     replace(assessed,outcome="not_found"))
                for malformed in bad:
                    with patch.object(assessment,"evaluate_local",return_value=malformed):
                        try:repo.local()
                        except (ValueError,RuntimeError) as exc:
                            assert str(exc) in ("gemini_local_assessment","gemini_local_citation","gemini_local_scope_changed")
                        else:raise AssertionError("malformed local assessment accepted")
                    local_open(i)
                print("PASS 11 wrong source/row/citation/locale/outcome assessments roll back native close")
            assert repo.local() is True
            assert repo.local() is False
        row=db.execute("select state,route,budget,error_code,assistant_message_id,user_message_id,question from smartcampus_private.auto_chat_turns where id=%s",(args[0],)).fetchone()
        evidence=assessed.outcome!="not_found"
        assert row[:4]==(("completed","local",budget,None) if evidence else ("rejected","external",budget,"auto_no_evidence")),row
        assert one(db,"select local_closed from sc_gemini_main.egress where turn=%s",(args[0],))
        assert one(db,"select count(*) from public.messages where owner_key=%s and thread_id=%s",(c["sub"],args[1]))==(2 if evidence else 0)
        if evidence:
            msg,user_msg=row[4:6]
            assert row[6] is None and user_msg and msg
            assert db.execute("select content,locale,role from public.messages where id=%s",(user_msg,)).fetchone()==(auto_bodies[i].question,auto_bodies[i].locale,"user")
            r=assessed.result
            assert db.execute("select content,locale,role,answer_kind,citation_count from public.messages where id=%s",(msg,)).fetchone()==(
                local_label[r["locale"]]+"\n"+r["text"],r["locale"],"assistant","grounded",len(r["citations"]))
            by_id={x["chunk_id"]:x for x in assessed.rows}; expected=[]
            for ordinal,citation in enumerate(r["citations"],1):
                span=by_id[citation["chunk_id"]];quote=citation["quote"];start=span["quote"].index(quote)
                expected.append((UUID(c["sub"]),args[3],UUID(citation["chunk_id"]),ordinal,start,start+len(quote),digest(citation["page_or_section"],quote)))
            assert db.execute("""select owner_key,document_id,chunk_id,ordinal,quote_start,quote_end,quote_hash
                from public.message_citations where message_id=%s order by ordinal""",(msg,)).fetchall()==expected
            assert one(db,"select count(*) from smartcampus_private.assistant_message_metadata where message_id=%s",(msg,))==0
        else:
            assert row[4] is None and row[5] is None and row[6]==auto_bodies[i].question
        role(db,c);assert native(db,"close_local",close_args) is None
        assert not native(db,"publishable",(*args,Jsonb(s),receipt,cap,WIRE));db.execute("reset role")
        assert one(db,"select phase from sc_gemini_main.egress where turn=%s",(args[0],))==(
            "unknown" if budget=="unknown" else "not_sent" if i==accepted[1] else "known")
        print("PASS exact fresh renderer and local close",expected_outcome,budget,
              "no-wire" if i==accepted[1] else "known" if i==accepted[0] else "settled-unknown")

    # Base workspace consent withdrawal (different from Gemini recipient)
    # never permits local content, including from an accounted receipt.
    i=accepted[4];c,args,s,cap=requests[i]
    db.execute("update public.auth_profiles set verified_consent=false,consent_version=null,consent_accepted_at=null where owner_key=%s",(c["sub"],))
    with patch.object(mainlane,"transaction",marked_tx),patch.object(assessment,"evaluate_local") as forbidden:
        assert repo_for(i).local() is False
        forbidden.assert_not_called()
    local_open(i)
    assert one(db,"select phase from sc_gemini_main.egress where turn=%s",(args[0],))=="known"
    print("PASS base consent denied before local evaluation; retained terminal receipt")
    if terminal_recovery:
        # Controlled no-evidence result exercises terminal rejection with
        # no external eligibility/fingerprint. Legacy mode above exercises
        # the actual unmocked no-evidence renderer on a different edition.
        i=accepted[5];c,args,s,cap=requests[i];miss=assessment.LocalAssessment("not_found",args[3])
        with patch.object(mainlane,"transaction",marked_tx),patch.object(assessment,"evaluate_local",return_value=miss):
            repo=repo_for(i)
            assert repo.local() is True and repo.local() is False
        assert db.execute("select state,route,budget,error_code from smartcampus_private.auto_chat_turns where id=%s",(args[0],)).fetchone()==(
            "rejected","external","external_metered","auto_no_evidence")
        assert one(db,"select count(*) from public.messages where owner_key=%s and thread_id=%s",(c["sub"],args[1]))==0
        print("PASS controlled fresh not_found (no external eligibility/fingerprint): terminal-only, zero pair")
    assert one(db,"select count(*) from smartcampus_personal.attempt where provider='gemini'")==13
    assert one(db,"select count(*) from sc_gemini_main.egress where phase='unknown'")==1
    assert one(db,"select sum(reserved_input+reserved_output) from sc_gemini_main.egress")==13*(input_bound+512)
    c,args,s,cap=requests[not_marked];role(db,c)
    assert native(db,"mark",(*args,Jsonb(s),cap,WIRE,input_bound,512))[0]=="project_unresolved"
    db.execute("reset role")
    print("PASS all 13 gross/person reserves retained, unknown project frozen, no further sender")
    # Real existing runtime canonical message writer, native publishable guard
    # and exact parent binding in one transaction, only the provider response
    # is a synthetic typed result. No hosted DSN or provider transport.
    i=accepted[3]; c,args,s,cap=requests[i]; receipt=results[i][1]; payload=payloads[i]
    pin=AutoSourcePin(__import__("uuid").UUID(c["sub"]),args[0],args[1],args[2],args[3],args[4],args[5])
    from psycopg.rows import dict_row
    @contextmanager
    def local_transaction(actor,consent=True):
        assert str(actor)==c["sub"]
        with psycopg.connect(**dsn,autocommit=True,row_factory=dict_row) as b:
            with b.transaction():
                role(b,c)
                yield b
    # Exact source read and production history methods, temporary native DB.
    previous_transaction=mainlane.transaction
    mainlane.transaction=local_transaction
    try:
        repo=mainlane.Repository(c["sub"],pin,payload,args[-1].obj,grant,regions[i],body=auto_bodies[i],parent_key=parent_keys[i])
        current,source=repo.current()
        plan=mainlane.prepare(current,source,pin,payload,now=int(time.time()),grant=grant)
        assert plan and current==s
        assert sha256(plan.wire.sealed).hexdigest()==WIRE
        output=ProviderResult("gemini",MODEL,usage_known=True,input_tokens=100,output_tokens=20,finish_reason="stop",
            content='{"status":"grounded","note":"","claims":[{"text":"E01","quotes":["E01"]}]}')
        checked=mainlane.select(plan,output);assert checked
        mid=repo.publish(plan,receipt,cap,WIRE,output,checked)
        assert mid is not None
        assert repo.publish(plan,receipt,cap,WIRE,output,checked) is None
    finally:
        mainlane.transaction=previous_transaction
    assert one(db,"select state from smartcampus_private.auto_chat_turns where id=%s",(args[0],))=="completed"
    assert one(db,"select count(*) from public.messages where owner_key=%s and thread_id=%s",(c["sub"],args[1]))==2
    assert one(db,"select count(*) from public.message_citations where message_id=%s and quote_hash=%s",(mid,QHASH))==1
    assert one(db,"select provider from smartcampus_private.assistant_message_metadata where message_id=%s",(mid,))=="gemini"
    print("PASS actual native canonical history pair/citation/provider metadata and parent completed atomically; replay no duplicate")
    # Restore earlier accepted parent for the canonical competing-child test.
    i=accepted[0]; c,args,s,cap=requests[i];receipt=results[i][1]
    # No reset/truncate/replay or direct canonical bypass.
    adult.bad(db,"update sc_gemini_main.project set opening_used_upper=1")
    adult.bad(db,"delete from sc_gemini_main.egress")
    adult.bad(db,"truncate sc_gemini_main.egress")
    role(db,c)
    # A canonical competing child has a normal workspace receipt; the new
    # trigger must veto insertion after an existing Gemini marker.
    db.execute("insert into smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result) values(%s,%s,%s,'{}')",(c["sub"],args[2],args[5]))
    adult.bad(db,"""insert into smartcampus_private.assistant_operations(owner_key,operation_key,thread_id,document_id,
      request_fingerprint,source_fingerprint,notice_version,consent_epoch)
      values(%s,%s,%s,%s,%s,%s,'fixture',now())""",(c["sub"],args[2],args[1],args[3],args[5],args[4]))
    db.execute("reset role")
    print("PASS retained ledger and competing canonical child denied")
    # Separate provider disable/rotation (cannot roll back old authority)
    db.execute("update sc_gemini_main.provider_authority set disabled=true,sequence=2")
    role(db,c)
    assert native(db,"authority",()) is None
    assert native(db,"scope",args) is None
    db.execute("reset role")
    adult.bad(db,"update sc_gemini_main.provider_authority set sequence=1,disabled=false")
    print("PASS provider-specific registry disable and stale proof rollback denied")
    db.execute("update public.auth_profiles set verified_consent=false,consent_version=null,consent_accepted_at=null where owner_key=%s",(c["sub"],))
    role(db,c)
    rev=revision()
    assert native(db,"consent_state",())=={"ready":False,"accepted":False,"notice":"workspace-gemini-free-v1","revision":rev}
    assert choose(False,uuid4(),rev)["result"]=="applied"
    assert choose(True,uuid4(),rev+1)=={"result":"denied"}
    db.execute("reset role")
    assert one(db,"select count(*) from sc_gemini_main.consent where actor=%s and revoked_at is not null",(c["sub"],))==1
    print("PASS own Google withdrawal remains possible after base consent revoked; positive denied")


def main():
    if not __debug__:
        raise SystemExit("Native assertions must be enabled")
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin",type=Path,default=PG)
    parser.add_argument("--standing",action="store_true")
    parser.add_argument("--owner-static",action="store_true")
    parser.add_argument("--terminal-recovery",action="store_true")
    parser.add_argument("--tcp-loopback",action="store_true")
    opt=parser.parse_args()
    if opt.terminal_recovery and not (opt.standing or opt.owner_static):
        parser.error("--terminal-recovery requires a standing fixture")
    pg=opt.pg_bin.resolve(strict=True)
    for k in list(os.environ):
        if k.startswith("PG"): del os.environ[k]
    for k in ("SMARTCAMPUS_DATABASE_URL","DATABASE_URL","SUPABASE_DB_URL"):
        os.environ.pop(k,None)
    os.environ.update(PYTHON_DOTENV_DISABLED="1",SMARTCAMPUS_RELEASE_MODE="fixture",
        OPENAI_API_KEY="",GROQ_API_KEY="",CLOUDFLARE_API_TOKEN="",AXFORGE_API_KEY="",GEMINI_API_KEY="",
        SMARTCAMPUS_GEMINI_MAIN_PRODUCTION_KEY="")
    with tempfile.TemporaryDirectory(prefix="sc-gemini-main-pg-",dir="/tmp") as scratch:
        home=Path(scratch);data=home/"data";sock=home/"socket";sock.mkdir(mode=0o700)
        env={"PATH":"/usr/bin:/bin","LC_ALL":"C","HOME":str(home)}
        def cmd(tool,*args):
            subprocess.run([str(pg/tool),*map(str,args)],env=env,check=True,stdout=subprocess.DEVNULL)
        if opt.tcp_loopback:
            # Some local clouds deny AF_UNIX. Use only a fresh isolated
            # 127.0.0.1 cluster, ephemeral port, random SCRAM and no Unix listener.
            password=secrets.token_hex(32);pw=home/"pw"
            pw.write_text(password+"\n");pw.chmod(0o600)
            cmd("initdb","-D",data,"-U","postgres","-E","UTF8","--locale=C",
                "--auth-local=reject","--auth-host=scram-sha-256","--pwfile",pw)
            pw.unlink()
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1",0));port=s.getsockname()[1]
            cmd("pg_ctl","-D",data,"-l",home/"pg.log","-o",f"-h 127.0.0.1 -k '' -p {port}","-w","start")
            dsn=dict(host="127.0.0.1",hostaddr="127.0.0.1",port=port,user="postgres",dbname="postgres",
                     password=password,sslmode="disable",connect_timeout=5)
        else:
            cmd("initdb","-D",data,"-U","postgres","-E","UTF8","--locale=C","--auth-local=trust","--auth-host=reject")
            cmd("pg_ctl","-D",data,"-l",home/"pg.log","-o",f"-c listen_addresses='' -k {sock} -p {PORT}","-w","start")
            dsn=dict(host=str(sock),port=PORT,user="postgres",dbname="postgres",connect_timeout=5)
        def verify_cluster(db):
                assert one(db,"select host(inet_server_addr())")==("127.0.0.1" if opt.tcp_loopback else None)
                assert one(db,"show listen_addresses")==("127.0.0.1" if opt.tcp_loopback else "")
                assert Path(one(db,"show data_directory")).resolve()==data.resolve()
        reopened=None
        running=True
        def activate_cohort(db,cutoff,cohort):
            nonlocal reopened,running
            # The checked-in owner activation deliberately forbids TCP even
            # for the exact disposable synthetic issuer. Do not patch or
            # bypass that guard. Exercise the rejection, close the cluster,
            # and run the SAME function on the SAME isolated data directory
            # in native single-user mode (no inet_server_addr / no socket).
            try:
                db.execute("select smartcampus_private.activate_workspace_adult_audience(%s,29,%s,%s)",(cutoff,cohort,"e"*64))
            except psycopg.Error as exc:
                assert exc.diag.message_primary=="adult_cohort_target_unreviewed"
            else:raise AssertionError("synthetic owner activation accepted a TCP connection")
            assert not one(db,"select enabled from smartcampus_private.workspace_adult_audience")
            assert one(db,"select count(*) from smartcampus_private.workspace_adult_attestation")==0
            db.close()
            cmd("pg_ctl","-D",data,"-m","fast","-w","stop");running=False
            assert len(cohort)==64 and all(ch in "0123456789abcdef" for ch in cohort)
            raw=f"select smartcampus_private.activate_workspace_adult_audience('{cutoff.isoformat()}'::timestamptz,29,'{cohort}','{'e'*64}');"
            statement="DO $fixture$ BEGIN IF inet_server_addr() IS NOT NULL THEN RAISE EXCEPTION 'not single-user'; END IF; "+raw.replace("select ", "perform ",1)+" END $fixture$;\n\n"
            checked=subprocess.run([pg/"postgres","--single","-j","-D",data,"postgres"],env=env,
                    input=statement,text=True,capture_output=True,timeout=120)
            if checked.returncode or any(x in checked.stdout+checked.stderr for x in ("ERROR:","FATAL:","PANIC:")):
                raise RuntimeError("native single-user cohort activation failed")
            cmd("pg_ctl","-D",data,"-l",home/"pg.log","-o",f"-h 127.0.0.1 -k '' -p {port}","-w","start");running=True
            reopened=psycopg.connect(**dsn,autocommit=True)
            verify_cluster(reopened)
            assert reopened.execute("""select enabled,cohort_count,cohort_sha from smartcampus_private.workspace_adult_audience""").fetchone()==(True,29,cohort)
            assert one(reopened,"select count(*) from smartcampus_private.workspace_adult_attestation")==29
            print("PASS real TCP owner activation denied; exact single-user activation committed; verified same local cluster/cohort after restart")
            return reopened
        try:
            with psycopg.connect(**dsn,autocommit=True) as db:
                verify_cluster(db)
                scenario(db,dsn,standing=opt.owner_static or opt.standing,owner_static=opt.owner_static,
                         terminal_recovery=opt.terminal_recovery,tcp_loopback=opt.tcp_loopback,
                         activate_cohort=activate_cohort if opt.tcp_loopback else None)
        finally:
            if reopened is not None:reopened.close()
            if running:cmd("pg_ctl","-D",data,"-m","fast","-w","stop")
    print("PASS disposable local cluster cleanup")
if __name__=="__main__":main()
