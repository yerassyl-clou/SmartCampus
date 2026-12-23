
reset role;
update smartcampus_private.assistant_config set rollout='allowlist';
update public.documents set source_sha256=repeat('c',64),source_format='pdf',page_count=26,source_bytes=200,is_syllabus=true
where id='55555555-5555-4555-8555-555555555552';
insert into public.documents(id,owner_key,course_id,title,ingestion_status,source_sha256,source_format,source_bytes,is_syllabus)
values('55555555-5555-4555-8555-555555555562','22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555551','Synthetic DOCX','ready',repeat('f',64),'docx',200,true);
insert into public.document_chunks (owner_key,document_id,chunk_index,locator,excerpt)
select '22222222-2222-4222-8222-222222222222',doc::uuid,n,loc||n,'Frozen local synthetic '||loc||n
from (values ('55555555-5555-4555-8555-555555555552','page:',26),('55555555-5555-4555-8555-555555555562','paragraph:',222)) p(doc,loc,total)
cross join lateral generate_series(0,total-1) n;
insert into smartcampus_private.document_text_manifests(owner_key,document_id,chunk_count,text_sha256)
select owner_key,document_id,count(*)::int,
       encode(sha256(convert_to(string_agg(excerpt,E'\n' order by chunk_index),'UTF8')),'hex')
from public.document_chunks where document_id in ('55555555-5555-4555-8555-555555555552','55555555-5555-4555-8555-555555555562') group by owner_key,document_id;
-- Neither stub claims generic/native extraction proof.
update smartcampus_private.assistant_synthetic_documents set source_sha256=repeat('c',64)
where document_id='55555555-5555-4555-8555-555555555552';
insert into smartcampus_private.assistant_synthetic_documents(owner_key,document_id,expires_at,source_sha256)
values('22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555562',clock_timestamp()+interval '1 hour',repeat('f',64));
insert into smartcampus_private.assistant_provider_policy
  (provider,model,operator,recipient_id,approved,synthetic_only,verified_free,privacy_verified,account_verified,
  valid_until,quota_scope,max_input_tokens,context_tokens,max_output_tokens)
values ('axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa',true,true,true,true,true,
        clock_timestamp()+interval '1 hour','optional-v2-a',70000,100000,1000),
       ('zai','glm-4.7-flash','Z.AI','zai.glm47.flash.v2qa',true,true,true,true,true,
        clock_timestamp()+interval '1 hour','optional-v2-z',70000,100000,1000),
       ('gemini','gemini-3.1-flash-lite','google','gemini.flash-lite.v2qa',true,true,true,true,true,
        clock_timestamp()+interval '1 hour','optional-v2-g',70000,100000,1000);
update smartcampus_private.assistant_provider_policy set
  recipient_id='openrouter.glm53.decart.v2qa',quota_scope='optional-v2-o',operator='decart/fp4',
  synthetic_only=true,max_input_tokens=70000,context_tokens=100000,requests_minute=20,requests_day=40,input_tokens_minute=80000
where provider='openrouter';
insert into smartcampus_private.assistant_consents(owner_key,notice_version,recipients)
select '22222222-2222-4222-8222-222222222222',n,array[r] from (values ('opt-ax','axforge.qwen38.27b.v2qa'),
  ('opt-zai','zai.glm47.flash.v2qa'),('opt-gem','gemini.flash-lite.v2qa'),
  ('opt-or','openrouter.glm53.decart.v2qa'),('opt-bad','other')) v(n,r);
insert into smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result)
select '22222222-2222-4222-8222-222222222222',concat('867b933c-ab87-41d4-8037-df97e196a',lpad(n::text,3,'0'))::uuid,repeat('a',64),'{}'
from generate_series(1,13) n;
insert into smartcampus_private.assistant_operations(id,owner_key,operation_key,thread_id,document_id,
   request_fingerprint,source_fingerprint,notice_version,consent_epoch,routing_policy_version,routing_fallback_permitted,created_at)
select w.operation_id,w.owner_key,w.operation_id,'55555555-5555-4555-8555-555555555553',
       case when right(w.operation_id::text,3) in ('007','012') then '55555555-5555-4555-8555-555555555562'::uuid else '55555555-5555-4555-8555-555555555552'::uuid end,
       repeat('a',64),repeat('b',64),consent.notice_version,accepted_at,
       case when right(w.operation_id::text,3)='003' then 1 else 2 end,right(w.operation_id::text,3)='004',now()
