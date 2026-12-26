"""Held standing daily native guard, exact production-equivalent local schema.

Only disposable Unix socket/fixture identities/digests; never test hosted or
use vendor tokens. The wire mounting below exists ONLY in this test cluster.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from threading import Barrier
from uuid import uuid4
import json
import os
import subprocess
import sys
import tempfile

import psycopg
from psycopg import Error

ROOT=Path(__file__).resolve().parents[2]
DB=ROOT/"database/supabase"
PG=Path(sys.argv[1] if len(sys.argv)>1 else "/opt/homebrew/opt/postgresql@16/bin").resolve(strict=True)
REF="xfixvobhhzdvxajjwjlj"
PRE="tuzspnktaesibhpecrzo"
ISSUER=f"https://{REF}.supabase.co/auth/v1"
DEPLOY="dpl_standingfixture2026"
SHA="a"*40
ACCOUNT="b"*32
CREDENTIAL="c"*64
MODEL="@cf/zai-org/glm-4.7-flash"
RECIPIENT="cloudflare.glm47.flash.production-v1"
NOTICE="standing-fixture-v2"
ISSUE="aw.Yg.Yw"
REVOKE="YQ.Yg.Yw"
PROOF='{"schema":"ordinary-v2-standing-cf","synthetic":true}'
digest=lambda v:sha256(v.encode()).hexdigest()
PROOF_SHA=digest(PROOF)
PORT=55539
WRITER="smartcampus_cf_day_v2_writer"
WORKSPACE_ROLE="smartcampus_workspace_api"

def val(db,sql,params=None):
    return db.execute(sql,params).fetchone()[0]
def put(db,sql,params=None):
    db.execute(sql,params)
def epoch(db):
    return int(val(db,"select extract(epoch from clock_timestamp())::bigint"))-1
def login(db,uid,sid):
    claims={"sub":str(uid),"session_id":str(sid),"role":"authenticated","aud":"authenticated",
            "iss":ISSUER,"exp":epoch(db)+600,"is_anonymous":False,"amr":[{"method":"oauth"}]}
    put(db,"select set_config('request.jwt.claim.sub',%s,false),set_config('request.jwt.claims',%s,false)",
        (str(uid),json.dumps(claims)))
def as_role(db,role,sql,params=None):
    with db.transaction():
        put(db,"set local role "+role)
        return val(db,sql,params)
def fail(fn,code):
    try:fn()
    except Error as e:assert e.diag.message_primary==code,(code,e.diag.message_primary)
    else:raise AssertionError("unexpected successful forbidden action: "+code)
def reg(db,record):
    return val(db,"select smartcampus_private.register_standing_cf_v2(%s::jsonb)",(json.dumps(record),))
def apply(db,p):
    return as_role(db,WRITER,"select smartcampus_private.apply_standing_cf_day_v2(%s::jsonb)",(json.dumps(p),))
def invalidate(db,gen,reason,proof=digest("daily-negative-fixture")):
    return as_role(db,WRITER,"select smartcampus_private.invalidate_standing_cf_day_v2(%s,%s,%s,%s)",
        (ACCOUNT,gen,reason,proof))
def day_count(db):
    return val(db,"select count(*) from smartcampus_private.standing_cf_v2_days")
def receipt(db,gen,*,derate=7000):
    now=epoch(db)
    day=datetime.fromtimestamp(now,timezone.utc)
    return dict(deployment_id=DEPLOY,source_sha=SHA,prod_ref=REF,preview_ref=PRE,issue_sequence=1,revoke_sequence=1,
        account_id=ACCOUNT,credential_fingerprint=CREDENTIAL,static_proof_sha256=PROOF_SHA,
        writer_fence_id="synthetic-exclusive-v2",utc_day=day.strftime("%Y-%m-%d"),
        observed_at=now,expires_at=now+600,proof_sha256=digest(f"fixture-receipt-{gen}"),
        subscriptions_sha256=digest("fixture-complete-empty-subscriptions"),preview_receipt_sha256=digest("fixture-preview-drained"),
        prod_gross=585,preview_gross=0,prod_carry=1000,preview_carry=0,preview_total=0,
        external_upper=0,prod_total=derate,margin=300,generation=gen,
        preview_off_verified=True,preview_expired_verified=True,
        preview_drained_verified=True,subscriptions_complete_empty=True)
def native_current(db,p,generation=None):
    return as_role(db,WORKSPACE_ROLE,"""select smartcampus_private.standing_cf_day_v2_current(
       %s,%s,%s,1,1,%s,%s)""",(DEPLOY,SHA,REF,p["expires_at"],generation or p["generation"]))
def register_fixture_user(db):
    uid,sid=uuid4(),uuid4()
    email="standing-synthetic@example.test"
    put(db,"insert into auth.users(id,email,email_confirmed_at) values(%s,%s,now())",(uid,email))
    put(db,"insert into auth.sessions(id,user_id) values(%s,%s)",(sid,uid))
    put(db,"insert into auth.identities values(%s,'google',jsonb_build_object('email',%s::text,'email_verified',true,'sub',%s::text))",
        (uid,email,uid))
    version=val(db,"select current_version from public.consent_policy")
    with db.transaction():
        login(db,uid,sid)
        put(db,"set local role smartcampus_workspace_api")
        put(db,"update public.auth_profiles set verified_consent=true,consent_version=%s,consent_accepted_at=now() where owner_key=%s",(version,uid))
    put(db,"insert into smartcampus_private.assistant_consents(owner_key,notice_version,recipients) values(%s,%s,%s)",
        (uid,NOTICE,[RECIPIENT]))
    return uid,sid
def new_operation(db,uid):
    course,doc,thread,operation=(uuid4() for _ in range(4))
    put(db,"insert into public.courses(id,owner_key,title) values(%s,%s,'Synthetic')",(course,uid))
    put(db,"insert into public.documents(id,owner_key,course_id,title,ingestion_status) values(%s,%s,%s,'Synthetic','ready')",(doc,uid,course))
    put(db,"insert into public.threads(id,owner_key,course_id,title) values(%s,%s,%s,'Synthetic')",(thread,uid,course))
    put(db,"insert into smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result) values(%s,%s,%s,'{}')",(uid,operation,"f"*64))
    put(db,"""insert into smartcampus_private.assistant_operations
        (id,owner_key,operation_key,thread_id,document_id,request_fingerprint,source_fingerprint,notice_version,consent_epoch)
        select %s,%s,%s,%s,%s,%s,%s,%s,accepted_at from smartcampus_private.assistant_consents
        where owner_key=%s and notice_version=%s""",(operation,uid,operation,thread,doc,"f"*64,"e"*64,NOTICE,uid,NOTICE))
    return operation

with tempfile.TemporaryDirectory(dir="/tmp",prefix="sc-standing-pg-") as scratch:
    home=Path(scratch); data=home/"data"; socket=home/"socket"; socket.mkdir(mode=0o700)
    env={"PATH":"/usr/bin:/bin","LC_ALL":"C","HOME":str(home)}
    subprocess.run([PG/"initdb","-D",data,"-U","postgres","-E","UTF8",
                    "--auth-local=trust","--auth-host=reject"],check=True,env=env,stdout=subprocess.DEVNULL)
    subprocess.run([PG/"pg_ctl","-D",data,"-l",home/"postgres.log","-o",
                    f"-k {socket} -h '' -p {PORT}", "-w","start"],check=True,env=env,stdout=subprocess.DEVNULL)
    try:
        def conn():
            return psycopg.connect(host=str(socket),port=PORT,dbname="postgres",user="postgres",
                                   autocommit=True,connect_timeout=5)
        with conn() as db:
            assert val(db,"select inet_server_addr() is null")
            assert Path(val(db,"show data_directory")).resolve()==data.resolve()
            migrations=sorted((DB/"migrations").glob("*.sql"))
            cutoff="20261222111002_full_syllabus_assistant.sql"
            closed=ROOT/"tools/closed_stage"; ops=DB/"operations"
            for path in (closed/"bootstrap.sql",*(x for x in migrations if x.name<cutoff),
                         ops/"preview_api.sql",ops/"profile_api.sql",*(x for x in migrations if x.name>=cutoff),
                         ops/"assistant_api_grants.sql"):
                put(db,path.read_text())
            put(db,"select set_config('smartcampus.production_issuer',%s,false)",(ISSUER,))
            put(db,"select set_config('smartcampus.preview_issuer',%s,false)",(f"https://{PRE}.supabase.co/auth/v1",))
            for name in ("production_admission.sql","personal_external_meter_candidate.sql"):
                put(db,(ops/name).read_text())
            put(db,(closed/"release.sql").read_text())
            put(db,"set smartcampus.personal_mark_lease_install_ref='xfixvobhhzdvxajjwjlj'")
            put(db,(ops/"personal_external_mark_minimum_lease.sql").read_text())
            signatures=("smartcampus_personal.require_release(text,text,text,text,bigint,bigint,bigint)",
              "smartcampus_private.assistant_reserve_external_held(uuid,text,text,text,text,integer,integer)")
            before=[val(db,"select pg_get_functiondef(%s::regprocedure)",(sig,)) for sig in signatures]
            put(db,"set smartcampus.standing_cf_v2_install_ref='xfixvobhhzdvxajjwjlj'")
            put(db,(ops/"assistant_standing_cf_day_v2.sql").read_text())
            assert before==[val(db,"select pg_get_functiondef(%s::regprocedure)",(sig,)) for sig in signatures]
            assert not val(db,"select exists(select from smartcampus_private.standing_cf_v2_binding)")
            for role in ("anon","authenticated","service_role",WORKSPACE_ROLE,WRITER):
                for table in ("standing_cf_v2_scope","standing_cf_v2_days","standing_cf_v2_keys",
                              "standing_cf_v2_binding","standing_cf_v2_invalidations","assistant_release_approvals"):
                    assert not val(db,"select has_table_privilege(%s,%s,'INSERT,UPDATE,DELETE')",(role,"smartcampus_private."+table))
                for fn in ("register_standing_cf_v2(jsonb)",):
                    assert not val(db,"select has_function_privilege(%s,%s,'EXECUTE')",(role,"smartcampus_private."+fn))
                assert val(db,"select has_function_privilege(%s,'smartcampus_private.apply_standing_cf_day_v2(jsonb)','EXECUTE')",(role,))==(role==WRITER)
            assert not val(db,"select rolcanlogin or rolsuper or rolcreaterole or rolbypassrls from pg_roles where rolname=%s",(WRITER,))
            print("PASS held install unchanged v1, dormant pointer and scoped ACL")
            put(db,"update smartcampus_private.production_admission set mode='open'")
            put(db,"update smartcampus_private.assistant_config set rollout='all'")
            uid,sid=register_fixture_user(db)
            prior=new_operation(db,uid)
            put(db,"update smartcampus_private.assistant_operations set state='uncertain' where id=%s",(prior,))
            put(db,"""insert into smartcampus_private.assistant_attempts
               (operation_id,attempt_no,provider,model,quota_scope,status,sent_at,dispatch_marked_at,settled_at,
                reserved_units,estimated_input_tokens,max_output_tokens,error_class)
               values(%s,3,'cloudflare',%s,'cloudflare-free','uncertain',
                 date_trunc('day',now(),'UTC')-interval '2 minutes',date_trunc('day',now(),'UTC')-interval '2 minutes',
                 now(),1000,80000,2000,'uncertain')""",(prior,MODEL))
            put(db,"""insert into smartcampus_private.assistant_usage_daily
                (provider,quota_scope,resource,window_start,window_end,reserved_units,actual_units)
                values('cloudflare','cloudflare-free','neurons',date_trunc('day',now(),'UTC'),
                       date_trunc('day',now(),'UTC')+interval '24 hours',585,200)""")
            put(db,"""insert into smartcampus_private.assistant_provider_policy
               (provider,model,operator,recipient_id,approved,synthetic_only,verified_free,privacy_verified,account_verified,
               valid_until,quota_scope,max_input_tokens,context_tokens,max_output_tokens,requests_minute,requests_day,input_tokens_minute,units_day)
               values('cloudflare',%s,'cloudflare',%s,true,false,true,true,true,now()+interval '30 minutes',
                      'cloudflare-free',80000,131072,2000,5,100,250000,7000)""",(MODEL,RECIPIENT))
            put(db,"insert into smartcampus_private.assistant_release_approvals(deployment_id,purpose,sequence,capsule) values(%s,'issue',1,%s),(%s,'revoke',1,%s)",
                (DEPLOY,ISSUE,DEPLOY,REVOKE))
            put(db,"insert into smartcampus_private.assistant_release_evidence(deployment_id,sequence,proof) values(%s,1,%s)",(DEPLOY,PROOF))
            val(db,"select smartcampus_personal.activate_first(%s,%s,%s,1,1,now()+interval '10 minutes',true,false)",(DEPLOY,SHA,REF))
            put(db,"insert into smartcampus_private.standing_cf_v2_keys values('fixture-issue','issue','active'),('fixture-revoke','revoke','active')")
            now=epoch(db)
            registration=dict(deployment_id=DEPLOY,source_sha=SHA,prod_ref=REF,preview_ref=PRE,
                issue_sequence=1,revoke_sequence=1,account_id=ACCOUNT,credential_fingerprint=CREDENTIAL,
                static_proof_sha256=PROOF_SHA,issue_capsule_sha256=digest(ISSUE),revoke_capsule_sha256=digest(REVOKE),
                issue_kid="fixture-issue",revoke_kid="fixture-revoke",issue_not_before=now-10,issue_accept_by=now+500,
                revoke_not_before=now-15,revoke_accept_by=now+490,writer_fence_id="synthetic-exclusive-v2",
                free_dashboard_sha256=digest("synthetic-reviewed-positive-free-witness"),dashboard_checked_at=now,
                exclusive_until=now+3600,prior_prod_carry_floor=927,prior_preview_carry_floor=0)
            fail(lambda:reg(db,dict(registration,static_proof_sha256="0"*64)),"standing_v2_heads_mismatch")
            fail(lambda:reg(db,dict(registration,dashboard_checked_at=now-86401)),"standing_v2_dashboard_witness_stale")
            try:reg(db,dict(registration,issue_accept_by=now-2))
            except Error as exc:assert exc.sqlstate=="23514"
            else:raise AssertionError("stale accepted window")
            accepted=reg(db,registration)
            assert int(accepted.timestamp())>=now
            assert day_count(db)==0
            fail(lambda:apply(db,receipt(db,1)),"standing_v2_runtime_not_mounted")
            # A fixture binding alone with old native code is not permission.
            put(db,"insert into smartcampus_private.standing_cf_v2_binding values(true,%s,1,1,%s,%s)",(DEPLOY,"a"*64,"b"*64))
            fail(lambda:apply(db,receipt(db,1)),"standing_v2_runtime_not_mounted")
            print("PASS explicit current registration/head proof/actual DB acceptance, missing/unmounted guard fails closed")

            # Test-only native wiring. The migration itself left v1 unchanged.
            # Actual application v2 wire integration still remains separately held.
            require=before[0]
            anchor="and cfg.valid_until>clock_timestamp()+interval '5 seconds';"
            assert require.count(anchor)==1
            require=require.replace(anchor,anchor[:-1]+"""
    and smartcampus_private.standing_cf_day_v2_current(p_deployment,p_sha,p_ref,p_issue,p_revoke,p_proof_expires,
      nullif(current_setting('smartcampus.fixture_day_generation',true),'')::bigint);""")
            put(db,require)
            reserve=before[1]
            anchor="ts:=clock_timestamp();"
            assert reserve.count(anchor)==1
            reserve=reserve.replace(anchor,anchor+"""
  if p_provider='cloudflare' and not smartcampus_private.standing_cf_day_v2_current(
     current_setting('smartcampus.fixture_deploy',true),current_setting('smartcampus.fixture_sha',true),
     current_setting('smartcampus.fixture_ref',true),1,1,
     nullif(current_setting('smartcampus.fixture_expiry',true),'')::bigint,
     nullif(current_setting('smartcampus.fixture_day_generation',true),'')::bigint)
  then return 'route_unverified'; end if;""")
            put(db,reserve)
            hashes=[val(db,"select encode(sha256(convert_to(prosrc,'UTF8')),'hex') from pg_proc where oid=%s::regprocedure",(sig,)) for sig in signatures]
            put(db,"update smartcampus_private.standing_cf_v2_binding set require_release_sha256=%s,reserve_sha256=%s",tuple(hashes))
            p=receipt(db,1)
            fail(lambda:apply(db,dict(p,account_id="f"*32)),"standing_v2_wrong_scope")
            fail(lambda:apply(db,dict(p,utc_day="2099-01-01")),"standing_v2_stale_or_future_day_evidence")
            fail(lambda:apply(db,dict(p,preview_expired_verified=False)),"standing_v2_day_shape")
            fail(lambda:apply(db,dict(p,prod_carry=927)),"standing_v2_ledger_changed")
            fail(lambda:apply(db,dict(p,prod_gross=584)),"standing_v2_ledger_changed")
            fail(lambda:apply(db,dict(p,preview_total=2700,preview_gross=2700)),"standing_v2_day_budget")
            pending=new_operation(db,uid)
            fail(lambda:apply(db,p),"standing_v2_drain_required")
            put(db,"update smartcampus_private.assistant_operations set state='failed' where id=%s",(pending,))
            assert day_count(db)==0
            rendezvous=Barrier(2)
            def worker(record):
                with conn() as connection:
                    rendezvous.wait(timeout=10)
                    return apply(connection,record)
            with ThreadPoolExecutor(max_workers=2) as pool:
                assert list(pool.map(worker,[p,p]))==[1,1]
            assert day_count(db)==1
            assert val(db,"select valid_until from smartcampus_personal.activation").timestamp()==p["expires_at"]
            assert val(db,"select valid_until from smartcampus_private.assistant_provider_policy where provider='cloudflare'").timestamp()==p["expires_at"]
            fail(lambda:apply(db,dict(p,proof_sha256="f"*64)),"standing_v2_generation_conflict")
            login(db,uid,sid)
            assert native_current(db,p) is True and native_current(db,p,2) is False
            for key,value in (("fixture_deploy",DEPLOY),("fixture_sha",SHA),("fixture_ref",REF),
                              ("fixture_expiry",str(p["expires_at"])),("fixture_day_generation","2")):
                val(db,"select set_config(%s,%s,false)",("smartcampus."+key,value))
            op_id=new_operation(db,uid)
            assert as_role(db,WORKSPACE_ROLE,"select smartcampus_private.assistant_reserve_external(%s,'cloudflare',%s,%s,%s,1000,100)",
                (op_id,MODEL,NOTICE,"e"*64))=="route_unverified"
            assert not val(db,"select exists(select from smartcampus_private.assistant_attempts where operation_id=%s)",(op_id,))
            put(db,"update smartcampus_private.assistant_operations set state='failed' where id=%s",(op_id,))
            print("PASS wrong scope/day/fence/carry/gross/pending and stale wire generation; two concurrent exact ACKs = one append")
            p2=receipt(db,2,derate=6500); assert apply(db,p2)==2
            fail(lambda:apply(db,receipt(db,3,derate=7000)),"standing_v2_same_day_cap_increase")
            login(db,uid,sid); assert native_current(db,p2) is True and native_current(db,p) is False
            assert val(db,"select reserved_units from smartcampus_private.assistant_usage_daily where provider='cloudflare' and resource='neurons'")==585
            assert val(db,"select reserved_units from smartcampus_private.assistant_attempts where operation_id=%s",(prior,))==1000
            assert invalidate(db,2,"evidence_unavailable") is True
            assert invalidate(db,2,"evidence_unavailable") is True
            assert native_current(db,p2) is False
            fail(lambda:apply(db,p2),"standing_v2_generation_conflict")
            # A transient failure can get a *new* verified generation; a
            # known plan/fence/credential change cannot reuse this owner scope.
            p3=receipt(db,3,derate=6500); assert apply(db,p3)==3
            assert native_current(db,p3) is True
            val(db,"select 1")
            put(db,"update smartcampus_private.standing_cf_v2_keys set key_state='retired' where kid='fixture-issue'")
            assert native_current(db,p3) is True
            assert invalidate(db,3,"evidence_unavailable") is True
            assert native_current(db,p3) is False
            assert invalidate(db,3,"plan_changed") is True  # stronger negative after transient closure
            assert native_current(db,p3) is False
            fail(lambda:apply(db,receipt(db,4,derate=6500)),"standing_v2_owner_fence_invalidated")
            put(db,"update smartcampus_private.standing_cf_v2_keys set key_state='revoked' where kid='fixture-issue'")
            fail(lambda:put(db,"update smartcampus_private.standing_cf_v2_keys set key_state='active' where kid='fixture-issue'"),"standing_v2_key_state_monotone")
            put(db,"insert into smartcampus_private.assistant_release_approvals(deployment_id,purpose,sequence,disabled) values(%s,'issue',2,true)",(DEPLOY,))
            assert as_role(db,WORKSPACE_ROLE,"select smartcampus_private.read_standing_cf_v2(%s,'issue')",(DEPLOY,)) is None
            revoke_read=as_role(db,WORKSPACE_ROLE,"select smartcampus_private.read_standing_cf_v2(%s,'revoke')",(DEPLOY,))
            assert revoke_read["format"]=="standing-v2" and revoke_read["revoke_key_state"]=="active"
            assert day_count(db)==3 and val(db,"select count(*) from smartcampus_private.standing_cf_v2_invalidations")==3
            print("PASS same-day low-water, historical carry/gross untouched, invalidation/negative ACK/recovery, key/approval revocation, independent withdrawal")
    finally:
        subprocess.run([PG/"pg_ctl","-D",data,"-m","immediate","-w","stop"],
                       check=True,env=env,stdout=subprocess.DEVNULL)
