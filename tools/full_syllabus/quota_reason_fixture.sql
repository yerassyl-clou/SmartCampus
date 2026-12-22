-- Runs after the barrier fixture on the same disposable database. Only the
-- owner seed touches synthetic ledger rows; every checked denial is no-write.
insert into smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result)
 values ('22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555558',repeat('a',64),'{}');
insert into smartcampus_private.assistant_operations(id,owner_key,operation_key,thread_id,document_id,
                                                     request_fingerprint,source_fingerprint,notice_version,consent_epoch)
 select '55555555-5555-4555-8555-555555555558',owner_key,'55555555-5555-4555-8555-555555555558',
 '55555555-5555-4555-8555-555555555553','55555555-5555-4555-8555-555555555552',repeat('a',64),repeat('b',64),
 notice_version,accepted_at from smartcampus_private.assistant_consents;
select smartcampus_private.assistant_increment_quota('cloudflare','test','requests_minute',
 date_trunc('minute',clock_timestamp(),'UTC'),date_trunc('minute',clock_timestamp(),'UTC')+interval '1 minute',1,1);
select smartcampus_private.assistant_increment_quota('cloudflare','test','requests',lo,hi,1,1)
 from smartcampus_private.assistant_quota_frame('cloudflare',clock_timestamp());
create temp table quota_reason_before on commit drop as table smartcampus_private.assistant_usage_daily;
update smartcampus_private.assistant_provider_policy set units_day=10 where provider='cloudflare';
select set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',true);
select set_config('request.jwt.claims',jsonb_build_object('sub','22222222-2222-4222-8222-222222222222',
  'session_id','55555555-5555-4555-8555-555555555555','role','authenticated','aud','authenticated','iss','https://staging.supabase.co/auth/v1',
  'is_anonymous',false,'exp',extract(epoch from now())::bigint+300,'amr','[{"method":"oauth"}]'::jsonb)::text,true);
set local role smartcampus_workspace_api;
do $reasons$
declare code text;
begin
  if smartcampus_private.assistant_reserve_external('55555555-5555-4555-8555-555555555558',
     'cloudflare','@cf/zai-org/glm-4.7-flash','test-notice',repeat('b',64),12000,2000)
     is distinct from 'skipped_limit' then raise exception 'Old app contract changed'; end if;
  with quota_reasons as materialized (
    select set_config('smartcampus.assistant_quota_result_version','2',true) as version
  )
  select smartcampus_private.assistant_reserve_external('55555555-5555-4555-8555-555555555558',
     'cloudflare','@cf/zai-org/glm-4.7-flash','test-notice',repeat('b',64),12000,2000)
  into code from quota_reasons where version='2';
  if code is distinct from 'skipped_daily_limit' then raise exception 'Expected exact daily neurons reason, got %',code; end if;
end $reasons$;
reset role;
update smartcampus_private.assistant_provider_policy set units_day=9000,requests_minute=1
 where provider='cloudflare';
set local role smartcampus_workspace_api;
do $reasons$
begin
  if smartcampus_private.assistant_reserve_external('55555555-5555-4555-8555-555555555558',
     'cloudflare','@cf/zai-org/glm-4.7-flash','test-notice',repeat('b',64),12000,2000)
     is distinct from 'skipped_minute_limit' then raise exception 'Expected exact minute request reason'; end if;
end $reasons$;
reset role;
update smartcampus_private.assistant_provider_policy set requests_minute=null,input_tokens_minute=1000
 where provider='cloudflare';
set local role smartcampus_workspace_api;
do $reasons$
begin
  if smartcampus_private.assistant_reserve_external('55555555-5555-4555-8555-555555555558',
     'cloudflare','@cf/zai-org/glm-4.7-flash','test-notice',repeat('b',64),12000,2000)
     is distinct from 'skipped_minute_limit' then raise exception 'Expected exact minute input reason'; end if;
end $reasons$;
reset role;
update smartcampus_private.assistant_provider_policy set input_tokens_minute=null,requests_day=1
 where provider='cloudflare';
set local role smartcampus_workspace_api;
do $reasons$
begin
  if smartcampus_private.assistant_reserve_external('55555555-5555-4555-8555-555555555558',
     'cloudflare','@cf/zai-org/glm-4.7-flash','test-notice',repeat('b',64),12000,2000)
     is distinct from 'skipped_daily_limit' then raise exception 'Expected exact daily request reason'; end if;
  if smartcampus_private.assistant_reserve_external('55555555-5555-4555-8555-555555555558',
     'cloudflare','@cf/zai-org/glm-4.7-flash','test-notice',repeat('b',64),24001,2000)
     is distinct from 'skipped_context_limit' then raise exception 'Context cannot be labeled daily'; end if;
end $reasons$;
reset role;
do $reasons$
begin
  if exists((table quota_reason_before except table smartcampus_private.assistant_usage_daily)
         union (table smartcampus_private.assistant_usage_daily except table quota_reason_before))
    or exists(select from smartcampus_private.assistant_attempts where operation_id='55555555-5555-4555-8555-555555555558')
    or exists(select from smartcampus_private.assistant_operations where id='55555555-5555-4555-8555-555555555558'
      and (state<>'pending' or first_sent_at is not null))
  then raise exception 'Denied requests changed ledger, attempts or personal usage'; end if;
end $reasons$;