from smartcampus_private.workspace_requests w join smartcampus_private.assistant_consents consent on consent.owner_key=w.owner_key
  and consent.notice_version=case right(w.operation_id::text,3) when '005' then 'opt-bad'
  when '007' then 'opt-zai' when '012' then 'opt-zai' when '008' then 'opt-gem' when '009' then 'opt-or' when '010' then 'opt-or' else 'opt-ax' end
where w.operation_id::text like '867b933c-%';
insert into smartcampus_private.assistant_optional_preview_review
(proof_digest,deployment,build_sha,tenant,permit_sha256,key_sha256,owner_key,document_id,original_sha,text_sha,
 source_format,chunk_count,provider,model,operator,recipient,quota_scope,max_input_tokens,max_output_tokens,context_tokens,
 reviewed_at,expires_at,window_lo,window_hi,base_tokens,cap_tokens,token_margin,base_requests,cap_requests,
 request_margin,max_rpm,max_tpm,outside_rpm,outside_tpm,rpm_margin,tpm_margin)
select repeat(digit,64),'dpl_COMMON123456',repeat('a',40),repeat('p',20),
 sha256(convert_to(repeat('e',64),'UTF8')),repeat('d',64),'22222222-2222-4222-8222-222222222222',d.id,d.source_sha256,m.text_sha256,
 d.source_format,m.chunk_count,p.provider,p.model,p.operator,p.recipient_id,p.quota_scope,
 p.max_input_tokens,p.max_output_tokens,p.context_tokens,
 date_trunc('second',clock_timestamp()) - interval '1 second',
 date_trunc('second',clock_timestamp())+case when n=7 then interval '0 second' else interval '12 minutes' end,
 date_trunc('day',clock_timestamp(),'UTC'),date_trunc('day',clock_timestamp(),'UTC')+interval '1 day',
 case when n=6 then 120000 else 1000 end,150000,1000,0,8,1,10,100000,0,0,1,1000
from (values (1,'1','axforge'),(2,'2','axforge'),(3,'3','zai'),(4,'4','gemini'),
 (5,'5','openrouter'),(6,'6','axforge'),(7,'7','axforge'),(8,'8','axforge'),(9,'9','zai')) c(n,digit,provider)
join smartcampus_private.assistant_provider_policy p using(provider)
join public.documents d on d.id=case when n in (3,9) then '55555555-5555-4555-8555-555555555562'::uuid else '55555555-5555-4555-8555-555555555552'::uuid end
join smartcampus_private.document_text_manifests m on m.document_id=d.id and m.owner_key=d.owner_key;
do $assert$ begin if not (not exists(select from unnest(array['anon','authenticated','service_role','smartcampus_workspace_api']) r where has_table_privilege(r,'smartcampus_private.assistant_optional_preview_review','SELECT'))) then raise exception 'table ACL'; end if; end $assert$;
do $assert$ begin if not (not has_column_privilege('smartcampus_workspace_api','smartcampus_private.assistant_attempts','optional_preview_mark','UPDATE')) then raise exception 'witness ACL'; end if; end $assert$;
select set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',true);
select set_config('request.jwt.claims',jsonb_build_object('sub','22222222-2222-4222-8222-222222222222',
  'session_id','55555555-5555-4555-8555-555555555555','role','authenticated','aud','authenticated','iss','https://staging.supabase.co/auth/v1',
  'is_anonymous',false,'exp',extract(epoch from now())::bigint+300,'amr','[{"method":"oauth"}]'::jsonb)::text,true);
set local role smartcampus_workspace_api;
do $$ begin
  if not row_security_active('smartcampus_private.assistant_message_metadata') then raise exception 'fixture did not enforce real history RLS'; end if;
end $$;

