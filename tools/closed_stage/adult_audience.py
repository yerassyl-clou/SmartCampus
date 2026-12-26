"""Disposable native PostgreSQL proof; never reads a hosted DSN or provider key."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from uuid import uuid4

import psycopg

ROOT=Path(__file__).resolve().parents[2]
DB=ROOT/"database/supabase"
CLOSED=ROOT/"tools/closed_stage"
PG=Path("/opt/homebrew/opt/postgresql@16/bin")
ISSUER="https://productionlab0000001.supabase.co/auth/v1"
PREVIEW="https://previewfixture000001.supabase.co/auth/v1"
PORT=55483
NOTICE="workspace-adult-v1"

def val(db,sql,args=None):
    return db.execute(sql,args).fetchone()[0]

def run(db,sql,args=None):
    return db.execute(sql,args)

def install(db):
    migrations=sorted((DB/"migrations").glob("*.sql"))
    cutoff="20261222111002_full_syllabus_assistant.sql"
    for path in (CLOSED/"bootstrap.sql",*(x for x in migrations if x.name<cutoff),
                 DB/"operations/preview_api.sql",DB/"operations/profile_api.sql",
                 *(x for x in migrations if x.name>=cutoff),DB/"operations/assistant_api_grants.sql"):
        run(db,path.read_text())
    run(db,"select set_config('smartcampus.production_issuer',%s,false)",(ISSUER,))
    run(db,"select set_config('smartcampus.preview_issuer',%s,false)",(PREVIEW,))
    run(db,(DB/"operations/production_admission.sql").read_text())
    run(db,(CLOSED/"release.sql").read_text())
    run(db,"update smartcampus_private.production_admission set mode='open'")

def account(db,name):
    actor,session=uuid4(),uuid4()
    email=name+"@example.test"
    run(db,"insert into auth.users(id,email,email_confirmed_at) values(%s,%s,clock_timestamp())",(actor,email))
    run(db,"insert into auth.sessions(id,user_id) values(%s,%s)",(session,actor))
    run(db,"insert into auth.identities values(%s,'google',%s)",(actor,json.dumps({"email":email,"email_verified":True,"sub":str(uuid4())})))
    return {"sub":str(actor),"session_id":str(session),"iss":ISSUER,"role":"authenticated","aud":"authenticated",
            "is_anonymous":False,"exp":val(db,"select extract(epoch from now())::bigint+1800"),"amr":[{"method":"oauth"}]}

def login(db,claims,role="authenticated"):
    run(db,"reset role")
    run(db,"select set_config('request.jwt.claims',%s,false)",(json.dumps(claims),))
    run(db,"set role "+role)

def bad(db,sql,args=None):
    try:
        run(db,sql,args)
    except psycopg.Error:
        return
    raise AssertionError("unexpected success")

def scenario(db):
    install(db)
    old1,old2=account(db,"old-one"),account(db,"old-two")
    # Preexisting accepted consent and a course must survive the gate.
    privacy_version=val(db,"select current_version from public.consent_policy")
    login(db,old1,"smartcampus_workspace_api")
    run(db,"update public.auth_profiles set verified_consent=true,consent_version=%s,consent_accepted_at=now() where owner_key=%s",(privacy_version,old1["sub"]))
    run(db,"insert into public.courses(owner_key,title) values(%s,'Synthetic Course')",(old1["sub"],))
    run(db,"reset role")
    cutoff=val(db,"select clock_timestamp()")
    import time; time.sleep(.01)
    newer=account(db,"new-registered")
    oldids=sorted((old1["sub"],old2["sub"]))
    digest=hashlib.sha256(",".join(oldids).encode()).hexdigest()
    before=run(db,"select to_jsonb(p) from public.auth_profiles p order by owner_key").fetchall()
    preoid=val(db,"select 'smartcampus_private.workspace_access_status()'::regprocedure::oid")
    run(db,(DB/"operations/workspace_adult_audience_v1.sql").read_text())
    assert preoid==val(db,"select 'smartcampus_private.workspace_access_status()'::regprocedure::oid")
    assert not val(db,"select enabled from smartcampus_private.workspace_adult_audience")
    assert val(db,"select count(*) from smartcampus_private.workspace_adult_attestation")==0
    for role in ("anon","authenticated","service_role","smartcampus_workspace_api"):
        assert not val(db,"select has_table_privilege(%s,'smartcampus_private.workspace_adult_attestation','SELECT,INSERT,UPDATE,DELETE')",(role,))
        assert not val(db,"select has_table_privilege(%s,'smartcampus_private.workspace_adult_audience','SELECT,INSERT,UPDATE,DELETE')",(role,))
        assert not val(db,"select has_function_privilege(%s,'smartcampus_private.workspace_adult_base_access_status()','EXECUTE')",(role,))
        assert not val(db,"select has_function_privilege(%s,'smartcampus_private.activate_workspace_adult_audience(timestamptz,integer,text,text)','EXECUTE')",(role,))
        assert val(db,"select has_function_privilege(%s,'public.accept_workspace_adult_attestation(text,boolean,boolean)','EXECUTE')",(role,))==(role=="authenticated")
    login(db,newer)
    assert val(db,"select public.workspace_session_access()")=="active"
    bad(db,"select public.accept_workspace_adult_attestation(%s,true,true)",(NOTICE,))
    run(db,"reset role")
    activate="select smartcampus_private.activate_workspace_adult_audience(%s,%s,%s,%s)"
    # Exact production pin rejects altered count/cutoff/digest/authority even
    # on a real local PG. No production data: temporarily change only fixture issuer.
    run(db,"update smartcampus_private.production_admission set issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1'")
    for params in ((cutoff,29,"3f13e4b8375871eaae0ab4985805054603f66dffa40a210229a15f7284a36005","1bf06a19f90da9088d6764f27580b3120acd88664b5ca2875ed031dc63319095"),
                   (cutoff,2,digest,"1"*64)):
        bad(db,activate,params)
        assert val(db,"select count(*) from smartcampus_private.workspace_adult_attestation")==0
    run(db,"update smartcampus_private.production_admission set issuer=%s",(ISSUER,))
    bad(db,activate,(cutoff,2,"0"*64,"1"*64))
    assert not val(db,"select enabled from smartcampus_private.workspace_adult_audience")
    assert val(db,"select count(*) from smartcampus_private.workspace_adult_attestation")==0
    run(db,activate,(cutoff,2,digest,"1"*64))
    assert val(db,"select count(*) from smartcampus_private.workspace_adult_attestation where basis='owner_verified_existing' and terms_accepted_at is null")==2
    assert before==run(db,"select to_jsonb(p) from public.auth_profiles p order by owner_key").fetchall()
    assert val(db,"select count(*) from public.courses")==1
    assert val(db,"select count(*) from public.signup_admissions")==1
    bad(db,activate,(cutoff,2,digest,"1"*64))
    print("PASS dormant install/ACL/OID, exact digest guarded seed, unchanged profile/course/signup, no reseed")

    for c in (old1,old2):
        login(db,c)
        assert val(db,"select public.workspace_session_access()")=="active"
    login(db,old1,"smartcampus_workspace_api")
    assert val(db,"select public.current_user_has_active_consent()")
    assert val(db,"select count(*) from public.courses")==1
    login(db,newer)
    assert val(db,"select public.workspace_session_access()")=="adult_required"
    assert not val(db,"select public.current_user_has_active_consent()")
    assert val(db,"select count(owner_key) from public.auth_profiles")==0
    bad(db,"select * from smartcampus_private.workspace_adult_attestation")
    bad(db,"select public.accept_workspace_adult_attestation(%s,false,true)",(NOTICE,))
    bad(db,"select public.accept_workspace_adult_attestation(%s,true,false)",(NOTICE,))
    bad(db,"select public.accept_workspace_adult_attestation('stale',true,true)")
    assert val(db,"select public.workspace_session_access()")=="adult_required"
    login(db,dict(newer,session_id=old1["session_id"],user_metadata={"adult":True}))
    assert val(db,"select public.workspace_session_access()")=="invalid"
    bad(db,"select public.accept_workspace_adult_attestation(%s,true,true)",(NOTICE,))
    login(db,dict(newer,user_metadata={"adult":True}))
    assert val(db,"select public.workspace_session_access()")=="adult_required"
    assert val(db,"select public.accept_workspace_adult_attestation(%s,true,true)",(NOTICE,))=="accepted"
    assert val(db,"select public.workspace_session_access()")=="active"
    assert not val(db,"select public.current_user_has_active_consent()")
    assert val(db,"select public.accept_workspace_adult_attestation(%s,true,true)",(NOTICE,))=="accepted"
    run(db,"reset role")
    assert val(db,"select count(*) from smartcampus_private.workspace_adult_attestation")==3
    assert val(db,"select count(*) from smartcampus_private.workspace_adult_attestation where basis='self_declared_18plus' and terms_accepted_at=affirmed_at")==1
    assert val(db,"select count(*) from public.signup_admissions")==1
    print("PASS owner-confirmed distinct, future pending RLS, forged JWT/false/old version denied, explicit self affirmation, separate privacy consent, idempotent")
    run(db,"update smartcampus_private.workspace_adult_attestation set revoked_at=clock_timestamp() where actor=%s",(newer["sub"],))
    login(db,newer)
    assert val(db,"select public.workspace_session_access()")=="adult_required"
    bad(db,"select public.accept_workspace_adult_attestation(%s,true,true)",(NOTICE,))
    run(db,"reset role")
    # A previously consenting owner loses age entitlement, but can exercise
    # exact own privacy rights without access to their course/AI. The deletion
    # request is only queued; no data is deleted and no consent can be restored.
    run(db,"insert into smartcampus_private.assistant_consents(owner_key,notice_version,recipients) values(%s,'fixture-ai',array['fixture-provider'])",(old1["sub"],))
    run(db,"update smartcampus_private.workspace_adult_attestation set revoked_at=clock_timestamp() where actor=%s",(old1["sub"],))
    login(db,old1)
    assert val(db,"select public.workspace_session_access()")=="adult_required"
    assert not val(db,"select public.current_user_has_active_consent()")
    bad(db,"select public.workspace_adult_privacy_action('accept')")
    assert val(db,"select public.workspace_adult_privacy_action('withdraw')")=={"status":"withdrawn"}
    receipt=val(db,"select public.workspace_adult_privacy_action('request_delete')")
    assert receipt["status"]=="pending"
    assert receipt==val(db,"select public.workspace_adult_privacy_action('request_delete')")
    assert val(db,"select public.workspace_adult_privacy_action('request_data')")["status"]=="pending"
    assert val(db,"select public.workspace_session_access()")=="adult_required"
    assert not val(db,"select public.current_user_has_active_consent()")
    login(db,old2)
    bad(db,"select public.workspace_adult_privacy_action('request_delete')")
    login(db,dict(old2,session_id=old1["session_id"]))
    bad(db,"select public.workspace_adult_privacy_action('withdraw')")
    run(db,"reset role")
    assert val(db,"select count(*) from smartcampus_private.workspace_adult_privacy_request")==2
    assert val(db,"select count(*) from smartcampus_private.assistant_consents where owner_key=%s and revoked_at is not null",(old1["sub"],))==1
    assert val(db,"select count(*) from public.courses")==1
    assert val(db,"select count(*) from public.signup_admissions")==1
    print("PASS prior owner's age revocation: narrow authenticated withdrawal and operator request receipts; no data deletion, foreign/active/invalid/positive denied")
    run(db,"update smartcampus_private.production_admission set mode='closed'")
    login(db,old1)
    assert val(db,"select public.workspace_session_access()")=="denied"
    run(db,"reset role")
    print("PASS revocation cannot self-rearm; normal closed gate still denies")
    assert val(db,"select inet_server_addr() is null")

def main():
    assert __debug__
    for key in list(os.environ):
        if key.startswith("PG"): del os.environ[key]
    with tempfile.TemporaryDirectory(prefix="sc-adult-pg-",dir="/tmp") as scratch:
        home=Path(scratch)
        data=home/"data"; sock=home/"socket";sock.mkdir(mode=0o700)
        env={"PATH":"/usr/bin:/bin","LC_ALL":"C","HOME":str(home)}
        def cmd(tool,*args):
            subprocess.run([str(PG/tool),*map(str,args)],env=env,check=True,stdout=subprocess.DEVNULL)
        cmd("initdb","-D",data,"-U","postgres","-E","UTF8","--locale=C","--auth-local=trust","--auth-host=reject")
        cmd("pg_ctl","-D",data,"-l",home/"pg.log","-o",f"-c listen_addresses='' -k {sock} -p {PORT}","-w","start")
        try:
            with psycopg.connect(host=str(sock),port=PORT,user="postgres",dbname="postgres",autocommit=True) as db:
                assert val(db,"select inet_server_addr() is null")
                assert Path(val(db,"show data_directory")).resolve()==data.resolve()
                scenario(db)
        finally: cmd("pg_ctl","-D",data,"-m","fast","-w","stop")
        print("PASS disposable socket-only cleanup")
if __name__=="__main__":main()
