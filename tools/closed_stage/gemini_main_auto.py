"""Actual isolated Unix-only PG16 main Gemini Auto meter acceptance. No provider."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time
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


def scenario(db,dsn):
    global WIRE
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
    db.execute("select smartcampus_private.activate_workspace_adult_audience(%s,29,%s,%s)",(cutoff,cohort,"e"*64))
    db.execute("update smartcampus_private.assistant_config set rollout='all'")
    db.execute("insert into smartcampus_private.assistant_release_approvals(deployment_id,purpose,sequence,capsule) values(%s,'issue',1,'aw.Yg.Yw'),(%s,'revoke',1,'aw.Yg.Yw')",(DEPLOY,DEPLOY))
    assert one(db,"select smartcampus_personal.activate_first(%s,%s,%s,1,1,now()+interval '10 minutes',true,false)",(DEPLOY,SRC,REF))==0
    db.execute((DB/"operations/gemini_main_auto_held.sql").read_text())
    assert one(db,"select count(*) from sc_gemini_main.project")==0
    for ts,expected in (("2026-12-24T18:59:59Z","2026-12-24T19:00:00+00:00"),
                        ("2026-12-24T19:00:00Z","2026-12-25T19:00:00+00:00")):
        assert one(db,"select smartcampus_personal.next_reset(%s::timestamptz)",(ts,)).astimezone(timezone.utc).isoformat()==expected
    for ts,expected in (("2026-12-24T19:00:00Z","2026-12-25T08:00:00+00:00"),
                        ("2026-12-25T08:00:00Z","2026-12-26T08:00:00+00:00"),
                        ("2026-03-08T12:00:00Z","2026-03-09T07:00:00+00:00")):
        assert one(db,"select ends_at from sc_gemini_main.pacific_window(%s::timestamptz)",(ts,)).astimezone(timezone.utc).isoformat()==expected
    print("PASS native independent Almaty/Pacific reset boundaries and DST")
    for r in ("anon","authenticated","service_role","smartcampus_workspace_api"):
        assert not one(db,"select has_table_privilege(%s,'sc_gemini_main.egress','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')",(r,))
        assert not one(db,"select has_table_privilege(%s,'sc_gemini_main.edition','SELECT,INSERT,UPDATE,DELETE')",(r,))
        assert not one(db,"select has_table_privilege(%s,'sc_gemini_main.consent_operation','SELECT,INSERT,UPDATE,DELETE')",(r,))
        assert not one(db,"select has_table_privilege(%s,'sc_gemini_main.consent_cursor','SELECT,INSERT,UPDATE,DELETE')",(r,))
        assert one(db,"select has_function_privilege(%s,'smartcampus_private.main_gemini_consent_receipt(text,boolean,uuid,bigint)','EXECUTE')",(r,))==(r=="smartcampus_workspace_api")
        assert one(db,"select has_function_privilege(%s,'smartcampus_private.main_gemini_scope(uuid,uuid,uuid,uuid,text,text,jsonb)','EXECUTE')",(r,))==(r=="smartcampus_workspace_api")
    now=one(db,"select floor(extract(epoch from clock_timestamp()))::bigint")
    expiry=now+500
    frontend="dpl_GeminiFrontendFixture1"; frontend_sha="c"*40
    original_projection=[dict(ordinal=1,topic="grading",chunk_index=0,locator=LOC,start=0,end=len(QUOTE),hash=QHASH)]
    projection=ga.projection_pin(original_projection)
    expected=DeploymentIdentity("team_fixture123","prj_fixture123",DEPLOY,"smartcampus-backend-abcdefghi-yerassyl-clous-projects.vercel.app",
        "1234567","main",SRC,REF,adult.PREVIEW.split("//")[1].split(".")[0],str(uuid4()),"fixture")
    release=ReleaseSequencePin(DEPLOY,1,1,expiry)
    manifest={**ga.FIXED, "project_pin":"1"*64,"credential_pin":"2"*64,
        "eligibility_evidence_pin":"3"*64,"quota_evidence_pin":"4"*64,"preview_fence_evidence_pin":"5"*64,
        "region_edge_evidence_pin":"6"*64,"region_key_pin":"7"*64,"frontend_deployment":frontend,
        "frontend_sha":frontend_sha,"cohort_authority":"e"*64,"opening_epoch":now,
        "opening_day":datetime.fromtimestamp(now,__import__("zoneinfo").ZoneInfo("America/Los_Angeles")).date().isoformat(),
        "opening_used_upper":0,"catalog":[dict(source_sha=ORIG,text_sha=TEXT,rights_pin="4"*64,projection_pin=projection)],
        "canonical_issue":1,"canonical_revoke":1}
    raw=ga.canonical(manifest);manifest_sha=sha256(raw.encode("ascii")).hexdigest()
    key=Ed25519PrivateKey.generate();keys={"fixture-issue":PinnedPublicKey("issue",key.public_key(),now-10,now+600)}
    claims=dict(iss=ga.ISSUER,aud=ga.AUDIENCE,sub=expected.subject,iat=now,nbf=now,exp=expiry,jti=str(uuid4()),schema=1,
        purpose=ga.PURPOSE,sequence=1,target=expected.target_claim(),review_ref="fixture",manifest_sha256=manifest_sha)
    capsule=jwt.encode(claims,key,algorithm="EdDSA",headers={"typ":ga.TYPE,"kid":"fixture-issue"})
    capsule_sha=sha256(capsule.encode("ascii")).hexdigest()
    grant=ga.verify_grant(dict(sequence=1,disabled=False,capsule=capsule,manifest=raw),expected=expected,
                          release=release,public_keys=keys,now=now)
    assert grant
    db.execute("insert into sc_gemini_main.provider_authority values(true,%s,1,false,%s,%s,%s,%s,to_timestamp(%s))",
               (DEPLOY,capsule,raw,capsule_sha,manifest_sha,expiry))
    base_target=dict(deployment=DEPLOY,sha=SRC,db=REF,issue=1,revoke=1,expires=expiry,
                     provider_seq=1,provider_manifest=manifest_sha,provider_capsule=capsule_sha)
    db.execute("""insert into sc_gemini_main.project(singleton,project_pin,credential_pin,approval_pin,deployment,source_sha,db_ref,issue_seq,revoke_seq,enabled,
    whole_client_adult_professional_verified,free_unbilled_verified,single_project_writer_verified,prior_usage_reconciled,terms_version,
    checked_at,valid_until,opened_at,opening_day,opening_used_upper,opening_65s_quiet_verified)
    values(true,%s,%s,%s,%s,%s,%s,1,1,true,true,true,true,true,'google-gemini-api-2026-03-23',
    now(),now()+interval '9 minutes',to_timestamp(%s),(to_timestamp(%s) at time zone 'America/Los_Angeles')::date,0,true)""",
    ("1"*64,"2"*64,manifest_sha,DEPLOY,SRC,REF,now,now))
    db.execute("insert into sc_gemini_main.edition values(%s,%s,%s,%s,true,now()+interval '9 minutes',null)",(ORIG,TEXT,"4"*64,projection))
    db.execute("insert into sc_gemini_main.fact values(%s,%s,1,'grading',0,%s,0,%s,%s)",(ORIG,TEXT,LOC,len(QUOTE),QHASH))
    auth_proof=Jsonb({"sequence":grant.sequence,"manifest":grant.manifest_sha,"capsule":grant.capsule_sha})
    def consent_args(accepted,key,rev,proof=True):
        return ("workspace-gemini-free-v1",accepted,key,rev,auth_proof if accepted and proof else None)
    def choose(accepted,key,rev,proof=True):
        return native(db,"consent",consent_args(accepted,key,rev,proof))
    def revision():
        return native(db,"consent_state",())["revision"]
    requests=[]; payloads=[]; regions=[]; consent_keys=[]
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
        db.execute("""insert into smartcampus_private.auto_chat_turns(id,owner_key,thread_id,request_key,child_key,fingerprint,child_fingerprint,document_id,
          source_fingerprint,question,locale,state,route,next_action,budget) values(%s,%s,%s,%s,%s,%s,%s,%s,%s,
          'What is the grading breakdown?','en','generating','external','check_status','unknown')""",
          (turn,actor,thread,key,child,"6"*64,fp,doc,source.fingerprint))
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
        payloads.append(payload);regions.append(region)
    # Exact foreign parent, revoked Google notice, stale region, mismatched
    # target and wrong quote rights denied; no marker created.
    c,args,s,cap=requests[0]
    role(db,users[1]); assert native(db,"scope",args) is None
    role(db,c); assert native(db,"scope",(*args[:-1],Jsonb(dict(args[-1].obj,sha="0"*40)))) is None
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
        if pos==1:
            assert choose(False,uuid4(),revision())["result"]=="applied"
            assert native(db,"claim",(*args,Jsonb(s),receipt,cap,WIRE)) is None
            assert native(db,"settle",(args[0],receipt,cap,WIRE,"not_sent","a"*64))
        else:
            claim=native(db,"claim",(*args,Jsonb(s),receipt,cap,WIRE))
            assert claim is not None
            assert native(db,"live",(*args,Jsonb(s),receipt,cap,WIRE))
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
    i=accepted[2]; c,args,s,cap=requests[i];receipt=results[i][1]
    role(db,c)
    assert not native(db,"publishable",(*args,Jsonb(s),receipt,cap,WIRE))
    assert native(db,"close_local",args[:-1])=="unknown"
    assert native(db,"close_local",args[:-1]) is None
    db.execute("reset role")
    i=accepted[0]; c,args,s,cap=requests[i];receipt=results[i][1]
    role(db,c)
    assert native(db,"mark",(*args,Jsonb(s),cap,WIRE,input_bound,512))[0]=="already_marked"
    assert native(db,"claim",(*args,Jsonb(s),receipt,cap,WIRE)) is None
    assert native(db,"publishable",(*args,Jsonb(s),receipt,cap,WIRE))
    assert native(db,"close_local",args[:-1])=="external_metered"
    assert not native(db,"publishable",(*args,Jsonb(s),receipt,cap,WIRE))
    assert native(db,"close_local",args[:-1]) is None
    db.execute("reset role")
    print("PASS 29 concurrent local native markers: 13 admitted, 16 project-limit, 13 shared personal debits; revoke-before-claim not_sent retained, unknown freeze/local-only, duplicate claim denied, local fence closes publisher")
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
        repo=mainlane.Repository(c["sub"],pin,payload,args[-1].obj,grant,regions[i])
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
    for k in list(os.environ):
        if k.startswith("PG"): del os.environ[k]
    with tempfile.TemporaryDirectory(prefix="sc-gemini-main-pg-",dir="/tmp") as scratch:
        home=Path(scratch);data=home/"data";sock=home/"socket";sock.mkdir(mode=0o700)
        env={"PATH":"/usr/bin:/bin","LC_ALL":"C","HOME":str(home)}
        def cmd(tool,*args):
            subprocess.run([str(PG/tool),*map(str,args)],env=env,check=True,stdout=subprocess.DEVNULL)
        cmd("initdb","-D",data,"-U","postgres","-E","UTF8","--locale=C","--auth-local=trust","--auth-host=reject")
        cmd("pg_ctl","-D",data,"-l",home/"pg.log","-o",f"-c listen_addresses='' -k {sock} -p {PORT}","-w","start")
        dsn=dict(host=str(sock),port=PORT,user="postgres",dbname="postgres")
        try:
            with psycopg.connect(**dsn,autocommit=True) as db:
                assert one(db,"select inet_server_addr() is null")
                assert Path(one(db,"show data_directory")).resolve()==data.resolve()
                scenario(db,dsn)
        finally: cmd("pg_ctl","-D",data,"-m","fast","-w","stop")
    print("PASS disposable socket-only cleanup")
if __name__=="__main__":main()
