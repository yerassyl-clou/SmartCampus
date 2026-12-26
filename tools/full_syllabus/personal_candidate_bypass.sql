-- A deferred constraint must close legacy callers; SET CONSTRAINTS proves
-- the exact same guard that would reject a positive commit acknowledgment.
do $test$ begin
  begin
    insert into public.ai_usage_ledger(operation_id,actor_class,subject_key,almaty_day,reserved_tokens,state,send_started_at)
    values(gen_random_uuid(),'registered','22222222-2222-4222-8222-222222222222',
      (now() at time zone 'Asia/Almaty')::date,15,'sending',clock_timestamp());
    set constraints all immediate;
    raise exception 'legacy ordinary writer escaped';
  exception when insufficient_privilege then
    if sqlerrm<>'personal_marker_required' then raise; end if;
  end;
  begin
    insert into smartcampus_private.assistant_attempts(operation_id,attempt_no,provider,model,quota_scope,status,
      reserved_units,estimated_input_tokens,max_output_tokens,dispatch_marked_at)
    values('77777777-7777-4777-8777-777777777772',1,'gemini','gemini-3.1-flash-lite','alternate','sending',10,300,100,clock_timestamp());
    set constraints all immediate;
    raise exception 'legacy Assistant writer escaped';
  exception when insufficient_privilege then
    if sqlerrm<>'personal_marker_required' then raise; end if;
  end;
  perform smartcampus_personal.pause();
  begin
    update smartcampus_personal.activation set phase='dormant';
    raise exception 'paused route restored legacy';
  exception when raise_exception then
    if sqlerrm<>'cannot revert common meter to legacy mode' then raise; end if;
  end;
end $test$;

-- Account erasure drops the personal identifiers, not vendor metering.
do $test$
declare
  erased uuid:='44444444-4444-4444-8444-444444444444';
  logical uuid:=gen_random_uuid();
begin
  if (select result from smartcampus_personal.mark(erased,'ordinary',logical,1,logical,
        'groq','openai/gpt-oss-20b',false))<>'newly_marked' then raise exception 'erase test setup'; end if;
  insert into smartcampus_personal.mark_binding values('ordinary',logical,1,clock_timestamp(),erased,1);
  delete from public.auth_profiles where owner_key=erased;
  if exists(select from smartcampus_personal.actor_lock where actor=erased)
     or exists(select from smartcampus_personal.operation where actor=erased)
     or exists(select from smartcampus_personal.attempt where actor=erased)
     or exists(select from smartcampus_personal.mark_binding where actor=erased)
     then raise exception 'personal metering IDs survived erasure'; end if;
end $test$;

-- Rollback cannot re-enable the legacy writer. Reviewed, drained resume
-- restores the exact active release without importing or resetting quotas.
do $test$
declare
  before_rows bigint:=(select count(*) from smartcampus_personal.operation);
begin
  begin
    perform smartcampus_personal.resume_reviewed('dpl_testnative2026',repeat('a',40),repeat('p',20),1,1,
      clock_timestamp()+interval '20 minutes',true,true);
    raise exception 'resume skipped drain';
  exception when raise_exception then
    if sqlerrm is distinct from 'personal meter resume needs a paused drained exact deployment and reviewed expiry' then raise; end if;
  end;
  update smartcampus_private.assistant_operations set state='failed' where state in ('pending','sending');
  begin
    perform smartcampus_personal.resume_reviewed('dpl_testnative2026',repeat('a',40),repeat('p',20),2,2,
      clock_timestamp()+interval '20 minutes',true,true);
    raise exception 'resume skipped signed sequence validation';
  exception when raise_exception then
    if sqlerrm is distinct from 'personal meter resume needs a paused drained exact deployment and reviewed expiry' then raise; end if;
  end;
  perform smartcampus_personal.resume_reviewed('dpl_testnative2026',repeat('a',40),repeat('p',20),1,1,
    clock_timestamp()+interval '20 minutes',true,true);
  if (select count(*) from smartcampus_personal.operation)<>before_rows
     or (select phase from smartcampus_personal.activation where singleton)<>'active' then
    raise exception 'resume changed quota ledger';
  end if;
end $test$;
