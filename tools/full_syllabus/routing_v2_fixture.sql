-- All IDs, accounts, quotas, and content in this fixture are disposable.
-- No outgoing request is involved.
update smartcampus_private.assistant_config set rollout='allowlist';
update smartcampus_private.assistant_provider_policy set
  synthetic_only=true, requests_minute=20, requests_day=40, input_tokens_minute=20000000,
  units_day=case when provider='cloudflare' then 9000 else 2000000 end,
  operator=case when provider='cloudflare' then 'Cloudflare' else 'decart/fp4' end;

update public.documents set source_sha256=repeat('c',64)
where id='55555555-5555-4555-8555-555555555552';
insert into smartcampus_private.assistant_allowlist(owner_key,expires_at,synthetic)
values ('22222222-2222-4222-8222-222222222222',clock_timestamp()+interval '1 hour',true);
insert into smartcampus_private.assistant_synthetic_documents
(owner_key,document_id,expires_at,source_sha256)
values ('22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555552',
        clock_timestamp()+interval '1 hour',repeat('c',64));

insert into smartcampus_private.workspace_requests (owner_key,operation_id,fingerprint,result)
select '22222222-2222-4222-8222-222222222222', ('77777777-7777-4777-8777-77777777777'||n)::uuid,
       repeat('a',64), '{}'::jsonb from generate_series(1,4) n;
insert into smartcampus_private.assistant_operations (id,owner_key,operation_key,thread_id,document_id,
   request_fingerprint,source_fingerprint,notice_version,consent_epoch,routing_policy_version,routing_fallback_permitted)
select ('77777777-7777-4777-8777-77777777777'||n)::uuid,owner_key,('77777777-7777-4777-8777-77777777777'||n)::uuid,
       '55555555-5555-4555-8555-555555555553','55555555-5555-4555-8555-555555555552',
       repeat('a',64),repeat('b',64),notice_version,accepted_at,2,n<>2
from smartcampus_private.assistant_consents cross join generate_series(1,4) n
where owner_key='22222222-2222-4222-8222-222222222222' and notice_version='test-notice';

select set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',true);
select set_config('request.jwt.claims',jsonb_build_object('sub','22222222-2222-4222-8222-222222222222',
  'session_id','55555555-5555-4555-8555-555555555555','role','authenticated','aud','authenticated','iss','https://staging.supabase.co/auth/v1',
  'is_anonymous',false,'exp',extract(epoch from now())::bigint+300,'amr','[{"method":"oauth"}]'::jsonb)::text,true);

do $fixture$
begin
 if has_function_privilege('smartcampus_workspace_api',
    'smartcampus_private.assistant_v2_next_attempt(uuid,text,smallint,boolean)','EXECUTE')
    or has_column_privilege('smartcampus_workspace_api','smartcampus_private.assistant_operations',
       'routing_policy_version','UPDATE')
 then raise exception 'v2 moved trust boundary'; end if;
 if exists(select from smartcampus_private.assistant_operations
    where id::text not like '77777777-%' and routing_policy_version<>1)
 then raise exception 'legacy rows changed'; end if;
end
$fixture$;

set local role smartcampus_workspace_api;
do $fixture$
declare
  op constant uuid:='77777777-7777-4777-8777-777777777771';
  pref constant text:=repeat('b',64);
  cf constant text:='@cf/zai-org/glm-4.7-flash';
  router constant text:='z-ai/glm-5.3:free';
  item text;
begin
  item:=smartcampus_private.assistant_reserve_external(op,'cloudflare',cf,'test-notice',pref,21000,2000);
  if item is distinct from 'ok' then raise exception 'v2 first hold: %',item; end if;
  if smartcampus_private.assistant_reserve_external(op,'openrouter',router,'test-notice',pref,21000,2000)
     is distinct from 'operation_conflict' then raise exception 'another hold while first outstanding'; end if;
  if smartcampus_private.assistant_mark_external_dispatch(op,'cloudflare','test-notice',pref)
     is distinct from 'ok' then raise exception 'v2 first mark'; end if;
  if smartcampus_private.assistant_mark_external_dispatch(op,'cloudflare','test-notice',pref)
     is distinct from 'already_marked' then raise exception 'v2 duplicate mark'; end if;
  if smartcampus_private.assistant_settle_external(op,'cloudflare','rejected',null,null,'rate_limit',120)
     is distinct from 'rejected' then raise exception 'v2 exact rejection'; end if;
  if smartcampus_private.assistant_reserve_external(op,'openrouter',router,'test-notice',pref,21000,2000)
     is distinct from 'ok' then raise exception 'v2 next hold'; end if;
  if smartcampus_private.assistant_mark_external_dispatch(op,'openrouter','test-notice',pref)
     is distinct from 'ok' then raise exception 'v2 second mark'; end if;
  if smartcampus_private.assistant_settle_external(op,'openrouter','rejected',null,null,'rate_limit',120)
     is distinct from 'rejected' then raise exception 'v2 second rejection'; end if;
  if smartcampus_private.assistant_reserve_external(op,'cloudflare',cf,'test-notice',pref,21000,2000)
     is distinct from 'operation_conflict' then raise exception 'v2 duplicate or third attempt'; end if;
end
$fixture$;

do $fixture$
declare
  op constant uuid:='77777777-7777-4777-8777-777777777772';
  other constant uuid:='77777777-7777-4777-8777-777777777773';
  pref constant text:=repeat('b',64);
  cf constant text:='@cf/zai-org/glm-4.7-flash';
  router constant text:='z-ai/glm-5.3:free';