do $assert$ begin if not (not exists(select from smartcampus_private.assistant_optional_preview_select('dpl_COMMON123456',repeat('a',40),repeat('p',20)))) then raise exception 'no selector before explicit activation'; end if; end $assert$;
reset role;
insert into smartcampus_private.assistant_optional_preview_selection(deployment,owner_key,proof_digest,notice_version)
values ('dpl_COMMON123456','22222222-2222-4222-8222-222222222222',repeat('1',64),'opt-ax')
on conflict(deployment,owner_key) do update set proof_digest=excluded.proof_digest,notice_version=excluded.notice_version;
set local role smartcampus_workspace_api;
do $assert$ begin if not ((select row(route_state,provider,document_id,key_sha256) from smartcampus_private.assistant_optional_preview_select('dpl_COMMON123456',repeat('a',40),repeat('p',20))) is not distinct from row('active'::text,'axforge'::text,'55555555-5555-4555-8555-555555555552'::uuid,repeat('d',64))) then raise exception 'exact resolver under common deployment'; end if; end $assert$;
do $assert$ begin if not ((select row(route_state,provider,document_id) from smartcampus_private.assistant_optional_preview_select('dpl_COMMON123456',repeat('f',40),repeat('p',20))) is not distinct from row('revoked'::text,null::text,null::uuid)) then raise exception 'mismatched SHA selects revoke-only'; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a001'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('1',64),null); if got is distinct from 'route_unverified' then raise exception 'empty permit: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a001'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('1',64),repeat('f',64)); if got is distinct from 'route_unverified' then raise exception 'wrong permit: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a001'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('q',20),'optional-v2-a',repeat('1',64),repeat('e',64)); if got is distinct from 'route_unverified' then raise exception 'wrong tenant: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a001'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('f',40),repeat('p',20),'optional-v2-a',repeat('1',64),repeat('e',64)); if got is distinct from 'route_unverified' then raise exception 'wrong build: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a001'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),30000,1000,'dpl_WRONG1234',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('1',64),repeat('e',64)); if got is distinct from 'route_unverified' then raise exception 'wrong deployment: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a001'::uuid,'axforge','qwen3.8-27b','wrong','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('1',64),repeat('e',64)); if got is distinct from 'route_unverified' then raise exception 'wrong operator: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a001'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('e',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('1',64),repeat('e',64)); if got is distinct from 'assistant_notice_changed' then raise exception 'wrong source: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a003'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('1',64),repeat('e',64)); if got is distinct from 'operation_conflict' then raise exception 'v1 denied: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a004'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('1',64),repeat('e',64)); if got is distinct from 'operation_conflict' then raise exception 'fallback denied: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a005'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-bad',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('1',64),repeat('e',64)); if got is distinct from 'route_unverified' then raise exception 'foreign recipient: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a002'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('7',64),repeat('e',64)); if got is distinct from 'route_unverified' then raise exception 'expired review: %',got; end if; end $assert$;
reset role;
insert into smartcampus_private.assistant_optional_preview_selection(deployment,owner_key,proof_digest,notice_version)
values ('dpl_COMMON123456','22222222-2222-4222-8222-222222222222',repeat('6',64),'opt-ax')
on conflict(deployment,owner_key) do update set proof_digest=excluded.proof_digest,notice_version=excluded.notice_version;
set local role smartcampus_workspace_api;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a002'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('6',64),repeat('e',64)); if got is distinct from 'skipped_daily_limit' then raise exception 'strict cap and margin: %',got; end if; end $assert$;
reset role;
insert into smartcampus_private.assistant_optional_preview_selection(deployment,owner_key,proof_digest,notice_version)
values ('dpl_COMMON123456','22222222-2222-4222-8222-222222222222',repeat('1',64),'opt-ax')
on conflict(deployment,owner_key) do update set proof_digest=excluded.proof_digest,notice_version=excluded.notice_version;
set local role smartcampus_workspace_api;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a001'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('1',64),repeat('e',64)); if got is distinct from 'ok' then raise exception 'exact reserve: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a002'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('1',64),repeat('e',64)); if got is distinct from 'operation_conflict' then raise exception 'single use: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_settle('867b933c-ab87-41d4-8037-df97e196a001'::uuid,'axforge','succeeded',24000,123,null,10); if got is distinct from 'operation_conflict' then raise exception 'unmarked settlement: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_mark('867b933c-ab87-41d4-8037-df97e196a001'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('2',64),repeat('e',64)); if got is distinct from 'route_unverified' then raise exception 'hold digest mismatch: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_mark('867b933c-ab87-41d4-8037-df97e196a001'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('1',64),repeat('e',64)); if got is distinct from 'ok' then raise exception 'exact mark: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_mark('867b933c-ab87-41d4-8037-df97e196a001'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('1',64),repeat('e',64)); if got is distinct from 'already_marked' then raise exception 'duplicate marker: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_abandon('867b933c-ab87-41d4-8037-df97e196a001'::uuid,'axforge'); if got is distinct from 'already_marked' then raise exception 'no refund: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_settle('867b933c-ab87-41d4-8037-df97e196a001'::uuid,'axforge','succeeded',24000,123,null,10); if got is distinct from 'succeeded' then raise exception 'metered settle: %',got; end if; end $assert$;

