begin;
set local lock_timeout='3s';

alter table smartcampus_private.assistant_attempts add column dispatch_marked_at timestamptz;
alter table smartcampus_private.assistant_operations add column consent_epoch timestamptz;
-- An older committed attempt is never presumed unsent.
update smartcampus_private.assistant_attempts set dispatch_marked_at=sent_at
where provider in ('openrouter','gemini','cloudflare');

alter function smartcampus_private.assistant_reserve_external(uuid,text,text,text,text,integer,integer)
  rename to assistant_reserve_external_held;
alter function smartcampus_private.assistant_settle_external(uuid,text,text,integer,integer,text,integer)
  rename to assistant_settle_external_marked;
alter function smartcampus_private.assistant_sweep() rename to assistant_sweep_marked;
do $acl$
begin
  if to_regrole('smartcampus_workspace_api') is not null then
    revoke execute on function
      smartcampus_private.assistant_reserve_external_held(uuid,text,text,text,text,integer,integer),
      smartcampus_private.assistant_settle_external_marked(uuid,text,text,integer,integer,text,integer),
      smartcampus_private.assistant_sweep_marked()
    from smartcampus_workspace_api;
  end if;
end
$acl$;

-- Existing atomic checks reserve immutable bucket identities and a single
-- attempt. No personal send is recorded until the new dispatch marker.
create function smartcampus_private.assistant_reserve_external(
  p_operation uuid,p_provider text,p_model text,p_notice_version text,p_source_fingerprint text,
  p_input integer,p_output integer)
returns text language plpgsql security definer set search_path='' as $$
declare
  actor uuid:=auth.uid();
  first_before timestamptz;
  consent_at timestamptz;
  result text;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api' and actor is not null
      and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  select first_sent_at,consent_epoch into first_before,consent_at
    from smartcampus_private.assistant_operations
    where id=p_operation and owner_key=actor for update;
  if not found then return 'resource_missing'; end if;
  if consent_at is null or not exists (
    select 1 from smartcampus_private.assistant_consents a where a.owner_key=actor
      and a.notice_version=p_notice_version and a.revoked_at is null and a.accepted_at=consent_at
  ) then return 'assistant_consent_required'; end if;
  result:=smartcampus_private.assistant_reserve_external_held(
    p_operation,p_provider,p_model,p_notice_version,p_source_fingerprint,p_input,p_output);
  if result='ok' then
    update smartcampus_private.assistant_operations set first_sent_at=first_before
    where id=p_operation and owner_key=actor;
  end if;
  return result;
end
$$;

-- The application MUST commit this barrier before creating/using a transport.
-- Return "already_marked" on replay so retry cannot authorize another HTTP call.
create function smartcampus_private.assistant_mark_external_dispatch(
  p_operation uuid,p_provider text,p_notice_version text,p_source_fingerprint text)
