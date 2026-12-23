-- Purely synthetic defaults of the exact-source ordinary eligibility gate,
-- for disposable tests only. No configuration or approval is installed by
-- the candidate itself (and no external API is called).
do $test$
begin
  if has_function_privilege('anon','smartcampus_private.ordinary_begin_with_personal_trial(uuid)','execute')
    or has_function_privilege('authenticated','smartcampus_private.assistant_mark_with_personal_trial(uuid,text,text,text)','execute')
    or has_function_privilege('service_role','smartcampus_private.personal_usage_trial()','execute')
    or has_function_privilege('smartcampus_workspace_api','smartcampus_personal_trial.rehearse_legacy_cutover()','execute')
  then raise exception 'trial actor grant too broad'; end if;
  if (select count(*) from smartcampus_personal_trial.operation where origin='assistant')<>4
     or (select count(*) from smartcampus_personal_trial.attempt
           where operation_id='77777777-7777-4777-8777-777777777771')<>2
     or (select count(*) from smartcampus_personal_trial.attempt
           where operation_id='77777777-7777-4777-8777-777777777772')<>1 then
    raise exception 'exact assistant fallback cardinality';
  end if;
end $test$;

update smartcampus_private.ordinary_groq_policy set enforced=true,
  account_tag='synthetic-free-v1',free_no_paid_verified=true,
  verified_at=clock_timestamp()-interval '10 seconds',valid_until=clock_timestamp()+interval '3 hours',
  verified_rpd=90,verified_rpm=4,verified_tpd=165000,verified_tpm=6000,
  external_rpd_bound=0,external_rpm_bound=0,external_tpd_bound=0,external_tpm_bound=0,
  evidence_sha256=repeat('c',64);
select set_config('smartcampus.groq_account_tag','synthetic-free-v1',true);

set local role smartcampus_workspace_api;
do $test$
declare
  user_id constant uuid:='22222222-2222-4222-8222-222222222222';
  op constant uuid:='88888888-8888-4888-8888-888888888881';
  result text;
begin
  begin
    perform smartcampus_private.ordinary_begin_with_personal_trial(op);
    raise exception 'without vendor reservation';
  exception when insufficient_privilege then
    null;
  end;
  if not (select created from smartcampus_private.reserve_ai(op,'registered',user_id,1500)) then
    raise exception 'reserve not created';
  end if;
  select v.result into result from smartcampus_private.ordinary_begin_with_personal_trial(op) v;
  if result is distinct from 'newly_marked' then raise exception 'ordinary common mark: %', result; end if;
  select v.result into result from smartcampus_private.ordinary_begin_with_personal_trial(op) v;
  if result is distinct from 'operation_conflict' then raise exception 'ordinary committed replay'; end if;
  if (select daily_used from smartcampus_private.personal_usage_trial())<>7 then
    raise exception 'mixed readback';
  end if;
  perform smartcampus_private.settle_ai(op,100,'groq',false);
end $test$;
reset role;

-- Rack up one logical day without exhausting the vendor. Only the local
-- actor authority should decline both new physically marked operations.
insert into smartcampus_personal_trial.operation(actor,origin,operation_id,marked_at,fallback_permitted)
select '22222222-2222-4222-8222-222222222222','assistant',gen_random_uuid(),
    clock_timestamp()-interval '2 minutes',false from generate_series(1,8);
set local role smartcampus_workspace_api;
do $test$
declare
  user_id constant uuid:='22222222-2222-4222-8222-222222222222';
  op constant uuid:='88888888-8888-4888-8888-888888888882';
  docop constant uuid:='77777777-7777-4777-8777-777777777774';
  result text;
begin
  if not (select created from smartcampus_private.reserve_ai(op,'registered',user_id,1500)) then
    raise exception 'second ordinary reserve not created';
  end if;
  select v.result into result from smartcampus_private.ordinary_begin_with_personal_trial(op) v;
  if result is distinct from 'assistant_daily_limit' then raise exception 'ordinary cap: %',result; end if;
  if smartcampus_private.assistant_reserve_external(docop,'cloudflare',
    '@cf/zai-org/glm-4.7-flash','test-notice',repeat('b',64),21000,2000) is distinct from 'ok' then
    raise exception 'provider hold should remain independently eligible';
  end if;
  select v.result into result from smartcampus_private.assistant_mark_with_personal_trial(
        docop,'cloudflare','test-notice',repeat('b',64)) v;
  if result is distinct from 'assistant_daily_limit' then raise exception 'assistant cap: %',result; end if;
  if smartcampus_private.assistant_abandon_external(docop,'cloudflare') is distinct from 'abandoned' then
    raise exception 'personal refusal made an irreversible provider mark';
  end if;
end $test$;
reset role;
do $test$ begin
  if (select state from public.ai_usage_ledger where operation_id='88888888-8888-4888-8888-888888888882')
      is distinct from 'reserved' then raise exception 'personal refusal failed to roll back Groq mark'; end if;
  if exists(select from smartcampus_private.assistant_attempts where operation_id='77777777-7777-4777-8777-777777777774'
        and dispatch_marked_at is not null) then raise exception 'personal refusal failed to roll back Assistant mark'; end if;
end $test$;