update smartcampus_private.workspace_requests set result='{"assistant":true,"pending":true}'
  where owner_key='22222222-2222-4222-8222-222222222222' and operation_id='867b933c-ab87-41d4-8037-df97e196a001'::uuid;
insert into public.messages(owner_key,thread_id,role,content,locale)
  values('22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555553','user',
    'Please summarize the syllabus: course objective, grading breakdown, submission cutoff, and closing deliverable.','en');
with inserted as (
  insert into public.messages(owner_key,thread_id,role,content,locale,answer_kind,citation_count)
  values('22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555553','assistant',
         'Fictional syllabus has an exact quote. [1]','en','grounded',1) returning id
)
select set_config('smartcampus.test_optional_message_001',id::text,true) from inserted;
insert into public.message_citations(owner_key,message_id,document_id,chunk_id,ordinal,quote_start,quote_end,quote_hash)
  select owner_key,current_setting('smartcampus.test_optional_message_001')::uuid,document_id,id,1,0,10,repeat('a',64)
  from public.document_chunks where document_id='55555555-5555-4555-8555-555555555552' and chunk_index=0;
do $assert$ begin
  begin insert into smartcampus_private.assistant_message_metadata(message_id,owner_key,thread_id,document_id,provider,model,outcome)
    values(current_setting('smartcampus.test_optional_message_001')::uuid,'22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555553','55555555-5555-4555-8555-555555555552','axforge','qwen3.8-27b','grounded');
  raise exception 'direct optional metadata unexpectedly succeeded';
  exception when insufficient_privilege then null; end;
end $assert$;
do $assert$
begin
  begin
    update smartcampus_private.assistant_operations set state='succeeded',
      message_id=current_setting('smartcampus.test_optional_message_001')::uuid
      where id='867b933c-ab87-41d4-8037-df97e196a001'::uuid;
    set constraints all immediate;
    raise exception 'optional success bypassed deferred witness';
  exception when insufficient_privilege then
    if sqlerrm <> 'optional_history_requires_witness' then raise; end if;
  end;
end $assert$;
update smartcampus_private.assistant_operations set state='succeeded',message_id=current_setting('smartcampus.test_optional_message_001')::uuid where id='867b933c-ab87-41d4-8037-df97e196a001'::uuid;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_record_optional_message('867b933c-ab87-41d4-8037-df97e196a001'::uuid,current_setting('smartcampus.test_optional_message_001')::uuid,'axforge','different-model','grounded'); if got is distinct from 'operation_conflict' then raise exception 'axforge wrong model witness: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_record_optional_message('867b933c-ab87-41d4-8037-df97e196a001'::uuid,current_setting('smartcampus.test_optional_message_001')::uuid,'axforge','qwen3.8-27b','grounded'); if got is distinct from 'operation_conflict' then raise exception 'axforge incorrect citation hash: %',got; end if; end $assert$;
reset role;
update public.message_citations c set quote_hash=encode(sha256(convert_to(x.locator,'UTF8')||decode('00','hex')
  ||convert_to(substring(x.excerpt from 1 for 10),'UTF8')),'hex')
  from public.document_chunks x where c.chunk_id=x.id and c.message_id=current_setting('smartcampus.test_optional_message_001')::uuid;
set local role smartcampus_workspace_api;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_record_optional_message('867b933c-ab87-41d4-8037-df97e196a001'::uuid,current_setting('smartcampus.test_optional_message_001')::uuid,'axforge','qwen3.8-27b','grounded'); if got is distinct from 'ok' then raise exception 'axforge witnessed history write: %',got; end if; end $assert$;
do $assert$ begin if not (exists(select from smartcampus_private.assistant_message_metadata a
   join public.messages m on (m.owner_key,m.thread_id,m.id)=(a.owner_key,a.thread_id,a.message_id)
   join public.message_citations c on (c.owner_key,c.message_id,c.document_id)=(a.owner_key,a.message_id,a.document_id)
   join public.document_chunks x on (x.owner_key,x.document_id,x.id)=(c.owner_key,c.document_id,c.chunk_id)
   where a.message_id=current_setting('smartcampus.test_optional_message_001')::uuid and a.provider='axforge' and a.model='qwen3.8-27b' and a.outcome='grounded'
    and m.answer_kind='grounded' and c.ordinal=1 and substring(x.excerpt from c.quote_start+1 for c.quote_end-c.quote_start)='Frozen loc')) then raise exception 'axforge standard owner history readback with citation'; end if; end $assert$;
