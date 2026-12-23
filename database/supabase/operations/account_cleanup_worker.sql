-- Optional hosted worker schema. Install after the normal workspace schema and
-- role provisioning, initially closed. No scheduling, credentials, role change,
-- account deletion, admission change, or backup changes are performed here.
begin;

create table if not exists smartcampus_private.account_cleanup_control (
  singleton boolean primary key default true check (singleton),
  policy_revision text check (policy_revision = 'account-erasure-v1'),
  admission_mode text not null default 'closed'
    check (admission_mode in ('closed','qa_allowlist','students')),
  heartbeat_at timestamptz,
  check (admission_mode = 'closed' or policy_revision is not null)
);
create table if not exists smartcampus_private.account_cleanup_qa (
  owner_key uuid primary key references auth.users(id) on delete cascade
);

alter table smartcampus_private.account_cleanup_control enable row level security;
alter table smartcampus_private.account_cleanup_qa enable row level security;
revoke all on table smartcampus_private.account_cleanup_control,
  smartcampus_private.account_cleanup_qa from public, anon, authenticated,
  service_role, smartcampus_workspace_api;
insert into smartcampus_private.account_cleanup_control(singleton)
values (true) on conflict (singleton) do nothing;

alter table public.cleanup_jobs
  add column if not exists account_cleanup_policy text,
  add column if not exists account_reports_scrubbed_at timestamptz;
alter table public.metric_report_snapshots alter column created_by drop not null;
create index if not exists report_accounts_subject_for_cleanup
  on smartcampus_private.report_accounts(account_id);
create index if not exists metric_report_snapshot_accounts_subject_for_cleanup
  on public.metric_report_snapshot_accounts(owner_key);
create index if not exists metric_report_snapshots_creator_for_cleanup
  on public.metric_report_snapshots(created_by)
  where created_by is not null;

-- The existing API verifies the active workspace session and consent before
-- enqueue. At the insert, request_cleanup has already marked the profile as
-- deleting, in the same transaction. Repeat the identity/role checks there.
create or replace function smartcampus_private.account_cleanup_admitted(
  p_owner_key uuid, p_status text
) returns boolean
language sql stable security definer set search_path = '' as $$
  select current_setting('role', true) is not distinct from 'smartcampus_workspace_api'
  and p_owner_key is not null and p_owner_key = auth.uid()
  and exists (
    select 1 from smartcampus_private.account_cleanup_control control
    where control.singleton and control.policy_revision = 'account-erasure-v1'
      and control.heartbeat_at between statement_timestamp() - interval '3 minutes'
                                   and statement_timestamp()
      and (control.admission_mode = 'students'
           or (control.admission_mode = 'qa_allowlist' and exists (
               select 1 from smartcampus_private.account_cleanup_qa qa
               where qa.owner_key = p_owner_key)))
  )
  and exists (
    select 1 from public.auth_profiles profile
    join auth.users account on account.id = profile.owner_key
    where profile.owner_key = p_owner_key
      and profile.account_class = 'registered'
      and profile.account_status = p_status and not profile.is_admin
      and account.email_confirmed_at <= statement_timestamp()
      and account.deleted_at is null
      and (account.banned_until is null or account.banned_until <= statement_timestamp())
  )
  and not exists (select 1 from smartcampus_private.workspace_owner w where w.owner_key = p_owner_key)
  and not exists (select 1 from smartcampus_private.launch_participants l
                  where l.owner_key = p_owner_key and l.role = 'operator')
  and not exists (select 1 from public.operator_acl acl
                  where acl.owner_key = p_owner_key and acl.active
                    and acl.revoked_at is null
                    and (acl.expires_at is null or acl.expires_at > statement_timestamp()))
$$;

create or replace function smartcampus_private.api_account_cleanup_allowed()
returns boolean language sql stable security definer set search_path = '' as $$
  select coalesce(public.current_user_has_active_consent(), false)
    and smartcampus_private.workspace_access_status() is not distinct from 'active'
    and smartcampus_private.account_cleanup_admitted(auth.uid(), 'active')
$$;

