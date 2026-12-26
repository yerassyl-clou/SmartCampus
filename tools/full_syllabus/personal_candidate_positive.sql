select set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',true);
select set_config('request.jwt.claims',jsonb_build_object('sub','22222222-2222-4222-8222-222222222222',
  'session_id','55555555-5555-4555-8555-555555555555','role','authenticated','aud','authenticated','iss','https://staging.supabase.co/auth/v1',
  'is_anonymous',false,'exp',extract(epoch from now())::bigint+300,'amr','[{"method":"oauth"}]'::jsonb)::text,true);
select set_config('smartcampus.groq_account_tag','synthetic-free-v1',true),
       set_config('smartcampus.groq_deployment_id','dpl_testnative2026',true),
       set_config('smartcampus.groq_git_sha',repeat('a',40),true),
       set_config('smartcampus.groq_production_ref',repeat('p',20),true),
       set_config('smartcampus.groq_key_sha256',repeat('e',64),true),
       set_config('smartcampus.personal_issue_seq','1',true),
       set_config('smartcampus.personal_revoke_seq','1',true),
       set_config('smartcampus.personal_expires_epoch',extract(epoch from clock_timestamp()+interval '25 minutes')::bigint::text,true);
set local role smartcampus_workspace_api;
do $test$
declare
  v_actor constant uuid:='22222222-2222-4222-8222-222222222222';
  ordinary constant uuid:='88888888-8888-4888-8888-888888888881';
  doc constant uuid:='77777777-7777-4777-8777-777777777771';
  code text;
begin
  if smartcampus_private.assistant_reserve_external(doc,'cloudflare','@cf/zai-org/glm-4.7-flash',
       'test-notice',repeat('b',64),21000,2000) is distinct from 'ok' then raise exception 'cloudflare reserve'; end if;
  select m.result into code from smartcampus_private.assistant_mark_with_personal(doc,'cloudflare',
       'test-notice',repeat('b',64),'dpl_testnative2026',repeat('f',40),repeat('p',20),1,1,extract(epoch from clock_timestamp()+interval '25 minutes')::bigint) m;
  if code is distinct from 'assistant_disabled' then raise exception 'wrong deploy got %',code; end if;
  select m.result into code from smartcampus_private.assistant_mark_with_personal(doc,'cloudflare',
       'test-notice',repeat('b',64),'dpl_testnative2026',repeat('a',40),repeat('p',20),1,1,extract(epoch from clock_timestamp()+interval '25 minutes')::bigint) m;
  if code is distinct from 'newly_marked' then raise exception 'Cloudflare remained marked after rollback or failed: %',code; end if;
  if not (select created from smartcampus_private.reserve_ai(ordinary,'registered',v_actor,1500)) then raise exception 'ordinary reserve'; end if;
  perform set_config('smartcampus.personal_issue_seq','999',true);
  select result into code from smartcampus_private.ordinary_begin_with_personal(ordinary);
  if code is distinct from 'provider_unavailable' then raise exception 'unverified signed pin: %',code; end if;
  perform set_config('smartcampus.personal_issue_seq','1',true);
  select result into code from smartcampus_private.ordinary_begin_with_personal(ordinary);
  if code is distinct from 'newly_marked' then raise exception 'ordinary mark/rollback %',code; end if;
  if smartcampus_private.ordinary_check_personal_launch(ordinary) is not true
     or smartcampus_private.ordinary_check_personal_launch(gen_random_uuid()) is not false then
    raise exception 'ordinary live receipt only';
  end if;
  if smartcampus_private.assistant_check_personal_launch(doc,'cloudflare','@cf/zai-org/glm-4.7-flash',
       'test-notice',repeat('b',64),'dpl_testnative2026',repeat('a',40),repeat('p',20),1,1,
       extract(epoch from clock_timestamp()+interval '25 minutes')::bigint) is not true then
    raise exception 'Cloudflare live receipt binds';
  end if;
  perform smartcampus_private.settle_ai(ordinary,100,'groq',false);
  if smartcampus_private.ordinary_settle_with_personal(ordinary,'terminal') is distinct from 'settled'
      or smartcampus_private.ordinary_settle_with_personal(ordinary,'uncertain') is distinct from 'operation_conflict'
    then raise exception 'ordinary wrong settlement binding'; end if;
  if (select daily_used from smartcampus_private.personal_usage())<>4 then raise exception 'day mixed totals wrong'; end if;
end $test$;
set constraints all immediate;
reset role;

select smartcampus_personal.set_lane_pause('cloudflare',true);
set local role smartcampus_workspace_api;
do $test$
begin
  if smartcampus_private.assistant_personal_offer('dpl_testnative2026',repeat('a',40),repeat('p',20),1,1,
    extract(epoch from clock_timestamp()+interval '25 minutes')::bigint) is not false then
      raise exception 'paused Cloudflare continued positive offer';
  end if;
  if smartcampus_private.assistant_check_personal_launch(
    '77777777-7777-4777-8777-777777777771','cloudflare','@cf/zai-org/glm-4.7-flash',
    'test-notice',repeat('b',64),'dpl_testnative2026',repeat('a',40),repeat('p',20),1,1,
    extract(epoch from clock_timestamp()+interval '25 minutes')::bigint) is not false then
      raise exception 'isolated Cloudflare pause missed active body fence';
  end if;
end $test$;
reset role;
do $test$ begin
  if not smartcampus_personal.lane_open('groq') then raise exception 'Cloudflare pause affected Groq'; end if;
  begin
    perform smartcampus_personal.set_lane_pause('axforge',false);
    raise exception 'pause owner promoted an unreviewed provider';
  exception when raise_exception then
    if sqlerrm is distinct from 'personal lane not reviewed' then raise; end if;
  end;
end $test$;
select smartcampus_personal.set_lane_pause('cloudflare',false);

set local role smartcampus_workspace_api;
do $test$ begin
  if smartcampus_private.assistant_settle_external('77777777-7777-4777-8777-777777777771','cloudflare',
       'succeeded',21000,80,null,100) is distinct from 'succeeded' then raise exception 'CF native terminal settlement'; end if;
end $test$;
reset role;
do $test$ begin
  if (select state from smartcampus_personal.attempt
      where origin='assistant' and operation_id='77777777-7777-4777-8777-777777777771')<>'terminal'
    then raise exception 'CF canonical terminal never followed provider'; end if;
  if (select daily_used from smartcampus_personal.status('22222222-2222-4222-8222-222222222222'))<>4 then
    raise exception 'CF settlement refunded or double charged';
  end if;
end $test$;
