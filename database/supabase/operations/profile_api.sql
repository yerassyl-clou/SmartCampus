-- Install after the profile migration and workspace role provisioning.
-- Keep the existing API role, owner UPDATE policy and Auth grants intact.
begin;
set local lock_timeout = '3s';
grant update(name_override) on public.auth_profiles to smartcampus_workspace_api;

-- Return only the requested presentation fields. A non-owner lookup must
-- belong to the frozen roster already authorized by the report route.
create function smartcampus_private.profile_names(ids uuid[], snapshot uuid)
returns table(account_id uuid, manual_name text, google_name text)
language sql stable security definer set search_path = '' as $$
  select p.owner_key, p.name_override,
    coalesce(nullif(btrim(g.identity_data->>'full_name'), ''), g.identity_data->>'name')
  from public.auth_profiles p
  join auth.users u on u.id=p.owner_key
  join auth.identities g on g.user_id=u.id and g.provider='google'
  left join smartcampus_private.launch_participants l on l.owner_key=p.owner_key
  where p.owner_key=any(ids) and cardinality(ids) between 1 and 100
    and (select smartcampus_private.workspace_access_status())='active'
    and ((snapshot is null and p.owner_key=auth.uid())
      or (snapshot is not null and (select smartcampus_private.api_operator())
        and not p.is_admin and p.account_class='registered' and exists (
          select from smartcampus_private.report_accounts a
          join smartcampus_private.report_extensions e using(snapshot_id)
          where a.snapshot_id=snapshot and a.account_id=p.owner_key
            and e.run_id is not distinct from l.run_id)))
    and p.account_status='active' and u.deleted_at is null
    and u.email_confirmed_at<=statement_timestamp()
    and (u.banned_until is null or u.banned_until<=statement_timestamp())
    and (l.owner_key is null or (l.active and l.google_email=lower(u.email)
      and l.issuer=auth.jwt()->>'iss' and p.is_admin=(l.role='operator')))
    and g.identity_data->'email_verified'='true'::jsonb
    and lower(g.identity_data->>'email')=lower(u.email)
    and nullif(g.identity_data->>'sub','') is not null
    and not exists (select from auth.identities other where other.user_id=u.id
                    and other.provider not in ('email','google'))
$$;
revoke all on function smartcampus_private.profile_names(uuid[],uuid)
  from public,anon,authenticated,service_role;
grant execute on function smartcampus_private.profile_names(uuid[],uuid) to smartcampus_workspace_api;
commit;
