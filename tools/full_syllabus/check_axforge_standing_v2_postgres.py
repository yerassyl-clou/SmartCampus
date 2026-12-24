"""Disposable Unix socket native fixture for Ax standing forward compatibility."""
from pathlib import Path
from contextlib import contextmanager
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import json, os, sys, tempfile, subprocess, re
import psycopg

ROOT=Path(__file__).resolve().parents[2]
DB=ROOT/"database/supabase"
PG=Path(sys.argv[1]).resolve(strict=True)
REF="xfixvobhhzdvxajjwjlj"
PRE="tuzspnktaesibhpecrzo"
ISSUER=f"https://{REF}.supabase.co/auth/v1"
PORT=55563

def val(db,q,args=None):
    return db.execute(q,args).fetchone()[0]

def put(db,q,args=None):
    return db.execute(q,args)

def installation():
    migrations=sorted((DB/"migrations").glob("*.sql"))
    cutoff="20261222111002_full_syllabus_assistant.sql"
    closed=ROOT/"tools/closed_stage"
    ops=DB/"operations"
    parts=[path.read_text() for path in (closed/"bootstrap.sql",*(x for x in migrations if x.name<cutoff),
                 ops/"preview_api.sql",ops/"profile_api.sql",*(x for x in migrations if x.name>=cutoff),
                 ops/"assistant_api_grants.sql")]
    parts.extend([f"set smartcampus.production_issuer='{ISSUER}';",
                  f"set smartcampus.preview_issuer='https://{PRE}.supabase.co/auth/v1';"])
    for name in ("production_admission.sql","personal_external_meter_candidate.sql"):
        parts.append((ops/name).read_text())
    parts.append((closed/"release.sql").read_text())
    parts.extend(["set smartcampus.personal_mark_lease_install_ref='xfixvobhhzdvxajjwjlj';",
       (ops/"personal_external_mark_minimum_lease.sql").read_text(),
       "set smartcampus.cf_fair_share_install_ref='xfixvobhhzdvxajjwjlj';",
       (ops/"assistant_cloudflare_fair_share_v1.sql").read_text(),
       "set smartcampus.standing_cf_v2_install_ref='xfixvobhhzdvxajjwjlj';"])
    for name in ("assistant_standing_cf_day_v2.sql","assistant_standing_cf_runtime_v2.sql"):
        parts.append((ops/name).read_text())
    parts.append("set smartcampus.axforge_public_install_ref='xfixvobhhzdvxajjwjlj';")
    for name in ("axforge_public_native_candidate.sql","axforge_public_witnessed_publication_candidate.sql",
                 "axforge_public_housekeeping_candidate.sql"):
        parts.append((ops/name).read_text())
    parts.append("set smartcampus.axforge_bounded_install_ref='xfixvobhhzdvxajjwjlj';")
    parts.append((ops/"axforge_public_bounded_nonrenewing_candidate.sql").read_text())
    return parts

def install(db):
    for q in installation(): put(db,q)


@contextmanager
def postgres():
    with tempfile.TemporaryDirectory(dir="/tmp",prefix="sc-ax-standing-pg-") as scratch:
        home=Path(scratch); data=home/"data"; sock=home/"socket"; sock.mkdir(mode=0o700)
        env={"PATH":"/usr/bin:/bin","LC_ALL":"C","HOME":str(home)}
        subprocess.run([PG/"initdb","-D",data,"-U","postgres","-E","UTF8",
                        "--auth-local=trust","--auth-host=reject"],check=True,env=env,stdout=subprocess.DEVNULL)
        start=subprocess.run([PG/"pg_ctl","-D",data,"-l",home/"postgres.log","-o",
                        f"-k {sock} -h '' -p {PORT}", "-w","start"],check=False,env=env,stdout=subprocess.DEVNULL)
        if start.returncode:
            raise RuntimeError((home/"postgres.log").read_text())
        try:
            def conn():
                return psycopg.connect(host=str(sock),port=PORT,dbname="postgres",user="postgres",
                                       autocommit=True,connect_timeout=5)
            with conn() as db:
                assert val(db,"select inet_server_addr() is null")
                assert Path(val(db,"show data_directory")).resolve()==data.resolve()
                install(db)
                yield db,conn
        finally:
            subprocess.run([PG/"pg_ctl","-D",data,"-m","immediate","-w","stop"],env=env,
                           check=True,stdout=subprocess.DEVNULL)

