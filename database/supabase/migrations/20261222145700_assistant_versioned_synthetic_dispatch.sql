begin;
set local lock_timeout='3s';

-- No provider, permission, cap or default-rollout changes. Old apps omit
-- these immutable fields (v1). One owner-scoped operation chooses v2 once.
alter table smartcampus_private.assistant_operations
  add column routing_policy_version smallint not null default 1
    check (routing_policy_version in (1,2)),
  add column routing_fallback_permitted boolean not null default false
    check (not routing_fallback_permitted or routing_policy_version=2);

-- Private helper used only after the dispatch advisory lock and owned-row
-- lock. Existing records don't use this rule. A pre-send denied reservation
-- creates no row, and an unmarked abandoned hold doesn't occupy a send slot.
-- Exact new provider ranks stay unavailable pending their independent budget,
-- policy, wire and settlement reviews. No account or model is added here.
create function smartcampus_private.assistant_v2_next_attempt(
  p_operation uuid,p_provider text,p_holding smallint,p_fallback boolean)
returns smallint language sql stable security invoker set search_path='' as $$
  with prior as (
    select count(*)::integer as sent,
           coalesce(bool_or(a.dispatch_marked_at is null or a.status<>'rejected'
              or a.error_class is distinct from 'rate_limit'
              or (p_provider='openrouter' and a.provider is distinct from 'cloudflare')
              or p_provider='cloudflare'),false) as blocked
      from smartcampus_private.assistant_attempts a
      where a.operation_id=p_operation and a.attempt_no is distinct from p_holding
  )
  select case when p_provider in ('cloudflare','openrouter') and not blocked and sent<2
      and (sent=0 or p_fallback is true) then (sent+1)::smallint end from prior;
$$;
revoke all on function smartcampus_private.assistant_v2_next_attempt(uuid,text,smallint,boolean)
  from public,anon,authenticated,service_role;

-- The unchanged restricted reserve wrapper is the only caller of the private
-- hold procedure. Both functions share the same lock and cap checks; keep the
-- existing settlement, accounting, expiry, role and source/consent fences.
create or replace function smartcampus_private.assistant_reserve_external_held(
  p_operation uuid,p_provider text,p_model text,p_notice_version text,p_source_fingerprint text,
  p_input integer,p_output integer)
returns text language plpgsql security definer set search_path='' as $$
declare
  actor uuid:=auth.uid();
  quota_reasons_v2 boolean:=coalesce(
    current_setting('smartcampus.assistant_quota_result_version',true)='2',false);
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
  if not found or cfg.rollout='off' or (o.routing_policy_version=2 and cfg.rollout<>'allowlist')
      or (cfg.rollout='allowlist' and not exists (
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
  -- The sealed protected recipient is unavailable to immutable V1 builds.
  if model_policy.recipient_id='cloudflare.glm47.flash.v2qa'
     and o.routing_policy_version<>2 then return 'route_unverified'; end if;
  if o.routing_policy_version=2 and not (
    model_policy.synthetic_only and (
      (p_provider='cloudflare' and p_model='@cf/zai-org/glm-4.7-flash' and model_policy.operator='Cloudflare')
      or (p_provider='openrouter' and p_model='z-ai/glm-5.3:free' and model_policy.operator='decart/fp4')
    )
  ) then return 'route_unverified'; end if;
  if o.routing_policy_version=2 and not smartcampus_private.assistant_synthetic_fixture_allowed(o.document_id)
    then return 'skipped_policy'; end if;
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
      or p_input+p_output>model_policy.context_tokens then return case when quota_reasons_v2 then 'skipped_context_limit' else 'skipped_limit' end; end if;
  if o.routing_policy_version=2 then
    attempt_index:=smartcampus_private.assistant_v2_next_attempt(
      o.id,p_provider,null,o.routing_fallback_permitted);
    if attempt_index is null then return 'operation_conflict'; end if;
  elsif exists(select 1 from smartcampus_private.assistant_attempts a where a.operation_id=o.id
      and (a.attempt_no>=attempt_index or a.status<>'rejected')) then return 'operation_conflict';
  end if;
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
                       else model_policy.requests_minute end) then return case when quota_reasons_v2 then 'skipped_minute_limit' else 'skipped_limit' end; end if;
  if model_policy.input_tokens_minute is not null and p_input+coalesce((
      select sum(q.reserved_units) from smartcampus_private.assistant_usage_daily q
      where q.provider=p_provider and q.resource='input_tokens_minute'
        and q.window_start>=minute_lo-interval '1 minute'
  ),0)>model_policy.input_tokens_minute then return case when quota_reasons_v2 then 'skipped_minute_limit' else 'skipped_limit' end; end if;
  if model_policy.requests_day is not null and 1+coalesce((
      select sum(q.reserved_units) from smartcampus_private.assistant_usage_daily q
      where q.provider=p_provider and q.resource='requests' and q.window_start>=f.daily_from
  ),0)>(case p_provider when 'openrouter' then least(50,model_policy.requests_day)
                        else model_policy.requests_day end) then return case when quota_reasons_v2 then 'skipped_daily_limit' else 'skipped_limit' end; end if;
  if model_policy.units_day is not null and units+coalesce((
      select sum(q.reserved_units) from smartcampus_private.assistant_usage_daily q
      where q.provider=p_provider and q.resource=f.metric and q.window_start>=f.daily_from
  ),0)>(case p_provider when 'cloudflare' then least(9000,model_policy.units_day)
                        else model_policy.units_day end) then return case when quota_reasons_v2 then 'skipped_daily_limit' else 'skipped_limit' end; end if;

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

create or replace function smartcampus_private.assistant_mark_external_dispatch(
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
  if o.routing_policy_version=2 and a.attempt_no is distinct from
      smartcampus_private.assistant_v2_next_attempt(o.id,p_provider,a.attempt_no,o.routing_fallback_permitted)
    then return 'operation_conflict'; end if;
  -- Never shift a hold to another provider minute. It would defeat the
  -- already-attested rolling budget (all provider/day frame boundaries align).
  if ts<a.sent_at or date_trunc('minute',ts,'UTC')<>date_trunc('minute',a.sent_at,'UTC') then
    return 'hold_expired';
  end if;
  if o.notice_version is null or o.notice_version is distinct from p_notice_version
      or o.source_fingerprint is distinct from p_source_fingerprint then return 'assistant_notice_changed'; end if;
  select * into cfg from smartcampus_private.assistant_config where config_key=1 for share;
  if not found or cfg.rollout='off' or (o.routing_policy_version=2 and cfg.rollout<>'allowlist')
      or (cfg.rollout='allowlist' and not exists (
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
  -- Recheck recipient isolation at mark, including policy changes after reserve.
  if p.recipient_id='cloudflare.glm47.flash.v2qa'
     and o.routing_policy_version<>2 then return 'route_unverified'; end if;
  if o.routing_policy_version=2 and not (
    p.synthetic_only and (
      (p_provider='cloudflare' and a.model='@cf/zai-org/glm-4.7-flash' and p.operator='Cloudflare')
      or (p_provider='openrouter' and a.model='z-ai/glm-5.3:free' and p.operator='decart/fp4')
    )
  ) then return 'route_unverified'; end if;
  if o.routing_policy_version=2 and not smartcampus_private.assistant_synthetic_fixture_allowed(o.document_id)
    then return 'skipped_policy'; end if;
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

commit;
