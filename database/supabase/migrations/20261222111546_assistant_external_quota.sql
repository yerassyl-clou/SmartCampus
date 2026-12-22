begin;
set local lock_timeout='3s';

-- Private schema enhancement, default disabled; never modifies the Groq ledger.
alter table smartcampus_private.assistant_operations add column notice_version text
  check (notice_version ~ '^[A-Za-z0-9._-]{1,48}$');

-- Only operators can designate a concrete synthetic fixture. Allowlisting a
-- student alone does not authorize arbitrary documents to a synthetic route.
create table smartcampus_private.assistant_synthetic_documents (
  owner_key uuid not null,
  document_id uuid not null,
  expires_at timestamptz not null,
  primary key (owner_key,document_id),
  foreign key (owner_key,document_id)
    references public.documents(owner_key,id) on delete cascade
);
alter table smartcampus_private.assistant_synthetic_documents enable row level security;
revoke all on smartcampus_private.assistant_synthetic_documents from public,anon,authenticated,service_role;

alter table smartcampus_private.assistant_usage_daily drop constraint assistant_usage_daily_resource_check;
alter table smartcampus_private.assistant_usage_daily add constraint assistant_usage_daily_resource_check
  check(resource in ('requests','input_tokens','neurons','combined_tokens','requests_minute','input_tokens_minute'));

-- Internal owner-only routine. Never grant to the API role. Anonymous budget
-- buckets remain usable after erasure of user-scoped receipts.
create function smartcampus_private.assistant_increment_quota(
  p_provider text,p_scope text,p_resource text,p_start timestamptz,p_end timestamptz,
  p_reserve bigint,p_actual bigint)
returns void language sql security invoker set search_path='' as $$
  insert into smartcampus_private.assistant_usage_daily
    (provider,quota_scope,resource,window_start,window_end,reserved_units,actual_units)
  values(p_provider,p_scope,p_resource,p_start,p_end,p_reserve,p_actual)
  on conflict(provider,quota_scope,resource,window_start) do update set
    reserved_units=assistant_usage_daily.reserved_units+excluded.reserved_units,
    actual_units=assistant_usage_daily.actual_units+excluded.actual_units,
    updated_at=clock_timestamp()
$$;
revoke all on function smartcampus_private.assistant_increment_quota(
  text,text,text,timestamptz,timestamptz,bigint,bigint) from public,anon,authenticated,service_role;

-- Recompute deterministic calendar boundaries in the same way for reserve and
-- settle. OpenRouter admits against 24h plus at most one hour of bucket rounding.
create function smartcampus_private.assistant_quota_frame(p_provider text,p_sent timestamptz)
returns table(lo timestamptz,hi timestamptz,daily_from timestamptz,metric text)
language sql stable security invoker set search_path='' as $$
  select
    case p_provider when 'openrouter' then date_trunc('hour',p_sent,'UTC')
      when 'gemini' then date_trunc('day',p_sent,'America/Los_Angeles')
      when 'cloudflare' then date_trunc('day',p_sent,'UTC') end,
    case p_provider when 'openrouter' then date_trunc('hour',p_sent,'UTC')+interval '1 hour'
      when 'gemini' then
        ((p_sent at time zone 'America/Los_Angeles')::date+1)::timestamp at time zone 'America/Los_Angeles'
      when 'cloudflare' then date_trunc('day',p_sent,'UTC')+interval '24 hours' end,
    case p_provider when 'openrouter' then date_trunc('hour',p_sent-interval '24 hours','UTC')
      when 'gemini' then date_trunc('day',p_sent,'America/Los_Angeles')
      when 'cloudflare' then date_trunc('day',p_sent,'UTC') end,
    case p_provider when 'cloudflare' then 'neurons' else 'combined_tokens' end
$$;
revoke all on function smartcampus_private.assistant_quota_frame(text,timestamptz)
  from public,anon,authenticated,service_role;

