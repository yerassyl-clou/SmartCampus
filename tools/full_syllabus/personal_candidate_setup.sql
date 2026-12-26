update smartcampus_private.assistant_config set rollout='all';
insert into smartcampus_private.assistant_release_approvals(deployment_id,purpose,sequence,capsule)
values('dpl_testnative2026','issue',1,'aw.Yg.Yw'),('dpl_testnative2026','revoke',1,'aw.Yg.Yw');
do $test$ begin
  begin
    perform smartcampus_personal.activate_first('dpl_testnative2026',repeat('a',40),repeat('p',20),1,1,
      clock_timestamp()+interval '20 minutes',true,true);
    raise exception 'cutover failed to drain';
  exception when raise_exception then
    if sqlerrm<>'personal meter backfill requires drained dispatch writers' then raise; end if;
  end;
end $test$;
-- Synthetic fixture only: mimic closed old leases after drained egress.
update smartcampus_private.assistant_operations set state='failed' where state in ('pending','sending');
update smartcampus_private.assistant_attempts set dispatch_marked_at=clock_timestamp()-interval '2 minutes'
where dispatch_marked_at is not null;
insert into public.ai_usage_ledger(operation_id,actor_class,subject_key,almaty_day,reserved_tokens,state,
  send_started_at,dispatch_almaty_day,charged_tokens,outcome_code)
select gen_random_uuid(),'registered','22222222-2222-4222-8222-222222222222',
  (now() at time zone 'Asia/Almaty')::date,100,fixture.state,now()-interval '2 minutes',
  (now() at time zone 'Asia/Almaty')::date,fixture.charged,fixture.outcome
from (values('settled',0,'local_extractive'),('settled',0,'groq'),('uncertain',100,'dispatch_interrupted')) fixture(state,charged,outcome);
set constraints all immediate;
do $test$ begin
  if smartcampus_personal.activate_first('dpl_testnative2026',repeat('a',40),repeat('p',20),1,1,
    clock_timestamp()+interval '20 minutes',true,true)<>2 then raise exception 'historical meter not exact'; end if;
  if exists (
    select from unnest(array['anon','authenticated','service_role','smartcampus_workspace_api']) r
    where has_function_privilege(r,'smartcampus_personal.activate_first(text,text,text,bigint,bigint,timestamptz,boolean,boolean)','EXECUTE')
       or has_table_privilege(r,'smartcampus_personal.mark_binding','INSERT')
  ) then raise exception 'private owner role contract'; end if;
end $test$;

update smartcampus_private.ordinary_groq_policy set enforced=true,
  account_tag='synthetic-free-v1',free_no_paid_verified=true,ordinary_privacy_verified=true,
  production_deployment_id='dpl_testnative2026',production_git_sha=repeat('a',40),
  production_ref=repeat('p',20),production_key_sha256=repeat('e',64),
  verified_at=clock_timestamp()-interval '10 seconds',valid_until=clock_timestamp()+interval '3 hours',
  verified_rpd=90,verified_rpm=4,verified_tpd=165000,verified_tpm=6000,
  external_rpd_bound=0,external_rpm_bound=0,external_tpd_bound=0,external_tpm_bound=0,
  evidence_sha256=repeat('c',64);
-- Once the import was observed, no existing uncertain vendor test may hide
-- the positive current Groq mark case (single-writer breaker remains intact).
delete from public.ai_usage_ledger where state='uncertain';
insert into smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result)
select '22222222-2222-4222-8222-222222222222',('77777777-7777-4777-8777-77777777777'||n)::uuid,repeat('a',64),'{}'
from generate_series(1,2) n;
insert into smartcampus_private.assistant_operations (id,owner_key,operation_key,thread_id,document_id,
   request_fingerprint,source_fingerprint,notice_version,consent_epoch)
select ('77777777-7777-4777-8777-77777777777'||n)::uuid,owner_key,('77777777-7777-4777-8777-77777777777'||n)::uuid,
       '55555555-5555-4555-8555-555555555553','55555555-5555-4555-8555-555555555552',
       repeat('a',64),repeat('b',64),notice_version,accepted_at
from smartcampus_private.assistant_consents cross join generate_series(1,2) n
where owner_key='22222222-2222-4222-8222-222222222222' and notice_version='test-notice' and revoked_at is null;