begin
  if smartcampus_private.assistant_reserve_external(op,'cloudflare',cf,'test-notice',pref,21000,2000)
     is distinct from 'ok' or smartcampus_private.assistant_mark_external_dispatch(op,'cloudflare','test-notice',pref)
     is distinct from 'ok' or smartcampus_private.assistant_settle_external(op,'cloudflare','rejected',null,null,'rate_limit',120)
     is distinct from 'rejected' then raise exception 'setup no-fallback'; end if;
  if smartcampus_private.assistant_reserve_external(op,'openrouter',router,'test-notice',pref,21000,2000)
     is distinct from 'operation_conflict' then raise exception 'persistent no-fallback not honored'; end if;

  if smartcampus_private.assistant_reserve_external(other,'cloudflare',cf,'test-notice',pref,21000,2000)
     is distinct from 'ok' or smartcampus_private.assistant_mark_external_dispatch(other,'cloudflare','test-notice',pref)
     is distinct from 'ok' or smartcampus_private.assistant_settle_external(other,'cloudflare','rejected',null,null,'auth',120)
     is distinct from 'rejected' then raise exception 'setup blocked reason'; end if;
  if smartcampus_private.assistant_reserve_external(other,'openrouter',router,'test-notice',pref,21000,2000)
     is distinct from 'operation_conflict' then raise exception 'auth is not a fallback certificate'; end if;
end
$fixture$;
reset role;

update smartcampus_private.assistant_synthetic_documents set source_sha256=repeat('d',64)
where document_id='55555555-5555-4555-8555-555555555552';
set local role smartcampus_workspace_api;
do $fixture$
begin
  if smartcampus_private.assistant_reserve_external('77777777-7777-4777-8777-777777777774','cloudflare',
    '@cf/zai-org/glm-4.7-flash','test-notice',repeat('b',64),21000,2000)
    is distinct from 'skipped_policy' then raise exception 'exact synthetic source guard'; end if;
end
$fixture$;
reset role;

do $fixture$
begin
 if (select array_agg(provider order by attempt_no) from smartcampus_private.assistant_attempts
     where operation_id='77777777-7777-4777-8777-777777777771' and dispatch_marked_at is not null)
     is distinct from array['cloudflare','openrouter']
   or (select array_agg(attempt_no order by attempt_no) from smartcampus_private.assistant_attempts
       where operation_id='77777777-7777-4777-8777-777777777771') is distinct from array[1,2]::smallint[]
   or exists(select from smartcampus_private.assistant_attempts where operation_id='77777777-7777-4777-8777-777777777774')
   or (select count(*) from smartcampus_private.assistant_operations where id::text like '77777777-%'
       and routing_policy_version=2 and first_sent_at is not null)<>3
   or exists(select from public.ai_usage_ledger)
 then raise exception 'incorrect v2 sequence, personal claim or legacy change'; end if;
end
$fixture$;

-- An old Preview could have an authorized hold before changing a recipient.
-- Neither that hold nor a new v1 reservation may dispatch the v2-only policy.
update smartcampus_private.assistant_synthetic_documents set source_sha256=repeat('c',64)
where document_id='55555555-5555-4555-8555-555555555552';
insert into smartcampus_private.workspace_requests (owner_key,operation_id,fingerprint,result)
select '22222222-2222-4222-8222-222222222222', ('77777777-7777-4777-8777-77777777777'||n)::uuid,
       repeat('a',64), '{}'::jsonb from generate_series(5,6) n;
insert into smartcampus_private.assistant_operations (id,owner_key,operation_key,thread_id,document_id,
   request_fingerprint,source_fingerprint,notice_version,consent_epoch)
select ('77777777-7777-4777-8777-77777777777'||n)::uuid,owner_key,('77777777-7777-4777-8777-77777777777'||n)::uuid,
       '55555555-5555-4555-8555-555555555553','55555555-5555-4555-8555-555555555552',
       repeat('a',64),repeat('b',64),notice_version,accepted_at
from smartcampus_private.assistant_consents cross join generate_series(5,6) n
where owner_key='22222222-2222-4222-8222-222222222222' and notice_version='test-notice';
set local role smartcampus_workspace_api;
do $fixture$
begin
  if smartcampus_private.assistant_reserve_external('77777777-7777-4777-8777-777777777775','cloudflare',
    '@cf/zai-org/glm-4.7-flash','test-notice',repeat('b',64),21000,2000)
    is distinct from 'ok' then raise exception 'legacy hold setup'; end if;
end
$fixture$;
reset role;
update smartcampus_private.assistant_provider_policy
set recipient_id='cloudflare.glm47.flash.v2qa' where provider='cloudflare';
set local role smartcampus_workspace_api;
do $fixture$
begin
  if smartcampus_private.assistant_reserve_external('77777777-7777-4777-8777-777777777776','cloudflare',
    '@cf/zai-org/glm-4.7-flash','test-notice',repeat('b',64),21000,2000)
    is distinct from 'route_unverified' then raise exception 'v1 reserved the sealed recipient'; end if;
  if smartcampus_private.assistant_mark_external_dispatch('77777777-7777-4777-8777-777777777775','cloudflare',
    'test-notice',repeat('b',64)) is distinct from 'route_unverified'
    then raise exception 'v1 marked after sealed recipient switch'; end if;
end
$fixture$;
reset role;