returns text language plpgsql security definer set search_path='' as $$
declare
  actor uuid:=auth.uid();
  ts timestamptz;
  o smartcampus_private.assistant_operations%rowtype;
  a smartcampus_private.assistant_attempts%rowtype;
  cfg smartcampus_private.assistant_config%rowtype;
  p smartcampus_private.assistant_provider_policy%rowtype;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api' and actor is not null
      and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  if p_provider is null or p_provider not in ('openrouter','gemini','cloudflare') then
    return 'route_unverified';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  ts:=clock_timestamp();
  select * into o from smartcampus_private.assistant_operations
    where id=p_operation and owner_key=actor for update;
  if not found then return 'resource_missing'; end if;
  select * into a from smartcampus_private.assistant_attempts
    where operation_id=o.id and provider=p_provider for update;
  if not found then return 'resource_missing'; end if;
  if a.dispatch_marked_at is not null then return 'already_marked'; end if;
  if a.status<>'sending' or o.state<>'sending' or o.lease_until<=ts then return 'operation_conflict'; end if;
  -- Never shift a hold to another provider minute. It would defeat the
  -- already-attested rolling budget (all provider/day frame boundaries align).
  if ts<a.sent_at or date_trunc('minute',ts,'UTC')<>date_trunc('minute',a.sent_at,'UTC') then
    return 'hold_expired';
  end if;
  if o.notice_version is null or o.notice_version is distinct from p_notice_version
      or o.source_fingerprint is distinct from p_source_fingerprint then return 'assistant_notice_changed'; end if;
  select * into cfg from smartcampus_private.assistant_config where config_key=1 for share;
  if not found or cfg.rollout='off' or (cfg.rollout='allowlist' and not exists (
    select 1 from smartcampus_private.assistant_allowlist l where l.owner_key=actor and l.expires_at>ts
  )) then return 'assistant_disabled'; end if;
  if not exists(
    select 1 from public.documents d join public.threads t
      on (d.owner_key,d.course_id)=(t.owner_key,t.course_id)
    join public.courses c on (d.owner_key,d.course_id)=(c.owner_key,c.id)
    where d.id=o.document_id and t.id=o.thread_id and d.owner_key=actor
      and d.ingestion_status='ready' and d.deleted_at is null and t.deleted_at is null and c.deleted_at is null
  ) then return 'resource_missing'; end if;
  select * into p from smartcampus_private.assistant_provider_policy
    where provider=p_provider and model=a.model and quota_scope=a.quota_scope for share;
  if not found or not p.approved or not p.verified_free or not p.privacy_verified
      or not p.account_verified or p.valid_until<=ts then return 'route_unverified'; end if;
  if p.synthetic_only and not (cfg.rollout='allowlist' and exists(
    select 1 from smartcampus_private.assistant_allowlist l
      join smartcampus_private.assistant_synthetic_documents s using(owner_key)
    where l.owner_key=actor and l.synthetic and l.expires_at>ts
      and s.document_id=o.document_id and s.expires_at>ts
  )) then return 'skipped_policy'; end if;
  if not exists(select 1 from smartcampus_private.assistant_consents l
     where l.owner_key=actor and l.notice_version=p_notice_version and l.revoked_at is null
       and l.accepted_at=o.consent_epoch and p.recipient_id=any(l.recipients)) then return 'assistant_consent_required'; end if;
  if o.first_sent_at is null and (select count(*) from smartcampus_private.assistant_operations r
      where r.owner_key=actor and r.first_sent_at is not null
        and r.day_almaty=(ts at time zone 'Asia/Almaty')::date)>=15 then return 'assistant_daily_limit'; end if;
  update smartcampus_private.assistant_attempts set dispatch_marked_at=ts
    where operation_id=o.id and attempt_no=a.attempt_no;
  update smartcampus_private.assistant_operations set first_sent_at=coalesce(first_sent_at,ts)
    where id=o.id;
  return 'ok';
end
$$;

-- Only runs inside already-locked private routines. Recomputes all four
-- rows from the original timestamp; no provider cap/rebate supplied by app.
create function smartcampus_private.assistant_reverse_unmarked_hold(
  p_operation uuid,p_provider text)
returns text language plpgsql security invoker set search_path='' as $$
declare
  a smartcampus_private.assistant_attempts%rowtype;
  f record;
  ts timestamptz:=clock_timestamp();
  minute_lo timestamptz;
  changed integer;
begin
  select * into a from smartcampus_private.assistant_attempts
    where operation_id=p_operation and provider=p_provider for update;
  if not found then return 'resource_missing'; end if;
  if a.dispatch_marked_at is not null then return 'already_marked'; end if;
  if a.status='rejected' and a.error_class='not_dispatched' then return 'abandoned'; end if;
  if a.status<>'sending' or p_provider not in ('openrouter','gemini','cloudflare') then
    return 'operation_conflict';
  end if;
  select * into f from smartcampus_private.assistant_quota_frame(p_provider,a.sent_at);
  minute_lo:=date_trunc('minute',a.sent_at,'UTC');
  update smartcampus_private.assistant_usage_daily q
    set reserved_units=q.reserved_units-h.reserve,actual_units=q.actual_units-h.actual,updated_at=ts
  from (values
    ('requests_minute'::text,minute_lo,1::bigint,1::bigint),
    ('input_tokens_minute',minute_lo,a.estimated_input_tokens::bigint,0::bigint),
    ('requests',f.lo,1::bigint,1::bigint),
    (f.metric,f.lo,a.reserved_units,0::bigint)
  ) h(metric,window_start,reserve,actual)
  where q.provider=p_provider and q.quota_scope=a.quota_scope
    and q.resource=h.metric and q.window_start=h.window_start;
  get diagnostics changed=ROW_COUNT;
  if changed<>4 then raise exception using errcode='P0001',message='assistant_hold_incomplete'; end if;
  update smartcampus_private.assistant_attempts set status='rejected',settled_at=ts,error_class='not_dispatched'
  where operation_id=a.operation_id and attempt_no=a.attempt_no;
  -- first_sent_at has not changed for this hold, and must retain any prior send.
  return 'abandoned';
end
$$;
create function smartcampus_private.assistant_abandon_external(p_operation uuid,p_provider text)
returns text language plpgsql security definer set search_path='' as $$
declare actor uuid:=auth.uid();
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api' and actor is not null
      and smartcampus_private.workspace_access_status()='active',false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  if p_provider is null or p_provider not in ('openrouter','gemini','cloudflare') then
    return 'route_unverified';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  perform 1 from smartcampus_private.assistant_operations where id=p_operation and owner_key=actor for update;
  if not found then return 'resource_missing'; end if;
  return smartcampus_private.assistant_reverse_unmarked_hold(p_operation,p_provider);
