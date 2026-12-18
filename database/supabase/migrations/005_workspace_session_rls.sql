begin;

drop policy if exists auth_profile_owner_read on public.auth_profiles;
create policy auth_profile_owner_read on public.auth_profiles
  for select to authenticated using (
    owner_key = (select auth.uid())
    and account_status = 'active'
    and (select smartcampus_private.workspace_access_status()) = 'active'
  );

create or replace function public.workspace_session_access()
returns text
language plpgsql
stable
security invoker
set search_path = ''
as $$
declare
  v_access text := smartcampus_private.workspace_access_status();
begin
  if v_access = 'active' and not exists (
    select 1 from public.auth_profiles profile where profile.owner_key = auth.uid()
  ) then
    return 'denied';
  end if;
  return v_access;
end;
$$;

-- Course content, upload intents, and private object policies already require
-- current consent. The session check also gates those policy and RPC paths.
create or replace function public.current_user_has_active_consent()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select smartcampus_private.workspace_access_status() = 'active' and exists (
    select 1
    from public.auth_profiles profile
    join public.consent_policy policy on policy.policy_key = 1
    where profile.owner_key = auth.uid()
      and profile.account_status = 'active'
      and profile.verified_consent
      and profile.consent_version = policy.current_version
      and profile.consent_accepted_at is not null
  );
$$;

create or replace function public.accept_current_user_consent(p_version text)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_owner_key uuid := auth.uid();
  v_version text := nullif(btrim(p_version), '');
  v_current_version text;
begin
  if v_owner_key is null or smartcampus_private.workspace_access_status() <> 'active' then
    raise exception using errcode = '42501', message = 'active_workspace_session_required';
  end if;
  if v_version is null or char_length(v_version) > 80 then
    raise exception using errcode = '22023', message = 'invalid_consent_version';
  end if;

  select policy.current_version into v_current_version
  from public.consent_policy policy
  where policy.policy_key = 1;
  if v_version is distinct from v_current_version then
    raise exception using errcode = '22023', message = 'consent_version_not_current';
  end if;

  update public.auth_profiles
  set verified_consent = true,
      consent_version = v_version,
      consent_accepted_at = clock_timestamp(),
      updated_at = clock_timestamp()
  where owner_key = v_owner_key and account_status = 'active';

  if not found then
    raise exception using errcode = '42501', message = 'active_profile_required';
  end if;
end;
$$;

commit;
