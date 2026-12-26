insert into auth.sessions(id,user_id) values ('55555555-5555-4555-8555-555555555555','22222222-2222-4222-8222-222222222222');
update public.auth_profiles set verified_consent=true,consent_version='privacy-v2',consent_accepted_at=now()
  where owner_key='22222222-2222-4222-8222-222222222222';
insert into public.courses(id,owner_key,title) values ('55555555-5555-4555-8555-555555555551','22222222-2222-4222-8222-222222222222','Synthetic');
insert into public.documents(id,owner_key,course_id,title,ingestion_status)
  values ('55555555-5555-4555-8555-555555555552','22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555551','Synthetic PDF','ready');
insert into public.threads(id,owner_key,course_id,title)
  values ('55555555-5555-4555-8555-555555555553','22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555551','Synthetic topic');
insert into smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result)
  values ('22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555554',repeat('a',64),'{}');
insert into smartcampus_private.assistant_operations(id,owner_key,operation_key,thread_id,document_id,request_fingerprint,source_fingerprint,notice_version)
  values ('55555555-5555-4555-8555-555555555554','22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555554','55555555-5555-4555-8555-555555555553','55555555-5555-4555-8555-555555555552',repeat('a',64),repeat('b',64),'test-notice');
insert into smartcampus_private.assistant_consents(owner_key,notice_version,recipients)
  values('22222222-2222-4222-8222-222222222222','test-notice',array['or-fixture','cf-fixture']);
update smartcampus_private.assistant_operations o set consent_epoch=c.accepted_at
from smartcampus_private.assistant_consents c where c.owner_key=o.owner_key and c.notice_version=o.notice_version;
insert into smartcampus_private.assistant_provider_policy
 (provider,model,operator,recipient_id,approved,synthetic_only,verified_free,privacy_verified,account_verified,
 valid_until,quota_scope,max_input_tokens,context_tokens,max_output_tokens,requests_minute,requests_day,input_tokens_minute,units_day)
 values
 ('openrouter','z-ai/glm-5.3:free','Synthetic','or-fixture',true,false,true,true,true,now()+interval '1 hour','test',24000,28000,2000,1,1,80000,150000),
 ('cloudflare','@cf/zai-org/glm-4.7-flash','Synthetic','cf-fixture',true,false,true,true,true,now()+interval '1 hour','test',24000,28000,2000,null,null,null,9000);
select set_config('request.jwt.claims',jsonb_build_object('sub','22222222-2222-4222-8222-222222222222',
  'session_id','55555555-5555-4555-8555-555555555555','role','authenticated','aud','authenticated','iss','https://staging.supabase.co/auth/v1',
  'is_anonymous',false,'exp',extract(epoch from now())::bigint+300,'amr','[{"method":"oauth"}]'::jsonb)::text,true);
set local role smartcampus_workspace_api;
do $fixture$
begin
 if smartcampus_private.assistant_reserve_external('55555555-5555-4555-8555-555555555554','openrouter',
   'z-ai/glm-5.3:free','test-notice',repeat('b',64),21000,2000)<>'assistant_disabled' then raise exception 'off not enforced'; end if;
end $fixture$;
reset role;
update smartcampus_private.assistant_config set rollout='all';
set local role smartcampus_workspace_api;
do $fixture$
declare
  op constant uuid:='55555555-5555-4555-8555-555555555554';
  result text;
