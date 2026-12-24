"""Actual standing runtime v2 mount, exact production-equivalent local schema.

Only disposable Unix socket/fixture identities/digests; never test hosted or
use vendor tokens. Uses exact owner-forward product mount SQL, not test-only replacements.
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
import time

import psycopg
from psycopg import Error

ROOT=Path(__file__).resolve().parents[2]
DB=ROOT/"database/supabase"
WITH_FAIR_SHARE="--with-fairshare" in sys.argv[1:]
pg_args=[x for x in sys.argv[1:] if x!="--with-fairshare"]
PG=Path(pg_args[0] if pg_args else "/opt/homebrew/opt/postgresql@16/bin").resolve(strict=True)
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
        result=val(db,sql,params)
        # Successful savepoint release retains SET LOCAL inside an outer
        # fixture transaction; restore its owner explicitly. Error paths
        # roll back the savepoint and restore role automatically.
        put(db,"reset role")
        return result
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

def verify_rotation(db, registration, p2, uid, sid):
    # Installation is a metadata-only owner step even while old rollout ALL.
    fn="smartcampus_private.rotate_standing_cf_runtime_v2(text,bigint,bigint,bigint,text,bigint,bigint,text,text)"
    signatures=("smartcampus_personal.require_release(text,text,text,text,bigint,bigint,bigint)",
                "smartcampus_private.assistant_reserve_external_held(uuid,text,text,text,text,integer,integer)",
                "smartcampus_private.apply_standing_cf_day_v2(jsonb)",
                "smartcampus_private.standing_cf_day_v2_current(text,text,text,bigint,bigint,bigint,bigint)")
    before=[val(db,"select pg_get_functiondef(%s::regprocedure)",(sig,)) for sig in signatures]
    initial_binding=val(db,"select to_jsonb(b) from smartcampus_private.standing_cf_v2_binding b")
    put(db,(DB/"operations/assistant_standing_cf_rotate_v2.sql").read_text())
    assert initial_binding==val(db,"select to_jsonb(b) from smartcampus_private.standing_cf_v2_binding b")
    assert before==[val(db,"select pg_get_functiondef(%s::regprocedure)",(sig,)) for sig in signatures]
    for role in ("anon","authenticated","service_role",WORKSPACE_ROLE,WRITER):
        assert not val(db,"select has_function_privilege(%s,%s,'EXECUTE')",(role,fn))
    assert not val(db,"select prosecdef from pg_proc where oid=%s::regprocedure",(fn,))
    assert val(db,"select rollout from smartcampus_private.assistant_config")=="all"
    assert native_current(db,p2) is True
    def activate(d,sha,issue=1,revoke=1):
        val(db,"select smartcampus_personal.pause()")
        val(db,"select smartcampus_personal.resume_reviewed(%s,%s,%s,%s,%s,now()+interval '10 minutes',true,false)",
            (d,sha,REF,issue,revoke))
    def fresh(d,sha,*,prod_floor=1000,preview_floor=0,credential=CREDENTIAL,until=None):
        now=epoch(db)
        proof=json.dumps({"schema":"ordinary-v2-standing-cf","synthetic_target":d},separators=(",",":"))
        put(db,"insert into smartcampus_private.assistant_release_approvals(deployment_id,purpose,sequence,capsule) values(%s,'issue',1,%s),(%s,'revoke',1,%s)",
            (d,ISSUE,d,REVOKE))
        put(db,"insert into smartcampus_private.assistant_release_evidence(deployment_id,sequence,proof) values(%s,1,%s)",(d,proof))
        row=dict(registration,deployment_id=d,source_sha=sha,static_proof_sha256=digest(proof),
            credential_fingerprint=credential,issue_not_before=now-10,issue_accept_by=now+500,
            revoke_not_before=now-15,revoke_accept_by=now+490,dashboard_checked_at=now-20,
            exclusive_until=until if until is not None else now+3600,prior_prod_carry_floor=prod_floor,
            prior_preview_carry_floor=preview_floor)
        reg(db,row); return row
    def rotate(row,*,old=DEPLOY,gen=2,proof=None):
        with db.transaction():
            return val(db,"select smartcampus_private.rotate_standing_cf_runtime_v2(%s,1,1,%s,%s,1,1,%s,%s)",
                (old,gen,row["deployment_id"],row["source_sha"],proof or row["static_proof_sha256"]))
    # Run all scenario mutations inside rollback to retain the existing V2
    # regression fixture and its subsequent invalidation/revoke tests.
    try:
        with db.transaction():
            good=fresh("dpl_standingfixtureRotateGood","b"*40)
            badcarry=fresh("dpl_standingfixtureRotateCarry","c"*40,prod_floor=927)
            badcred=fresh("dpl_standingfixtureRotateCred","d"*40,credential="d"*64)
            fail(lambda:rotate(good),"standing_v2_rotate_activation")
            # The severe same-fence breach cannot be escaped by a freshly
            # registered different deployment. Roll back this negative case.
            try:
                with db.transaction():
                    assert invalidate(db,2,"plan_changed") is True
                    put(db,"update smartcampus_private.assistant_config set rollout='off'")
                    activate(good["deployment_id"],good["source_sha"])
                    fail(lambda:rotate(good),"standing_v2_rotate_fence_invalidated")
                    raise RuntimeError("rollback severe fixture")
            except RuntimeError as e: assert str(e)=="rollback severe fixture"
            activate(good["deployment_id"],good["source_sha"])
            fail(lambda:rotate(good),"standing_v2_rotate_not_cold_drained")
            put(db,"update smartcampus_private.assistant_config set rollout='off'")
            pending=new_operation(db,uid)
            fail(lambda:rotate(good),"standing_v2_rotate_not_cold_drained")
            put(db,"update smartcampus_private.assistant_operations set state='failed' where id=%s",(pending,))
            fail(lambda:rotate(good,old="dpl_standingNotCurrent"),"standing_v2_rotate_old_binding_cas")
            fail(lambda:rotate(good,gen=1),"standing_v2_rotate_generation_cas")
            fail(lambda:rotate(good,proof="0"*64),"standing_v2_rotate_new_scope")
            # The correct current scope but revoked new signer is not usable.
            try:
                with db.transaction():
                    put(db,"update smartcampus_private.standing_cf_v2_keys set key_state='revoked' where kid='fixture-issue'")
                    fail(lambda:rotate(good),"standing_v2_rotate_revoked_key")
                    raise RuntimeError("rollback revoked fixture")
            except RuntimeError as e: assert str(e)=="rollback revoked fixture"
            activate(badcarry["deployment_id"],badcarry["source_sha"])
            fail(lambda:rotate(badcarry),"standing_v2_rotate_carry_floor")
            activate(badcred["deployment_id"],badcred["source_sha"])
            fail(lambda:rotate(badcred),"standing_v2_rotate_new_scope")
            activate(good["deployment_id"],good["source_sha"])
            tables=("smartcampus_private.standing_cf_v2_scope","smartcampus_private.standing_cf_v2_owner_witnesses",
                "smartcampus_private.standing_cf_v2_keys","smartcampus_private.standing_cf_v2_days",
                "smartcampus_private.standing_cf_v2_invalidations","smartcampus_private.assistant_release_approvals",
                "smartcampus_private.assistant_release_evidence","smartcampus_private.assistant_release_approval_watermarks",
                "smartcampus_private.assistant_usage_daily","smartcampus_private.assistant_attempts",
                "smartcampus_private.assistant_operations","smartcampus_private.assistant_provider_policy",
                "smartcampus_personal.activation","smartcampus_personal.operation","smartcampus_personal.attempt","public.ai_usage_ledger")
            def snapshots():
                return [val(db,f"select coalesce(jsonb_agg(to_jsonb(z) order by to_jsonb(z)::text),'[]') from {tab} z") for tab in tables]
            unchanged=snapshots(); rotate(good)
            assert unchanged==snapshots()
            assert day_count(db)==2
            binding=val(db,"select to_jsonb(b) from smartcampus_private.standing_cf_v2_binding b")
            assert binding==dict(initial_binding,deployment_id=good["deployment_id"])
            assert native_current(db,p2) is False
            cold=as_role(db,WRITER,"select smartcampus_private.read_standing_cf_operator_v2()")
            assert cold["activation_exact"] and cold["heads_current"] and cold["generation"]==2
            assert cold["current_guard_active"] is False and cold["same_day_prod_ceiling"]==6500
            assert cold["prod_carry"]==1000 and cold["prod_gross"]==585
            # No blind retry/rollback to the accepted historic registration,
            # even though its old day has not yet expired.
            fail(lambda:rotate(good),"standing_v2_rotate_old_binding_cas")
            activate(DEPLOY,SHA)
            fail(lambda:rotate(registration,old=good["deployment_id"]),"standing_v2_rotate_new_scope")
            activate(good["deployment_id"],good["source_sha"])
            new=dict(receipt(db,3,derate=6500),deployment_id=good["deployment_id"],source_sha=good["source_sha"],
                static_proof_sha256=good["static_proof_sha256"])
            fail(lambda:apply(db,p2),"standing_v2_activation_not_exact")
            fail(lambda:apply(db,dict(new,generation=1)),"standing_v2_generation_conflict")
            fail(lambda:apply(db,dict(new,prod_total=6501)),"standing_v2_same_day_cap_increase")
            assert apply(db,new)==3 and day_count(db)==3
            cold=as_role(db,WRITER,"select smartcampus_private.read_standing_cf_operator_v2()")
            assert cold["generation"]==3 and cold["current_guard_active"] is False
            assert val(db,"select rollout from smartcampus_private.assistant_config")=="off"
            put(db,"update smartcampus_private.assistant_config set rollout='all'")
            warm=as_role(db,WRITER,"select smartcampus_private.read_standing_cf_operator_v2()")
            assert warm["generation"]==3 and warm["current_guard_active"] is True
            login(db,uid,sid)
            assert as_role(db,WORKSPACE_ROLE,"select smartcampus_private.standing_cf_day_v2_current(%s,%s,%s,1,1,%s,3)",
                (good["deployment_id"],good["source_sha"],REF,new["expires_at"])) is True
            assert native_current(db,p2) is False
            assert warm["prod_gross"]==585 and warm["prod_carry"]==1000 and warm["same_day_prod_ceiling"]==6500
            raise RuntimeError("rollback rotation fixture")
    except RuntimeError as e: assert str(e)=="rollback rotation fixture"
    assert initial_binding==val(db,"select to_jsonb(b) from smartcampus_private.standing_cf_v2_binding b")
    login(db,uid,sid); assert native_current(db,p2) is True
    print("PASS owner-only cold standing binding rotation, exact generation CAS/carry/fence/keys, no data or cap reset, fresh scope guard only")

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
            if WITH_FAIR_SHARE:
                put(db,"set smartcampus.cf_fair_share_install_ref='xfixvobhhzdvxajjwjlj'")
                put(db,(ops/"assistant_cloudflare_fair_share_v1.sql").read_text())
                assert not val(db,"select enabled from smartcampus_private.cf_fair_share_v1_config")
                assert val(db,"select count(*) from smartcampus_private.cf_fair_share_v1_windows")==0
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
            put(db,(ops/"assistant_standing_cf_runtime_v2.sql").read_text())
            assert not val(db,"select exists(select from smartcampus_private.standing_cf_v2_binding)")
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
            # Demonstrate still-live exact legacy v1 through actual native
            # offer and reserve guard after mount, prior to owner v2 cutover.
            legacy="dpl_standinglegacyfixture"
            put(db,"insert into smartcampus_private.assistant_release_approvals(deployment_id,purpose,sequence,capsule) values(%s,'issue',1,%s),(%s,'revoke',1,%s)",(legacy,ISSUE,legacy,REVOKE))
            put(db,"insert into smartcampus_private.assistant_release_evidence(deployment_id,sequence,proof) values(%s,1,%s)",(legacy,'{"schema":"ordinary-v1","synthetic":true}'))
            val(db,"select smartcampus_personal.activate_first(%s,%s,%s,1,1,now()+interval '10 minutes',true,false)",(legacy,SHA,REF))
            login(db,uid,sid)
            assert as_role(db,WORKSPACE_ROLE,"select smartcampus_private.assistant_personal_offer(%s,%s,%s,1,1,%s)",(legacy,SHA,REF,epoch(db)+650)) is True
            assert as_role(db,WORKSPACE_ROLE,"select smartcampus_private.assistant_reserve_external(%s,'cloudflare',%s,%s,%s,1000,100)",(uuid4(),MODEL,NOTICE,"e"*64))=="resource_missing"
            print("PASS actual native mounted legacy v1 offer and reserve guard unchanged")
            put(db,"update smartcampus_private.assistant_config set rollout='off'")
            val(db,"select smartcampus_personal.pause()")
            val(db,"select smartcampus_personal.resume_reviewed(%s,%s,%s,1,1,now()+interval '10 minutes',true,false)",(DEPLOY,SHA,REF))

            put(db,"insert into smartcampus_private.standing_cf_v2_keys values('fixture-issue','issue','active'),('fixture-revoke','revoke','active')")
            now=epoch(db)
            registration=dict(deployment_id=DEPLOY,source_sha=SHA,prod_ref=REF,preview_ref=PRE,
                issue_sequence=1,revoke_sequence=1,account_id=ACCOUNT,credential_fingerprint=CREDENTIAL,
                static_proof_sha256=PROOF_SHA,issue_capsule_sha256=digest(ISSUE),revoke_capsule_sha256=digest(REVOKE),
                issue_kid="fixture-issue",revoke_kid="fixture-revoke",issue_not_before=now-10,issue_accept_by=now+500,
                revoke_not_before=now-15,revoke_accept_by=now+490,writer_fence_id="synthetic-exclusive-v2",
                free_dashboard_sha256=digest("synthetic-reviewed-positive-free-witness"),dashboard_checked_at=now-30,
                exclusive_until=now+5,prior_prod_carry_floor=927,prior_preview_carry_floor=0)
            fail(lambda:reg(db,dict(registration,static_proof_sha256="0"*64)),"standing_v2_heads_mismatch")
            fail(lambda:reg(db,dict(registration,dashboard_checked_at=now-86401)),"standing_v2_dashboard_witness_stale")
            try:reg(db,dict(registration,issue_accept_by=now-2))
            except Error as exc:assert exc.sqlstate=="23514"
            else:raise AssertionError("stale accepted window")
            accepted=reg(db,registration)
            assert int(accepted.timestamp())>=now
            assert day_count(db)==0
            fail(lambda:apply(db,receipt(db,1)),"standing_v2_runtime_not_mounted")
            # Native mount must use the latest genuine owner witness, not
            # the original registration's expired operational fence.
            early_witness={k:registration[k] for k in ("deployment_id","account_id","credential_fingerprint",
                "writer_fence_id","static_proof_sha256","issue_sequence","revoke_sequence")}
            early_witness.update(free_dashboard_sha256=digest("early-fixture-new-positive-witness"),
                witness_generation=2,dashboard_checked_at=now-15,exclusive_until=now+3600)
            assert val(db,"select smartcampus_private.renew_standing_cf_owner_witness_v2(%s::jsonb)",
                       (json.dumps(early_witness),))==2
            time.sleep(max(0,registration["exclusive_until"]-time.time()+0.15))
            assert val(db,"select exclusive_until<=clock_timestamp() from smartcampus_private.standing_cf_v2_scope")
            # Real mount code, owner binding only and no receipt yet.
            for role in ("anon","authenticated","service_role",WORKSPACE_ROLE,WRITER):
                assert not val(db,"select has_function_privilege(%s,'smartcampus_private.bind_standing_cf_runtime_v2(text,bigint,bigint)','EXECUTE')",(role,))
            login(db,uid,sid)
            assert as_role(db,WORKSPACE_ROLE,"select smartcampus_private.assistant_personal_offer(%s,%s,%s,1,1,%s)",(DEPLOY,SHA,REF,epoch(db)+650)) is False
            val(db,"select smartcampus_private.bind_standing_cf_runtime_v2(%s,1,1)",(DEPLOY,))
            assert day_count(db)==0
            put(db,"update smartcampus_private.assistant_config set rollout='all'")  # negative fixture
            cold_op=new_operation(db,uid)
            result=as_role(db,WORKSPACE_ROLE,"select smartcampus_private.assistant_reserve_external(%s,'cloudflare',%s,%s,%s,1000,100)",(cold_op,MODEL,NOTICE,"e"*64))
            assert result=="route_unverified",result
            assert not val(db,"select exists(select from smartcampus_private.assistant_attempts where operation_id=%s)",(cold_op,))
            put(db,"update smartcampus_private.assistant_operations set state='failed' where id=%s",(cold_op,))
            put(db,"update smartcampus_private.assistant_config set rollout='off'")
            print("PASS actual owner-only mount, cold v2 without generation denies despite active legacy expiry")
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
            assert val(db,"select rollout from smartcampus_private.assistant_config")=="off"
            cold=as_role(db,WRITER,"select smartcampus_private.read_standing_cf_operator_v2()")
            assert cold["generation"]==1 and cold["current_proof_sha256"]==p["proof_sha256"]
            assert cold["current_effective_expiry"]==p["expires_at"] and cold["current_guard_active"] is False
            login(db,uid,sid)
            assert native_current(db,p) is False
            put(db,"update smartcampus_private.assistant_config set rollout='all'")
            assert val(db,"select valid_until from smartcampus_personal.activation").timestamp()==p["expires_at"]
            assert val(db,"select valid_until from smartcampus_private.assistant_provider_policy where provider='cloudflare'").timestamp()==p["expires_at"]
            fail(lambda:apply(db,dict(p,proof_sha256="f"*64)),"standing_v2_generation_conflict")
            login(db,uid,sid)
            assert native_current(db,p) is True and native_current(db,p,2) is False
            snapshot=as_role(db,WRITER,"select smartcampus_private.read_standing_cf_operator_v2()")
            assert snapshot["heads_current"] and snapshot["activation_exact"] and snapshot["generation"]==1
            assert snapshot["current_guard_active"] is True and snapshot["current_effective_expiry"]==p["expires_at"]
            assert snapshot["current_guard_day_start"]==snapshot["window_start"]
            assert snapshot["prod_gross"]==585 and snapshot["prod_carry"]==1000 and snapshot["same_day_prod_ceiling"]==7000
            assert snapshot["scope"]["witness_generation"]==2
            if WITH_FAIR_SHARE:
                assert val(db,"select count(*) from smartcampus_private.cf_fair_share_v1_students(clock_timestamp())")==1
                assert val(db,"select count(*) from smartcampus_private.cf_fair_share_v1_windows")==0
                assert as_role(db,WORKSPACE_ROLE,"select smartcampus_private.api_cf_fair_share_v1(%s)",(NOTICE,)) is None
            for role in ("anon","authenticated","service_role",WORKSPACE_ROLE,WRITER):
                assert not val(db,"select has_function_privilege(%s,'smartcampus_private.renew_standing_cf_owner_witness_v2(jsonb)','EXECUTE')",(role,))
                assert val(db,"select has_function_privilege(%s,'smartcampus_private.read_standing_cf_operator_v2()','EXECUTE')",(role,))==(role==WRITER)
                assert not val(db,"select has_table_privilege(%s,'smartcampus_private.standing_cf_v2_owner_witnesses','INSERT,UPDATE,DELETE')",(role,))
            witness={k:registration[k] for k in ("deployment_id","account_id","credential_fingerprint","writer_fence_id",
                      "static_proof_sha256","issue_sequence","revoke_sequence")}
            witness.update(free_dashboard_sha256=digest("second-fixture-positive-witness"),
                           witness_generation=3,dashboard_checked_at=epoch(db),exclusive_until=registration["exclusive_until"]+7200)
            assert val(db,"select smartcampus_private.renew_standing_cf_owner_witness_v2(%s::jsonb)",(json.dumps(witness),))==3
            again=as_role(db,WRITER,"select smartcampus_private.read_standing_cf_operator_v2()")
            assert again["scope"]["witness_generation"]==3 and again["generation"]==1 and native_current(db,p) is True
            assert again["scope"]["issue_capsule_sha256"]==snapshot["scope"]["issue_capsule_sha256"]
            assert again["scope"]["revoke_capsule_sha256"]==snapshot["scope"]["revoke_capsule_sha256"]
            print("PASS actual narrow production operator aggregate and independently renewable owner witness without new signature/day")
            val(db,"select set_config('smartcampus.standing_cf_v2_generation','2',false)")
            op_id=new_operation(db,uid)
            assert as_role(db,WORKSPACE_ROLE,"select smartcampus_private.assistant_reserve_external(%s,'cloudflare',%s,%s,%s,1000,100)",
                (op_id,MODEL,NOTICE,"e"*64))=="route_unverified"
            assert not val(db,"select exists(select from smartcampus_private.assistant_attempts where operation_id=%s)",(op_id,))
            # Same actual operation: wrong generation never held anything;
            # exact current generation reserves and marks using unchanged
            # canonical personal meter (rollback fixture, no provider HTTP).
            try:
                with db.transaction():
                    put(db,"set local role "+WORKSPACE_ROLE)
                    val(db,"select set_config('smartcampus.standing_cf_v2_generation','1',true)")
                    assert val(db,"select smartcampus_private.assistant_reserve_external(%s,'cloudflare',%s,%s,%s,1000,100)",(op_id,MODEL,NOTICE,"e"*64))=="ok"
                    mark=val(db,"select result from smartcampus_private.assistant_mark_with_personal(%s,'cloudflare',%s,%s,%s,%s,%s,1,1,%s)",(op_id,NOTICE,"e"*64,DEPLOY,SHA,REF,p["expires_at"]))
                    assert mark=="newly_marked",mark
                    assert val(db,"select smartcampus_private.assistant_check_personal_launch(%s,'cloudflare',%s,%s,%s,%s,%s,%s,1,1,%s)",(op_id,MODEL,NOTICE,"e"*64,DEPLOY,SHA,REF,p["expires_at"])) is True
                    val(db,"select set_config('smartcampus.standing_cf_v2_generation','2',true)")
                    assert val(db,"select smartcampus_private.assistant_check_personal_launch(%s,'cloudflare',%s,%s,%s,%s,%s,%s,1,1,%s)",(op_id,MODEL,NOTICE,"e"*64,DEPLOY,SHA,REF,p["expires_at"])) is False
                    raise RuntimeError("rollback local synthetic mark")
            except RuntimeError as exc: assert str(exc)=="rollback local synthetic mark"
            assert not val(db,"select exists(select from smartcampus_private.assistant_attempts where operation_id=%s)",(op_id,))
            put(db,"update smartcampus_private.assistant_operations set state='failed' where id=%s",(op_id,))
            print("PASS actual native reserve/mark/near-wire exact generation, stale generation denial, fixture rollback; two concurrent ACKs one append")
            if WITH_FAIR_SHARE:
                # Owner-reviewed separate local fixture activation, not part
                # of actual standing registration or day apply. Keep same
                # existing advisory and snapshot actual enrolled cohort/cap.
                with db.transaction():
                    val(db,"select pg_advisory_xact_lock(11706031,1)")
                    put(db,"update smartcampus_private.cf_fair_share_v1_config set enabled=true")
                    val(db,"select smartcampus_private.cf_fair_share_v1_observe(clock_timestamp(),7000)")
                assert val(db,"select eligible_high_water from smartcampus_private.cf_fair_share_v1_windows")==1
            p2=receipt(db,2,derate=6500); assert apply(db,p2)==2
            if WITH_FAIR_SHARE:
                assert val(db,"select ceiling_units from smartcampus_private.cf_fair_share_v1_windows")==6500
                assert val(db,"select eligible_high_water from smartcampus_private.cf_fair_share_v1_windows")==1
                budget=as_role(db,WORKSPACE_ROLE,"select smartcampus_private.api_cf_fair_share_v1(%s)",(NOTICE,))
                assert budget["state"]=="available" and budget["entitlement_units"]==5850,budget
                # Reviewed QA exclusion in this disposable fixture pushes the
                # request through the operational pool, not a student share.
                put(db,"insert into smartcampus_private.cf_fair_share_v1_exclusions values(%s)",(uid,))
                denied_op=new_operation(db,uid)
                val(db,"select set_config('smartcampus.standing_cf_v2_generation','2',false)")
                with db.transaction():
                    put(db,"set local role "+WORKSPACE_ROLE)
                    result=val(db,"select smartcampus_private.assistant_reserve_external(%s,'cloudflare',%s,%s,%s,80000,2000)",
                        (denied_op,MODEL,NOTICE,"e"*64))
                    assert result=="assistant_personal_budget_limit",result
                    assert val(db,"select current_setting('smartcampus.cf_fair_share_v1_observed',true)")=="1"
                assert not val(db,"select exists(select from smartcampus_private.assistant_attempts where operation_id=%s)",(denied_op,))
                assert val(db,"select reserved_units from smartcampus_private.assistant_usage_daily where provider='cloudflare' and resource='neurons'")==585
                put(db,"update smartcampus_private.assistant_operations set state='failed' where id=%s",(denied_op,))
                # Fixture only: restore actor classification; prior daily
                # denominator remains sealed. Exact eligible retry is a
                # separate operation, never retrying external wire.
                put(db,"delete from smartcampus_private.cf_fair_share_v1_exclusions where owner_key=%s",(uid,))
                eligible_op=new_operation(db,uid)
                try:
                    with db.transaction():
                        put(db,"set local role "+WORKSPACE_ROLE)
                        assert val(db,"select smartcampus_private.assistant_reserve_external(%s,'cloudflare',%s,%s,%s,1000,100)",
                            (eligible_op,MODEL,NOTICE,"e"*64))=="ok"
                        assert val(db,"select result from smartcampus_private.assistant_mark_with_personal(%s,'cloudflare',%s,%s,%s,%s,%s,1,1,%s)",
                            (eligible_op,NOTICE,"e"*64,DEPLOY,SHA,REF,p2["expires_at"]))=="newly_marked"
                        assert val(db,"select smartcampus_private.assistant_check_personal_launch(%s,'cloudflare',%s,%s,%s,%s,%s,%s,1,1,%s)",
                            (eligible_op,MODEL,NOTICE,"e"*64,DEPLOY,SHA,REF,p2["expires_at"])) is True
                        raise RuntimeError("rollback combined fixture")
                except RuntimeError as exc:assert str(exc)=="rollback combined fixture"
                assert not val(db,"select exists(select from smartcampus_private.assistant_attempts where operation_id=%s)",(eligible_op,))
                put(db,"update smartcampus_private.assistant_operations set state='failed' where id=%s",(eligible_op,))
                print("PASS fair-share dormant/active standing integration: actual cohort & low-water, typed denial preserves gross, exact reserve/mark/near-wire")
            fail(lambda:apply(db,receipt(db,3,derate=7000)),"standing_v2_same_day_cap_increase")
            login(db,uid,sid); assert native_current(db,p2) is True and native_current(db,p) is False
            assert val(db,"select reserved_units from smartcampus_private.assistant_usage_daily where provider='cloudflare' and resource='neurons'")==585
            assert val(db,"select reserved_units from smartcampus_private.assistant_attempts where operation_id=%s",(prior,))==1000
            verify_rotation(db,registration,p2,uid,sid)
            assert invalidate(db,2,"evidence_unavailable") is True
            assert invalidate(db,2,"evidence_unavailable") is True
            assert native_current(db,p2) is False
            closed_guard=as_role(db,WRITER,"select smartcampus_private.read_standing_cf_operator_v2()")
            assert closed_guard["generation"]==2 and closed_guard["current_proof_sha256"]==p2["proof_sha256"]
            assert closed_guard["current_guard_active"] is False and closed_guard["current_effective_expiry"]<p2["expires_at"]
            # Actual same-generation wire gate after Preview-drain evidence
            # becomes unavailable. No new hold until fresh verified receipt.
            val(db,"select set_config('smartcampus.standing_cf_v2_generation','2',false)")
            closed_op=new_operation(db,uid)
            closed_result=as_role(db,WORKSPACE_ROLE,"select smartcampus_private.assistant_reserve_external(%s,'cloudflare',%s,%s,%s,1000,100)",
                (closed_op,MODEL,NOTICE,"e"*64))
            assert closed_result==("assistant_disabled" if WITH_FAIR_SHARE else "route_unverified"),closed_result
            assert not val(db,"select exists(select from smartcampus_private.assistant_attempts where operation_id=%s)",(closed_op,))
            put(db,"update smartcampus_private.assistant_operations set state='failed' where id=%s",(closed_op,))
            fail(lambda:apply(db,p2),"standing_v2_generation_conflict")
            # A transient failure can get a *new* verified generation; a
            # known plan/fence/credential change cannot reuse this owner scope.
            p3=receipt(db,3,derate=6500); assert apply(db,p3)==3
            assert native_current(db,p3) is True
            reopened=as_role(db,WRITER,"select smartcampus_private.read_standing_cf_operator_v2()")
            assert reopened["current_guard_active"] is True and reopened["generation"]==3
            assert reopened["current_effective_expiry"]==p3["expires_at"]
            if WITH_FAIR_SHARE:
                assert val(db,"select ceiling_units from smartcampus_private.cf_fair_share_v1_windows")==6500
                assert val(db,"select eligible_high_water from smartcampus_private.cf_fair_share_v1_windows")==1
                # Native daily renewal after expired/invalidated prior lease
                # leaves the same actual current-day fair-share snapshot and
                # cumulative gross, never resets usage to regain capacity.
                assert val(db,"select reserved_units from smartcampus_private.assistant_usage_daily where provider='cloudflare' and resource='neurons'")==585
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
            disabled=as_role(db,WRITER,"select smartcampus_private.read_standing_cf_operator_v2()")
            assert disabled["heads_current"] is False and disabled["current_guard_active"] is False
            revoke_read=as_role(db,WORKSPACE_ROLE,"select smartcampus_private.read_standing_cf_v2(%s,'revoke')",(DEPLOY,))
            assert revoke_read["format"]=="standing-v2" and revoke_read["revoke_key_state"]=="active"
            assert day_count(db)==3 and val(db,"select count(*) from smartcampus_private.standing_cf_v2_invalidations")==3
            print("PASS same-day low-water, historical carry/gross untouched, invalidation/negative ACK/recovery, key/approval revocation, independent withdrawal")
            # Independent second DB (same disposable PG process, separate DB
            # schema). Roles are cluster-global, so skip only duplicate
            # fixture role CREATE statements when replaying exact sources.
            put(db,"create database preview_fixture")
            with psycopg.connect(host=str(socket),port=PORT,dbname="preview_fixture",user="postgres",
                                 autocommit=True,connect_timeout=5) as preview:
                src=(closed/"bootstrap.sql").read_text()
                src=chr(10).join(line for line in src.splitlines() if not line.startswith("CREATE ROLE "))
                put(preview,src)
                for path in (*(x for x in migrations if x.name<cutoff),ops/"preview_api.sql",
                             ops/"profile_api.sql",*(x for x in migrations if x.name>=cutoff),
                             ops/"assistant_api_grants.sql",ops/"preview_cloudflare_receipt.sql"):
                    src=path.read_text().replace("create role smartcampus_workspace_api nologin noinherit;","")
                    put(preview,src)
                put(preview,"set smartcampus.standing_cf_v2_preview_install_ref='tuzspnktaesibhpecrzo'")
                put(preview,(ops/"assistant_standing_cf_preview_reader_v2.sql").read_text())
                p_role="smartcampus_cf_day_v2_preview_reader"
                for role in ("anon","authenticated","service_role",WORKSPACE_ROLE,WRITER,p_role):
                    assert val(preview,"select has_function_privilege(%s,'smartcampus_private.read_standing_cf_preview_v2()','EXECUTE')",(role,))==(role==p_role)
                assert as_role(preview,p_role,"select smartcampus_private.read_standing_cf_preview_v2()") is None
                with preview.transaction():
                    put(preview,"set transaction read only")
                    put(preview,"set local role "+p_role)
                    q=val(preview,"select smartcampus_private.read_standing_cf_preview_v2()")
                assert q["preview_ref"]==PRE and q["preview_off"] and q["preview_expired"]
                assert q["preview_gross"]==0 and q["preview_carry"]==0 and q["preview_pending"]==0
                print("PASS actual independently isolated Preview-only read-only aggregate and ACL")
    finally:
        subprocess.run([PG/"pg_ctl","-D",data,"-m","immediate","-w","stop"],
                       check=True,env=env,stdout=subprocess.DEVNULL)