update smartcampus_private.workspace_requests set result=jsonb_build_object('id',current_setting('smartcampus.test_optional_message_001')::uuid,'assistant',true,'outcome','grounded','provider','axforge','model','qwen3.8-27b')
  where owner_key='22222222-2222-4222-8222-222222222222' and operation_id='867b933c-ab87-41d4-8037-df97e196a001'::uuid;

reset role;
insert into smartcampus_private.assistant_optional_preview_selection(deployment,owner_key,proof_digest,notice_version)
values ('dpl_COMMON123456','22222222-2222-4222-8222-222222222222',repeat('3',64),'opt-zai')
on conflict(deployment,owner_key) do update set proof_digest=excluded.proof_digest,notice_version=excluded.notice_version;
set local role smartcampus_workspace_api;
do $assert$ begin if not ((select row(route_state,provider,document_id) from smartcampus_private.assistant_optional_preview_select('dpl_COMMON123456',repeat('a',40),repeat('p',20))) is not distinct from row('active'::text,'zai'::text,'55555555-5555-4555-8555-555555555562'::uuid)) then raise exception 'second review activating separate DOCX in same deployment'; end if; end $assert$;
reset role;
update public.document_chunks set excerpt=excerpt||' altered' where document_id='55555555-5555-4555-8555-555555555562' and chunk_index=221;
set local role smartcampus_workspace_api;
do $assert$ begin if not ((select route_state from smartcampus_private.assistant_optional_preview_select('dpl_COMMON123456',repeat('a',40),repeat('p',20)))='revoked') then raise exception 'stored DOCX suffix tamper with still matching stale manifest'; end if; end $assert$;
reset role;
update public.document_chunks set excerpt='Frozen local synthetic paragraph:221'
 where document_id='55555555-5555-4555-8555-555555555562' and chunk_index=221;
set local role smartcampus_workspace_api;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a007'::uuid,'zai','glm-4.7-flash','Z.AI','zai.glm47.flash.v2qa','opt-zai',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-z',repeat('3',64),repeat('e',64)); if got is distinct from 'ok' then raise exception 'zai exact reserve: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_mark('867b933c-ab87-41d4-8037-df97e196a007'::uuid,'zai','glm-4.7-flash','Z.AI','zai.glm47.flash.v2qa','opt-zai',repeat('b',64),'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-z',repeat('3',64),repeat('e',64)); if got is distinct from 'ok' then raise exception 'zai exact mark: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_settle('867b933c-ab87-41d4-8037-df97e196a007'::uuid,'zai','succeeded',24000,123,null,10); if got is distinct from 'succeeded' then raise exception 'ZAI successful settled response: %',got; end if; end $assert$;

update smartcampus_private.workspace_requests set result='{"assistant":true,"pending":true}'
  where owner_key='22222222-2222-4222-8222-222222222222' and operation_id='867b933c-ab87-41d4-8037-df97e196a007'::uuid;
insert into public.messages(owner_key,thread_id,role,content,locale)
  values('22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555553','user',
    'Please summarize the syllabus: course objective, grading breakdown, submission cutoff, and closing deliverable.','en');
with inserted as (
  insert into public.messages(owner_key,thread_id,role,content,locale,answer_kind,citation_count)
  values('22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555553','assistant',
         'Fictional syllabus has an exact quote. [1]','en','grounded',1) returning id
)
select set_config('smartcampus.test_optional_message_007',id::text,true) from inserted;
insert into public.message_citations(owner_key,message_id,document_id,chunk_id,ordinal,quote_start,quote_end,quote_hash)
  select owner_key,current_setting('smartcampus.test_optional_message_007')::uuid,document_id,id,1,0,10,repeat('a',64)
  from public.document_chunks where document_id='55555555-5555-4555-8555-555555555562' and chunk_index=0;
