update smartcampus_private.assistant_config set rollout='allowlist';
update public.documents set source_sha256=repeat('c',64)
where id='55555555-5555-4555-8555-555555555552';
insert into smartcampus_private.assistant_allowlist(owner_key,expires_at,synthetic)
values ('22222222-2222-4222-8222-222222222222',clock_timestamp()+interval '1 hour',true);
insert into smartcampus_private.assistant_synthetic_documents(owner_key,document_id,expires_at,source_sha256)
values ('22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555552',
        clock_timestamp()+interval '1 hour',repeat('c',64));
insert into smartcampus_private.assistant_release_approvals values
 ('dpl_TestGeminiNative','issue',5,false,'fixture.issue.approval'),
 ('dpl_TestGeminiNative','revoke',3,false,'fixture.revoke.approval');

insert into smartcampus_private.assistant_provider_policy
(provider,model,operator,recipient_id,approved,synthetic_only,verified_free,privacy_verified,account_verified,
 valid_until,quota_scope,max_input_tokens,context_tokens,max_output_tokens,requests_minute,requests_day,input_tokens_minute,units_day)
values ('gemini','gemini-3.1-flash-lite','Google','gemini.flash-lite.v1qa',true,true,true,true,true,
  now()+interval '4 seconds','gemini-native-test',40000,100000,2000,13,450,225000,null);
insert into smartcampus_private.assistant_consents(owner_key,notice_version,recipients)
 values('22222222-2222-4222-8222-222222222222','gemini-synthetic-test',array['gemini.flash-lite.v1qa']);
insert into smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result)
 select '22222222-2222-4222-8222-222222222222',('88888888-8888-4888-8888-88888888888'||i)::uuid,
 repeat('a',64),'{}'::jsonb from generate_series(1,3) i;
insert into smartcampus_private.assistant_operations (id,owner_key,operation_key,thread_id,document_id,
 request_fingerprint,source_fingerprint,notice_version,consent_epoch,routing_policy_version,routing_fallback_permitted)
 select ('88888888-8888-4888-8888-88888888888'||i)::uuid,owner_key,('88888888-8888-4888-8888-88888888888'||i)::uuid,
 '55555555-5555-4555-8555-555555555553','55555555-5555-4555-8555-555555555552',
 repeat('a',64),repeat('b',64),notice_version,accepted_at,1,false
 from smartcampus_private.assistant_consents cross join generate_series(1,3) i where notice_version='gemini-synthetic-test';

insert into sc_gemini_trial.project_policy(project_pin,owner_id,policy_digest,notice_digest,verified_at,valid_until,free_only,
 rpm,input_tpm,rpd,outside_mode,outside_rpm,outside_input_tpm,outside_rpd,outside_digest,outside_verified_at,outside_valid_until)
 values(repeat('1',64),'22222222-2222-4222-8222-222222222222',repeat('2',64),
 encode(sha256(convert_to('gemini-synthetic-test','UTF8')),'hex'),
 now()-interval '1 min',now()+interval '1 hour',true,13,225000,450,'exclusive',0,0,0,
 repeat('3',64),now()-interval '1 min',now()+interval '20 min');
insert into sc_gemini_trial.model_policy(project_pin,model,surface,policy_digest,verified_at,valid_until,free_entitlement,
 independent_quota_verified,rpm,input_tpm,rpd,context_bound,completion_cap,outside_mode,outside_rpm,outside_input_tpm,
 outside_rpd,outside_digest,outside_verified_at,outside_valid_until)
 values(repeat('1',64),'gemini-3.1-flash-lite','interactions',repeat('2',64),now()-interval '1 min',now()+interval '35 min',
 true,true,13,225000,450,100000,2000,'exclusive',0,0,0,repeat('3',64),now()-interval '1 min',now()+interval '20 min');
insert into sc_gemini_trial.fixture_consent
 select project_pin,'gemini-3.1-flash-lite',repeat('b',64),policy_digest,notice_digest,now()+interval '10 min'
 from sc_gemini_trial.project_policy;
insert into sc_gemini_trial.production_gate values(repeat('1',64),'22222222-2222-4222-8222-222222222222',
 '55555555-5555-4555-8555-555555555552',repeat('2',64),repeat('4',64),repeat('5',64),
 'dpl_TestGeminiNative',5,3,true,now()+interval '10 min');

select set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',true);
select set_config('request.jwt.claims',jsonb_build_object('sub','22222222-2222-4222-8222-222222222222',
  'session_id','55555555-5555-4555-8555-555555555555','role','authenticated','aud','authenticated',
  'iss','https://staging.supabase.co/auth/v1','is_anonymous',false,'exp',extract(epoch from now())::bigint+300,
  'amr','[{"method":"oauth"}]'::jsonb)::text,true);
