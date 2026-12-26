"""Real clock near hh:mm:58.915; isolated PostgreSQL, no Python/vendor transport."""
from pathlib import Path
import os
import re
import subprocess
import sys

root=Path(__file__).resolve().parents[2]
tools=root/"tools/full_syllabus"
db=root/"database/supabase"
pg=Path(sys.argv[1]).resolve()
data=Path(sys.argv[2]).resolve()
assert data.is_relative_to(Path("/tmp").resolve()) and data.name=="data" and not (data/"postmaster.pid").exists()
assert (data/"PG_VERSION").read_text().strip()=="16"
orig="20261222111002_full_syllabus_assistant.sql"
moves=sorted((db/"migrations").glob("*.sql"))
paths=(root/"tools/closed_stage/bootstrap.sql",*[p for p in moves if p.name<orig],
       root/"tools/closed_stage/release.sql",db/"operations/preview_api.sql",
       db/"operations/profile_api.sql",*[p for p in moves if p.name>=orig],
       root/"tools/closed_stage/accounts.sql",db/"operations/personal_external_meter_candidate.sql",
       db/"operations/preview_cloudflare_receipt.sql")
parts=[p.read_text() for p in paths]
parts += [(tools/"barrier_fixture.sql").read_text(),(tools/"personal_candidate_setup.sql").read_text(),
 "set smartcampus.personal_mark_lease_install_ref='tuzspnktaesibhpecrzo';",
 (db/"operations/personal_external_mark_minimum_lease.sql").read_text()]
actor="22222222-2222-4222-8222-222222222222"
cf_short="77777777-7777-4777-8777-777777777771"
cf_good="77777777-7777-4777-8777-777777777772"
gr_good="88888888-8888-4888-8888-888888888881"
def actor_tx():
    s=(tools/"personal_candidate_positive.sql").read_text()
    return s[:s.index("do $test$")]
def cf_reserve(op):
    return f"""smartcampus_private.assistant_reserve_external('{op}','cloudflare','@cf/zai-org/glm-4.7-flash',
                                'test-notice',repeat('b',64),21000,2000)"""
def cf_mark(op):
    return f"""smartcampus_private.assistant_mark_with_personal('{op}','cloudflare','test-notice',repeat('b',64),
      'dpl_testnative2026',repeat('a',40),repeat('p',20),1,1,
      extract(epoch from clock_timestamp()+interval '25 minutes')::bigint)"""
parts.append(actor_tx()+f"""do $case$
declare t timestamptz; t0 timestamptz; s double precision; code text;
begin
  t:=clock_timestamp(); t0:=date_trunc('minute',t,'UTC')+interval '58.75 seconds';
  if t0<t then t0:=t0+interval '1 minute'; end if;
  perform pg_sleep_until(t0);
  if {cf_reserve(cf_short)} is distinct from 'ok' then raise exception 'near-window real reserve failed'; end if;
  perform pg_sleep_until(t0+interval '.165 seconds');
  t:=clock_timestamp();
  s:=extract(second from t at time zone 'UTC');
  if s<58.89 or s>59.30 then raise exception 'actual fixture clock not adjacent to recorded boundary: %',s; end if;
  select r.result into code from {cf_mark(cf_short)} r;
  if code is distinct from 'personal_window_refresh' then raise exception 'bad near UTC mark % at %',code,t; end if;
  raise warning 'PASS actual CF UTC :% deferred inside native transaction',s;
end
$case$;
reset role;""")
parts.append(f"""do $case$
begin
 if exists(select from smartcampus_private.assistant_attempts where operation_id='{cf_short}' and dispatch_marked_at is not null)
 or exists(select from smartcampus_private.assistant_operations where id='{cf_short}' and first_sent_at is not null)
 or exists(select from smartcampus_personal.operation where operation_id='{cf_short}')
 or exists(select from smartcampus_personal.attempt where operation_id='{cf_short}')
 or exists(select from smartcampus_personal.mark_binding where operation_id='{cf_short}')
 then raise exception 'short lease left native/canonical marks'; end if;
 raise warning 'PASS short UTC lease leaves zero durable vendor marker and canonical debit';
end $case$;""")
parts.append(actor_tx()+f"""do $case$
declare t timestamptz; code text; deadline timestamptz;
begin
 if smartcampus_private.assistant_abandon_external('{cf_short}','cloudflare') is distinct from 'abandoned'
 then raise exception 'proved unmarked hold did not release'; end if;
 t:=date_trunc('minute',clock_timestamp(),'UTC')+interval '1 minute 1 second';
 perform pg_sleep_until(t);
 if {cf_reserve(cf_good)} is distinct from 'ok' then raise exception 'positive CF reserve'; end if;
 select r.result,r.launch_not_after into code,deadline from {cf_mark(cf_good)} r;
 if code is distinct from 'newly_marked' or deadline>clock_timestamp()+interval '5 seconds'
    or deadline>date_trunc('minute',clock_timestamp(),'UTC')+interval '1 minute'
 then raise exception 'good CF lease changed %, %',code,deadline; end if;
 if not (select created from smartcampus_private.reserve_ai('{gr_good}','registered','{actor}',1500))
 then raise exception 'positive ordinary reserve'; end if;
 select r.result,r.launch_not_after into code,deadline
  from smartcampus_private.ordinary_begin_with_personal('{gr_good}') r;
 if code is distinct from 'newly_marked' or deadline>clock_timestamp()+interval '5 seconds'
 then raise exception 'good Groq lease changed %, %',code,deadline; end if;
 raise warning 'PASS independent new good-window CF and Groq operations preserve their five-second maximum';
end $case$;
reset role;""")
parts.append(actor_tx()+f"""do $case$
begin
 if smartcampus_private.assistant_abandon_external('{cf_good}','cloudflare') is distinct from 'already_marked'
 then raise exception 'already committed mark was released'; end if;
 if smartcampus_private.assistant_settle_external('{cf_good}','cloudflare','uncertain',null,null,'uncertain',947)
      is distinct from 'uncertain' then raise exception 'genuine committed unknown could not safely settle'; end if;
end $case$;
reset role;
do $case$
begin
 if (select state from smartcampus_personal.attempt where operation_id='{cf_good}') is distinct from 'uncertain'
  or not exists(select from smartcampus_personal.operation where operation_id='{cf_good}')
 then raise exception 'committed uncertainty lost its original accounting'; end if;
 raise warning 'PASS committed unknown remains uncertain and charged, no pre-send refund';
end $case$;""")
gr_short="88888888-8888-4888-8888-888888888882"
parts.append(f"""create function smartcampus_personal.fixture_short_mark_wait() returns trigger language plpgsql as $fixture$
begin
 if new.provider='groq' and new.operation_id='{gr_short}' then perform pg_sleep(2.25); end if;
 return new;
end
$fixture$;
create trigger fixture_short_mark_wait after insert on smartcampus_personal.attempt
 for each row execute function smartcampus_personal.fixture_short_mark_wait();""")