begin
 result:=smartcampus_private.assistant_reserve_external(op,'openrouter','z-ai/glm-5.3:free','test-notice',repeat('b',64),21000,2000);
 if result<>'ok' then raise exception 'first reserve: %',result; end if;
 result:=smartcampus_private.assistant_reserve_external(op,'cloudflare','@cf/zai-org/glm-4.7-flash','test-notice',repeat('b',64),21000,2000);
 if result<>'operation_conflict' then raise exception 'no parallel reserve: %',result; end if;
 if (select first_sent_at is not null from smartcampus_private.assistant_operations where id=op)
    then raise exception 'hold charged personal early'; end if;
 result:=smartcampus_private.assistant_settle_external(op,'openrouter','rejected',null,null,'rate_limit',70);
 if result<>'operation_conflict' then raise exception 'unmarked settlement: %',result; end if;
 result:=smartcampus_private.assistant_mark_external_dispatch(op,'openrouter','test-notice',repeat('b',64));
 if result<>'ok' then raise exception 'mark once: %',result; end if;
 result:=smartcampus_private.assistant_mark_external_dispatch(op,'openrouter','test-notice',repeat('b',64));
 if result<>'already_marked' then raise exception 'mark replay: %',result; end if;
 result:=smartcampus_private.assistant_abandon_external(op,'openrouter');
 if result<>'already_marked' then raise exception 'marked refund: %',result; end if;
 result:=smartcampus_private.assistant_settle_external(op,'openrouter','rejected',null,null,'rate_limit',70);
 if result<>'rejected' then raise exception 'confirmed rejection: %',result; end if;
 result:=smartcampus_private.assistant_reserve_external(op,'cloudflare','@cf/zai-org/glm-4.7-flash','test-notice',repeat('b',64),21000,2000);
 if result<>'ok' then raise exception 'ordered fallback reserve: %',result; end if;
 result:=smartcampus_private.assistant_mark_external_dispatch(op,'cloudflare','test-notice',repeat('b',64));
 if result<>'ok' then raise exception 'fallback mark: %',result; end if;
 result:=smartcampus_private.assistant_settle_external(op,'cloudflare','succeeded',20500,80,null,11);
 if result<>'succeeded' then raise exception 'confirmed settlement: %',result; end if;
 result:=smartcampus_private.assistant_settle_external(op,'cloudflare','succeeded',20500,80,null,11);
 if result<>'succeeded' then raise exception 'idempotent settlement: %',result; end if;
end $fixture$;
reset role;
do $fixture$
begin
 if (select count(*) from smartcampus_private.assistant_operations where first_sent_at is not null)<>1 then raise exception 'personal usage charged twice'; end if;
 if (select count(*) from smartcampus_private.assistant_attempts)<>2 then raise exception 'wrong number of attempts'; end if;
 if (select reserved_units from smartcampus_private.assistant_usage_daily where provider='cloudflare' and resource='neurons')<>189 then raise exception 'neuron reserve'; end if;
 if (select actual_units from smartcampus_private.assistant_usage_daily where provider='cloudflare' and resource='neurons')<>116 then raise exception 'neuron settle or duplicate'; end if;
 if exists(select from public.ai_usage_ledger) then raise exception 'legacy ledger modified'; end if;
end $fixture$;

insert into smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result)
 values ('22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555556',repeat('a',64),'{}');
insert into smartcampus_private.assistant_operations(id,owner_key,operation_key,thread_id,document_id,request_fingerprint,source_fingerprint,notice_version)
 values ('55555555-5555-4555-8555-555555555556','22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555556',
 '55555555-5555-4555-8555-555555555553','55555555-5555-4555-8555-555555555552',repeat('a',64),repeat('b',64),'test-notice');
update smartcampus_private.assistant_operations o set consent_epoch=c.accepted_at
from smartcampus_private.assistant_consents c where c.owner_key=o.owner_key and c.notice_version=o.notice_version;
set local role smartcampus_workspace_api;
do $fixture$
declare op constant uuid:='55555555-5555-4555-8555-555555555556'; result text;
begin
 result:=smartcampus_private.assistant_reserve_external(op,'cloudflare','@cf/zai-org/glm-4.7-flash','test-notice',repeat('b',64),21000,2000);
 if result<>'ok' then raise exception 'no-send reserve: %',result; end if;
 result:=smartcampus_private.assistant_abandon_external(op,'cloudflare');
 if result<>'abandoned' then raise exception 'no-send refund: %',result; end if;
 result:=smartcampus_private.assistant_abandon_external(op,'cloudflare');
 if result<>'abandoned' then raise exception 'no-send replay: %',result; end if;
 result:=smartcampus_private.assistant_mark_external_dispatch(op,'cloudflare','test-notice',repeat('b',64));
 if result<>'operation_conflict' then raise exception 'abandoned mark denied: %',result; end if;