PREIMAGES=[
      "axp_guard(jsonb,smartcampus_private.axp_edition)","read_axforge_public_scope(uuid,text,text,text)",
      "write_axforge_public_consent(uuid,uuid,boolean,jsonb)","axp_effective_consent(smartcampus_private.axp_edition)",
      "claim_axforge_public_operation(uuid,uuid,text,text,jsonb)","prior_axforge_public_admission(uuid,jsonb)",
      "mark_axforge_public(uuid,jsonb,text,integer,integer)","axp_current_mark(uuid,uuid,jsonb,text,text)",
      "cancel_axforge_public_unmarked(uuid,jsonb)","read_axforge_public_result(uuid,uuid,uuid,jsonb)",
      "axforge_public_admission_available(uuid,jsonb)"]

def preimages(db):
    for x in PREIMAGES:
        print(x,val(db,"select encode(sha256(convert_to(prosrc,'UTF8')),'hex') from pg_proc where oid=%s::regprocedure",("smartcampus_private."+x,)))

def standalone(parts):
    with tempfile.TemporaryDirectory(dir="/tmp",prefix="sc-ax-standing-single-") as scratch:
        home=Path(scratch); data=home/"data"
        env={"PATH":"/usr/bin:/bin","LC_ALL":"C","HOME":str(home)}
        subprocess.run([PG/"initdb","-D",data,"-U","postgres","-E","UTF8","--auth-local=trust","--auth-host=reject"],check=True,env=env,stdout=subprocess.DEVNULL)
        batches=[]
        for part in parts:
            q=re.sub(r"^[ \t]*(?:begin|commit)[ \t]*;[ \t]*$","",part,flags=re.MULTILINE|re.IGNORECASE)
            batches.append("DO $batch$ BEGIN EXECUTE convert_from(decode('"+q.encode().hex()+"','hex'),'UTF8'); END $batch$;")
        run=subprocess.run([PG/"postgres","--single","-j","-D",data,"postgres"],text=True,input="\n\n".join(batches)+"\n\n",capture_output=True,env=env,timeout=120)
        log=run.stdout+run.stderr
        for line in log.splitlines():
            if any(z in line for z in ("WARNING:  PASS","WARNING:  PREIMAGE","ERROR:","FATAL:","DETAIL:")): print(line[:1000])
        assert not run.returncode and not any(z in log for z in ("ERROR:  ","FATAL:  ","PANIC:  "))