create or replace function smartcampus_private.guard_hosted_account_cleanup()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
  if new.target_type is distinct from 'account' then
    return new;
  end if;
  if new.target_id is distinct from new.owner_key
     or smartcampus_private.account_cleanup_admitted(new.owner_key, 'deleting') is distinct from true then
    -- The entire API transaction rolls back, including the early profile lock.
    raise exception using errcode = '42501', message = 'account_cleanup_not_admitted';
  end if;
  new.account_cleanup_policy := 'account-erasure-v1';
  new.account_reports_scrubbed_at := null;
  return new;
end
$$;
drop trigger if exists hosted_account_cleanup_guard on public.cleanup_jobs;
create trigger hosted_account_cleanup_guard
before insert on public.cleanup_jobs
for each row execute function smartcampus_private.guard_hosted_account_cleanup();

-- Do not re-add identifying rows while/after an account is being erased.
-- FOR SHARE orders an in-flight report against the active-to-deleting write;
-- FOR KEY SHARE would not conflict with the status update.
create or replace function smartcampus_private.guard_frozen_report_account()
returns trigger language plpgsql security definer set search_path = '' as $$
declare
  v_subject uuid;
begin
  if tg_table_schema = 'smartcampus_private' and tg_table_name = 'report_accounts' then
    v_subject := new.account_id;
  else
    v_subject := new.owner_key;
  end if;
  perform 1 from public.auth_profiles profile
    where profile.owner_key = v_subject and profile.account_status = 'active'
    for share;
  if not found then return null; end if;
  return new;
end
$$;
drop trigger if exists require_live_report_subject on smartcampus_private.report_accounts;
create trigger require_live_report_subject
before insert or update on smartcampus_private.report_accounts
for each row execute function smartcampus_private.guard_frozen_report_account();
drop trigger if exists require_live_report_subject on public.metric_report_snapshot_accounts;
create trigger require_live_report_subject
before insert or update on public.metric_report_snapshot_accounts
for each row execute function smartcampus_private.guard_frozen_report_account();

-- Call from the existing service credential only, after worker config is
-- verified. Closed admissions still permit draining already authorized work.
create or replace function public.record_account_cleanup_worker_ready()
returns boolean language plpgsql security definer set search_path = '' as $$
begin
  if current_setting('role', true) is distinct from 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  update smartcampus_private.account_cleanup_control
    set heartbeat_at = clock_timestamp()
    where singleton and policy_revision = 'account-erasure-v1';
  return found;
end
$$;

create or replace function public.list_account_cleanup_jobs(p_limit integer)
returns table(job_id uuid) language plpgsql stable security definer set search_path = '' as $$
begin
  if current_setting('role', true) is distinct from 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  if p_limit is null or p_limit not between 1 and 10 then
    raise exception using errcode = '22023', message = 'invalid_cleanup_batch';
  end if;
  return query select job.id
    from public.cleanup_jobs job
    where job.target_type = 'account'
      and job.owner_key is not null and job.target_id = job.owner_key
      and job.account_cleanup_policy = 'account-erasure-v1'
      and (job.state = 'pending'
           or (job.state = 'failed' and job.updated_at <= statement_timestamp() - interval '1 minute')
           or (job.state = 'claimed' and job.lease_expires_at <= statement_timestamp()))
    order by job.updated_at, job.id limit p_limit;
end
$$;

-- Runs after the existing worker verified Storage and before it calls Auth.
-- Do not accept a raw user UUID, remove aggregate rows, or change backup retention.
create or replace function public.scrub_account_cleanup_reports(p_job_id uuid, p_lease_token uuid)
returns boolean language plpgsql security definer set search_path = '' as $$
declare
  v_job public.cleanup_jobs%rowtype;