-- Must be called in the same owner-scoped transaction as current source text
-- reassembly/fingerprint comparison and current notice policy validation.
-- Commit a successful reserve before dispatch, then leave the DB connection.
create function smartcampus_private.assistant_reserve_external(
  p_operation uuid,p_provider text,p_model text,p_notice_version text,p_source_fingerprint text,
  p_input integer,p_output integer)
returns text language plpgsql security definer set search_path='' as $$
declare
  actor uuid:=auth.uid();
  ts timestamptz;
  minute_lo timestamptz;
  f record;
  o smartcampus_private.assistant_operations%rowtype;
  model_policy smartcampus_private.assistant_provider_policy%rowtype;
  cfg smartcampus_private.assistant_config%rowtype;
  attempt_index smallint;
  units bigint;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and actor is not null and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  attempt_index:=case p_provider when 'openrouter' then 1 when 'gemini' then 2
                   when 'cloudflare' then 3 end;
  if attempt_index is null then return 'route_unverified'; end if;
  if p_input is null or p_input not between 1 and 2000000
      or p_output is null or p_output not between 1 and 2000 then
    return 'capacity_unverified';
  end if;

  -- Same lock as local slot/lease checks. A distinct verified app role alone
  -- is not a bypass: bind the actual actor, live consent, source and policy.
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  ts:=clock_timestamp();
  select * into o from smartcampus_private.assistant_operations
    where id=p_operation and owner_key=actor for update;
  if not found then return 'resource_missing'; end if;
  if o.state not in ('pending','sending') or o.lease_until<=ts then return 'operation_conflict'; end if;
  if o.notice_version is null or o.notice_version is distinct from p_notice_version
      or o.source_fingerprint is distinct from p_source_fingerprint then
    return 'assistant_notice_changed';
  end if;
  select * into cfg from smartcampus_private.assistant_config where config_key=1 for share;
  if not found or cfg.rollout='off' or (cfg.rollout='allowlist' and not exists (
    select 1 from smartcampus_private.assistant_allowlist a where a.owner_key=actor and a.expires_at>ts
  )) then return 'assistant_disabled'; end if;
  if not exists (
    select 1 from public.threads t join public.courses c on (t.owner_key,t.course_id)=(c.owner_key,c.id)
    join public.documents d on (d.owner_key,d.course_id)=(c.owner_key,c.id)
    where t.owner_key=actor and t.id=o.thread_id and d.id=o.document_id
      and t.deleted_at is null and c.deleted_at is null and d.deleted_at is null
      and d.ingestion_status='ready'
  ) then return 'resource_missing'; end if;
  select * into model_policy from smartcampus_private.assistant_provider_policy
    where provider=p_provider and model=p_model for share;
  if not found or not model_policy.approved or not model_policy.verified_free
      or not model_policy.privacy_verified or not model_policy.account_verified
      or model_policy.valid_until<=ts then return 'route_unverified'; end if;
  if model_policy.synthetic_only and not (cfg.rollout='allowlist' and exists (
    select 1 from smartcampus_private.assistant_allowlist a
      join smartcampus_private.assistant_synthetic_documents s using(owner_key)
    where a.owner_key=actor and a.synthetic and a.expires_at>ts
      and s.document_id=o.document_id and s.expires_at>ts
  )) then return 'skipped_policy'; end if;
  if not exists(select 1 from smartcampus_private.assistant_consents a
    where a.owner_key=actor and a.notice_version=p_notice_version and a.revoked_at is null
      and model_policy.recipient_id=any(a.recipients)) then return 'assistant_consent_required'; end if;
  if p_input>model_policy.max_input_tokens or p_output>model_policy.max_output_tokens
      or p_input+p_output>model_policy.context_tokens then return 'skipped_limit'; end if;
  if exists(select 1 from smartcampus_private.assistant_attempts a where a.operation_id=o.id
      and (a.attempt_no>=attempt_index or a.status<>'rejected')) then return 'operation_conflict'; end if;
  if o.first_sent_at is null and (
    select count(*) from smartcampus_private.assistant_operations existing
    where existing.owner_key=actor and existing.first_sent_at is not null
      and existing.day_almaty=(ts at time zone 'Asia/Almaty')::date
  )>=15 then return 'assistant_daily_limit'; end if;

  select * into f from smartcampus_private.assistant_quota_frame(p_provider,ts);
  minute_lo:=date_trunc('minute',ts,'UTC');
  units:=case p_provider when 'cloudflare' then
    (5500::bigint*p_input+36400::bigint*p_output+999999)/1000000
    else p_input::bigint+p_output end;

  -- No client-chosen cap and no reset via changing model/provider account tag.
  -- Minute rollups include both touching minute buckets (safe over-count).
  if p_provider='openrouter' and (model_policy.requests_minute is null or model_policy.requests_day is null)
    or p_provider='gemini' and (model_policy.requests_minute is null or model_policy.requests_day is null
                                or model_policy.input_tokens_minute is null)
    or p_provider='cloudflare' and model_policy.units_day is null then return 'capacity_unverified'; end if;
  if model_policy.requests_minute is not null and 1+coalesce((
      select sum(q.reserved_units) from smartcampus_private.assistant_usage_daily q
      where q.provider=p_provider and q.resource='requests_minute'
        and q.window_start>=minute_lo-interval '1 minute'
  ),0)>(case p_provider when 'openrouter' then least(20,model_policy.requests_minute)
                       else model_policy.requests_minute end) then return 'skipped_limit'; end if;
  if model_policy.input_tokens_minute is not null and p_input+coalesce((
      select sum(q.reserved_units) from smartcampus_private.assistant_usage_daily q
      where q.provider=p_provider and q.resource='input_tokens_minute'
        and q.window_start>=minute_lo-interval '1 minute'
  ),0)>model_policy.input_tokens_minute then return 'skipped_limit'; end if;
  if model_policy.requests_day is not null and 1+coalesce((
      select sum(q.reserved_units) from smartcampus_private.assistant_usage_daily q
      where q.provider=p_provider and q.resource='requests' and q.window_start>=f.daily_from
  ),0)>(case p_provider when 'openrouter' then least(50,model_policy.requests_day)
                        else model_policy.requests_day end) then return 'skipped_limit'; end if;
  if model_policy.units_day is not null and units+coalesce((
      select sum(q.reserved_units) from smartcampus_private.assistant_usage_daily q
      where q.provider=p_provider and q.resource=f.metric and q.window_start>=f.daily_from
  ),0)>(case p_provider when 'cloudflare' then least(9000,model_policy.units_day)
                        else model_policy.units_day end) then return 'skipped_limit'; end if;

  perform smartcampus_private.assistant_increment_quota(p_provider,model_policy.quota_scope,
    'requests_minute',minute_lo,minute_lo+interval '1 minute',1,1);
  perform smartcampus_private.assistant_increment_quota(p_provider,model_policy.quota_scope,
    'input_tokens_minute',minute_lo,minute_lo+interval '1 minute',p_input,0);
  perform smartcampus_private.assistant_increment_quota(p_provider,model_policy.quota_scope,
    'requests',f.lo,f.hi,1,1);
  perform smartcampus_private.assistant_increment_quota(p_provider,model_policy.quota_scope,
    f.metric,f.lo,f.hi,units,0);
  insert into smartcampus_private.assistant_attempts
    (operation_id,attempt_no,provider,model,quota_scope,status,sent_at,reserved_units,estimated_input_tokens,max_output_tokens)
  values(o.id,attempt_index,p_provider,p_model,model_policy.quota_scope,'sending',ts,units,p_input,p_output);
  update smartcampus_private.assistant_operations set state='sending',first_sent_at=coalesce(first_sent_at,ts)
    where id=o.id;
  return 'ok';