# Reuse only the exact deterministic synthetic fixture definitions from the
# preexisting Ax publication rehearsal; no imports or execution of its runner.
def fixture_parts():
    raw=(ROOT/"tools/full_syllabus/check_axforge_public_publication_single.py").read_text()
    scope={"ROOT":ROOT,"DB":DB,"SQL":ROOT/"tools/full_syllabus","parts":[]}
    exec(raw[raw.index('A="b4f'):raw.index('parts.append(f"""set smartcampus.axforge_public_install_ref')],scope)
    exec(raw[raw.index('seed=(SQL/'):raw.index('parts.append(set_role+assert_sql')],scope)
    start=raw.index('parts.append(f"""insert into smartcampus_private.axp_authorization')
    end=raw.index('parts.append(assert_sql',start)
    exec(raw[start:end],scope)
    a,t,dp,sha,g,role,check=(scope[k] for k in ("A","T","DP","SHA","G","set_role","assert_sql"))
    # Existing fixture pre-dates production admission: establish exact owner
    # launch participant before its verified-consent update to use real triggers.
    seed=scope["parts"][0]
    profile=re.search(r"update public.auth_profiles .*?;",seed,re.S).group()
    seed=seed.replace(profile,"")
    position=seed.index("insert into auth.sessions")
    scope["parts"][0]=seed[:position]+profile+"\n"+seed[position:]
    parts=["update smartcampus_private.production_admission set mode='open'"]+scope["parts"]
    parts.append(role+check(f"smartcampus_private.write_axforge_public_consent('{t}','09819623-8e9e-4ed9-9f54-a389716d1ab0',true,{g})='accepted'","legacy V1 consent unchanged"))
    parts.append("""update smartcampus_private.assistant_config set rollout='off';
      select smartcampus_personal.pause();
      update smartcampus_personal.lane_control set paused=true where provider='axforge';
      update smartcampus_private.axp_account set paused=true;""")
    parts.append("set smartcampus.axforge_standing_install_ref='xfixvobhhzdvxajjwjlj';"+(DB/"operations/axforge_public_standing_base_v2_candidate.sql").read_text())
    parts.append(check("not (select standing_mode from smartcampus_private.axp_consent) and not exists(select from smartcampus_private.axp_charge)","forward mount preserves old V1 consent and zero charging"))
    parts.append(check("not has_function_privilege('smartcampus_workspace_api','smartcampus_private.axp_write_consent_internal(uuid,uuid,boolean,jsonb)','EXECUTE') and not has_table_privilege('smartcampus_workspace_api','smartcampus_private.axp_consent_cursor','INSERT,UPDATE,DELETE') and not has_table_privilege('smartcampus_workspace_api','smartcampus_private.axp_consent_revision_event','INSERT,UPDATE,DELETE')","internal legacy positive and native cursor/receipt DML inaccessible"))

    nd="dpl_SyntheticAxStanding42"; issue="aw.Yg.Yw"; rev="YQ.Yg.Yw"
    proof='{"schema":"ordinary-v2-standing-cf","synthetic":true}'
    digest=lambda x:sha256(x.encode()).hexdigest()
    import json
    def js(value): return "'"+json.dumps(value,separators=(",",":")).replace("'","''")+"'::jsonb"
    reg=dict(deployment_id=nd,source_sha=sha,prod_ref=REF,preview_ref=PRE,
        issue_sequence=1,revoke_sequence=1,account_id="b"*32,credential_fingerprint="c"*64,
        static_proof_sha256=digest(proof),issue_capsule_sha256=digest(issue),revoke_capsule_sha256=digest(rev),
        issue_kid="fixture-issue",revoke_kid="fixture-revoke",writer_fence_id="synthetic-exclusive-v2",
        free_dashboard_sha256=digest("synthetic-reviewed-positive-free-witness"),prior_prod_carry_floor=927,
        prior_preview_carry_floor=0)
    day=dict(deployment_id=nd,source_sha=sha,prod_ref=REF,preview_ref=PRE,issue_sequence=1,revoke_sequence=1,
        account_id="b"*32,credential_fingerprint="c"*64,static_proof_sha256=digest(proof),writer_fence_id="synthetic-exclusive-v2",
        proof_sha256=digest("fixture-receipt-1"),subscriptions_sha256=digest("fixture-complete-empty-subscriptions"),
        preview_receipt_sha256=digest("fixture-preview-drained"),prod_gross=0,preview_gross=0,prod_carry=927,
        preview_carry=0,preview_total=0,external_upper=0,prod_total=7000,margin=300,generation=1,
        preview_off_verified=True,preview_expired_verified=True,preview_drained_verified=True,subscriptions_complete_empty=True)
    parts.append(f"""insert into smartcampus_private.assistant_provider_policy
       (provider,model,operator,recipient_id,approved,synthetic_only,verified_free,privacy_verified,account_verified,
        valid_until,quota_scope,max_input_tokens,context_tokens,max_output_tokens,requests_minute,requests_day,input_tokens_minute,units_day)
       values('cloudflare','@cf/zai-org/glm-4.7-flash','cloudflare','cloudflare.glm47.flash.production-v1',true,false,true,true,true,
        now()+interval '30 minutes','cloudflare-free',80000,131072,2000,5,100,250000,7000);
      insert into smartcampus_private.assistant_release_approvals(deployment_id,purpose,sequence,capsule)
        values('{nd}','issue',1,'{issue}'),('{nd}','revoke',1,'{rev}');
      insert into smartcampus_private.assistant_release_evidence(deployment_id,sequence,proof) values('{nd}',1,'{proof}');
      select smartcampus_personal.resume_reviewed('{nd}','{sha}','{REF}',1,1,now()+interval '10 minutes',true,false);
      insert into smartcampus_private.standing_cf_v2_keys values('fixture-issue','issue','active'),('fixture-revoke','revoke','active');
      select smartcampus_private.register_standing_cf_v2({js(reg)}||jsonb_build_object(
      'issue_not_before',floor(extract(epoch from now()))::bigint-10,
      'issue_accept_by',floor(extract(epoch from now()))::bigint+500,
      'revoke_not_before',floor(extract(epoch from now()))::bigint-15,
      'revoke_accept_by',floor(extract(epoch from now()))::bigint+490,
      'dashboard_checked_at',floor(extract(epoch from now()))::bigint-30,
      'exclusive_until',floor(extract(epoch from now()))::bigint+3600));
      select smartcampus_private.bind_standing_cf_runtime_v2('{nd}',1,1);
      insert into smartcampus_private.axp_authorization
        select '{nd}',purpose,sequence,disabled,capsule,manifest from smartcampus_private.axp_authorization
        where dpl='{dp}' and ((purpose='issue' and sequence=2) or (purpose='revoke' and sequence=1));
      select set_config('fixture.standing_guard',({g}||jsonb_build_object(
        'dpl','{nd}','base_mode','standing-v2-static','base_issue_sha','{digest(issue)}','base_revoke_sha','{digest(rev)}',
        'base_expires',(select (manifest::jsonb->>'expires_at')::bigint from smartcampus_private.axp_authorization where (dpl,purpose,sequence)=('{nd}','issue',2)),
        'ax_expires',(select (manifest::jsonb->>'expires_at')::bigint from smartcampus_private.axp_authorization where (dpl,purpose,sequence)=('{nd}','issue',2))))::text,false);
      select set_config('fixture.day',({js(day)}||jsonb_build_object('utc_day',to_char(now() at time zone 'UTC','YYYY-MM-DD'),
        'observed_at',floor(extract(epoch from now()))::bigint-1,
        'expires_at',floor(extract(epoch from now()))::bigint+600))::text,false);""")
    sg="current_setting('fixture.standing_guard')::jsonb"
    rg=f"({sg}-array['base_issue','base_expires','ax_issue','ax_revoke','ax_expires','approval_sha','notice_sha','base_issue_sha'])"
    parts.append(role+check(f"not smartcampus_private.axforge_public_admission_available('{t}',{sg})","cold paused Ax lane denies positive admission"))
    parts.append(role+check(f"smartcampus_private.write_axforge_public_consent('{t}','09819623-8e9e-4ed9-9f54-a389716d1ab1',false,{rg})='revoked'","cold standing static revoke independent of day and positive gate"))
    parts.append("""update smartcampus_private.assistant_config set rollout='all';
       update smartcampus_private.axp_account set paused=false;
       update smartcampus_personal.lane_control set paused=false where provider='axforge';""")
    parts.append(role+check(f"smartcampus_private.axforge_public_admission_available('{t}',{sg})","independently signed Ax available before any Cloudflare daily proof"))
    parts.append("update smartcampus_private.assistant_config set rollout='off'")
    parts.append("""set local role smartcampus_cf_day_v2_writer;
       select smartcampus_private.apply_standing_cf_day_v2(current_setting('fixture.day')::jsonb);""")
    parts.append("""update smartcampus_private.assistant_config set rollout='all';
       update smartcampus_private.axp_account set paused=false;
       update smartcampus_personal.lane_control set paused=false where provider='axforge';""")
    parts.append(role+check(f"smartcampus_private.axforge_public_admission_available('{t}',{sg})","fresh standing base and independent native Ax grant"))
    parts.append(role+check(f"not smartcampus_private.axforge_public_admission_available('{t}',{sg}||jsonb_build_object('base_generation',2)) and not smartcampus_private.axforge_public_admission_available('{t}',{sg}-array['base_mode','base_issue_sha','base_revoke_sha']) and not smartcampus_private.axforge_public_admission_available('{t}',{sg}||jsonb_build_object('base_revoke_sha',repeat('0',64)))","wrong mode, injected CF generation, digest deny"))
    parts.append("set local role smartcampus_cf_day_v2_writer; select smartcampus_private.invalidate_standing_cf_day_v2(repeat('b',32),1,'evidence_unavailable',repeat('f',64));")
    parts.append(role+check(f"smartcampus_private.axforge_public_admission_available('{t}',{sg}) and (select document_id is not null from smartcampus_private.read_axforge_public_scope('{t}','{nd}','{sha}','{REF}'))","CF invalidated/expired independent Ax admission and own source remain available"))
    parts.append(role+check(f"smartcampus_private.axforge_public_consent_revision('{t}')=1","cold withdrawal advanced owner-thread durable revision"))
    parts.append(role+check(f"smartcampus_private.write_axforge_public_consent_revision('{t}','09819623-8e9e-4ed9-9f54-a389716d1aa0',true,{sg},0)='operation_conflict' and smartcampus_private.axforge_public_consent_revision('{t}')=1","delayed unseen accept after newer withdrawal denied"))
    parts.append(role+check(f"smartcampus_private.write_axforge_public_consent('{t}','09819623-8e9e-4ed9-9f54-a389716d1aa1',true,{sg})='route_unverified'","old direct positive signature denied"))
    parts.append(role+check(f"smartcampus_private.write_axforge_public_consent_revision('{t}','09819623-8e9e-4ed9-9f54-a389716d1ab2',true,{sg},1)='accepted' and smartcampus_private.axforge_public_consent_revision('{t}')=2","fresh explicit Ax consent with latest observed revision"))
    parts.append(role+check(f"smartcampus_private.write_axforge_public_consent_revision('{t}','09819623-8e9e-4ed9-9f54-a389716d1ab2',true,{sg},1)='accepted' and smartcampus_private.axforge_public_consent_revision('{t}')=2","exact acceptance replay does not reapply"))
    parts.append(role+check(f"smartcampus_private.write_axforge_public_consent('{t}','09819623-8e9e-4ed9-9f54-a389716d1ab1',false,{rg})='operation_conflict' and smartcampus_private.axforge_public_consent_revision('{t}')=2","old withdrawal replay cannot overwrite newer explicit consent"))
    parts.append("insert into public.threads(id,owner_key,course_id,title) values('1242d338-b9d1-446b-aafb-fe295729cc72','b4f00ec9-00c7-46e2-9101-e07bf540851d','69377b6d-eb5d-4e2d-807d-b57439bf15df','Synthetic blank thread')")
    parts.append(role+check(f"smartcampus_private.write_axforge_public_consent_revision('1242d338-b9d1-446b-aafb-fe295729cc72','09819623-8e9e-4ed9-9f54-a389716d1ac1',false,{rg},0)='revoked' and smartcampus_private.axforge_public_consent_revision('1242d338-b9d1-446b-aafb-fe295729cc72')=1 and smartcampus_private.axforge_public_consent_revision('{t}')=2","withdrawal with no existing vote fences empty owner-thread independently"))
    parts.append(role+check(f"smartcampus_private.write_axforge_public_consent_revision('1242d338-b9d1-446b-aafb-fe295729cc72','09819623-8e9e-4ed9-9f54-a389716d1ac2',true,{sg},0)='operation_conflict'","empty-thread delayed accept denied by cursor"))

    parts.append(role+f"""do $c$ declare r record; begin
      select * into r from smartcampus_private.claim_axforge_public_operation('{t}','3537c6e5-0b97-4834-98d6-3464a10260cf','objective','en',{sg});
      if r.result<>'newly_claimed' then raise exception 'standing claim %',r.result;end if;
      perform set_config('fixture.op',r.operation_id::text,false);end $c$;""")
    parts.append(check("standing_base is not null" .replace("standing_base","(select standing_base from smartcampus_private.axp_turn where operation_id=current_setting('fixture.op')::uuid)"),"operation frozen binding"))
    op="current_setting('fixture.op')::uuid"
    parts.append(role+check(f"smartcampus_private.prior_axforge_public_admission({op},{sg})='explicit_public_route_before_any_mark'","exact prior admission"))
    parts.append(role+check(f"(select result from smartcampus_private.mark_axforge_public({op},{sg}||jsonb_build_object('base_generation',2),repeat('c',64),1012,384))<>'newly_marked'","injected CF generation cannot mark"))
    parts.append(check("not exists(select from smartcampus_private.axp_charge) and not exists(select from smartcampus_personal.attempt)","zero charge after rejected mark"))
    # Remaining serialized mark/revoke stages are also usable as a real two-
    # session race when the disposable socket capability is available.
    return parts,role,check,t,sg,rg,op