do $assert$ begin
  begin insert into smartcampus_private.assistant_message_metadata(message_id,owner_key,thread_id,document_id,provider,model,outcome)
    values(current_setting('smartcampus.test_optional_message_007')::uuid,'22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555553','55555555-5555-4555-8555-555555555562','zai','glm-4.7-flash','grounded');
  raise exception 'direct optional metadata unexpectedly succeeded';
  exception when insufficient_privilege then null; end;
end $assert$;
update smartcampus_private.assistant_operations set state='succeeded',message_id=current_setting('smartcampus.test_optional_message_007')::uuid where id='867b933c-ab87-41d4-8037-df97e196a007'::uuid;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_record_optional_message('867b933c-ab87-41d4-8037-df97e196a007'::uuid,current_setting('smartcampus.test_optional_message_007')::uuid,'zai','different-model','grounded'); if got is distinct from 'operation_conflict' then raise exception 'zai wrong model witness: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_record_optional_message('867b933c-ab87-41d4-8037-df97e196a007'::uuid,current_setting('smartcampus.test_optional_message_007')::uuid,'zai','glm-4.7-flash','grounded'); if got is distinct from 'operation_conflict' then raise exception 'zai incorrect citation hash: %',got; end if; end $assert$;
reset role;
update public.message_citations c set quote_hash=encode(sha256(convert_to(x.locator,'UTF8')||decode('00','hex')
  ||convert_to(substring(x.excerpt from 1 for 10),'UTF8')),'hex')
  from public.document_chunks x where c.chunk_id=x.id and c.message_id=current_setting('smartcampus.test_optional_message_007')::uuid;
set local role smartcampus_workspace_api;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_record_optional_message('867b933c-ab87-41d4-8037-df97e196a007'::uuid,current_setting('smartcampus.test_optional_message_007')::uuid,'zai','glm-4.7-flash','grounded'); if got is distinct from 'ok' then raise exception 'zai witnessed history write: %',got; end if; end $assert$;
do $assert$ begin if not (exists(select from smartcampus_private.assistant_message_metadata a
   join public.messages m on (m.owner_key,m.thread_id,m.id)=(a.owner_key,a.thread_id,a.message_id)
   join public.message_citations c on (c.owner_key,c.message_id,c.document_id)=(a.owner_key,a.message_id,a.document_id)
   join public.document_chunks x on (x.owner_key,x.document_id,x.id)=(c.owner_key,c.document_id,c.chunk_id)
   where a.message_id=current_setting('smartcampus.test_optional_message_007')::uuid and a.provider='zai' and a.model='glm-4.7-flash' and a.outcome='grounded'
    and m.answer_kind='grounded' and c.ordinal=1 and substring(x.excerpt from c.quote_start+1 for c.quote_end-c.quote_start)='Frozen loc')) then raise exception 'zai standard owner history readback with citation'; end if; end $assert$;
update smartcampus_private.workspace_requests set result=jsonb_build_object('id',current_setting('smartcampus.test_optional_message_007')::uuid,'assistant',true,'outcome','grounded','provider','zai','model','glm-4.7-flash')
  where owner_key='22222222-2222-4222-8222-222222222222' and operation_id='867b933c-ab87-41d4-8037-df97e196a007'::uuid;

reset role;
update smartcampus_private.assistant_optional_preview_selection set proof_digest=repeat('9',64)
  where deployment='dpl_COMMON123456' and owner_key='22222222-2222-4222-8222-222222222222';