end $fixture$;
reset role;
do $fixture$
begin
 if (select count(*) from smartcampus_private.assistant_operations where first_sent_at is not null)<>1 then raise exception 'abandon charged personal'; end if;
 if (select reserved_units from smartcampus_private.assistant_usage_daily where provider='cloudflare' and resource='neurons')<>189 then raise exception 'no-send wrong provider refund'; end if;
 if (select actual_units from smartcampus_private.assistant_usage_daily where provider='cloudflare' and resource='neurons')<>116 then raise exception 'no-send wrong actual'; end if;
 if (select reserved_units from smartcampus_private.assistant_usage_daily where provider='cloudflare' and resource='requests')<>1
 or (select actual_units from smartcampus_private.assistant_usage_daily where provider='cloudflare' and resource='requests')<>1 then raise exception 'no-send wrong request refund'; end if;
end $fixture$;
insert into smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result)
 values ('22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555557',repeat('a',64),'{}');
insert into smartcampus_private.assistant_operations(id,owner_key,operation_key,thread_id,document_id,request_fingerprint,source_fingerprint,notice_version,consent_epoch)
 select '55555555-5555-4555-8555-555555555557','22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555557',
 '55555555-5555-4555-8555-555555555553','55555555-5555-4555-8555-555555555552',repeat('a',64),repeat('b',64),'test-notice',accepted_at
 from smartcampus_private.assistant_consents;
set local role smartcampus_workspace_api;
do $fixture$
begin
 if smartcampus_private.assistant_reserve_external('55555555-5555-4555-8555-555555555557',
  'cloudflare','@cf/zai-org/glm-4.7-flash','test-notice',repeat('b',64),21000,2000)<>'ok' then raise exception 'epoch setup'; end if;
end $fixture$;
reset role;
update smartcampus_private.assistant_consents set revoked_at=greatest(clock_timestamp(),accepted_at);
update smartcampus_private.assistant_consents set accepted_at=greatest(clock_timestamp(),accepted_at+interval '1 microsecond'),revoked_at=null;
set local role smartcampus_workspace_api;
do $fixture$
begin
 if smartcampus_private.assistant_mark_external_dispatch('55555555-5555-4555-8555-555555555557',
   'cloudflare','test-notice',repeat('b',64))<>'assistant_consent_required' then raise exception 'epoch change must block dispatch'; end if;
end $fixture$;
reset role;
update smartcampus_private.assistant_operations set lease_until=clock_timestamp()-interval '1 second'
 where id='55555555-5555-4555-8555-555555555557';
set local role smartcampus_workspace_api;
do $fixture$
begin
 if smartcampus_private.assistant_sweep()<>1 then raise exception 'sweep did not close expired unmarked hold'; end if;
 if smartcampus_private.assistant_sweep()<>0 then raise exception 'sweep not idempotent'; end if;
end $fixture$;
reset role;
do $fixture$
begin
 if (select status from smartcampus_private.assistant_attempts where operation_id='55555555-5555-4555-8555-555555555557')<>'rejected'
 or (select reserved_units from smartcampus_private.assistant_usage_daily where provider='cloudflare' and resource='neurons')<>189
 then raise exception 'expired unmarked hold not refunded'; end if;
 if has_function_privilege('smartcampus_workspace_api','smartcampus_private.assistant_reverse_unmarked_hold(uuid,text)','EXECUTE')
 or has_function_privilege('smartcampus_workspace_api','smartcampus_private.assistant_reserve_external_held(uuid,text,text,text,text,integer,integer)','EXECUTE')
 then raise exception 'unsafe internal quota ACL'; end if;
end $fixture$;