def final_parts():
    parts,role,check,t,sg,rg,op=fixture_parts()
    parts.append(role+f"""do $mark$ declare r record; begin
      select * into r from smartcampus_private.mark_axforge_public({op},{sg},repeat('c',64),1012,384);
      if r.result<>'newly_marked' then raise exception 'mark %',r.result;end if;
      perform set_config('fixture.receipt',r.receipt::text,false);
      if not smartcampus_private.live_axforge_public({op},r.receipt,{sg},repeat('c',64)) then raise exception 'wire grant absent'; end if;
      end $mark$;""")
    parts.append(check("(select count(*) from smartcampus_private.axp_charge)=1 and (select count(*) from smartcampus_personal.attempt)=1 and not exists(select from smartcampus_private.assistant_attempts)","one shared personal and separate Ax charge, no generic attempt"))
    parts.append(role+check(f"smartcampus_private.live_axforge_public({op},current_setting('fixture.receipt')::uuid,{sg},repeat('c',64))","invalidated CF day does not block independently marked Ax wire"))
    parts.append("select smartcampus_personal.pause()")
    parts.append(role+check(f"not smartcampus_private.live_axforge_public({op},current_setting('fixture.receipt')::uuid,{sg},repeat('c',64))","global owner pause blocks marked Ax wire"))
    parts.append(role+check(f"(select withdrawable and consent_revision=2 from smartcampus_private.axforge_public_privacy_status('{t}',{rg}))","privacy-only read remains live with global pause and expired CF day"))
    parts.append(role+check(f"not exists(select from smartcampus_private.axforge_public_privacy_status('55555555-5555-4555-8555-555555555555',{rg})) and not exists(select from smartcampus_private.axforge_public_privacy_status('{t}',{rg}||jsonb_build_object('base_revoke_sha',repeat('0',64))))","privacy unknown thread and invalid static revoke denied"))

    parts.append(role+check(f"smartcampus_private.write_axforge_public_consent_revision('{t}','09819623-8e9e-4ed9-9f54-a389716d1ab3',false,{rg},2)='revoked'","withdrawal after mark"))
    parts.append(role+check(f"not smartcampus_private.live_axforge_public({op},current_setting('fixture.receipt')::uuid,{sg},repeat('c',64))","revocation blocks wire"))
    parts.append(role+check(f"(select not withdrawable and consent_revision=3 from smartcampus_private.axforge_public_privacy_status('{t}',{rg}))","cold privacy status confirms revocation and latest durable revision"))

    parts.append(check("(select count(*) from smartcampus_private.axp_charge)=1 and (select count(*) from smartcampus_personal.attempt)=1","withdrawal preserves charge"))
    return parts

