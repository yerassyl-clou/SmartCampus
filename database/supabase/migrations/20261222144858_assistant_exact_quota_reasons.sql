begin;
set local lock_timeout='3s';

-- Replace only the private hold implementation, preserving its privileges,
-- grant identity, admission rules and accounting. The already-installed restricted
-- wrapper returns its safe scalar unchanged. Old servers never opt in to the
-- new reason formats and still receive skipped_limit. The transaction-local
-- internal flag selects vocabulary only, never limits or dispatch permission.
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
      or p_input+p_output>model_policy.context_tokens then return case when quota_reasons_v2 then 'skipped_context_limit' else 'skipped_limit' end; end if;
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
commit;
