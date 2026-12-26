"""Opt-in socket-free dispatch barrier test on disposable PostgreSQL."""
from pathlib import Path
import os, re, subprocess, tempfile
R=Path(__file__).resolve().parents[2]
M=next((R/'database/supabase/migrations').glob('*full_syllabus_assistant.sql'))
Q=next(M.parent.glob('*assistant_external_quota.sql'))
BARRIER=next(M.parent.glob('*assistant_dispatch_barrier.sql'))
REASONS=next(M.parent.glob('*assistant_exact_quota_reasons.sql'))
B=Path(os.environ['SMARTCAMPUS_LOCAL_POSTGRES_BIN']).resolve(strict=True)
D=R/'database/supabase'
checks="""
do $$
begin
 if (select rollout from smartcampus_private.assistant_config) <> 'off' then raise exception 'off'; end if;
 if exists(select from smartcampus_private.assistant_provider_policy) then raise exception 'seed'; end if;
 if (select count(*) from pg_class c join pg_namespace n on n.oid=c.relnamespace where nspname='smartcampus_private' and relname like 'assistant_%' and relkind='r' and relrowsecurity)<>8 then raise exception 'rls'; end if;
 if exists (select from unnest(array['anon','authenticated','service_role']) r where
     has_table_privilege(r,'smartcampus_private.assistant_consents','SELECT') or
     has_function_privilege(r,'smartcampus_private.assistant_sweep()','EXECUTE') or
     has_function_privilege(r,'smartcampus_private.configure_assistant_api_grants()','EXECUTE'))
 then raise exception 'privileges'; end if;
 if not has_table_privilege('smartcampus_workspace_api','smartcampus_private.assistant_config','SELECT')
    or has_table_privilege('smartcampus_workspace_api','smartcampus_private.assistant_config','UPDATE')
    or has_table_privilege('smartcampus_workspace_api','smartcampus_private.assistant_usage_daily','SELECT')
    or not has_function_privilege('smartcampus_workspace_api','smartcampus_private.assistant_sweep()','EXECUTE')
    or has_table_privilege('smartcampus_workspace_api','smartcampus_private.assistant_attempts','INSERT')
    or not has_function_privilege('smartcampus_workspace_api','smartcampus_private.assistant_reserve_external(uuid,text,text,text,text,integer,integer)','EXECUTE')
    or has_function_privilege('authenticated','smartcampus_private.assistant_reserve_external(uuid,text,text,text,text,integer,integer)','EXECUTE')
 then raise exception 'application bounds'; end if;
end $$;
"""
env={'PATH':'/usr/bin:/bin','LC_ALL':'C'}
for phase in ('fresh','upgrade'):
    with tempfile.TemporaryDirectory(dir='/tmp',prefix='sc-asst-single-') as temp:
        db=Path(temp)/'db'
        subprocess.run([str(B/'initdb'),'-D',str(db),'-U','postgres','-E','UTF8','--auth-local=trust','--auth-host=reject'],env=env,check=True,stdout=subprocess.DEVNULL)
        def run(sql,label):
            sql=re.sub(r'(?im)^begin;[ \t]*$', '', sql, count=1)
            sql=re.sub(r'(?im)^commit;[ \t]*\s*$', '', sql, count=1)
            sql="DO $harness$ BEGIN EXECUTE convert_from(decode('"+sql.encode().hex()+"','hex'),'UTF8'); END $harness$;\n"
            result=subprocess.run([str(B/'postgres'),'--single','-j','-D',str(db),'postgres'],env=env,text=True,input=sql,capture_output=True)
            if result.returncode or 'ERROR:' in result.stderr or 'FATAL:' in result.stderr:
                print(label,result.stderr[:1800],flush=True)
                raise RuntimeError(label)
        for p in [R/'tools/closed_stage/bootstrap.sql',*sorted(p for p in (D/'migrations').glob('*.sql') if p.name < M.name),R/'tools/closed_stage/release.sql']:
            run(p.read_text(),p.name)
        if phase=='fresh':
            run(M.read_text(),M.name)
            run(Q.read_text(),Q.name)
            run(BARRIER.read_text(),BARRIER.name)
        for p in [D/'operations/preview_api.sql',D/'operations/profile_api.sql']:
            run(p.read_text(),p.name)
        if phase=='fresh':
            run("select smartcampus_private.configure_assistant_api_grants(); select smartcampus_private.configure_assistant_quota_grants();",'late grant')
        else:
            run(M.read_text(),M.name)
            run(Q.read_text(),Q.name)
            run(BARRIER.read_text(),BARRIER.name)
        run(REASONS.read_text(),REASONS.name)
        run(checks,'ACL off/role boundaries')
        run((R/'tools/closed_stage/accounts.sql').read_text(),'synthetic fixture accounts')
        run(Path(__file__).with_name('barrier_fixture.sql').read_text(),'private quota behavior')
        run(Path(__file__).with_name('quota_reason_fixture.sql').read_text(),'precise quota denials')
        print(phase,'PASS',flush=True)
