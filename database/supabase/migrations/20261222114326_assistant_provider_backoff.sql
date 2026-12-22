begin;
set local lock_timeout='3s';

create table smartcampus_private.assistant_provider_backoff (
  provider text primary key check (provider in ('openrouter','cloudflare')),
  model text not null,
  operator text not null,
  quota_scope text not null,
  policy_valid_until timestamptz not null,
  until_at timestamptz,
  auth_disabled boolean not null default false,
  check (auth_disabled or until_at is not null)
);
alter table smartcampus_private.assistant_provider_backoff enable row level security;
revoke all on smartcampus_private.assistant_provider_backoff from public,anon,authenticated,service_role;

-- Only a verified, live workspace actor with an existing owned operation
-- sees whether the fixed route is backlogged. No clocks, IDs or policy facts
-- are disclosed by the error string.
create function smartcampus_private.assistant_external_backoff_state(p_operation uuid,p_provider text)
returns text language plpgsql stable security definer set search_path='' as $$
declare actor uuid:=auth.uid();
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api' and actor is not null
      and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  if p_provider is null or p_provider not in ('openrouter','cloudflare') then return 'route_unverified'; end if;
  if not exists(select 1 from smartcampus_private.assistant_operations
    where id=p_operation and owner_key=actor and state in ('pending','sending')
      and lease_until>clock_timestamp()) then return 'operation_conflict'; end if;
  if exists(select 1 from smartcampus_private.assistant_provider_backoff b
    join smartcampus_private.assistant_provider_policy p
      on (p.provider,p.model,p.operator,p.quota_scope,p.valid_until)=
        (b.provider,b.model,b.operator,b.quota_scope,b.policy_valid_until)
    where b.provider=p_provider and (b.auth_disabled or b.until_at>clock_timestamp()))
  then return 'cooldown'; end if;
  return 'ok';
end
$$;
revoke all on function smartcampus_private.assistant_external_backoff_state(uuid,text)
  from public,anon,authenticated,service_role;

-- Mutate only after a committed, owned, classified rejection. Retry-After
-- is bounded and anchored to the original settlement, so repeat calls never
-- extend the wait. Auth failures pause only the exact policy snapshot until
-- a trusted operator re-verifies it (or clears the pause).
create function smartcampus_private.assistant_note_external_backoff(
  p_operation uuid,p_provider text,p_kind text,p_seconds integer)
returns text language plpgsql security definer set search_path='' as $$
declare
  actor uuid:=auth.uid();
  a record;
  p smartcampus_private.assistant_provider_policy%rowtype;
  until_time timestamptz;
  disabled boolean;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api' and actor is not null
      and smartcampus_private.workspace_access_status()='active',false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  if p_provider is null or p_provider not in ('openrouter','cloudflare')
    or p_kind is null or p_kind not in ('retry_after','auth')
    or (p_kind='retry_after' and (p_seconds is null or p_seconds not between 1 and 86400))
    or (p_kind='auth' and p_seconds is not null) then return 'ignored'; end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  select t.model,t.quota_scope,t.settled_at,t.error_class into a
  from smartcampus_private.assistant_attempts t
  join smartcampus_private.assistant_operations o on o.id=t.operation_id
  where t.operation_id=p_operation and t.provider=p_provider and o.owner_key=actor
    and o.state='sending' and o.lease_until>clock_timestamp() and t.status='rejected'
    and t.dispatch_marked_at is not null and t.settled_at is not null;
  if not found then return 'ignored'; end if;
  disabled:=p_kind='auth';
  if disabled and a.error_class is distinct from 'auth'
    or not disabled and a.error_class not in ('rate_limit','provider_unavailable') then
    return 'ignored';
  end if;
  select * into p from smartcampus_private.assistant_provider_policy
    where provider=p_provider and model=a.model and quota_scope=a.quota_scope
      and approved and verified_free and privacy_verified and account_verified
      and valid_until>clock_timestamp() for share;
  if not found then return 'ignored'; end if;
  until_time:=case when disabled then null else a.settled_at+make_interval(secs=>p_seconds) end;
  if not disabled and until_time<=clock_timestamp() then return 'ignored'; end if;
  insert into smartcampus_private.assistant_provider_backoff(provider,model,operator,quota_scope,
    policy_valid_until,until_at,auth_disabled)
  values(p_provider,p.model,p.operator,p.quota_scope,p.valid_until,until_time,disabled)
  on conflict(provider) do update set
    model=excluded.model,operator=excluded.operator,quota_scope=excluded.quota_scope,
    policy_valid_until=excluded.policy_valid_until,
    until_at=case when (assistant_provider_backoff.model,assistant_provider_backoff.operator,
                       assistant_provider_backoff.quota_scope,assistant_provider_backoff.policy_valid_until)=
                       (excluded.model,excluded.operator,excluded.quota_scope,excluded.policy_valid_until)
      then greatest(assistant_provider_backoff.until_at,excluded.until_at) else excluded.until_at end,
    auth_disabled=case when (assistant_provider_backoff.model,assistant_provider_backoff.operator,
                             assistant_provider_backoff.quota_scope,assistant_provider_backoff.policy_valid_until)=
                             (excluded.model,excluded.operator,excluded.quota_scope,excluded.policy_valid_until)
      then assistant_provider_backoff.auth_disabled or excluded.auth_disabled else excluded.auth_disabled end;
  return 'ok';
end
$$;
revoke all on function smartcampus_private.assistant_note_external_backoff(uuid,text,text,integer)
  from public,anon,authenticated,service_role;

create function smartcampus_private.configure_assistant_backoff_grants() returns void
language plpgsql security invoker set search_path='' as $$
begin
  if to_regrole('smartcampus_workspace_api') is not null then
    grant execute on function smartcampus_private.assistant_external_backoff_state(uuid,text),
      smartcampus_private.assistant_note_external_backoff(uuid,text,text,integer)
      to smartcampus_workspace_api;
  end if;
end
$$;
revoke all on function smartcampus_private.configure_assistant_backoff_grants()
  from public,anon,authenticated,service_role;
select smartcampus_private.configure_assistant_backoff_grants();
commit;