end
$$;
revoke all on function smartcampus_private.assistant_reserve_external(uuid,text,text,text,text,integer,integer)
  from public,anon,authenticated,service_role;

-- One settlement for a committed dispatch. Preserve conservative reservations
-- for ambiguous/unknown usage, plus any overrun from an honest provider receipt.
-- This does not write messages or determine whether an answer may be published.
create function smartcampus_private.assistant_settle_external(
  p_operation uuid,p_provider text,p_state text,p_input integer,p_output integer,
  p_error_class text,p_latency_ms integer)
returns text language plpgsql security definer set search_path='' as $$
declare
  actor uuid:=auth.uid();
  ts timestamptz;
  a smartcampus_private.assistant_attempts%rowtype;
  f record;
  minute_lo timestamptz;
  units bigint;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api' and actor is not null
      and smartcampus_private.workspace_access_status()='active',false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  if p_provider is null or p_provider not in ('openrouter','gemini','cloudflare')
    or p_state is null or p_state not in ('succeeded','rejected','blocked','invalid','uncertain')
    or (p_input is null)<>(p_output is null) or (p_state='succeeded' and p_input=0)
    or p_input not between 0 and 4000000 or p_output not between 0 and 4000000
    or (p_state='rejected' and (p_error_class is null or p_error_class not in
      ('rate_limit','provider_unavailable','auth','skipped_billing')))
    or (p_error_class is not null and p_error_class not in
        ('rate_limit','provider_unavailable','auth','skipped_billing','provider_blocked',
         'invalid_output','uncertain','dispatch_interrupted','deadline','provider_unverified'))
    or p_latency_ms not between 0 and 600000 then return 'invalid_settlement'; end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  ts:=clock_timestamp();
  select t.* into a from smartcampus_private.assistant_attempts t
    join smartcampus_private.assistant_operations o on o.id=t.operation_id
    where t.operation_id=p_operation and t.provider=p_provider and o.owner_key=actor for update of t;
  if not found then return 'resource_missing'; end if;
  if a.status<>'sending' then return a.status; end if;
  if p_input is not null then
    select * into f from smartcampus_private.assistant_quota_frame(p_provider,a.sent_at);
    minute_lo:=date_trunc('minute',a.sent_at,'UTC');
    units:=case p_provider when 'cloudflare' then
      (5500::bigint*p_input+36400::bigint*p_output+999999)/1000000
      else p_input::bigint+p_output end;
    perform smartcampus_private.assistant_increment_quota(p_provider,a.quota_scope,
      'input_tokens_minute',minute_lo,minute_lo+interval '1 minute',
      greatest(0,p_input-a.estimated_input_tokens),p_input);
    perform smartcampus_private.assistant_increment_quota(p_provider,a.quota_scope,
      f.metric,f.lo,f.hi,greatest(0,units-a.reserved_units),units);
  end if;
  update smartcampus_private.assistant_attempts set status=p_state,settled_at=ts,
    input_tokens=p_input,output_tokens=p_output,actual_units=units,
    latency_ms=p_latency_ms,error_class=p_error_class
  where operation_id=a.operation_id and attempt_no=a.attempt_no;
  return p_state;
end
$$;
revoke all on function smartcampus_private.assistant_settle_external(uuid,text,text,integer,integer,text,integer)
  from public,anon,authenticated,service_role;

-- Extend the original bootstrap helper without weakening any existing RLS.
create function smartcampus_private.configure_assistant_quota_grants() returns void
language plpgsql security invoker set search_path='' as $$
begin
  if to_regrole('smartcampus_workspace_api') is not null then
    -- Attempts are now written only by narrowly authorized routines. The
    -- same restriction keeps application callers from manufacturing a receipt.
    revoke insert,update on smartcampus_private.assistant_attempts from smartcampus_workspace_api;
    revoke update(status,settled_at,input_tokens,output_tokens,actual_units,latency_ms,error_class)
      on smartcampus_private.assistant_attempts from smartcampus_workspace_api;
    grant execute on function
      smartcampus_private.assistant_reserve_external(uuid,text,text,text,text,integer,integer),
      smartcampus_private.assistant_settle_external(uuid,text,text,integer,integer,text,integer)
      to smartcampus_workspace_api;
  end if;
end
$$;
revoke all on function smartcampus_private.configure_assistant_quota_grants()
  from public,anon,authenticated,service_role;
select smartcampus_private.configure_assistant_quota_grants();
commit;
