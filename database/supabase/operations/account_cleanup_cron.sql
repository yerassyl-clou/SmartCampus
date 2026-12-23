-- Optional scheduler for protected, non-production Preview. No jobs, egress,
-- secret provisioning, account admissions, or account erasure on install.
-- Run only after account_cleanup_worker.sql and the provider prerequisites.
begin;
set local lock_timeout = '3s';

do $$
begin
  if to_regprocedure('extensions.hmac(bytea,bytea,text)') is null
     or to_regprocedure('net.http_post(text,jsonb,jsonb,jsonb,integer)') is null
     or to_regclass('net._http_response') is null
     or to_regclass('vault.decrypted_secrets') is null
     or to_regprocedure('cron.schedule(text,text,text)') is null
  then
    raise exception 'account_cleanup_cron_provider_prerequisites_missing';
  end if;
end
$$;

create table if not exists smartcampus_private.account_cleanup_cron_control (
  singleton boolean primary key default true check (singleton),
  dispatch_enabled boolean not null default false,
  preview_ref text check (preview_ref ~ '^[a-z0-9]{20}$'),
  production_ref text check (production_ref ~ '^[a-z0-9]{20}$'),
  last_dispatch_at timestamptz,
  last_request_id bigint,
  last_observed_request_id bigint,
  last_observed_at timestamptz,
  last_http_status integer,
  last_http_timeout boolean,
  last_claim_at timestamptz,
  check (preview_ref is null or production_ref is null or preview_ref <> production_ref),
  check (not dispatch_enabled or (preview_ref is not null and production_ref is not null))
);
create table if not exists smartcampus_private.account_cleanup_cron_nonce (
  nonce uuid primary key,
  consumed_at timestamptz not null
);
alter table smartcampus_private.account_cleanup_cron_control enable row level security;
alter table smartcampus_private.account_cleanup_cron_nonce enable row level security;
revoke all on table smartcampus_private.account_cleanup_cron_control,
  smartcampus_private.account_cleanup_cron_nonce from public, anon, authenticated,
  service_role, smartcampus_workspace_api;
insert into smartcampus_private.account_cleanup_cron_control(singleton)
values (true) on conflict (singleton) do nothing;

-- The scheduler runs as the installer/admin, not browser/API/Edge roles.
-- SECURITY INVOKER intentionally never grants access to Vault or net tables.
create or replace function smartcampus_private.dispatch_account_cleanup_edge_tick()
returns bigint language plpgsql security invoker set search_path = '' as $$
declare
  v_control smartcampus_private.account_cleanup_cron_control%rowtype;
  v_now timestamptz;
  v_epoch bigint;
  v_nonce uuid;
  v_secret text;
  v_signed text;
  v_req bigint;
  v_status integer;
  v_timeout boolean;
begin
  select * into v_control from smartcampus_private.account_cleanup_cron_control
    where singleton for update;
  if not found or not v_control.dispatch_enabled
     or v_control.preview_ref is null or v_control.production_ref is null
     or v_control.preview_ref = v_control.production_ref then
    return null;
  end if;
  v_now := clock_timestamp();

  -- Observe the previous request by ID. Do not retain response bodies, text,
  -- custom headers, identities, request credentials, or provider error detail.
  if v_control.last_request_id is not null
     and v_control.last_request_id is distinct from v_control.last_observed_request_id then
    select response.status_code, coalesce(response.timed_out, false)
      into v_status, v_timeout from net._http_response response
      where response.id = v_control.last_request_id;
    if found then
      update smartcampus_private.account_cleanup_cron_control
        set last_observed_request_id = v_control.last_request_id,
            last_observed_at = v_now, last_http_status = v_status, last_http_timeout = v_timeout
        where singleton;
    elsif v_control.last_dispatch_at > v_now - interval '90 seconds' then
      -- Don't enqueue a second request while the preceding dispatch is pending.
      return null;
    else
      update smartcampus_private.account_cleanup_cron_control
        set last_observed_request_id = v_control.last_request_id,
            last_observed_at = v_now, last_http_status = null, last_http_timeout = true
        where singleton;
    end if;
  end if;
  if v_control.last_dispatch_at > v_now - interval '55 seconds'
     or not exists (select 1 from smartcampus_private.account_cleanup_control c
                    where c.singleton and c.policy_revision = 'account-erasure-v1') then
    return null;
  end if;

  -- Reject ambiguous/invalid secret rows; never print the secret or use SQL
  -- literal headers. The signed envelope is time-bound and can be claimed once.
  select case when count(*) = 1 then min(secret.decrypted_secret) end into v_secret
    from vault.decrypted_secrets secret where secret.name = 'smartcampus_account_cleanup_tick_secret_hex';
  if v_secret is null or v_secret !~ '^[0-9a-f]{64}$' or v_secret = repeat('0',64) then
    raise exception 'account_cleanup_cron_vault_secret_unavailable';
  end if;

  v_epoch := floor(extract(epoch from v_now))::bigint;
  v_nonce := gen_random_uuid();
  v_signed := encode(extensions.hmac(
    convert_to('account-cleanup-tick-v1' || chr(10) || 'POST' || chr(10) ||
               v_control.preview_ref || chr(10) || v_epoch::text || chr(10) || v_nonce::text, 'UTF8'),
    decode(v_secret, 'hex'), 'sha256'), 'hex');

  v_req := net.http_post(
    url := 'https://' || v_control.preview_ref || '.supabase.co/functions/v1/account-cleanup-tick',
    body := '{}'::jsonb,
    headers := jsonb_build_object(
      'Content-Type','application/json',
      'X-SC-Tick-Timestamp',v_epoch::text,
      'X-SC-Tick-Nonce',v_nonce::text,
      'X-SC-Tick-Signature',v_signed
    ),
    timeout_milliseconds := 50000
  );
  if v_req is null then
    raise exception 'account_cleanup_cron_request_not_queued';
  end if;
  update smartcampus_private.account_cleanup_cron_control
    set last_dispatch_at = v_now, last_request_id = v_req where singleton;
  return v_req;