set local role smartcampus_workspace_api;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a012'::uuid,'zai','glm-4.7-flash','Z.AI','zai.glm47.flash.v2qa','opt-zai',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-z',repeat('9',64),repeat('e',64)); if got is distinct from 'ok' then raise exception 'second independent ZAI proof: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_mark('867b933c-ab87-41d4-8037-df97e196a012'::uuid,'zai','glm-4.7-flash','Z.AI','zai.glm47.flash.v2qa','opt-zai',repeat('b',64),'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-z',repeat('9',64),repeat('e',64)); if got is distinct from 'ok' then raise exception 'second independent ZAI marker: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_settle('867b933c-ab87-41d4-8037-df97e196a012'::uuid,'zai','succeeded',30001,123,null,10); if got is distinct from 'uncertain' then raise exception 'meter overrun: %',got; end if; end $assert$;
reset role;
insert into smartcampus_private.assistant_optional_preview_selection(deployment,owner_key,proof_digest,notice_version)
values ('dpl_COMMON123456','22222222-2222-4222-8222-222222222222',repeat('4',64),'opt-gem')
on conflict(deployment,owner_key) do update set proof_digest=excluded.proof_digest,notice_version=excluded.notice_version;
set local role smartcampus_workspace_api;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a008'::uuid,'gemini','gemini-3.1-flash-lite','google','gemini.flash-lite.v2qa','opt-gem',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-g',repeat('4',64),repeat('e',64)); if got is distinct from 'ok' then raise exception 'gemini exact reserve: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_mark('867b933c-ab87-41d4-8037-df97e196a008'::uuid,'gemini','gemini-3.1-flash-lite','google','gemini.flash-lite.v2qa','opt-gem',repeat('b',64),'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-g',repeat('4',64),repeat('e',64)); if got is distinct from 'ok' then raise exception 'gemini exact mark: %',got; end if; end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_settle('867b933c-ab87-41d4-8037-df97e196a008'::uuid,'gemini','succeeded',null,null,null,10); if got is distinct from 'uncertain' then raise exception 'unknown meter: %',got; end if; end $assert$;
reset role;
insert into smartcampus_private.assistant_optional_preview_selection(deployment,owner_key,proof_digest,notice_version)
values ('dpl_COMMON123456','22222222-2222-4222-8222-222222222222',repeat('5',64),'opt-or')
on conflict(deployment,owner_key) do update set proof_digest=excluded.proof_digest,notice_version=excluded.notice_version;
set local role smartcampus_workspace_api;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a009'::uuid,'openrouter','z-ai/glm-5.3:free','decart/fp4','openrouter.glm53.decart.v2qa','opt-or',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-o',repeat('5',64),repeat('e',64)); if got is distinct from 'ok' then raise exception 'openrouter exact reserve: %',got; end if; end $assert$;
do $assert$ begin
  begin perform smartcampus_private.assistant_mark_external_dispatch('867b933c-ab87-41d4-8037-df97e196a009'::uuid,'openrouter','opt-or',repeat('b',64)); raise exception 'old mark did not enforce marker witness';
  exception when check_violation then null; end;
end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_mark('867b933c-ab87-41d4-8037-df97e196a009'::uuid,'openrouter','z-ai/glm-5.3:free','decart/fp4','openrouter.glm53.decart.v2qa','opt-or',repeat('b',64),'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-o',repeat('5',64),repeat('e',64)); if got is distinct from 'ok' then raise exception 'openrouter exact mark: %',got; end if; end $assert$;
do $assert$ begin
  begin perform smartcampus_private.assistant_settle_external('867b933c-ab87-41d4-8037-df97e196a009'::uuid,'openrouter','succeeded',24000,123,null,10); raise exception 'old settlement did not enforce witness';
  exception when check_violation then null; end;
end $assert$;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_settle('867b933c-ab87-41d4-8037-df97e196a009'::uuid,'openrouter','succeeded',24000,123,null,10); if got is distinct from 'succeeded' then raise exception 'openrouter correct settlement: %',got; end if; end $assert$;
do $assert$ begin
  begin perform smartcampus_private.assistant_reserve_external('867b933c-ab87-41d4-8037-df97e196a010'::uuid,'openrouter','z-ai/glm-5.3:free','opt-or',repeat('b',64),25000,1000); raise exception 'old reserve did not enforce witness';
  exception when check_violation then null; end;
end $assert$;
reset role;
insert into smartcampus_private.assistant_optional_preview_selection(deployment,owner_key,proof_digest,notice_version)
values ('dpl_COMMON123456','22222222-2222-4222-8222-222222222222',repeat('2',64),'opt-ax')
on conflict(deployment,owner_key) do update set proof_digest=excluded.proof_digest,notice_version=excluded.notice_version;
set local role smartcampus_workspace_api;
do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_reserve('867b933c-ab87-41d4-8037-df97e196a011'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),30000,1000,'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('2',64),repeat('e',64)); if got is distinct from 'ok' then raise exception 'unmarked fixture: %',got; end if; end $assert$;
reset role;

update smartcampus_private.assistant_optional_preview_review set revoked_at=clock_timestamp() where proof_digest=repeat('2',64);
update smartcampus_private.assistant_operations set lease_until=clock_timestamp()-interval '1 second' where id='867b933c-ab87-41d4-8037-df97e196a011'::uuid;
set local role smartcampus_workspace_api;

