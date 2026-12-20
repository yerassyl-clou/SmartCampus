-- Install only with a tested identity cleanup worker. No Auth administration grants.
begin;
create function smartcampus_private.api_account_cleanup_allowed()
returns boolean language sql stable security definer set search_path='' as $$
  select public.current_user_has_active_consent() and exists (
    select from smartcampus_private.launch_participants l
    join public.auth_profiles p using(owner_key)
    where l.owner_key=auth.uid() and l.active and l.role='student' and not p.is_admin
      and p.account_class='registered'
      and not exists (select from smartcampus_private.workspace_owner w where w.owner_key=l.owner_key)
  )
$$;
revoke all on function smartcampus_private.api_account_cleanup_allowed() from public,anon,authenticated,service_role;
grant execute on function smartcampus_private.api_account_cleanup_allowed() to smartcampus_workspace_api;
commit;