end
$$;

-- Call solely from the signed Edge handler after verification, using its
-- existing server-side service role; the public endpoint never exposes it.
create or replace function public.claim_account_cleanup_edge_tick(
  p_preview_ref text, p_nonce uuid, p_issued_at bigint
) returns boolean language plpgsql security definer set search_path = '' as $$
declare
  v_control smartcampus_private.account_cleanup_cron_control%rowtype;
  v_now timestamptz;
  v_epoch bigint;
begin
  if current_setting('role', true) is distinct from 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  if p_preview_ref is null or p_preview_ref !~ '^[a-z0-9]{20}$'
     or p_nonce is null or p_nonce::text !~ '^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$'
     or p_issued_at is null then
    return false;
  end if;
  select * into v_control from smartcampus_private.account_cleanup_cron_control
    where singleton for update;
  if not found or not v_control.dispatch_enabled
     or v_control.preview_ref is distinct from p_preview_ref
     or v_control.production_ref is null or v_control.production_ref = p_preview_ref
     or not exists (
       select 1 from smartcampus_private.account_cleanup_control c
         where c.singleton and c.policy_revision = 'account-erasure-v1'
     ) then
    return false;
  end if;

  v_now := clock_timestamp();
  v_epoch := floor(extract(epoch from v_now))::bigint;
  if p_issued_at < v_epoch - 90 or p_issued_at > v_epoch + 5
     or v_control.last_claim_at > v_now - interval '45 seconds' then
    return false;
  end if;
  -- Keep records much longer than signature lifetime but bounded at one tick
  -- per 45s. No user IDs or account data are stored here.
  delete from smartcampus_private.account_cleanup_cron_nonce
    where consumed_at < v_now - interval '10 minutes';
  insert into smartcampus_private.account_cleanup_cron_nonce(nonce,consumed_at)
    values (p_nonce,v_now) on conflict (nonce) do nothing;
  if not found then
    return false;
  end if;
  update smartcampus_private.account_cleanup_cron_control
    set last_claim_at = v_now where singleton;
  return true;
end
$$;

revoke all on function smartcampus_private.dispatch_account_cleanup_edge_tick(),
  public.claim_account_cleanup_edge_tick(text,uuid,bigint)
  from public, anon, authenticated, service_role, smartcampus_workspace_api;
grant execute on function public.claim_account_cleanup_edge_tick(text,uuid,bigint) to service_role;

-- Keep the observation query private. Boolean freshness and aggregate counts
-- are sufficient for operator alerting; do not grant the view to the app.
create or replace view smartcampus_private.account_cleanup_cron_health
with (security_invoker = true) as
select job.dispatch_enabled, control.admission_mode,
  control.policy_revision is not null as retention_policy_confirmed,
  coalesce(control.heartbeat_at between statement_timestamp() - interval '3 minutes'
                                    and statement_timestamp(), false) as worker_ready,
  job.last_dispatch_at, job.last_claim_at, job.last_observed_at, job.last_http_status,
  coalesce(job.last_http_timeout, false) as last_http_timeout,
  counts.pending_count, counts.failed_count, counts.active_lease_count, counts.expired_lease_count,
  counts.oldest_incomplete_at
from smartcampus_private.account_cleanup_cron_control job
cross join smartcampus_private.account_cleanup_control control
cross join lateral (
  select count(*) filter (where c.state = 'pending') as pending_count,
    count(*) filter (where c.state = 'failed') as failed_count,
    count(*) filter (where c.state = 'claimed' and c.lease_expires_at > statement_timestamp()) as active_lease_count,
    count(*) filter (where c.state = 'claimed' and c.lease_expires_at <= statement_timestamp()) as expired_lease_count,
    min(c.updated_at) filter (where c.state in ('pending', 'failed', 'claimed')) as oldest_incomplete_at
  from public.cleanup_jobs c
  where c.target_type = 'account' and c.account_cleanup_policy = 'account-erasure-v1'
) counts
where job.singleton and control.singleton;
revoke all on table smartcampus_private.account_cleanup_cron_health
  from public, anon, authenticated, service_role, smartcampus_workspace_api;

commit;