do $assert$ declare got text; begin got:=smartcampus_private.assistant_optional_preview_mark('867b933c-ab87-41d4-8037-df97e196a011'::uuid,'axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa','opt-ax',repeat('b',64),'dpl_COMMON123456',repeat('a',40),repeat('p',20),'optional-v2-a',repeat('2',64),repeat('e',64)); if got is distinct from 'route_unverified' then raise exception 'revoked before mark: %',got; end if; end $assert$;
select smartcampus_private.assistant_sweep();
do $assert$ begin if not ((select row(route_state,document_id,provider) from smartcampus_private.assistant_optional_preview_select('dpl_COMMON123456',repeat('a',40),repeat('p',20))) is not distinct from row('revoked'::text,null::uuid,null::text)) then raise exception 'revoked review leaves a tombstone not no-selection'; end if; end $assert$;
reset role;

do $assert$ begin if not (exists(select from smartcampus_private.assistant_attempts where operation_id='867b933c-ab87-41d4-8037-df97e196a011'::uuid and status='rejected' and dispatch_marked_at is null and optional_preview_terminal='rejected')) then raise exception 'unmarked sweep witness'; end if; end $assert$;
do $assert$ begin if not ((select count(*) from smartcampus_private.assistant_optional_preview_charge)=6) then raise exception 'budget conservatively retains all held capacity'; end if; end $assert$;
do $assert$ begin if not (exists(select from smartcampus_private.assistant_optional_preview_charge where provider='zai' and scope_blocked and charged_tokens=31000)) then raise exception 'overrun accounted and blocked'; end if; end $assert$;
do $assert$ begin if not (exists(select from smartcampus_private.assistant_optional_preview_charge where provider='gemini' and scope_blocked)) then raise exception 'unknown blocked'; end if; end $assert$;
do $assert$ begin if not (not exists(select from smartcampus_private.assistant_attempts where provider='cloudflare' and optional_preview_digest is not null)) then raise exception 'legacy Cloudflare untouched'; end if; end $assert$;
do $assert$ begin if not (not exists(select from smartcampus_private.assistant_usage_daily where quota_scope like 'optional-v2-%')) then raise exception 'old aggregate untouched'; end if; end $assert$;
do $assert$ begin if not ((select count(distinct provider) from smartcampus_private.assistant_optional_preview_review where deployment='dpl_COMMON123456')=4) then raise exception 'multiple immutable review providers coexist in same deployment'; end if; end $assert$;

-- Standard Cloudflare direct metadata remains legal under the same actual
-- API role. No optional route RPC or optional attempt is involved here.
set local role smartcampus_workspace_api;
with inserted as (
  insert into public.messages(owner_key,thread_id,role,content,locale,answer_kind,citation_count)
  values('22222222-2222-4222-8222-222222222222','55555555-5555-4555-8555-555555555553','assistant',
         'Cloudflare standard history fixture','en','insufficient',0) returning id
)
select set_config('smartcampus.test_ordinary_message',id::text,true) from inserted;
insert into smartcampus_private.assistant_message_metadata(message_id,owner_key,thread_id,document_id,provider,model,outcome)
  values(current_setting('smartcampus.test_ordinary_message')::uuid,'22222222-2222-4222-8222-222222222222',
    '55555555-5555-4555-8555-555555555553','55555555-5555-4555-8555-555555555552',
    'cloudflare','@cf/zai-org/glm-4.7-flash','missing');
do $assert$ begin
  if not exists(select from smartcampus_private.assistant_message_metadata
    where message_id=current_setting('smartcampus.test_ordinary_message')::uuid and provider='cloudflare')
    then raise exception 'ordinary history did not round-trip'; end if;
end $assert$;
reset role;
set constraints all immediate;
set constraints all deferred;
-- Deletion of a previously witnessed message must still allow old ON DELETE
-- behavior; roll back this destructive synthetic test so readback remains.
do $assert$
begin
  begin
    delete from public.messages where id=current_setting('smartcampus.test_optional_message_001')::uuid;
    set constraints all immediate;
    if exists(select from smartcampus_private.assistant_message_metadata
        where message_id=current_setting('smartcampus.test_optional_message_001')::uuid)
      or (select message_id from smartcampus_private.assistant_operations
          where id='867b933c-ab87-41d4-8037-df97e196a001'::uuid) is not null
      then raise exception 'history erase semantics changed'; end if;
    raise exception using errcode='P7777',message='rollback synthetic delete';
  exception when sqlstate 'P7777' then null;
  end;
end $assert$;
