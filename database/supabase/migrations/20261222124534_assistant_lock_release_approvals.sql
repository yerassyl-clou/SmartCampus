begin;
set local lock_timeout='3s';

-- Use only inside an existing fresh workspace phase, after current owner,
-- assistant consent and exact document checks, and immediately before the
-- dispatch marker or successful publication. The application verifies the
-- purpose-limited signed capsules and their expiry before passing sequences.
-- This SQL lock serializes both approved sequences against appended disables/
-- supersession; it never returns the signed instructions.
create function smartcampus_private.assistant_lock_release_approvals(
  p_deployment_id text,p_issue_sequence bigint,p_revoke_sequence bigint
) returns boolean language plpgsql volatile security definer set search_path='' as $$
declare
  actor uuid;
  rollout_mode text;
  invite_expiry timestamptz;
  live_issue bigint;
  live_revoke bigint;
begin
  if current_setting('role',true) is distinct from 'smartcampus_workspace_api'
     or current_setting('transaction_isolation',true) is distinct from 'read committed'
     or p_deployment_id is null or length(p_deployment_id)>84
     or p_deployment_id collate "C" !~ '^dpl_[A-Za-z0-9]{8,80}$'
     or p_issue_sequence is null or p_issue_sequence<=0
     or p_revoke_sequence is null or p_revoke_sequence<=0
  then return false; end if;

  actor:=auth.uid();
  if actor is null
     or current_setting('request.jwt.claim.sub',true) is distinct from actor::text
     or (auth.jwt()->>'sub') is distinct from actor::text
     or smartcampus_private.workspace_access_status() is distinct from 'active'
     or public.current_user_has_active_consent() is not true
     or not exists(select from public.auth_profiles p where p.owner_key=actor and p.account_status='active')
  then return false; end if;

  select c.rollout into rollout_mode from smartcampus_private.assistant_config c
    where c.config_key=1 for share;
  if rollout_mode is null or rollout_mode not in ('all','allowlist') then return false; end if;
  if rollout_mode='allowlist' then
    select a.expires_at into invite_expiry from smartcampus_private.assistant_allowlist a
      where a.owner_key=actor for share;
    if invite_expiry is null or invite_expiry<=clock_timestamp() then return false; end if;
  end if;

  -- Keep the SQL write order configuration -> issue -> revoke. Share locks
  -- coexist for readers but conflict with the append trigger's watermark update.
  -- Do not predicate the lock on latest_sequence: PostgreSQL must fetch the
  -- updated row after any wait and compare the expected value afterwards.
  select w.latest_sequence into live_issue
    from smartcampus_private.assistant_release_approval_watermarks w
    where w.deployment_id=p_deployment_id and w.purpose='issue' for share;
  if live_issue is distinct from p_issue_sequence then return false; end if;
  select w.latest_sequence into live_revoke
    from smartcampus_private.assistant_release_approval_watermarks w
    where w.deployment_id=p_deployment_id and w.purpose='revoke' for share;
  if live_revoke is distinct from p_revoke_sequence then return false; end if;

  -- Rows are append-only and anchored by the now-locked watermarks. Check
  -- allowlist time again after the watermark waits; do not renew an expiry.
  return (rollout_mode='all' or invite_expiry>clock_timestamp())
     and public.current_user_has_active_consent() is true
     and exists(
       select from smartcampus_private.assistant_release_approvals a
       where a.deployment_id=p_deployment_id and a.purpose='issue'
         and a.sequence=live_issue and not a.disabled and a.capsule is not null
     )
     and exists(
       select from smartcampus_private.assistant_release_approvals a
       where a.deployment_id=p_deployment_id and a.purpose='revoke'
         and a.sequence=live_revoke and not a.disabled and a.capsule is not null
     );
end
$$;
revoke all on function smartcampus_private.assistant_lock_release_approvals(text,bigint,bigint)
  from public,anon,authenticated,service_role;

create function smartcampus_private.configure_assistant_release_lock_grants() returns void
language plpgsql security invoker set search_path='' as $$
begin
  if to_regrole('smartcampus_workspace_api') is not null then
    revoke all on function smartcampus_private.configure_assistant_release_lock_grants()
      from smartcampus_workspace_api;
    grant execute on function smartcampus_private.assistant_lock_release_approvals(text,bigint,bigint)
      to smartcampus_workspace_api;
  end if;
end
$$;
revoke all on function smartcampus_private.configure_assistant_release_lock_grants()
  from public,anon,authenticated,service_role;
select smartcampus_private.configure_assistant_release_lock_grants();
commit;
