begin;
set local lock_timeout='3s';

-- An independent, fail-closed surface. Never seed provider evidence or widen existing grants.
create table smartcampus_private.assistant_config (
  config_key smallint primary key default 1 check (config_key=1),
  rollout text not null default 'off' check (rollout in ('off','allowlist','all')),
  notice_version text not null default 'assistant-v1' check (notice_version ~ '^[A-Za-z0-9._-]{1,48}$'),
  updated_at timestamptz not null default clock_timestamp()
);
insert into smartcampus_private.assistant_config (config_key) values (1);

create table smartcampus_private.assistant_provider_policy (
  provider text primary key check (provider in ('openrouter','gemini','cloudflare','groq')),
  model text not null,
  operator text not null check (length(operator) between 1 and 120),
  recipient_id text not null check (recipient_id ~ '^[a-z0-9][a-z0-9._/-]{0,95}$'),
  approved boolean not null default false,
  synthetic_only boolean not null default true,
  verified_free boolean not null default false,
  privacy_verified boolean not null default false,
  account_verified boolean not null default false,
  valid_until timestamptz not null,
  quota_scope text not null check (quota_scope ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
  max_input_tokens integer not null check (max_input_tokens between 1 and 2000000),
  context_tokens integer not null check (context_tokens between max_input_tokens and 2000000),
  max_output_tokens integer not null check (max_output_tokens between 1 and 2000),
  requests_minute integer check (requests_minute between 1 and 100000),
  requests_day integer check (requests_day between 1 and 100000),
  input_tokens_minute integer check (input_tokens_minute between 1 and 100000000),
  units_day bigint check (units_day between 1 and 1000000000),
  check (not approved or (verified_free and privacy_verified and account_verified)),
  check (
    (provider='openrouter' and model in ('z-ai/glm-5.3:free','nvidia/nemotron-3.5-super-vl:free'))
    or (provider='gemini' and model='gemini-3.1-flash-lite' and synthetic_only)
    or (provider='cloudflare' and model='@cf/zai-org/glm-4.7-flash')
    or (provider='groq' and model='openai/gpt-oss-120b')
  )
);

create table smartcampus_private.assistant_allowlist (
  owner_key uuid primary key references public.auth_profiles(owner_key) on delete cascade,
  expires_at timestamptz not null,
  synthetic boolean not null default false
);

create table smartcampus_private.assistant_consents (
  owner_key uuid not null references public.auth_profiles(owner_key) on delete cascade,
  notice_version text not null check (notice_version ~ '^[A-Za-z0-9._-]{1,48}$'),
  recipients text[] not null check (cardinality(recipients) between 1 and 4
    and array_position(recipients,null) is null),
  include_recent_context boolean not null default false,
  include_tasks boolean not null default false,
  accepted_at timestamptz not null default clock_timestamp(),
  revoked_at timestamptz check (revoked_at is null or revoked_at >= accepted_at),
  primary key (owner_key,notice_version)
);

create table smartcampus_private.assistant_operations (
  id uuid primary key default gen_random_uuid(),
  owner_key uuid not null references public.auth_profiles(owner_key) on delete cascade,
  operation_key uuid not null,
  thread_id uuid,
  document_id uuid,
  state text not null default 'pending' check (state in
    ('pending','sending','succeeded','failed','cancelled','uncertain')),
  created_at timestamptz not null default clock_timestamp(),
  first_sent_at timestamptz,
  day_almaty date generated always as ((first_sent_at at time zone 'Asia/Almaty')::date) stored,
  lease_until timestamptz not null default (clock_timestamp()+interval '3 minutes'),
  message_id uuid references public.messages(id) on delete set null,
  error_class text check (error_class ~ '^[a-z][a-z0-9_]{0,63}$'),
  request_fingerprint text not null check (request_fingerprint ~ '^[a-f0-9]{64}$'),
  source_fingerprint text not null check (source_fingerprint ~ '^[a-f0-9]{64}$'),
  unique (owner_key,operation_key),
  foreign key (owner_key,operation_key)
    references smartcampus_private.workspace_requests(owner_key,operation_id) on delete cascade
    deferrable initially deferred,
  foreign key (owner_key,thread_id)
    references public.threads(owner_key,id) on delete set null (thread_id),
  foreign key (owner_key,document_id)
    references public.documents(owner_key,id) on delete set null (document_id)
);
create index assistant_operations_burst_idx on smartcampus_private.assistant_operations(owner_key,created_at desc);
create index assistant_operations_daily_idx on smartcampus_private.assistant_operations(owner_key,day_almaty)
  where first_sent_at is not null;
create index assistant_operations_pending_idx on smartcampus_private.assistant_operations(lease_until)
  where state in ('pending','sending');
create index assistant_operations_thread_idx on smartcampus_private.assistant_operations(owner_key,thread_id);
create index assistant_operations_document_idx on smartcampus_private.assistant_operations(owner_key,document_id);
create index assistant_operations_message_idx on smartcampus_private.assistant_operations(message_id)
  where message_id is not null;

create table smartcampus_private.assistant_attempts (
  operation_id uuid not null references smartcampus_private.assistant_operations(id) on delete cascade,
  attempt_no smallint not null check (attempt_no between 1 and 4),
  provider text not null check (provider in ('openrouter','gemini','cloudflare','groq')),
  model text not null check (length(model) between 1 and 120),
  quota_scope text not null check (quota_scope ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
  status text not null check (status in
    ('sending','succeeded','rejected','blocked','invalid','uncertain')),
  created_at timestamptz not null default clock_timestamp(),
  sent_at timestamptz not null default clock_timestamp(),
  settled_at timestamptz,
  day_utc date generated always as ((sent_at at time zone 'UTC')::date) stored,
  reserved_units bigint not null check (reserved_units between 1 and 1000000000),
  estimated_input_tokens integer not null check (estimated_input_tokens between 1 and 2000000),
  max_output_tokens integer not null check (max_output_tokens between 1 and 2000),
  input_tokens integer check (input_tokens between 0 and 4000000),
  output_tokens integer check (output_tokens between 0 and 4000000),
  actual_units bigint check (actual_units between 0 and 1000000000),
  latency_ms integer check (latency_ms between 0 and 600000),
  error_class text check (error_class ~ '^[a-z][a-z0-9_]{0,63}$'),
  groq_operation_id uuid,
  primary key (operation_id,attempt_no),
  unique (operation_id,provider),
  unique (groq_operation_id),
  check ((provider='groq')=(groq_operation_id is not null)),
  check ((status='sending')=(settled_at is null))
);
create index assistant_attempts_capacity_idx
  on smartcampus_private.assistant_attempts(provider,quota_scope,sent_at desc);

-- No owning-account FK: loss of a document/account must not reset shared usage.
-- Rows hold only provider aggregates, never user, question, or document content.
create table smartcampus_private.assistant_usage_daily (
  provider text not null check (provider in ('openrouter','gemini','cloudflare')),
  quota_scope text not null check (quota_scope ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
  resource text not null check (resource in ('requests','input_tokens','neurons','combined_tokens')),
  window_start timestamptz not null,
  window_end timestamptz not null check (window_end>window_start),
  reserved_units bigint not null default 0 check (reserved_units>=0),
  actual_units bigint not null default 0 check (actual_units>=0),
  updated_at timestamptz not null default clock_timestamp(),
  primary key (provider,quota_scope,resource,window_start)
);

do $tables$
declare t text;
begin
  foreach t in array array['assistant_config','assistant_provider_policy','assistant_allowlist','assistant_consents',
    'assistant_operations','assistant_attempts','assistant_usage_daily'] loop
    execute format('alter table smartcampus_private.%I enable row level security',t);
    execute format('revoke all on smartcampus_private.%I from public,anon,authenticated,service_role',t);
  end loop;
end $tables$;

-- Existing app transaction locks the authenticated owner's profile before calling these
-- functions. Lock order: existing profile, assistant lock, then assistant state/usage.
-- Only a verified regular server role can take an assistant slot, not PostgREST roles.
create function smartcampus_private.assistant_claim_slot() returns text
language plpgsql security definer set search_path='' as $$
declare
  ts timestamptz;
  actor uuid:=auth.uid();
  local_day date;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and actor is not null and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  ts:=pg_catalog.clock_timestamp();
  local_day:=(ts at time zone 'Asia/Almaty')::date;
  if exists(select 1 from smartcampus_private.assistant_operations
      where owner_key=actor and state in ('pending','sending') and lease_until>ts) then
    return 'send_pending';
  end if;
  if (select count(*) from smartcampus_private.assistant_operations
      where state in ('pending','sending') and lease_until>ts)>=2 then
    return 'assistant_busy';
  end if;
  if (select count(*) from smartcampus_private.assistant_operations
      where owner_key=actor and created_at>ts-interval '60 seconds')>=5 then
    return 'assistant_rate_limit';
  end if;
  if (select count(*) from smartcampus_private.assistant_operations
      where owner_key=actor and day_almaty=local_day and first_sent_at is not null)>=15 then
    return 'assistant_daily_limit';
  end if;
  return 'ok';
end
$$;

-- An expired send can have reached the third party. Close it as uncertain exactly
-- once and never refund by deleting the attempt. The shared budget keeps its hold.
-- A lease with no committed send is released without consuming a user's daily use.
create function smartcampus_private.assistant_sweep() returns integer
language plpgsql security definer set search_path='' as $$
declare
  ts timestamptz;
  changed integer;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and auth.uid() is not null and smartcampus_private.workspace_access_status()='active',false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  ts:=pg_catalog.clock_timestamp();
  with expired as (
    select id from smartcampus_private.assistant_operations
    where state in ('pending','sending') and lease_until<=ts
    order by lease_until limit 50 for update skip locked
  ), checked as (
    update smartcampus_private.assistant_attempts a
    set status='uncertain',settled_at=ts,error_class='dispatch_interrupted'
    from expired e where a.operation_id=e.id and a.status='sending'
    returning a.operation_id
  )
  update smartcampus_private.assistant_operations o
  set state=case when exists(select 1 from checked c where c.operation_id=o.id) then 'uncertain' else 'cancelled' end,
      error_class=case when exists(select 1 from checked c where c.operation_id=o.id)
                  then 'dispatch_interrupted' else 'lease_expired' end
  from expired e where o.id=e.id;
  get diagnostics changed=ROW_COUNT;
  return changed;
end
$$;
revoke all on function smartcampus_private.assistant_claim_slot(),smartcampus_private.assistant_sweep()
  from public,anon,authenticated,service_role;

-- Deployment groups are created at different points in hosted and fresh-local
-- provisioning. Run this helper as migration owner, never as the application.
create function smartcampus_private.configure_assistant_api_grants() returns void
language plpgsql security invoker set search_path='' as $$
begin
  if to_regrole('smartcampus_workspace_api') is null then
    return;
  end if;
  grant select on smartcampus_private.assistant_config,smartcampus_private.assistant_provider_policy,
    smartcampus_private.assistant_allowlist to smartcampus_workspace_api;
  grant select,insert,update(recipients,include_recent_context,include_tasks,accepted_at,revoked_at)
    on smartcampus_private.assistant_consents to smartcampus_workspace_api;
  grant select,insert,update(state,first_sent_at,lease_until,message_id,error_class)
    on smartcampus_private.assistant_operations to smartcampus_workspace_api;
  grant select,insert,update(status,settled_at,input_tokens,output_tokens,actual_units,latency_ms,error_class)
    on smartcampus_private.assistant_attempts to smartcampus_workspace_api;
  grant execute on function smartcampus_private.assistant_claim_slot(),smartcampus_private.assistant_sweep()
    to smartcampus_workspace_api;
  if not exists(select 1 from pg_catalog.pg_policies where schemaname='smartcampus_private'
      and tablename='assistant_config' and policyname='assistant_api_read') then
    create policy assistant_api_read on smartcampus_private.assistant_config
      for select to smartcampus_workspace_api using (auth.uid() is not null
        and smartcampus_private.workspace_access_status()='active');
    create policy assistant_api_read on smartcampus_private.assistant_provider_policy
      for select to smartcampus_workspace_api using (auth.uid() is not null
        and smartcampus_private.workspace_access_status()='active');
    create policy assistant_api_read on smartcampus_private.assistant_allowlist
      for select to smartcampus_workspace_api using (owner_key=auth.uid()
        and smartcampus_private.workspace_access_status()='active');
    create policy assistant_api_read on smartcampus_private.assistant_consents
      for select to smartcampus_workspace_api using (owner_key=auth.uid()
        and smartcampus_private.workspace_access_status()='active');
    create policy assistant_api_accept on smartcampus_private.assistant_consents
      for insert to smartcampus_workspace_api with check (owner_key=auth.uid()
        and public.current_user_has_active_consent());
    create policy assistant_api_change on smartcampus_private.assistant_consents
      for update to smartcampus_workspace_api
      using (owner_key=auth.uid() and smartcampus_private.workspace_access_status()='active')
      with check (owner_key=auth.uid() and smartcampus_private.workspace_access_status()='active'
        and (revoked_at is not null or public.current_user_has_active_consent()));
    create policy assistant_api_scope on smartcampus_private.assistant_operations
      for all to smartcampus_workspace_api
      using (owner_key=auth.uid() and public.current_user_has_active_consent())
      with check (owner_key=auth.uid() and public.current_user_has_active_consent());
    create policy assistant_api_scope on smartcampus_private.assistant_attempts
      for all to smartcampus_workspace_api using (
        exists(select 1 from smartcampus_private.assistant_operations o where o.id=operation_id
          and o.owner_key=auth.uid()))
      with check (
        exists(select 1 from smartcampus_private.assistant_operations o where o.id=operation_id
          and o.owner_key=auth.uid()));
  end if;
end
$$;
revoke all on function smartcampus_private.configure_assistant_api_grants()
  from public,anon,authenticated,service_role;
select smartcampus_private.configure_assistant_api_grants();
commit;
