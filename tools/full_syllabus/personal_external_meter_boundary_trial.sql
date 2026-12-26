-- Opt-in native integration candidate for exact #121 (2989410). No hosted installation.
-- Apply after the existing schema and personal_external_meter_trial.sql.
-- No provider or user authority is seeded. Legacy endpoints stay unchanged
-- in this trial: never activate all-writer enforcement until their cutover.
begin;
do $local_only$
begin
  if current_setting('smartcampus.personal_meter_trial',true) is distinct from 'disposable_local_only'
     or current_setting('listen_addresses') is distinct from ''
     or inet_server_addr() is not null
     or current_setting('data_directory') !~ '^(/private)?/tmp/sc-meter-pg[.][a-zA-Z0-9]+/data$' then
    raise exception 'personal meter trial requires a disposable private Unix-only cluster';
  end if;
end
$local_only$;

create function smartcampus_private.assistant_mark_with_personal_trial(
  p_operation uuid,p_provider text,p_notice text,p_source text
)
returns table(result text,launch_not_after timestamptz)
language plpgsql security definer set search_path='' as $$
declare
  v_actor uuid:=auth.uid();
  v_outcome text;
  o smartcampus_private.assistant_operations%rowtype;
  a smartcampus_private.assistant_attempts%rowtype;
  earlier smartcampus_private.assistant_attempts%rowtype;
  prior_receipt uuid;
  v_count integer;
  permit_fallback boolean;
  v_marker record;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and v_actor is not null and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  -- Provider-first canonical lock order; contained savepoint. Failure at
  -- the personal gate rolls back the existing mark as well as our hold.
  begin
    v_outcome:=smartcampus_private.assistant_mark_external_dispatch(p_operation,p_provider,p_notice,p_source);
    if v_outcome is distinct from 'ok' then
      return query select v_outcome,null::timestamptz;
      return;
    end if;
    select * into strict o from smartcampus_private.assistant_operations op
      where op.id=p_operation and op.owner_key=v_actor;
    select * into strict a from smartcampus_private.assistant_attempts ar
      where ar.operation_id=o.id and ar.provider=p_provider and ar.dispatch_marked_at is not null;
    select count(*) into v_count from smartcampus_private.assistant_attempts ar
      where ar.operation_id=o.id and ar.dispatch_marked_at is not null;
    permit_fallback:=o.routing_policy_version=2 and o.routing_fallback_permitted is true;
    if v_count=2 and permit_fallback then
      select * into strict earlier from smartcampus_private.assistant_attempts ar
        where ar.operation_id=o.id and ar.dispatch_marked_at is not null and ar.attempt_no<>a.attempt_no;
      -- v2 only: durable positively classified rejection, not generic HTTP
      -- status or legacy rejected attempts. Uncertain and invalid never retry.
      if earlier.status<>'rejected' or earlier.error_class is distinct from 'rate_limit'
         or earlier.input_tokens is not null or earlier.output_tokens is not null then
        raise exception using errcode='PZ001',message='operation_conflict';
      end if;
      select ar.receipt into strict prior_receipt from smartcampus_personal_trial.attempt ar
        where ar.actor=v_actor and ar.origin='assistant' and ar.operation_id=o.id and ar.ordinal=1
          and ar.provider=earlier.provider and ar.model=earlier.model;
      v_outcome:=smartcampus_personal_trial.settle(v_actor,'assistant',o.id,1,prior_receipt,
                                                 'known_pre_generation_rejection');
      if v_outcome not in ('settled','already_settled') then
        raise exception using errcode='PZ001',message='operation_conflict';
      end if;
    elsif v_count<>1 then
      raise exception using errcode='PZ001',message='operation_conflict';
    end if;
    select * into v_marker from smartcampus_personal_trial.mark(v_actor,'assistant',o.id,v_count,
      gen_random_uuid(),a.provider,a.model,permit_fallback);
    if v_marker.result is distinct from 'newly_marked' then
      raise exception using errcode='PZ001',message=coalesce(v_marker.result,'operation_conflict');
    end if;
    return query select 'newly_marked'::text,v_marker.launch_not_after;
  exception when sqlstate 'PZ001' then
    return query select sqlerrm,null::timestamptz;
  end;
end
$$;