begin
  if current_setting('role', true) is distinct from 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  select * into v_job from public.cleanup_jobs job where job.id = p_job_id for update;
  if not found or v_job.target_type is distinct from 'account'
     or v_job.account_cleanup_policy is distinct from 'account-erasure-v1'
     or v_job.owner_key is null or v_job.target_id is distinct from v_job.owner_key then
    raise exception using errcode = 'P0002', message = 'cleanup_job_not_found';
  end if;
  if p_lease_token is null or v_job.state is distinct from 'claimed'
     or v_job.lease_token is distinct from p_lease_token
     or v_job.lease_expires_at <= clock_timestamp() then
    raise exception using errcode = '55P03', message = 'cleanup_lease_lost';
  end if;
  if not public.verify_cleanup_storage(p_job_id, p_lease_token) then
    return false;
  end if;
  if not exists (select 1 from public.auth_profiles profile
                 where profile.owner_key = v_job.owner_key and profile.account_status = 'deleting'
                   and not profile.is_admin and profile.account_class = 'registered') and (
       v_job.account_reports_scrubbed_at is null
       or exists (select 1 from auth.users account where account.id = v_job.owner_key)
       or exists (select 1 from public.auth_profiles profile where profile.owner_key = v_job.owner_key)
     ) then
    return false;
  end if;

  -- Older scoped cleanup jobs may remain retryable after an interrupted request.
  -- Serialize their state and only remove them after their exact objects are gone.
  perform 1 from public.cleanup_jobs child
    where child.owner_key = v_job.owner_key and child.target_type in ('course','document')
      and child.state <> 'completed'
    order by child.id for update;
  if exists (
    select 1 from public.cleanup_jobs child
      where child.owner_key = v_job.owner_key and child.target_type in ('course','document')
        and child.state = 'claimed' and child.lease_expires_at > clock_timestamp()
  ) or exists (
    select 1 from public.cleanup_jobs child
    join public.cleanup_job_objects listed on listed.job_id = child.id
    join storage.objects object on object.bucket_id = listed.bucket_id and object.name = listed.object_key
    where child.owner_key = v_job.owner_key and child.target_type in ('course','document')
      and child.state <> 'completed'
  ) then
    return false;
  end if;
  delete from public.cleanup_jobs child
    where child.owner_key = v_job.owner_key and child.target_type in ('course','document')
      and child.state <> 'completed';
  delete from smartcampus_private.report_accounts detail where detail.account_id = v_job.owner_key;
  delete from public.metric_report_snapshot_accounts detail where detail.owner_key = v_job.owner_key;
  update public.metric_report_snapshots as snapshot
    set created_by = null where snapshot.created_by = v_job.owner_key;
  update public.operator_acl as acl
    set granted_by = null where acl.granted_by = v_job.owner_key;
  update public.cleanup_jobs set account_reports_scrubbed_at = clock_timestamp()
    where id = v_job.id;
  return true;
end
$$;

create or replace function smartcampus_private.guard_account_cleanup_completion()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
  if old.target_type = 'account' and old.state <> 'completed' and new.state = 'completed'
     and (old.account_cleanup_policy is distinct from 'account-erasure-v1'
          or old.account_reports_scrubbed_at is null
          or exists (select 1 from smartcampus_private.report_accounts detail where detail.account_id = old.owner_key)
          or exists (select 1 from public.metric_report_snapshot_accounts detail where detail.owner_key = old.owner_key)
          or exists (select 1 from public.metric_report_snapshots snapshot where snapshot.created_by = old.owner_key)
          or exists (select 1 from public.operator_acl acl where acl.granted_by = old.owner_key)
          or exists (select 1 from auth.users account where account.id = old.owner_key)
          or exists (select 1 from public.auth_profiles profile where profile.owner_key = old.owner_key)) then
    raise exception using errcode = 'P0001', message = 'account_cleanup_scrub_unverified';
  end if;
  return new;
end
$$;
drop trigger if exists hosted_account_cleanup_completion on public.cleanup_jobs;
create trigger hosted_account_cleanup_completion
before update of state on public.cleanup_jobs
for each row execute function smartcampus_private.guard_account_cleanup_completion();

revoke all on function smartcampus_private.account_cleanup_admitted(uuid,text),
  smartcampus_private.api_account_cleanup_allowed(),
  smartcampus_private.guard_hosted_account_cleanup(),
  smartcampus_private.guard_frozen_report_account(),
  smartcampus_private.guard_account_cleanup_completion(),
  public.record_account_cleanup_worker_ready(),
  public.list_account_cleanup_jobs(integer),
  public.scrub_account_cleanup_reports(uuid,uuid)
  from public, anon, authenticated, service_role, smartcampus_workspace_api;
grant execute on function smartcampus_private.api_account_cleanup_allowed() to smartcampus_workspace_api;
grant execute on function public.record_account_cleanup_worker_ready(),
  public.list_account_cleanup_jobs(integer), public.scrub_account_cleanup_reports(uuid,uuid)
  to service_role;

commit;
