-- Install after the profile migration and workspace role provisioning.
-- Keep the existing API role, owner UPDATE policy and Auth grants intact.
begin;
set local lock_timeout = '3s';
grant update(name_override) on public.auth_profiles to smartcampus_workspace_api;

-- Return only the requested presentation fields. A non-owner lookup must
-- belong to the frozen roster already authorized by the report route.
create function smartcampus_private.profile_names(ids uuid[], snapshot uuid)
returns table(account_id uuid, manual_name text, google_name text)
language plpgsql stable security definer set search_path = '' as $$
declare
  admission text := 'preview';
begin
  if cardinality(ids) not between 1 and 100
     or smartcampus_private.workspace_access_status() is distinct from 'active' then
    return;
  end if;
  if snapshot is not null then
    if smartcampus_private.api_operator() is not true then return; end if;
    -- Production alone installs the admission policy. Read it once per page.
    if to_regclass('smartcampus_private.production_admission') is not null then
      select mode into admission from smartcampus_private.production_admission
      where issuer=auth.jwt()->>'iss';
    end if;
  end if;
  return query
  select p.owner_key, p.name_override,
    coalesce(nullif(btrim(g.identity_data->>'full_name'), ''), g.identity_data->>'name')
  from public.auth_profiles p
  join auth.users u on u.id=p.owner_key
  join auth.identities g on g.user_id=u.id and g.provider='google'
  left join smartcampus_private.launch_participants l on l.owner_key=p.owner_key
  where p.owner_key=any(ids)
    and p.account_status='active' and u.deleted_at is null
    and u.email_confirmed_at<=statement_timestamp()
    and (u.banned_until is null or u.banned_until<=statement_timestamp())
    and g.identity_data->'email_verified'='true'::jsonb
    and lower(g.identity_data->>'email')=lower(u.email)
    and nullif(g.identity_data->>'sub','') is not null
    and not exists (select from auth.identities other where other.user_id=u.id
                    and other.provider not in ('email','google'))
    and case when snapshot is null then p.owner_key=auth.uid()
    else not p.is_admin and p.account_class='registered' and exists (
      select from smartcampus_private.report_accounts a
      join smartcampus_private.report_extensions e using(snapshot_id)
      join public.metric_report_snapshots s using(snapshot_id)
      where a.snapshot_id=snapshot and a.account_id=p.owner_key
        and e.run_id is not distinct from l.run_id
        and case
          when l.owner_key is not null then l.active and l.role='student'
            and l.google_email=lower(u.email) and l.issuer=auth.jwt()->>'iss'
          when admission='preview' then exists (
            select from smartcampus_private.workspace_owner w where w.owner_key=p.owner_key
              and w.google_email=lower(u.email) and w.issuer=auth.jwt()->>'iss')
          else admission in ('open','existing') and s.release_id=public.current_verified_producer_release()
            and not exists (select from public.operator_acl where owner_key=p.owner_key)
            and not exists (select from smartcampus_private.workspace_owner where
                            owner_key=p.owner_key or google_email=lower(u.email))
            and not exists (select from smartcampus_private.launch_participants where google_email=lower(u.email))
            and (admission='open' or exists (
              select from public.workspace_release_accounts m
              join public.signup_admissions sa on sa.identity_key=m.owner_key
              where m.owner_key=p.owner_key and m.workspace_id=s.workspace_id
                and m.verified_at<=statement_timestamp() and sa.state='admitted'))
        end
    ) end;
end;
$$;
revoke all on function smartcampus_private.profile_names(uuid[],uuid)
  from public,anon,authenticated,service_role;
grant execute on function smartcampus_private.profile_names(uuid[],uuid) to smartcampus_workspace_api;
commit;