def race(db,connect):
    # Separate real transactions, same exact fixture grant. Each transaction
    # obtains the existing shared meter/revocation lock; either order is legal.
    parts,role,check,t,sg,rg,op=fixture_parts()
    for q in parts: put(db,q)
    guard=val(db,f"select {sg}")
    revoke=val(db,f"select {rg}")
    operation=val(db,f"select {op}")
    barrier=Barrier(2)
    def actor_worker(kind):
        with connect() as conn:
            with conn.transaction():
                put(conn,role)
                barrier.wait(timeout=10)
                if kind=="mark":
                    return conn.execute("select result,receipt from smartcampus_private.mark_axforge_public(%s,%s::jsonb,repeat('c',64),1012,384)",
                         (operation,json.dumps(guard))).fetchone()
                return val(conn,"select smartcampus_private.write_axforge_public_consent_revision(%s,'09819623-8e9e-4ed9-9f54-a389716d1ab3',false,%s::jsonb,2)",
                          (t,json.dumps(revoke)))
    with ThreadPoolExecutor(max_workers=2) as pool:
        marked,withdrawn=list(pool.map(actor_worker,("mark","withdraw")))
    assert withdrawn=="revoked",withdrawn
    n=val(db,"select count(*) from smartcampus_private.axp_charge")
    personal=val(db,"select count(*) from smartcampus_personal.attempt")
    assert n==personal==int(marked[0]=="newly_marked"),(n,personal,marked)
    assert not val(db,"select exists(select from smartcampus_private.assistant_attempts)")
    assert val(db,"select revoked from smartcampus_private.axp_consent")
    with db.transaction():
        put(db,role)
        if marked[1] is not None:
            assert not val(db,"select smartcampus_private.live_axforge_public(%s,%s,%s::jsonb,repeat('c',64))",
                           (operation,marked[1],json.dumps(guard)))
        assert val(db,"select smartcampus_private.prior_axforge_public_admission(%s,%s::jsonb)",(operation,json.dumps(guard)))=="unavailable"
    print("PASS concurrent native mark/withdrawal",marked[0],withdrawn,n,personal)

if __name__=="__main__":
    if "--standalone" in sys.argv:
        clauses=["raise warning 'PREIMAGE % %','"+x+"',(select encode(sha256(convert_to(prosrc,'UTF8')),'hex') from pg_proc where oid='smartcampus_private."+x+"'::regprocedure);" for x in PREIMAGES]
        parts=installation()+["do $pins$ begin "+" ".join(clauses)+" end $pins$;"]
        if "--functional" in sys.argv:
            parts.extend(final_parts())
        elif "--mount" in sys.argv:
            parts.extend(["set smartcampus.axforge_standing_install_ref='xfixvobhhzdvxajjwjlj';",
                (DB/"operations/axforge_public_standing_base_v2_candidate.sql").read_text(),
                "do $test$ begin raise warning 'PASS actual forward mounted'; end $test$;"])
        standalone(parts)
    else:
        with postgres() as (db,conn):
            preimages(db)
            if "--race" in sys.argv: race(db,conn)