parts.append(actor_tx()+f"""do $case$ declare code text;
begin
 perform smartcampus_private.settle_ai('{gr_good}',100,'groq',false);
 if smartcampus_private.ordinary_settle_with_personal('{gr_good}','terminal') is distinct from 'settled'
 then raise exception 'known good Groq debit not terminal'; end if;
 if not (select created from smartcampus_private.reserve_ai('{gr_short}','registered','{actor}',1500))
 then raise exception 'short Groq reservation did not form'; end if;
 select r.result into code from smartcampus_private.ordinary_begin_with_personal('{gr_short}') r;
 if code is distinct from 'personal_window_refresh'
 then raise exception 'Groq marker delay did not reject known short window: %',code; end if;
end $case$;
reset role;""")
parts.append(f"""do $case$ begin
 if not exists(select from public.ai_usage_ledger where operation_id='{gr_short}' and state='reserved' and send_started_at is null)
 or exists(select from smartcampus_personal.operation where operation_id='{gr_short}')
 or exists(select from smartcampus_personal.attempt where operation_id='{gr_short}')
 or exists(select from smartcampus_personal.mark_binding where operation_id='{gr_short}')
 then raise exception 'Groq short lease left canonical debit or started vendor hold'; end if;
 raise warning 'PASS short native Groq lease rolls back send marker and canonical debit';
end $case$;""")
parts.append("select 'MINIMUM_MARK_LEASE_SUITE_COMPLETE';")
def stage(s):
    if s.startswith("select 'MINIMUM_MARK_LEASE_SUITE_COMPLETE'"):return s
    s=re.sub(r"^[ \t]*(?:begin|commit)[ \t]*;[ \t]*$","",s,flags=re.MULTILINE|re.IGNORECASE)
    return "DO $preserve_body$ BEGIN EXECUTE convert_from(decode('"+s.encode().hex()+"','hex'),'UTF8'); END $preserve_body$;"
result=subprocess.run([str(pg),"--single","-j","-D",str(data),"postgres"],
  input="\n\n".join(stage(p) for p in parts)+"\n\n",text=True,
  capture_output=True,timeout=145,env={"PATH":"/usr/bin:/bin"})
trace=result.stdout+"\n"+result.stderr
for line in trace.splitlines():
    if any(v in line for v in ("ERROR:","FATAL:","WARNING:  PASS","MINIMUM_MARK_LEASE_SUITE_COMPLETE")):
        print(line)
if (result.returncode or "MINIMUM_MARK_LEASE_SUITE_COMPLETE" not in trace
    or any(v in trace for v in ("ERROR:  ","FATAL:  ","PANIC:  "))):
    raise SystemExit(1)