create function smartcampus_private.ordinary_begin_with_personal_trial(p_operation uuid)
returns table(result text,launch_not_after timestamptz)
language plpgsql security definer set search_path='' as $$
declare
  v_actor uuid:=auth.uid();
  v_marker record;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and v_actor is not null and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  begin
    if smartcampus_private.begin_ai_send(p_operation) is distinct from true then
      return query select 'operation_conflict'::text,null::timestamptz;
      return;
    end if;
    -- The existing provider transaction already read-locks this policy;
    -- never let a local old 110/90/6 path satisfy this candidate contract.
    if not exists(select from smartcampus_private.ordinary_groq_policy
        where singleton and enforced) then
      raise exception using errcode='PZ001',message='provider_unavailable';
    end if;
    -- The old actor-constrained begin_ai_send holds its own ledger row.
    -- Ordinary has one exact pinned Groq model/send per operation.
    if not exists(select from public.ai_usage_ledger l where l.operation_id=p_operation
        and l.subject_key=v_actor and l.actor_class='registered'
        and l.state='sending' and l.send_started_at is not null) then
      raise exception using errcode='PZ001',message='operation_conflict';
    end if;
    select * into v_marker from smartcampus_personal_trial.mark(v_actor,'ordinary',p_operation,1,
      p_operation,'groq','openai/gpt-oss-20b',false);
    if v_marker.result is distinct from 'newly_marked' then
      raise exception using errcode='PZ001',message=coalesce(v_marker.result,'operation_conflict');
    end if;
    return query select 'newly_marked'::text,v_marker.launch_not_after;
  exception when sqlstate 'PZ001' then
    return query select sqlerrm,null::timestamptz;
  end;
end
$$;

-- Authenticated caller supplies no actor ID. Only the existing verified
-- workspace API role with an active consent can ask centrally for usage.
create function smartcampus_private.personal_usage_trial()
returns table(daily_used bigint,daily_limit integer,rolling_used bigint,rolling_limit integer,resets_at timestamptz)
language sql stable security definer set search_path='' as $$
  select u.* from smartcampus_personal_trial.status(auth.uid()) u
  where current_setting('role',true)='smartcampus_workspace_api' and auth.uid() is not null
    and public.current_user_has_active_consent()
$$;

-- Inactive-rollout/backfill rehearsal ONLY. A reader cannot call this
-- because role grants remain owner-only. Do not infer attempts or tokens.
-- Quiesce ALL old metadata writers outside this routine before calling.
create function smartcampus_personal_trial.rehearse_legacy_cutover()
returns bigint language plpgsql security invoker set search_path='' as $$
declare
  t timestamptz;
  start_at timestamptz;
  added bigint;
begin
  lock table smartcampus_private.assistant_operations,smartcampus_private.assistant_attempts,
             public.ai_usage_ledger in share row exclusive mode;
  if exists(select from smartcampus_private.assistant_operations where state in ('pending','sending'))
     or exists(select from public.ai_usage_ledger where state in ('reserved','sending')) then
    raise exception 'personal meter backfill requires drained dispatch writers';
  end if;
  t:=clock_timestamp();
  start_at:=least(date_trunc('day',t,'Asia/Almaty'),t-interval '65 seconds');
  -- Auditable union: one row per logical operation and namespace, anchored
  -- to FIRST durable mark (not created_at, temporary v1 first_sent_at, or
  -- latest fallback). Registered Groq proof is send_started_at only.
  create temporary table personal_backfill_scope on commit drop as
    select op.owner_key as actor,'assistant'::text as origin,op.id as operation_id,
           min(a.dispatch_marked_at) as marked_at
    from smartcampus_private.assistant_operations op join smartcampus_private.assistant_attempts a
      on a.operation_id=op.id and a.dispatch_marked_at is not null
    group by op.owner_key,op.id having min(a.dispatch_marked_at)>=start_at
    union all
    select l.subject_key,'ordinary',l.operation_id,l.send_started_at
    from public.ai_usage_ledger l join public.auth_profiles p on p.owner_key=l.subject_key
    where l.actor_class='registered' and l.send_started_at>=start_at
      and smartcampus_private.ai_counted(l);
  if exists(select from pg_temp.personal_backfill_scope where marked_at>t) then
    raise exception 'personal meter backfill found future mark';
  end if;
  if exists(select from pg_temp.personal_backfill_scope x join smartcampus_personal_trial.operation m
      on (m.actor,m.origin,m.operation_id)=(x.actor,x.origin,x.operation_id)
      where m.marked_at is distinct from x.marked_at or m.fallback_permitted) then
    raise exception 'personal meter backfill requires a quiescent pre-switch ledger';
  end if;
  insert into smartcampus_personal_trial.actor_lock(actor)
  select distinct s.actor from pg_temp.personal_backfill_scope s on conflict do nothing;
  insert into smartcampus_personal_trial.operation(actor,origin,operation_id,marked_at,fallback_permitted)
  select s.actor,s.origin,s.operation_id,s.marked_at,false from pg_temp.personal_backfill_scope s on conflict do nothing;
  get diagnostics added=row_count;
  drop table pg_temp.personal_backfill_scope;
  return added;
end
$$;

revoke execute on function smartcampus_personal_trial.rehearse_legacy_cutover()
  from public,anon,authenticated,service_role,smartcampus_workspace_api;
revoke execute on function
  smartcampus_private.assistant_mark_with_personal_trial(uuid,text,text,text),
  smartcampus_private.ordinary_begin_with_personal_trial(uuid),
  smartcampus_private.personal_usage_trial()
  from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function
  smartcampus_private.assistant_mark_with_personal_trial(uuid,text,text,text),
  smartcampus_private.ordinary_begin_with_personal_trial(uuid),
  smartcampus_private.personal_usage_trial()
  to smartcampus_workspace_api;
commit;
