"""Exact production-schema local fixture, no internet or provider send."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier
from uuid import uuid4
import json
import os
import subprocess
import sys
import tempfile

import psycopg

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "database/supabase"
PG = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/homebrew/opt/postgresql@16/bin").resolve(strict=True)
MODEL = "@cf/zai-org/glm-4.7-flash"
ISSUER = "https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1"
NOTICE = "test-notice-fair-share"
WORKSPACE = "33333333-3333-4333-8333-333333333333"
PORT = 55538
DEPLOY = "dpl_testfairshare2026"
PROVIDER = "cloudflare"
RECIPIENT = "cloudflare.glm47.flash.production-v1"
REF = "xfixvobhhzdvxajjwjlj"
SRC = "a" * 40
PROOF = "b" * 64
FINGERPRINT = "c" * 64
NOW = datetime.now(timezone.utc)

def dml(db, sql, params=None):
    return db.execute(sql, params)

def val(db, sql, params=()):
    return dml(db, sql, params).fetchone()[0]

def setup_user(db, name):
    ident, session = uuid4(), uuid4()
    email = name + "@example.test"
    dml(db, "insert into auth.users(id,email,email_confirmed_at) values(%s,%s,now())", (ident,email))
    dml(db, "insert into auth.sessions(id,user_id) values(%s,%s)", (session,ident))
    dml(db, """insert into auth.identities values(%s,'google',jsonb_build_object(
        'email',%s::text,'email_verified',true,'sub',%s::text))""", (ident,email,ident))
    return ident, session

def login(db, user):
    uid,sid=user
    claims = {"sub":str(uid),"session_id":str(sid),"role":"authenticated","aud":"authenticated",
              "iss":ISSUER,"exp":int(datetime.now(timezone.utc).timestamp())+600,
              "is_anonymous":False,"amr":[{"method":"oauth"}]}
    dml(db,"select set_config('request.jwt.claim.sub',%s,false)",(str(uid),))
    dml(db,"select set_config('request.jwt.claims',%s,false)",(json.dumps(claims),))

def fixture_member(db,user):
    uid=user[0]
    # Owner fixture seeds genuinely verified membership/identity from prior
    # days without consuming artificial same-day public signup capacity.
    dml(db, """insert into public.signup_admissions(identity_key,operation_id,almaty_day,admitted_at)
               values(%s,%s,(now() at time zone 'Asia/Almaty')::date-1,now()-interval '1 day')""",
        (uid,uuid4()))
    dml(db, """update public.auth_profiles p set verified_consent=true,consent_version=c.current_version,
              consent_accepted_at=now() from public.consent_policy c where p.owner_key=%s""",(uid,))
    dml(db,"""insert into public.workspace_release_accounts(workspace_id,owner_key,evidence_ref)
                values(%s,%s,'local verified synthetic')""", (WORKSPACE,uid))

def op(db,user):
    uid=user[0]
    if not val(db,"select exists(select from smartcampus_private.assistant_consents where owner_key=%s)",(uid,)):
        dml(db,"insert into smartcampus_private.assistant_consents(owner_key,notice_version,recipients) values(%s,%s,%s)",
            (uid,NOTICE,[RECIPIENT]))
    course,document,thread,operation=(uuid4() for _ in range(4))
    dml(db,"insert into public.courses(id,owner_key,title) values(%s,%s,'Synthetic')",(course,uid))
    dml(db,"""insert into public.documents(id,owner_key,course_id,title,ingestion_status)
              values(%s,%s,%s,'Synthetic','ready')""",(document,uid,course))
    dml(db,"insert into public.threads(id,owner_key,course_id,title) values(%s,%s,%s,'Synthetic')",(thread,uid,course))
    dml(db,"insert into smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result) values(%s,%s,%s,'{}')",
        (uid,operation,FINGERPRINT))
    dml(db,"""insert into smartcampus_private.assistant_operations
                (id,owner_key,operation_key,thread_id,document_id,request_fingerprint,source_fingerprint,notice_version,consent_epoch)
              select %s,%s,%s,%s,%s,%s,%s,%s,accepted_at
              from smartcampus_private.assistant_consents where owner_key=%s and notice_version=%s""",
        (operation,uid,operation,thread,document,FINGERPRINT,PROOF,NOTICE,uid,NOTICE))
    return operation

def reserve(db, operation, tokens=28_978, output=2000):
    return val(db,"select smartcampus_private.assistant_reserve_external(%s,%s,%s,%s,%s,%s,%s)",
               (operation,PROVIDER,MODEL,NOTICE,PROOF,tokens,output))

def abandon(db, operation):
    return val(db,"select smartcampus_private.assistant_abandon_external(%s,'cloudflare')",(operation,))

def as_actor(db, user, fn, *args):
    with db.transaction():
        login(db,user)
        dml(db,"set local role smartcampus_workspace_api")
        return fn(db,*args)

def budget(db,user):
    return as_actor(db,user,val,"select smartcampus_private.api_cf_fair_share_v1(%s)",(NOTICE,))

def gross(db):
    return val(db,"""select coalesce(sum(reserved_units),0) from smartcampus_private.assistant_usage_daily
               where provider='cloudflare' and resource='neurons' and window_start=date_trunc('day',now(),'UTC')""")

def wait_for_mark_window(db):
    # Native dispatch must remain in the *reserved* UTC minute and retain
    # at least 3s launch lease. Do not create a reservation at the minute
    # tail or retry a marked operation. This fixture only uses DB time.
    room_sql = """select extract(epoch from date_trunc('minute',t,'UTC')
                    + interval '1 minute'-t)::float8
                  from (select clock_timestamp() t) s"""
    room=val(db,room_sql)
    if room<10:
        dml(db,"select pg_sleep(%s)",(room+0.2,))
    assert val(db,room_sql)>=9, "fixture did not enter a safe native mark window"

def mark(db,opid):
    return val(db,"""select result from smartcampus_private.assistant_mark_with_personal(
        %s,'cloudflare',%s,%s,%s,%s,%s,1,1,%s)""",
        (opid,NOTICE,PROOF,DEPLOY,SRC,REF,int(datetime.now(timezone.utc).timestamp())+900))

def settle(db,opid,state,input_,output_,error):
    return val(db,"select smartcampus_private.assistant_settle_external(%s,'cloudflare',%s,%s,%s,%s,25)",
               (opid,state,input_,output_,error))

with tempfile.TemporaryDirectory(dir="/tmp",prefix="sc-fairshare-pg-") as scratch:
    home=Path(scratch)
    datadir=home/"data"
    socket=home/"socket"
    socket.mkdir(mode=0o700)
    env={"PATH":"/usr/bin:/bin","LC_ALL":"C","HOME":str(home)}
    subprocess.run([PG/"initdb","-D",datadir,"-U","postgres","-E","UTF8",
                    "--auth-local=trust","--auth-host=reject"],check=True,env=env,stdout=subprocess.DEVNULL)
    subprocess.run([PG/"pg_ctl","-D",datadir,"-l",home/"postgres.log","-o",
                    f"-k {socket} -h '' -p {PORT}", "-w","start"],check=True,env=env,stdout=subprocess.DEVNULL)
    try:
        def conn():
            return psycopg.connect(host=str(socket),port=PORT,dbname="postgres",user="postgres",
                                   autocommit=True,connect_timeout=5)
        with conn() as db:
            assert val(db,"select inet_server_addr() is null")
            assert Path(val(db,"show data_directory")).resolve() == datadir.resolve()
            migrations=sorted((DB/"migrations").glob("*.sql"))
            cutoff="20261222111002_full_syllabus_assistant.sql"
            closed=ROOT/"tools/closed_stage"
            for path in (closed/"bootstrap.sql",*(x for x in migrations if x.name<cutoff),
                         DB/"operations/preview_api.sql",DB/"operations/profile_api.sql",
                         *(x for x in migrations if x.name>=cutoff),DB/"operations/assistant_api_grants.sql"):
                dml(db,path.read_text())
            dml(db,"select set_config('smartcampus.production_issuer',%s,false)",(ISSUER,))
            dml(db,"select set_config('smartcampus.preview_issuer','https://tuzspnktaesibhpecrzo.supabase.co/auth/v1',false)")
            for name in ("production_admission.sql","personal_external_meter_candidate.sql"):
                dml(db,(DB/"operations"/name).read_text())
            dml(db,(closed/"release.sql").read_text())
            dml(db,"set smartcampus.personal_mark_lease_install_ref='xfixvobhhzdvxajjwjlj'")
            dml(db,(DB/"operations/personal_external_mark_minimum_lease.sql").read_text())
            dml(db,"set smartcampus.cf_fair_share_install_ref='xfixvobhhzdvxajjwjlj'")
            dml(db,(DB/"operations/assistant_cloudflare_fair_share_v1.sql").read_text())
            assert not val(db,"select enabled from smartcampus_private.cf_fair_share_v1_config")
            for role in ("anon","authenticated","service_role","smartcampus_workspace_api"):
                assert not val(db,"select has_table_privilege(%s,'smartcampus_private.cf_fair_share_v1_windows','SELECT')",(role,))
                assert not val(db,"select has_function_privilege(%s,'smartcampus_private.cf_fair_share_v1_students(timestamptz)','EXECUTE')",(role,))
                assert not val(db,"select has_column_privilege(%s,'smartcampus_private.assistant_attempts','cf_fair_share_burst','UPDATE')",(role,))
                assert val(db,"select has_function_privilege(%s,'smartcampus_private.api_cf_fair_share_v1(text)','EXECUTE')",(role,)) == (role=="smartcampus_workspace_api")
            print("PASS exact install/preimage, dormant default and least privileges")
            dml(db,"update smartcampus_private.production_admission set mode='open'")
            dml(db,"update smartcampus_private.assistant_config set rollout='all'")
            dml(db,"""insert into smartcampus_private.assistant_provider_policy
                (provider,model,operator,recipient_id,approved,synthetic_only,verified_free,privacy_verified,
                 account_verified,valid_until,quota_scope,max_input_tokens,context_tokens,max_output_tokens,
                 requests_minute,requests_day,input_tokens_minute,units_day)
                values('cloudflare',%s,'cloudflare',%s,true,false,true,true,true,now()+interval '1 hour',
                       'cloudflare-free',80000,131072,2000,100,100,10000000,7000)""",(MODEL,RECIPIENT))
            dml(db,"""insert into smartcampus_private.assistant_release_approvals(deployment_id,purpose,sequence,capsule)
                      values(%s,'issue',1,'aw.Yg.Yw'),(%s,'revoke',1,'aw.Yg.Yw')""",(DEPLOY,DEPLOY))
            assert val(db,"select smartcampus_personal.activate_first(%s,%s,%s,1,1,now()+interval '10 minutes',true,false)",
                       (DEPLOY,SRC,REF)) == 0
            dml(db,"alter table public.auth_profiles disable trigger enroll_verified_student")
            dml(db,"alter table public.workspace_release_accounts disable trigger require_verified_membership")
            assert val(db,"select count(*) from smartcampus_private.cf_fair_share_v1_students(clock_timestamp())")==0
            users=[]
            for n in range(1,101):
                user=setup_user(db,f"student{n}")
                fixture_member(db,user)
                users.append(user)
                if n in (1,10,20,21,50,100):
                    assert val(db,"select count(*) from smartcampus_private.cf_fair_share_v1_students(clock_timestamp())")==n
            qa=setup_user(db,"scoped_qa")
            fixture_member(db,qa)
            dml(db,"insert into smartcampus_private.cf_fair_share_v1_exclusions values(%s)",(qa[0],))
            assert val(db,"select count(*) from smartcampus_private.cf_fair_share_v1_students(clock_timestamp())")==100
            dml(db,"alter table public.auth_profiles enable trigger enroll_verified_student")
            dml(db,"alter table public.workspace_release_accounts enable trigger require_verified_membership")
            a,b,c,d,e=users[:5]
            old=op(db,a)
            assert budget(db,a) is None
            assert as_actor(db,a,reserve,old,1000,100)=="ok"
            assert gross(db)==10
            assert as_actor(db,a,abandon,old)=="abandoned"
            assert gross(db)==0
            dml(db,"update smartcampus_private.cf_fair_share_v1_config set enabled=true")
            assert val(db,"select count(*) from smartcampus_private.cf_fair_share_v1_windows")==0
            assert budget(db,a)["entitlement_units"]==63
            assert val(db,"select count(*) from smartcampus_private.cf_fair_share_v1_windows")==1
            for victim in users[-2:]:
                dml(db,"update public.auth_profiles set account_status='deleting' where owner_key=%s",(victim[0],))
            assert budget(db,a)["entitlement_units"]==63  # no new 64 after unrelated deletions and before any reserve
            for victim in users[-2:]:
                dml(db,"update public.auth_profiles set account_status='active' where owner_key=%s",(victim[0],))
            # Test-only empty-window fixture (never a production operation).
            dml(db,"delete from smartcampus_private.cf_fair_share_v1_windows")
            dml(db,"update smartcampus_private.assistant_provider_policy set requests_day=1 where provider='cloudflare'")
            dml(db,"""insert into smartcampus_private.assistant_usage_daily(provider,quota_scope,resource,window_start,window_end,reserved_units,actual_units)
                   values('cloudflare','cloudflare-free','requests',date_trunc('day',now(),'UTC'),
                    date_trunc('day',now(),'UTC')+interval '24 hours',1,1)
                  on conflict(provider,quota_scope,resource,window_start) do update set reserved_units=1,actual_units=1""")
            denied=op(db,a)
            with db.transaction():
                login(db,a); dml(db,"set local role smartcampus_workspace_api")
                assert reserve(db,denied)=="skipped_limit"
                assert val(db,"select current_setting('smartcampus.cf_fair_share_v1_observed',true)")=="1"
            assert val(db,"select eligible_high_water from smartcampus_private.cf_fair_share_v1_windows")==100
            assert gross(db)==0 and not val(db,"select exists(select from smartcampus_private.assistant_attempts where operation_id=%s)",(denied,))
            dml(db,"delete from smartcampus_private.assistant_usage_daily where provider='cloudflare' and resource='requests'")
            dml(db,"update smartcampus_private.assistant_provider_policy set requests_day=100 where provider='cloudflare'")
            assert budget(db,b)["state"]=="unavailable"  # no external consent => no percentage.
            # Reserved 233 > personal 63. One bounded burst covers the delta.
            first=op(db,a)
            assert as_actor(db,a,reserve,first)=="ok"
            assert gross(db)==233
            view=budget(db,a)
            assert (view["accounted_units"],view["held_units"],view["remaining_percent"],view["shared_burst_available"])==(0,233,0,False)
            assert val(db,"select count(*) from smartcampus_personal.attempt")==0
            before=gross(db)
            second=op(db,a)
            assert as_actor(db,a,reserve,second)=="assistant_personal_budget_limit"
            assert not val(db,"select exists(select from smartcampus_private.assistant_attempts where operation_id=%s)",(second,))
            assert gross(db)==before
            assert as_actor(db,a,abandon,first)=="abandoned"
            assert gross(db)==0 and budget(db,a)["shared_burst_available"] is True
            # Deliberately short native launch lease: use the same actual
            # deadline guard without waiting until the wall-clock minute tail.
            # The provider reservation stays unmarked; no personal debit or
            # dispatch callback is created, and confirmed prewire abandon is safe.
            wait_for_mark_window(db)
            short=op(db,a)
            assert as_actor(db,a,reserve,short)=="ok"
            prior_expiry=val(db,"select valid_until from smartcampus_private.assistant_provider_policy where provider='cloudflare'")
            with db.transaction():
                dml(db,"""update smartcampus_private.assistant_provider_policy
                            set valid_until=clock_timestamp()+interval '2 seconds' where provider='cloudflare'""")
                login(db,a); dml(db,"set local role smartcampus_workspace_api")
                outcome=mark(db,short)
                assert outcome=="personal_window_refresh",outcome
            dml(db,"update smartcampus_private.assistant_provider_policy set valid_until=%s where provider='cloudflare'",(prior_expiry,))
            assert val(db,"select count(*) from smartcampus_personal.attempt")==0
            assert val(db,"select dispatch_marked_at is null from smartcampus_private.assistant_attempts where operation_id=%s",(short,))
            assert gross(db)==233 and as_actor(db,a,abandon,short)=="abandoned" and gross(db)==0
            print("PASS short native launch lease denies prewire mark and preserves accounting until confirmed abandon")
            # Actual native settlement attempts (still no HTTP) exercise distinct buckets.
            wait_for_mark_window(db)
            actual=op(db,a)
            assert as_actor(db,a,reserve,actual)=="ok"
            assert as_actor(db,a,mark,actual)=="newly_marked"
            assert as_actor(db,a,abandon,actual)=="already_marked"
            assert as_actor(db,a,settle,actual,"invalid",4215,2000,"invalid_output")=="invalid"
            assert as_actor(db,a,settle,actual,"invalid",4215,2000,"invalid_output")=="invalid"
            details=budget(db,a)
            assert details["accounted_units"]==96 and details["held_units"]==0 and gross(db)==233
            assert details["remaining_percent"]==0
            wait_for_mark_window(db)
            unknown=op(db,b)
            assert as_actor(db,b,reserve,unknown)=="ok"
            assert as_actor(db,b,mark,unknown)=="newly_marked"
            assert as_actor(db,b,settle,unknown,"uncertain",None,None,"uncertain")=="uncertain"
            assert budget(db,b)["accounted_units"]==0 and budget(db,b)["held_units"]==233
            assert gross(db)==466
            assert val(db,"select count(*) from smartcampus_personal.attempt")==2
            print("PASS dormant compatibility, own-only consent status, 63-unit share, typed denial/full rollback, known invalid/nondispatch/unknown reconciliation")

            # Eligible first registration raises the real daily watermark. The
            # owner-side fixture has re-enabled both production admission triggers.
            newcomer=setup_user(db,"new_registered")
            version=val(db,"select current_version from public.consent_policy")
            with db.transaction():
                login(db,newcomer)
                dml(db,"set local role smartcampus_workspace_api")
                dml(db,"""update public.auth_profiles p set verified_consent=true,consent_version=%s,consent_accepted_at=now()
                         where p.owner_key=current_setting('request.jwt.claim.sub')::uuid""", (version,))
            assert val(db,"select max(eligible_high_water) from smartcampus_private.cf_fair_share_v1_windows")==101
            dml(db,"update public.auth_profiles set account_status='deleting' where owner_key=%s",(newcomer[0],))
            assert val(db,"select count(*) from smartcampus_private.cf_fair_share_v1_students(clock_timestamp())")==100
            assert budget(db,a)["entitlement_units"]==62
            assert val(db,"""select count(*) from smartcampus_private.cf_fair_share_v1_measure(
                %s,date_trunc('day',now(),'UTC')+interval '24 hours',7000,null)""",(a[0],))==0
            z=budget(db,a)["resets_at"]
            assert datetime.fromisoformat(z).utcoffset()==timedelta(0) and datetime.fromisoformat(z).hour==0
            print("PASS canonical registration trigger, 100→101→100 monotone high-water, next UTC-day reset")

            # A reactivated existing member has no new workspace INSERT; GET
            # must seal the enlarged denominator before either UI or admission.
            dml(db,"update public.auth_profiles set account_status='active' where owner_key=%s",(newcomer[0],))
            dml(db,"alter table public.auth_profiles disable trigger enroll_verified_student")
            dml(db,"alter table public.workspace_release_accounts disable trigger require_verified_membership")
            returnee=setup_user(db,"historical_returnee")
            dml(db,"update auth.users set banned_until=now()+interval '1 day' where id=%s",(returnee[0],))
            fixture_member(db,returnee)
            dml(db,"alter table public.auth_profiles enable trigger enroll_verified_student")
            dml(db,"alter table public.workspace_release_accounts enable trigger require_verified_membership")
            assert budget(db,a)["entitlement_units"]==62
            dml(db,"update auth.users set banned_until=null where id=%s",(returnee[0],))
            assert budget(db,a)["entitlement_units"]==61
            dml(db,"update auth.users set banned_until=now()+interval '1 day' where id=%s",(returnee[0],))
            assert budget(db,a)["entitlement_units"]==61
            assert val(db,"select eligible_high_water from smartcampus_private.cf_fair_share_v1_windows")==102
            # At 61 base: known overage=35, unknown overage=172 of ops pool700.
            # Force 4-way concurrent requests to contend for the same remaining pool.
            race_ops=[op(db,user) for user in [c,d,e,users[6]]]
            participants=[c,d,e,users[6]]
            barrier=Barrier(4)
            def go(item):
                user,operation=item
                with conn() as isolated:
                    barrier.wait(timeout=10)
                    return as_actor(isolated,user,reserve,operation)
            with ThreadPoolExecutor(max_workers=4) as pool:
                outcomes=list(pool.map(go,zip(participants,race_ops)))
            assert outcomes.count("ok")==2 and outcomes.count("assistant_personal_budget_limit")==2,outcomes
            assert gross(db)==932
            assert val(db,"select sum(actual_units) from smartcampus_private.assistant_usage_daily where provider='cloudflare' and resource='neurons'")==96
            assert val(db,"select count(*) from smartcampus_private.assistant_attempts where cf_fair_share_burst and status='sending'")==2
            # No horizontal read: another admitted user sees its own different meter.
            short=op(db,users[7])
            assert as_actor(db,users[7],reserve,short,1000,100)=="ok"
            assert budget(db,users[7])["held_units"]==10
            assert budget(db,a)["held_units"]==0
            assert as_actor(db,users[7],abandon,short)=="abandoned"
            dml(db,"delete from smartcampus_private.assistant_operations where id=%s",(actual,))
            assert gross(db)==932
            assert val(db,"""select burst_used from smartcampus_private.cf_fair_share_v1_measure(
                %s,clock_timestamp(),7000,null)""",(a[0],))>=233
            print("PASS concurrent two winners in the shared pool, local zero-spend, counters survive erasure")

            # A lower confirmed daily ceiling is never widened by the same
            # day's policy change; preserve global reserved gross under a hard cap.
            dml(db,"update smartcampus_private.assistant_provider_policy set units_day=945 where provider='cloudflare'")
            tiny=op(db,users[8])
            assert as_actor(db,users[8],reserve,tiny,100,1)!="ok" or gross(db)<=945
            dml(db,"update smartcampus_private.assistant_provider_policy set units_day=7000 where provider='cloudflare'")
            # The locked policy-change trigger sealed a lower cap even
            # if the first native reservation under it was denied.
            assert val(db,"select ceiling_units from smartcampus_private.cf_fair_share_v1_windows")==945
            last=op(db,users[9]); before=gross(db)
            assert as_actor(db,users[9],reserve,last,1000,1000)=="skipped_daily_limit"
            assert gross(db)==before
            dml(db,"update smartcampus_personal.activation set valid_until=now()-interval '1 second'")
            assert budget(db,a)["state"]=="unavailable"
            print("PASS daily hard ceiling, no budget disclosure on expired activation, no provider HTTP")
    finally:
        subprocess.run([PG/"pg_ctl","-D",datadir,"-m","immediate","-w","stop"],
                       check=True,env=env,stdout=subprocess.DEVNULL)
