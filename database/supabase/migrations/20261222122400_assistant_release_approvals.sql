begin;
set local lock_timeout = '3s';

-- Owner-maintained operational evidence. Never store credentials, user data
-- or an unsigned provider configuration. The server verifies every capsule.
create table smartcampus_private.assistant_release_approvals (
  deployment_id text not null check (deployment_id ~ '^dpl_[A-Za-z0-9]{8,80}$'),
  purpose text not null check (purpose in ('issue','revoke')),
  sequence bigint not null check (sequence > 0),
  disabled boolean not null default false,
  capsule text,
  primary key (deployment_id,purpose,sequence),
  check ((disabled and capsule is null) or (
    not disabled and capsule is not null
    and octet_length(capsule) between 5 and 32768
    and capsule collate "C" ~ '^[A-Za-z0-9_-]+[.][A-Za-z0-9_-]+[.][A-Za-z0-9_-]+$'
  ))
);
alter table smartcampus_private.assistant_release_approvals enable row level security;
revoke all on smartcampus_private.assistant_release_approvals from public,anon,authenticated,service_role;

-- Internal write watermark. An atomic conflicting-row update is deliberate:
-- a concurrent lower sequence cannot slip past an older MVCC snapshot.
create table smartcampus_private.assistant_release_approval_watermarks (
  deployment_id text not null,
  purpose text not null,
  latest_sequence bigint not null,
  primary key (deployment_id,purpose),
  foreign key (deployment_id,purpose,latest_sequence)
    references smartcampus_private.assistant_release_approvals(deployment_id,purpose,sequence)
    deferrable initially deferred
);
alter table smartcampus_private.assistant_release_approval_watermarks enable row level security;
revoke all on smartcampus_private.assistant_release_approval_watermarks from public,anon,authenticated,service_role;

create function smartcampus_private.advance_assistant_release_approval() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
  insert into smartcampus_private.assistant_release_approval_watermarks
    (deployment_id,purpose,latest_sequence)
  values (new.deployment_id,new.purpose,new.sequence)
  on conflict (deployment_id,purpose) do update
     set latest_sequence=excluded.latest_sequence
     where assistant_release_approval_watermarks.latest_sequence < excluded.latest_sequence;
  if not found then
    raise exception using errcode='23514',message='release_approval_sequence_not_increasing';
  end if;
  return new;
end
$$;
create trigger enforce_assistant_release_approval_sequence
before insert on smartcampus_private.assistant_release_approvals
for each row execute function smartcampus_private.advance_assistant_release_approval();

create function smartcampus_private.keep_assistant_release_approval_history() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
  raise exception using errcode='55000',message='release_approval_history_is_append_only';
end
$$;
create trigger keep_assistant_release_approval_history
before update or delete or truncate on smartcampus_private.assistant_release_approvals
for each statement execute function smartcampus_private.keep_assistant_release_approval_history();
create trigger keep_assistant_release_approval_watermarks
before delete or truncate on smartcampus_private.assistant_release_approval_watermarks
for each statement execute function smartcampus_private.keep_assistant_release_approval_history();
revoke all on function smartcampus_private.advance_assistant_release_approval(),
  smartcampus_private.keep_assistant_release_approval_history() from public,anon,authenticated,service_role;

-- Authentication claims must come from the existing verified server request;
-- there is no browser grant and there is no listing or historical reader.
-- Call in a fresh READ COMMITTED workspace transaction. 'revoke' deliberately
-- remains readable while rollout is off and after the base consent is withdrawn.
create function smartcampus_private.assistant_read_release_approval(
  p_deployment_id text,p_purpose text
) returns table(sequence bigint,disabled boolean,capsule text)
language plpgsql stable security definer set search_path='' as $$
declare
  actor uuid;
begin
  if current_setting('role',true) is distinct from 'smartcampus_workspace_api'
     or current_setting('transaction_isolation',true) is distinct from 'read committed'
     or p_purpose is null or p_purpose not in ('issue','revoke')
     or p_deployment_id is null or length(p_deployment_id)>84
     or p_deployment_id collate "C" !~ '^dpl_[A-Za-z0-9]{8,80}$'
  then return; end if;

  actor:=auth.uid();
  if actor is null
     or current_setting('request.jwt.claim.sub',true) is distinct from actor::text
     or (auth.jwt()->>'sub') is distinct from actor::text
     or smartcampus_private.workspace_access_status() is distinct from 'active'
     or not exists(select from public.auth_profiles p where p.owner_key=actor and p.account_status='active')
  then return; end if;

  if p_purpose='issue' and (
      public.current_user_has_active_consent() is not true
      or not exists(
        select from smartcampus_private.assistant_config cfg
        where cfg.config_key=1 and (cfg.rollout='all' or
          (cfg.rollout='allowlist' and exists (
            select from smartcampus_private.assistant_allowlist a
            where a.owner_key=actor and a.expires_at>statement_timestamp()
          )))
      )
  ) then return; end if;

  -- An explicit disabled/expired/bad latest approval is never filtered out.
  -- Presenting an invalid latest capsule to a verifier is a denial, not a
  -- reason to read a previous sequence. No body leaves the server in logs/UI.
  return query
    select a.sequence,a.disabled,a.capsule
    from smartcampus_private.assistant_release_approvals a
    where a.deployment_id=p_deployment_id and a.purpose=p_purpose
    order by a.sequence desc
    limit 1;
end
$$;
revoke all on function smartcampus_private.assistant_read_release_approval(text,text)
  from public,anon,authenticated,service_role;

create function smartcampus_private.configure_assistant_release_approval_grants() returns void
language plpgsql security invoker set search_path='' as $$
begin
  if to_regrole('smartcampus_workspace_api') is not null then
    revoke all on smartcampus_private.assistant_release_approvals,
      smartcampus_private.assistant_release_approval_watermarks from smartcampus_workspace_api;
    revoke all on function smartcampus_private.advance_assistant_release_approval(),
      smartcampus_private.keep_assistant_release_approval_history(),
      smartcampus_private.configure_assistant_release_approval_grants() from smartcampus_workspace_api;
    grant execute on function smartcampus_private.assistant_read_release_approval(text,text)
      to smartcampus_workspace_api;
  end if;
end
$$;
revoke all on function smartcampus_private.configure_assistant_release_approval_grants()
  from public,anon,authenticated,service_role;
select smartcampus_private.configure_assistant_release_approval_grants();
commit;