do $acl$
begin
 if exists(select from unnest(array['anon','authenticated','service_role','smartcampus_workspace_api']) r
    where has_table_privilege(r,'sc_gemini_trial.production_gate','SELECT,INSERT,UPDATE,DELETE')
       or has_table_privilege(r,'sc_gemini_trial.trial_delivery','SELECT,INSERT,UPDATE,DELETE')
       or has_function_privilege(r,'smartcampus_private.assistant_gemini_synthetic_mark(uuid,text,text,text,text,text,int,int,text,bigint,bigint,bigint)','EXECUTE')
          is distinct from (r='smartcampus_workspace_api'))
 then raise exception 'Unexpected Gemini runtime access'; end if;
end $acl$;

set local role smartcampus_workspace_api;
do $check$
declare op constant uuid:='88888888-8888-4888-8888-888888888881';
 next_op constant uuid:='88888888-8888-4888-8888-888888888882';
 third_op constant uuid:='88888888-8888-4888-8888-888888888883';
 deadline timestamptz;
 expiry bigint:=extract(epoch from now()+interval '10 minutes')::bigint;
begin
 if smartcampus_private.assistant_reserve_external(op,'gemini','gemini-3.1-flash-lite',
       'gemini-synthetic-test',repeat('b',64),21000,2000) is distinct from 'ok'
 then raise exception 'Gemini core reserve failed'; end if;
 deadline:=smartcampus_private.assistant_gemini_synthetic_mark(op,repeat('1',64),repeat('2',64),repeat('9',64),
    repeat('5',64),repeat('6',64),21000,2000,'dpl_TestGeminiNative',5,3,expiry);
 if deadline is not null then raise exception 'Unbound Gemini credential marked'; end if;
 deadline:=smartcampus_private.assistant_gemini_synthetic_mark(op,repeat('1',64),repeat('2',64),repeat('4',64),
    repeat('5',64),repeat('6',64),21000,2000,'dpl_TestGeminiNative',4,3,expiry);
 if deadline is not null then raise exception 'Stale issue approval marked'; end if;
 deadline:=smartcampus_private.assistant_gemini_synthetic_mark(op,repeat('1',64),repeat('2',64),repeat('4',64),
    repeat('5',64),repeat('6',64),21000,2000,'dpl_TestGeminiNative',5,3,expiry);
 if deadline is null or deadline>now()+interval '4 seconds'
    or deadline>clock_timestamp()+interval '5 seconds'
    or smartcampus_private.assistant_mark_external_dispatch(op,'gemini','gemini-synthetic-test',repeat('b',64))
      is distinct from 'ok' then raise exception 'Atomic lifecycle mark missing'; end if;
 if smartcampus_private.assistant_gemini_synthetic_mark(op,repeat('1',64),repeat('2',64),repeat('4',64),
    repeat('5',64),repeat('6',64),21000,2000,'dpl_TestGeminiNative',5,3,expiry)
    is not null then raise exception 'Gemini mark replayed'; end if;
 if not smartcampus_private.assistant_gemini_synthetic_settle(op,repeat('1',64),repeat('6',64),'known',20000,210)
    or smartcampus_private.assistant_settle_external(op,'gemini','succeeded',20000,210,null,20)
       is distinct from 'succeeded' then raise exception 'Known settlement missing'; end if;

 if smartcampus_private.assistant_reserve_external(next_op,'gemini','gemini-3.1-flash-lite',
       'gemini-synthetic-test',repeat('b',64),21000,2000) is distinct from 'ok'
    or smartcampus_private.assistant_gemini_synthetic_mark(next_op,repeat('1',64),repeat('2',64),repeat('4',64),
       repeat('5',64),repeat('6',64),21000,2000,'dpl_TestGeminiNative',5,3,expiry) is null
    or smartcampus_private.assistant_mark_external_dispatch(next_op,'gemini','gemini-synthetic-test',repeat('b',64))
       is distinct from 'ok'
    or not smartcampus_private.assistant_gemini_synthetic_settle(next_op,repeat('1',64),repeat('6',64),'unknown',null,null)
    or smartcampus_private.assistant_settle_external(next_op,'gemini','uncertain',null,null,'uncertain',20)
       is distinct from 'uncertain' then raise exception 'Unknown settlement missing'; end if;
 if smartcampus_private.assistant_reserve_external(third_op,'gemini','gemini-3.1-flash-lite',
       'gemini-synthetic-test',repeat('b',64),21000,2000) is distinct from 'ok'
    or smartcampus_private.assistant_gemini_synthetic_mark(third_op,repeat('1',64),repeat('2',64),repeat('4',64),
       repeat('5',64),repeat('6',64),21000,2000,'dpl_TestGeminiNative',5,3,expiry) is not null
 then raise exception 'Unknown spend did not freeze next operation'; end if;
end $check$;
reset role;
do $retained$
begin
 if (select count(*) from sc_gemini_trial.egress_mark)<>2
    or (select count(*) from sc_gemini_trial.trial_delivery where phase='unknown')<>1
    or (select count(*) from smartcampus_private.assistant_attempts
           where provider='gemini' and dispatch_marked_at is not null)<>2
 then raise exception 'Marks or unknown charge not durable'; end if;
end $retained$;