end
$$;

create function smartcampus_private.assistant_settle_external(
  p_operation uuid,p_provider text,p_state text,p_input integer,p_output integer,
  p_error_class text,p_latency_ms integer)
returns text language plpgsql security definer set search_path='' as $$
declare actor uuid:=auth.uid(); marked timestamptz;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api' and actor is not null
      and smartcampus_private.workspace_access_status()='active',false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  select a.dispatch_marked_at into marked from smartcampus_private.assistant_attempts a
    join smartcampus_private.assistant_operations o on o.id=a.operation_id
    where o.owner_key=actor and a.operation_id=p_operation and a.provider=p_provider for update of a;
  if not found then return 'resource_missing'; end if;
  if marked is null then return 'operation_conflict'; end if;
  return smartcampus_private.assistant_settle_external_marked(
    p_operation,p_provider,p_state,p_input,p_output,p_error_class,p_latency_ms);
end
$$;

-- Sweep reverses only expired holds that lack a committed dispatch marker,
-- then applies existing conservative interruption handling to marked sends.
create function smartcampus_private.assistant_sweep() returns integer
language plpgsql security definer set search_path='' as $$
declare
  a record;
  picked uuid[];
  at_time timestamptz;
  changed integer;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api' and auth.uid() is not null
      and smartcampus_private.workspace_access_status()='active',false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  at_time:=clock_timestamp();
  select array_agg(x.id) into picked from (
    select id from smartcampus_private.assistant_operations
    where state in ('pending','sending') and lease_until<=at_time
    order by lease_until,id limit 50 for update skip locked
  ) x;
  if picked is null then return 0; end if;
  for a in select operation_id,provider from smartcampus_private.assistant_attempts
    where operation_id=any(picked)
      and provider in ('openrouter','gemini','cloudflare')
      and status='sending' and dispatch_marked_at is null
  loop
    perform smartcampus_private.assistant_reverse_unmarked_hold(a.operation_id,a.provider);
  end loop;
  with settled as (
    update smartcampus_private.assistant_attempts t
    set status='uncertain',settled_at=at_time,error_class='dispatch_interrupted'
    where t.operation_id=any(picked) and t.status='sending'
    returning t.operation_id
  )
  update smartcampus_private.assistant_operations o
  set state=case when exists(select 1 from settled t where t.operation_id=o.id) then 'uncertain' else 'cancelled' end,
      error_class=case when exists(select 1 from settled t where t.operation_id=o.id)
                  then 'dispatch_interrupted' else 'lease_expired' end
  where o.id=any(picked);
  get diagnostics changed=ROW_COUNT;
  return changed;
end
$$;

revoke all on function
  smartcampus_private.assistant_reserve_external(uuid,text,text,text,text,integer,integer),
  smartcampus_private.assistant_mark_external_dispatch(uuid,text,text,text),
  smartcampus_private.assistant_reverse_unmarked_hold(uuid,text),
  smartcampus_private.assistant_abandon_external(uuid,text),
  smartcampus_private.assistant_settle_external(uuid,text,text,integer,integer,text,integer),
  smartcampus_private.assistant_sweep()
  from public,anon,authenticated,service_role;

-- Same owner-run provisioner for a fresh bootstrap, new exact entrypoints.
create or replace function smartcampus_private.configure_assistant_quota_grants() returns void
language plpgsql security invoker set search_path='' as $$
begin
  if to_regrole('smartcampus_workspace_api') is not null then
    revoke insert,update on smartcampus_private.assistant_attempts from smartcampus_workspace_api;
    revoke update(status,settled_at,input_tokens,output_tokens,actual_units,latency_ms,error_class)
      on smartcampus_private.assistant_attempts from smartcampus_workspace_api;
    revoke execute on function
      smartcampus_private.assistant_reserve_external_held(uuid,text,text,text,text,integer,integer),
      smartcampus_private.assistant_settle_external_marked(uuid,text,text,integer,integer,text,integer),
      smartcampus_private.assistant_sweep_marked(),
      smartcampus_private.assistant_reverse_unmarked_hold(uuid,text)
      from smartcampus_workspace_api;
    grant execute on function
      smartcampus_private.assistant_reserve_external(uuid,text,text,text,text,integer,integer),
      smartcampus_private.assistant_mark_external_dispatch(uuid,text,text,text),
      smartcampus_private.assistant_abandon_external(uuid,text),
      smartcampus_private.assistant_settle_external(uuid,text,text,integer,integer,text,integer),
      smartcampus_private.assistant_sweep()
      to smartcampus_workspace_api;
  end if;
end
$$;
select smartcampus_private.configure_assistant_quota_grants();
commit;
