begin;

alter table public.ai_usage_ledger
  add column if not exists dispatch_almaty_day date;
update public.ai_usage_ledger
set dispatch_almaty_day = (send_started_at at time zone 'Asia/Almaty')::date
where dispatch_almaty_day is null and send_started_at is not null;

alter table public.cleanup_jobs
  alter column target_id drop not null;

create table if not exists public.workspace_release_registry (
  release_id text primary key check (char_length(release_id) between 1 and 120),
  workspace_id uuid not null,
  verification_ref text not null check (char_length(verification_ref) between 1 and 500),
  source_version text not null check (char_length(source_version) between 1 and 120),
  verified_at timestamptz not null default statement_timestamp()
);

create table if not exists public.metric_report_snapshots (
  snapshot_id uuid primary key default gen_random_uuid(),
  workspace_id uuid not null,
  release_id text not null references public.workspace_release_registry(release_id),
  window_from timestamptz not null,
  window_until timestamptz not null,
  cutoff timestamptz not null,
  observed_from timestamptz not null,
  eligibility_coverage_status text not null
    check (eligibility_coverage_status in ('complete', 'partial', 'unavailable')),
  eligible_denominator bigint,
  eligibility_source_version text,
  eligibility_limitation text,
  created_by uuid not null,
  created_at timestamptz not null default statement_timestamp(),
  check (window_from <= window_until),
  check (observed_from <= cutoff),
  check (
    (eligibility_coverage_status = 'unavailable' and eligible_denominator is null)
    or (eligibility_coverage_status <> 'unavailable'
        and eligible_denominator is not null and eligible_denominator >= 0)
  ),
  check (
    (eligibility_coverage_status = 'unavailable' and eligibility_source_version is null)
    or (eligibility_coverage_status <> 'unavailable'
        and nullif(btrim(eligibility_source_version), '') is not null)
  )
);

create table if not exists public.workspace_release_accounts (
  workspace_id uuid not null,
  owner_key uuid not null references public.auth_profiles(owner_key) on delete cascade,
  evidence_ref text not null check (char_length(evidence_ref) between 1 and 500),
  verified_at timestamptz not null default statement_timestamp(),
  primary key (workspace_id, owner_key)
);

create table if not exists public.product_event_operation_scopes (
  operation_id uuid primary key,
  workspace_id uuid not null,
  release_id text not null references public.workspace_release_registry(release_id),
  bound_at timestamptz not null default statement_timestamp()
);

-- Producer provenance is recorded independently of analytics, in the transaction
-- that created the source. A registered release or shared account alone is not proof.
create table if not exists public.producer_instance_release (
  singleton boolean primary key default true check (singleton),
  release_id text not null references public.workspace_release_registry(release_id),
  verification_ref text not null check (length(btrim(verification_ref)) between 1 and 500)
);
create table if not exists public.product_source_release_evidence (
  source_kind text not null,
  source_key uuid not null,
  release_id text not null references public.workspace_release_registry(release_id),
  primary key(source_kind, source_key)
);
alter table public.producer_instance_release enable row level security;
alter table public.product_source_release_evidence enable row level security;
revoke all on public.producer_instance_release, public.product_source_release_evidence
  from public, anon, authenticated, service_role;

-- Explicit operator setup for a dedicated producer database; never infer a
-- default merely because only one account or release happens to be registered.
create or replace function public.configure_producer_instance_release(
  p_release_id text, p_verification_ref text
) returns void language plpgsql security definer set search_path = pg_catalog, public as $$
begin
  if current_setting('role', true) is distinct from 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  if nullif(btrim(p_verification_ref), '') is null or length(p_verification_ref) > 500 then
    raise exception using errcode = '22023', message = 'invalid_producer_evidence';
  end if;
  if p_release_id is null then
    delete from public.producer_instance_release where singleton;
    return;
  end if;
  if not exists (select 1 from public.workspace_release_registry
                 where release_id = p_release_id and verified_at <= statement_timestamp()) then
    raise exception using errcode = '22023', message = 'unverified_workspace_release';
  end if;
  insert into public.producer_instance_release(singleton, release_id, verification_ref)
  values (true, p_release_id, p_verification_ref)
  on conflict(singleton) do update set release_id=excluded.release_id,
                                      verification_ref=excluded.verification_ref;
end;
$$;
revoke all on function public.configure_producer_instance_release(text,text)
  from public, anon, authenticated, service_role;
grant execute on function public.configure_producer_instance_release(text,text) to service_role;

-- Resolve origin from trusted producer context, not request arguments or
-- user-editable profile metadata. A contradictory signed claim fails closed.
create or replace function public.current_verified_producer_release()
returns text language sql stable security definer set search_path=pg_catalog,public as $$
  with context as (
    select (select release_id from public.producer_instance_release where singleton) as dedicated,
           nullif(current_setting('request.jwt.claims',true),'')::jsonb
              #>> '{app_metadata,smartcampus_release_id}' as signed
  )
  select r.release_id from context c join public.workspace_release_registry r
    on r.release_id = coalesce(c.signed,c.dedicated)
  where (c.signed is null or c.dedicated is null or c.signed=c.dedicated)
    and r.verified_at <= statement_timestamp()
$$;
revoke all on function public.current_verified_producer_release()
  from public, anon, authenticated, service_role;

-- A true quota denial may abort its reservation and leave no ai_usage_ledger
-- row. The server's limiter records it separately, before asynchronous telemetry.
create table if not exists public.live_rate_limit_receipts (
  operation_id uuid primary key, release_id text not null references public.workspace_release_registry,
  owner_key uuid not null references public.auth_profiles(owner_key) on delete cascade,
  outcome_code text not null check(outcome_code ~ '^[a-z0-9_]{1,80}$'),
  occurred_at timestamptz not null default statement_timestamp()
);
alter table public.live_rate_limit_receipts enable row level security;
revoke all on public.live_rate_limit_receipts from public, anon, authenticated, service_role;

create or replace function public.record_live_rate_limit_source(
  p_operation_id uuid, p_owner_key uuid, p_outcome_code text
) returns void language plpgsql security definer set search_path=pg_catalog,public as $$
declare
  v_release text;
  prior public.live_rate_limit_receipts%rowtype;
begin
  if current_setting('role',true) is distinct from 'service_role' then
    raise exception using errcode='42501', message='trusted_service_required';
  end if;
  v_release := public.current_verified_producer_release();
  if v_release is null then
    raise exception using errcode='P0002', message='event_source_unverified';
  end if;
  if p_operation_id is null or p_owner_key is null or p_outcome_code is null
     or p_outcome_code !~ '^[a-z0-9_]{1,80}$' then
    raise exception using errcode='22023', message='invalid_product_event';
  end if;
  if not exists (select 1 from public.workspace_release_accounts a
    join public.workspace_release_registry r on r.workspace_id=a.workspace_id
    where r.release_id=v_release and a.owner_key=p_owner_key
      and a.verified_at<=statement_timestamp()) then
    raise exception using errcode='22023', message='unverified_workspace_release';
  end if;
  insert into public.live_rate_limit_receipts(operation_id,release_id,owner_key,outcome_code)
  values (p_operation_id,v_release,p_owner_key,p_outcome_code) on conflict do nothing;
  select * into strict prior from public.live_rate_limit_receipts where operation_id=p_operation_id;
  if (prior.release_id,prior.owner_key,prior.outcome_code) is distinct from
     (v_release,p_owner_key,p_outcome_code) then
    raise exception using errcode='23505', message='idempotency_conflict';
  end if;
end;
$$;
revoke all on function public.record_live_rate_limit_source(uuid,uuid,text)
  from public, anon, authenticated, service_role;
grant execute on function public.record_live_rate_limit_source(uuid,uuid,text) to service_role;

create or replace function public.capture_product_source_release()
returns trigger language plpgsql security definer set search_path = pg_catalog, public as $$
declare
  v_source uuid;
  v_parent_course uuid;
  v_needs_course boolean := false;
  v_release text;
  v_workspace uuid;
begin
  if tg_op = 'DELETE' then
    if tg_table_name in ('ai_usage_ledger', 'signup_admissions') then
      v_source := old.operation_id;
    else
      v_source := old.id;
    end if;
    delete from public.product_source_release_evidence
    where source_kind=tg_table_name and source_key=v_source;
    return old;
  end if;
  v_release := public.current_verified_producer_release();
  select workspace_id into v_workspace from public.workspace_release_registry
  where release_id=v_release;
  if not found then return new; end if;

  if tg_table_name in ('ai_usage_ledger','signup_admissions') then
    v_source := new.operation_id;
  else
    v_source := new.id;
  end if;
  if tg_table_name in ('documents','deadlines') then
    v_needs_course := true;
    v_parent_course := new.course_id;
  elsif tg_table_name = 'messages' then
    if new.role <> 'assistant' then return new; end if;
    v_needs_course := true;
    select course_id into v_parent_course from public.threads
      where id=new.thread_id and owner_key=new.owner_key;
  elsif tg_table_name = 'cleanup_jobs' then
    if new.target_type='course' then
      v_needs_course := true;
      v_parent_course := new.target_id;
    elsif new.target_type='document' then
      v_needs_course := true;
      select course_id into v_parent_course from public.documents
        where id=new.target_id and owner_key=new.owner_key;
    elsif not exists (
      select 1 from public.workspace_release_accounts
      where owner_key=new.owner_key and workspace_id=v_workspace
    ) then return new;
    end if;
  end if;
  if v_needs_course and not exists (
    select 1 from public.product_source_release_evidence src
    join public.workspace_release_registry r on r.release_id=src.release_id
    where src.source_kind='courses' and src.source_key=v_parent_course
      and r.workspace_id=v_workspace
  ) then return new; end if;
  insert into public.product_source_release_evidence(source_kind,source_key,release_id)
  values (tg_table_name,v_source,v_release);
  return new;
end;
$$;
revoke all on function public.capture_product_source_release()
  from public, anon, authenticated, service_role;
do $$
declare t text;
begin
  foreach t in array array['courses','documents','deadlines','messages',
                       'ai_usage_ledger','signup_admissions','cleanup_jobs'] loop
    execute format('drop trigger if exists capture_product_source_release on public.%I',t);
    execute format('create trigger capture_product_source_release after insert or delete on public.%I
      for each row execute function public.capture_product_source_release()',t);
  end loop;
end;
$$;

create table if not exists public.workspace_metric_eligibility_snapshots (
  workspace_id uuid not null,
  release_id text not null references public.workspace_release_registry(release_id),
  cutoff timestamptz not null,
  coverage_status text not null
    check (coverage_status in ('complete', 'partial', 'unavailable')),
  eligible_denominator bigint,
  source_version text,
  limitation text,
  primary key (workspace_id, release_id, cutoff),
  check (
    (coverage_status = 'unavailable' and eligible_denominator is null)
    or (coverage_status <> 'unavailable'
        and eligible_denominator is not null and eligible_denominator >= 0)
  ),
  check (
    (coverage_status = 'unavailable' and source_version is null)
    or (coverage_status <> 'unavailable'
        and nullif(btrim(source_version), '') is not null)
  )
);

-- Exact-window, non-identifying evidence of new registrations. Dated coverage
-- is not a count, and present membership is not a history of deleted users.
create table if not exists public.workspace_registration_counts (
  workspace_id uuid not null,
  release_id text not null references public.workspace_release_registry(release_id),
  window_from timestamptz not null,
  window_until timestamptz not null,
  cutoff timestamptz not null,
  registration_count bigint not null check (registration_count >= 0),
  source_version text not null check (char_length(btrim(source_version)) between 1 and 120),
  primary key (workspace_id, release_id, window_from, window_until, cutoff),
  check (window_from < window_until and window_until <= cutoff)
);
alter table public.workspace_registration_counts enable row level security;
revoke all on public.workspace_registration_counts from public, anon, authenticated, service_role;

create table if not exists public.metric_report_snapshot_values (
  snapshot_id uuid not null
    references public.metric_report_snapshots(snapshot_id) on delete cascade,
  metric text not null,
  classification text not null,
  release_id text not null,
  mode text not null,
  value bigint,
  denominator bigint,
  coverage_status text not null,
  coverage_percent numeric,
  coverage_as_of timestamptz,
  source_version text,
  limitation text,
  primary key (snapshot_id, metric, mode)
);

-- Old frozen values retain their original envelope; unknown historical
-- per-metric bounds stay NULL rather than being reconstructed at read time.
alter table public.metric_report_snapshot_values
  add column if not exists effective_from timestamptz,
  add column if not exists effective_until timestamptz;

create table if not exists public.metric_report_snapshot_accounts (
  snapshot_id uuid not null
    references public.metric_report_snapshots(snapshot_id) on delete cascade,
  owner_key uuid not null,
  primary key (snapshot_id, owner_key)
);

create table if not exists public.cleanup_completion_receipts (
  cleanup_job_id uuid primary key,
  completed_at timestamptz not null,
  target_type text check (target_type in ('document', 'course', 'account')),
  release_id text
);

alter table public.cleanup_completion_receipts
  add column if not exists target_type text,
  add column if not exists release_id text,
  add column if not exists operation_proof bytea;
update public.cleanup_completion_receipts receipt
set target_type = job.target_type
from public.cleanup_jobs job
where receipt.cleanup_job_id = job.id
  and receipt.target_type is null;

alter table public.product_events
  add column if not exists workspace_id uuid;
create index if not exists product_events_workspace_window_idx
  on public.product_events(workspace_id, release_id, occurred_at, event_type)
  where workspace_id is not null;

alter table public.product_event_operation_scopes
  add column if not exists independently_observed boolean not null default false;
-- Previous first-append bindings are not independently verified. Do not
-- fabricate provenance for them on upgrade or alter already frozen snapshots.
update public.product_events e set workspace_id=null
where workspace_id is not null and e.mode='live' and not exists (
  select 1 from public.product_event_operation_scopes s
  where s.operation_id=e.operation_id and s.release_id=e.release_id
    and s.workspace_id=e.workspace_id and s.independently_observed
);

alter table public.cleanup_jobs
  alter column operation_id drop not null;

insert into public.cleanup_completion_receipts(cleanup_job_id, completed_at)
select job.id, job.completed_at
from public.cleanup_jobs job
where job.state = 'completed' and job.completed_at is not null
on conflict (cleanup_job_id) do nothing;

alter table public.workspace_release_registry enable row level security;
alter table public.workspace_release_accounts enable row level security;
alter table public.product_event_operation_scopes enable row level security;
alter table public.workspace_metric_eligibility_snapshots enable row level security;
alter table public.metric_report_snapshots enable row level security;
alter table public.metric_report_snapshot_values enable row level security;
alter table public.metric_report_snapshot_accounts enable row level security;
alter table public.cleanup_completion_receipts enable row level security;
revoke all on table public.workspace_release_registry, public.workspace_release_accounts,
  public.product_event_operation_scopes,
  public.workspace_metric_eligibility_snapshots,
  public.metric_report_snapshots, public.metric_report_snapshot_values,
  public.metric_report_snapshot_accounts, public.cleanup_completion_receipts
  from public, anon, authenticated, service_role;

create or replace function public.register_workspace_release(
  p_workspace_id uuid,
  p_release_id text,
  p_verification_ref text,
  p_source_version text
)
returns void
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_existing public.workspace_release_registry%rowtype;
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  if p_workspace_id is null or p_release_id is null
     or btrim(p_release_id) = '' or char_length(p_release_id) > 120
     or p_verification_ref is null or btrim(p_verification_ref) = ''
     or char_length(p_verification_ref) > 500
     or p_source_version is null or btrim(p_source_version) = ''
     or char_length(p_source_version) > 120 then
    raise exception using errcode = '22023', message = 'invalid_workspace_release';
  end if;
  insert into public.workspace_release_registry(
    workspace_id, release_id, verification_ref, source_version
  ) values (p_workspace_id, p_release_id, p_verification_ref, p_source_version)
  on conflict (release_id) do nothing;
  select * into v_existing
  from public.workspace_release_registry release_record
  where release_record.release_id = p_release_id;
  if v_existing.workspace_id <> p_workspace_id
     or v_existing.verification_ref <> p_verification_ref
     or v_existing.source_version <> p_source_version then
    raise exception using errcode = '23505', message = 'workspace_release_conflict';
  end if;
end;
$$;

create or replace function public.record_workspace_release_account(
  p_workspace_id uuid,
  p_owner_key uuid,
  p_evidence_ref text
)
returns void
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  if p_workspace_id is null or p_owner_key is null
     or p_evidence_ref is null or btrim(p_evidence_ref) = ''
     or char_length(p_evidence_ref) > 500 then
    raise exception using errcode = '22023', message = 'invalid_workspace_account';
  end if;
  if not exists (
    select 1
    from public.workspace_release_registry release_record
    where release_record.workspace_id = p_workspace_id
  ) then
    raise exception using errcode = '22023', message = 'unverified_workspace_release';
  end if;
  if not exists (
    select 1
    from public.auth_profiles profile
    join auth.users user_record on user_record.id = profile.owner_key
    join public.consent_policy policy
      on policy.policy_key = 1 and policy.current_version = profile.consent_version
    where profile.owner_key = p_owner_key
      and profile.account_class = 'registered'
      and profile.account_status = 'active'
      and not profile.is_admin
      and profile.verified_consent
      and profile.consent_accepted_at is not null
      and user_record.email_confirmed_at is not null
  ) then
    raise exception using errcode = '22023', message = 'ineligible_workspace_account';
  end if;
  insert into public.workspace_release_accounts(workspace_id, owner_key, evidence_ref)
  values (p_workspace_id, p_owner_key, p_evidence_ref)
  on conflict (workspace_id, owner_key) do nothing;
end;
$$;

-- Trusted intake of aggregate source evidence only; cannot rewrite history.
create or replace function public.record_workspace_registration_count(
  p_workspace_id uuid, p_release_id text, p_window_from timestamptz,
  p_window_until timestamptz, p_cutoff timestamptz, p_count bigint,
  p_source_version text
)
returns void language plpgsql security definer
set search_path = pg_catalog, public
as $$
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  if p_workspace_id is null or p_release_id is null or p_count is null or p_count < 0
     or p_window_from is null or p_window_until is null or p_cutoff is null
     or p_window_from >= p_window_until or p_window_until > p_cutoff
     or p_cutoff > statement_timestamp() or p_source_version is null
     or char_length(btrim(p_source_version)) not between 1 and 120 then
    raise exception using errcode = '22023', message = 'invalid_registration_count';
  end if;
  if not exists (
    select 1 from public.workspace_release_registry release_record
    where release_record.release_id = p_release_id
      and release_record.workspace_id = p_workspace_id
      and release_record.verified_at <= p_cutoff
  ) then
    raise exception using errcode = '22023', message = 'unverified_workspace_release';
  end if;
  insert into public.workspace_registration_counts
    (workspace_id, release_id, window_from, window_until, cutoff, registration_count, source_version)
  values (p_workspace_id, p_release_id, p_window_from, p_window_until, p_cutoff, p_count, p_source_version)
  on conflict (workspace_id, release_id, window_from, window_until, cutoff) do nothing;
  if not exists (
    select 1 from public.workspace_registration_counts evidence
    where evidence.workspace_id = p_workspace_id and evidence.release_id = p_release_id
      and evidence.window_from = p_window_from and evidence.window_until = p_window_until
      and evidence.cutoff = p_cutoff and evidence.registration_count = p_count
      and evidence.source_version = p_source_version
  ) then
    raise exception using errcode = '23505', message = 'registration_count_conflict';
  end if;
end;
$$;
revoke all on function public.record_workspace_registration_count(
  uuid, text, timestamptz, timestamptz, timestamptz, bigint, text
) from public, anon, authenticated, service_role;
grant execute on function public.record_workspace_registration_count(
  uuid, text, timestamptz, timestamptz, timestamptz, bigint, text
) to service_role;

create or replace function public.record_workspace_metric_eligibility_snapshot(
  p_workspace_id uuid,
  p_release_id text,
  p_cutoff timestamptz,
  p_coverage_status text,
  p_eligible_denominator bigint,
  p_source_version text,
  p_limitation text default null
)
returns void
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_existing public.workspace_metric_eligibility_snapshots%rowtype;
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  if p_workspace_id is null or p_release_id is null or btrim(p_release_id) = ''
     or p_cutoff is null or p_cutoff > statement_timestamp()
     or p_coverage_status not in ('complete', 'partial', 'unavailable')
     or (p_coverage_status = 'unavailable'
         and (p_eligible_denominator is not null or p_source_version is not null))
     or (p_coverage_status <> 'unavailable'
         and (p_eligible_denominator is null or p_eligible_denominator < 0
              or nullif(btrim(p_source_version), '') is null)) then
    raise exception using errcode = '22023', message = 'invalid_eligibility_snapshot';
  end if;
  if not exists (
    select 1
    from public.workspace_release_registry release_record
    where release_record.workspace_id = p_workspace_id
      and release_record.release_id = p_release_id
      and release_record.verified_at <= p_cutoff
  ) then
    raise exception using errcode = '22023', message = 'unverified_workspace_release';
  end if;
  insert into public.workspace_metric_eligibility_snapshots(
    workspace_id, release_id, cutoff, coverage_status, eligible_denominator,
    source_version, limitation
  ) values (
    p_workspace_id, p_release_id, p_cutoff, p_coverage_status,
    p_eligible_denominator, p_source_version, p_limitation
  )
  on conflict (workspace_id, release_id, cutoff) do nothing;
  select * into v_existing
  from public.workspace_metric_eligibility_snapshots evidence
  where evidence.workspace_id = p_workspace_id
    and evidence.release_id = p_release_id
    and evidence.cutoff = p_cutoff;
  if v_existing.coverage_status is distinct from p_coverage_status
     or v_existing.eligible_denominator is distinct from p_eligible_denominator
     or v_existing.source_version is distinct from p_source_version
     or v_existing.limitation is distinct from p_limitation then
    raise exception using errcode = '23505', message = 'eligibility_snapshot_conflict';
  end if;
end;
$$;

do $$
begin
  if to_regprocedure(
       'public.create_document_upload_intent_without_receipt(uuid,uuid,uuid,text,text,bigint)'
     ) is null then
    alter function public.create_document_upload_intent(
      uuid, uuid, uuid, text, text, bigint
    ) rename to create_document_upload_intent_without_receipt;
  end if;
end;
$$;
revoke all on function public.create_document_upload_intent_without_receipt(
  uuid, uuid, uuid, text, text, bigint
) from public, anon, authenticated, service_role;

create or replace function public.create_document_upload_intent(
  p_course_id uuid,
  p_document_id uuid,
  p_operation_id uuid,
  p_filename text,
  p_media_type text,
  p_reserved_bytes bigint
)
returns table (intent_id uuid, bucket_id text, object_key text, status text, expires_at timestamptz)
language plpgsql
security definer
set search_path = pg_catalog, public, storage
as $$
declare
  v_owner_key uuid := auth.uid();
  v_media_type text := lower(split_part(coalesce(p_media_type, ''), ';', 1));
  v_request_fingerprint text;
  v_receipt public.upload_admission_receipts%rowtype;
begin
  if v_owner_key is null then
    raise exception using errcode = '42501', message = 'authenticated_user_required';
  end if;
  if not public.current_user_has_active_consent() then
    raise exception using errcode = '42501', message = 'verified_consent_required';
  end if;
  v_request_fingerprint := md5(jsonb_build_array(
    p_course_id, p_document_id, p_filename, v_media_type, p_reserved_bytes
  )::text);
  select * into v_receipt
  from public.upload_admission_receipts receipt
  where receipt.owner_key = v_owner_key
    and receipt.operation_id = p_operation_id
  for update;
  if found then
    if v_receipt.request_fingerprint is not null
       and v_receipt.request_fingerprint <> v_request_fingerprint then
      raise exception using errcode = '23505', message = 'idempotency_conflict';
    end if;
    if v_receipt.terminal_status in ('reserved', 'uploading', 'processing', 'ready', 'failed')
       and v_receipt.bucket_id is not null and v_receipt.object_key is not null then
      if v_receipt.terminal_status in ('reserved', 'uploading', 'processing')
         and v_receipt.expires_at <= clock_timestamp() then
        raise exception using errcode = 'P0001', message = 'upload_intent_expired';
      end if;
      return query select v_receipt.intent_id, v_receipt.bucket_id,
        v_receipt.object_key, v_receipt.terminal_status, v_receipt.expires_at;
      return;
    end if;
    raise exception using errcode = 'P0001', message = 'upload_intent_expired';
  end if;
  return query
  select * from public.create_document_upload_intent_without_receipt(
    p_course_id, p_document_id, p_operation_id, p_filename, p_media_type,
    p_reserved_bytes
  );
end;
$$;

create or replace function public.begin_ai_send(p_operation_id uuid)
returns boolean
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_now timestamptz;
  v_day date;
  v_row public.ai_usage_ledger%rowtype;
  v_in_flight integer;
  v_actor_daily_limit integer;
  v_subject_daily_limit integer;
  v_global_count integer;
  v_actor_count integer;
  v_subject_count integer;
  v_daily_tokens bigint;
  v_minute_count integer;
  v_minute_tokens bigint;
  v_demo_recent integer;
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  perform public.acquire_quota_lock('ai:admission:global');
  perform public.acquire_quota_lock('ai:dispatch:global');
  v_now := clock_timestamp();
  v_day := (v_now at time zone 'Asia/Almaty')::date;
  select * into v_row
  from public.ai_usage_ledger ledger
  where ledger.operation_id = p_operation_id
  for update;
  if not found or v_row.state <> 'reserved' then
    return false;
  end if;
  if v_row.reservation_expires_at <= v_now then
    update public.ai_usage_ledger
    set state = 'rejected',
        outcome_code = 'reservation_expired',
        settled_at = v_now
    where operation_id = p_operation_id;
    return false;
  end if;
  perform public.acquire_quota_lock(
    'ai:partition:' || v_day::text || ':' || v_row.actor_class
  );
  perform public.acquire_quota_lock(
    'ai:subject:' || v_day::text || ':' || v_row.actor_class || ':' ||
    v_row.subject_key::text
  );
  v_actor_daily_limit := case v_row.actor_class
    when 'registered' then 90
    when 'demo' then 15
    else 5
  end;
  v_subject_daily_limit := case v_row.actor_class
    when 'registered' then 6
    when 'demo' then 2
    else 5
  end;
  select count(*) into v_global_count
  from public.ai_usage_ledger ledger
  where coalesce(
          ledger.dispatch_almaty_day,
          (ledger.send_started_at at time zone 'Asia/Almaty')::date,
          case when ledger.state = 'reserved' then ledger.almaty_day end
        ) = v_day
    and ledger.state <> 'rejected'
    and ledger.operation_id <> p_operation_id;
  select count(*) into v_actor_count
  from public.ai_usage_ledger ledger
  where coalesce(
          ledger.dispatch_almaty_day,
          (ledger.send_started_at at time zone 'Asia/Almaty')::date,
          case when ledger.state = 'reserved' then ledger.almaty_day end
        ) = v_day
    and ledger.actor_class = v_row.actor_class
    and ledger.state <> 'rejected'
    and ledger.operation_id <> p_operation_id;
  select count(*) into v_subject_count
  from public.ai_usage_ledger ledger
  where coalesce(
          ledger.dispatch_almaty_day,
          (ledger.send_started_at at time zone 'Asia/Almaty')::date,
          case when ledger.state = 'reserved' then ledger.almaty_day end
        ) = v_day
    and ledger.actor_class = v_row.actor_class
    and ledger.subject_key = v_row.subject_key
    and ledger.state <> 'rejected'
    and ledger.operation_id <> p_operation_id;
  select coalesce(sum(ledger.charged_tokens), 0) +
         coalesce(sum(case when ledger.state in ('reserved', 'sending')
                           then ledger.reserved_tokens else 0 end), 0)
    into v_daily_tokens
  from public.ai_usage_ledger ledger
  where coalesce(
          ledger.dispatch_almaty_day,
          (ledger.send_started_at at time zone 'Asia/Almaty')::date,
          case when ledger.state = 'reserved' then ledger.almaty_day end
        ) = v_day
    and ledger.state <> 'rejected'
    and ledger.operation_id <> p_operation_id;
  select count(*), coalesce(sum(
    case when ledger.state in ('reserved', 'sending')
         then ledger.reserved_tokens else ledger.charged_tokens end
  ), 0)
    into v_minute_count, v_minute_tokens
  from public.ai_usage_ledger ledger
  where ledger.state <> 'rejected'
    and ledger.operation_id <> p_operation_id
    and (
      (ledger.state = 'reserved' and ledger.created_at >= v_now - interval '1 minute')
      or ledger.send_started_at >= v_now - interval '1 minute'
    );
  if v_row.actor_class = 'demo' then
    select count(*) into v_demo_recent
    from public.ai_usage_ledger ledger
    where ledger.actor_class = 'demo'
      and ledger.subject_key = v_row.subject_key
      and ledger.state <> 'rejected'
      and ledger.operation_id <> p_operation_id
      and (
        ledger.send_started_at >= v_now - interval '1 hour'
        or (
          ledger.state = 'reserved'
          and ledger.created_at >= v_now - interval '1 hour'
        )
      );
    if v_demo_recent >= 1 then
      raise exception using errcode = 'P0001', message = 'demo_hourly_quota_reached';
    end if;
  end if;
  if v_global_count >= 110 or v_actor_count >= v_actor_daily_limit
     or v_subject_count >= v_subject_daily_limit
     or v_daily_tokens + v_row.reserved_tokens > 165000
     or v_minute_count >= 4
     or v_minute_tokens + v_row.reserved_tokens > 6000 then
    raise exception using errcode = 'P0001', message = 'ai_quota_reached';
  end if;
  select count(*) into v_in_flight
  from public.ai_usage_ledger ledger
  where ledger.state = 'sending';
  if v_in_flight >= 2 then
    raise exception using errcode = 'P0001', message = 'ai_in_flight_limit_reached';
  end if;
  update public.ai_usage_ledger
  set state = 'sending',
      send_started_at = v_now,
      dispatch_almaty_day = v_day
  where operation_id = p_operation_id and state = 'reserved';
  return found;
end;
$$;

do $$
begin
  if to_regprocedure(
       'public.append_event_without_outcome_check(uuid,text,uuid,text,text,text,text,uuid)'
     ) is null then
    alter function public.append_event(
      uuid, text, uuid, text, text, text, text, uuid
    ) rename to append_event_without_outcome_check;
  end if;
end;
$$;

create or replace function public.append_event(
  p_operation_id uuid,
  p_event_type text,
  p_owner_key uuid default null,
  p_actor_class text default null,
  p_release_id text default null,
  p_mode text default 'live',
  p_outcome_code text default null,
  p_activity_id uuid default null
)
returns uuid
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_actor_class text := p_actor_class;
  v_event_id uuid;
  v_activity_course_id uuid;
  v_consent_version text;
  v_consent_accepted_at timestamptz;
  v_activity_verified boolean := false;
  v_eligible_at_event boolean := false;
  v_workspace_id uuid;
  v_receipt public.cleanup_completion_receipts%rowtype;
  v_source_release text;
  v_source_kind text;
  v_source_key uuid;
  v_denied_at timestamptz;
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  if p_operation_id is null or p_event_type is null or p_mode is null
     or p_event_type not in (
    'course_created', 'document_ready', 'grounded_chat', 'deadline_saved',
    'ai_admitted', 'ai_settled', 'delete_completed', 'signup_admitted',
    'operation_error', 'rate_limited'
  ) or p_mode not in ('live', 'demo', 'preview', 'test', 'ops')
     or (p_release_id is not null and char_length(p_release_id) > 120)
     or (p_outcome_code is not null and p_outcome_code !~ '^[a-z0-9_]{1,80}$') then
    raise exception using errcode = '22023', message = 'invalid_product_event';
  end if;
  if p_mode = 'live' and (
    p_release_id is null or btrim(p_release_id) = '' or p_owner_key is null
    or not exists (
      select 1
      from public.workspace_release_registry release_record
      join public.workspace_release_accounts release_account
        on release_account.workspace_id = release_record.workspace_id
      where release_record.release_id = p_release_id
        and release_record.verified_at <= statement_timestamp()
        and release_account.owner_key = p_owner_key
        and release_account.verified_at <= statement_timestamp()
    )
  ) then
    raise exception using errcode = '22023', message = 'unverified_workspace_release';
  end if;
  select release_record.workspace_id into v_workspace_id
  from public.workspace_release_registry release_record
  where release_record.release_id = p_release_id
    and release_record.verified_at <= statement_timestamp();
  if p_release_id is not null and v_workspace_id is null then
    raise exception using errcode = '22023', message = 'unverified_workspace_release';
  end if;
  if p_mode = 'live' or (p_release_id is not null and p_event_type in
       ('ai_admitted','ai_settled','operation_error','signup_admitted')) then
    v_source_kind := case p_event_type
      when 'course_created' then 'courses' when 'document_ready' then 'documents'
      when 'deadline_saved' then 'deadlines' when 'grounded_chat' then 'messages'
      when 'signup_admitted' then 'signup_admissions' else 'ai_usage_ledger' end;
    v_source_key := case when v_source_kind in ('signup_admissions','ai_usage_ledger')
                         then p_operation_id else p_activity_id end;
    if p_event_type='rate_limited' then
      select release_id, occurred_at into v_source_release, v_denied_at from public.live_rate_limit_receipts
      where operation_id=p_operation_id and owner_key=p_owner_key
        and outcome_code=p_outcome_code;
    else
      select release_id into v_source_release from public.product_source_release_evidence
      where source_kind=v_source_kind and source_key=v_source_key;
    end if;
    if not found then
      raise exception using errcode='P0002', message='event_source_unverified';
    end if;
    if v_source_release is distinct from p_release_id then
      raise exception using errcode='23505', message='operation_scope_conflict';
    end if;
  end if;
  if p_event_type = 'operation_error' then
    perform 1
    from public.ai_usage_ledger ledger
    join public.product_events admission
      on admission.operation_id = ledger.operation_id
     and admission.event_type = 'ai_admitted'
      and admission.owner_key is not distinct from p_owner_key
     and admission.release_id is not distinct from p_release_id
      and admission.mode = p_mode
      and (
        p_mode <> 'live'
        or (
          admission.workspace_id = v_workspace_id
          and exists (
            select 1
            from public.product_event_operation_scopes scope
            where scope.operation_id = admission.operation_id
              and scope.workspace_id = v_workspace_id
              and scope.release_id = p_release_id
          )
        )
      )
    where ledger.operation_id = p_operation_id
      and ledger.state in ('settled', 'uncertain')
      and ledger.outcome_code = p_outcome_code
      and ledger.outcome_code not in ('provider_success', 'success')
      and (
        (ledger.actor_class = 'registered' and ledger.subject_key = p_owner_key
         and p_mode = 'live')
        or (ledger.actor_class = 'demo' and p_owner_key is null and p_mode = 'demo')
        or (ledger.actor_class = 'ops' and p_owner_key is null and p_mode = 'ops')
      );
    if not found then
      raise exception using errcode = 'P0002', message = 'event_outcome_not_found';
    end if;
  end if;
  if p_event_type = 'delete_completed' then
    if p_mode <> 'ops' or p_owner_key is not null or p_activity_id is null
       or p_release_id is null or p_operation_id is null
       or v_actor_class is distinct from 'automated' then
      raise exception using errcode = '22023', message = 'invalid_product_event';
    end if;
    select * into v_receipt
    from public.cleanup_completion_receipts receipt
    where receipt.cleanup_job_id = p_activity_id
    for update;
    if not found or v_receipt.target_type is null then
      raise exception using errcode = 'P0002', message = 'event_admission_not_found';
    end if;
    if v_receipt.operation_proof is null or v_receipt.release_id is null then
      raise exception using errcode='P0002', message='event_source_unverified';
    end if;
    if v_receipt.operation_proof is distinct from
       sha256(convert_to('cleanup:v1:' || p_activity_id::text || ':' || p_operation_id::text, 'UTF8')) then
      raise exception using errcode='23505', message='idempotency_conflict';
    end if;
    if v_receipt.release_id <> p_release_id then
      raise exception using errcode = '23505', message = 'cleanup_release_conflict';
    end if;
    insert into public.product_event_operation_scopes(
      operation_id, workspace_id, release_id, independently_observed
    ) values (p_operation_id, v_workspace_id, p_release_id, true)
    on conflict (operation_id) do update
      set independently_observed = product_event_operation_scopes.independently_observed
                                   or excluded.independently_observed
      where product_event_operation_scopes.workspace_id=excluded.workspace_id
        and product_event_operation_scopes.release_id=excluded.release_id;
    if not exists (
      select 1
      from public.product_event_operation_scopes scope
      where scope.operation_id = p_operation_id
        and scope.workspace_id = v_workspace_id
        and scope.release_id = p_release_id
    ) then
      raise exception using errcode = '23505', message = 'operation_scope_conflict';
    end if;
    select event.event_id into v_event_id
    from public.product_events event
    where event.event_type = 'delete_completed'
      and event.activity_id = p_activity_id
      and event.release_id = p_release_id;
    if found then
      if exists (
        select 1 from public.product_events event
        where event.event_id = v_event_id
          and (event.actor_class <> v_actor_class or event.mode <> 'ops'
               or event.owner_key is not null or event.operation_id is distinct from p_operation_id
               or event.outcome_code is distinct from p_outcome_code)
      ) then
        raise exception using errcode = '23505', message = 'idempotency_conflict';
      end if;
      return v_event_id;
    end if;
    insert into public.product_events(
      operation_id, event_type, owner_key, actor_class, release_id, mode,
      activity_id, workspace_id, eligible_at_event, outcome_code
    ) values (
      p_operation_id, p_event_type, null, v_actor_class, p_release_id, 'ops',
      p_activity_id, v_workspace_id, false, p_outcome_code
    ) returning event_id into v_event_id;
    return v_event_id;
  end if;
  v_event_id := public.append_event_without_outcome_check(
    p_operation_id, p_event_type, p_owner_key, p_actor_class,
    p_release_id, p_mode, p_outcome_code, p_activity_id
  );
  if v_source_release is not null then
    insert into public.product_event_operation_scopes(
      operation_id, workspace_id, release_id, independently_observed
    ) values (p_operation_id, v_workspace_id, p_release_id, true)
    on conflict (operation_id) do update
      set independently_observed = product_event_operation_scopes.independently_observed
                                   or excluded.independently_observed
      where product_event_operation_scopes.workspace_id=excluded.workspace_id
        and product_event_operation_scopes.release_id=excluded.release_id;
    if not exists (
      select 1
      from public.product_event_operation_scopes scope
      where scope.operation_id = p_operation_id
        and scope.workspace_id = v_workspace_id
        and scope.release_id = p_release_id
    ) then
      raise exception using errcode = '23505', message = 'operation_scope_conflict';
    end if;
  else
    -- A non-live fixture label isn't independent source proof.
    v_workspace_id := null;
  end if;
  update public.product_events
  set workspace_id = v_workspace_id, occurred_at = coalesce(v_denied_at,occurred_at)
  where event_id = v_event_id and (workspace_id is distinct from v_workspace_id
            or (v_denied_at is not null and occurred_at is distinct from v_denied_at));
  return v_event_id;
end;
$$;

revoke all on function public.append_event_without_outcome_check(
  uuid, text, uuid, text, text, text, text, uuid
) from public, anon, authenticated, service_role;

do $$
begin
  if to_regprocedure(
       'public.record_metric_coverage_without_release_registry(text,text,text,timestamptz,timestamptz,text,numeric,text,text,timestamptz)'
     ) is null then
    alter function public.record_metric_coverage(
      text, text, text, timestamptz, timestamptz, text, numeric, text, text, timestamptz
    ) rename to record_metric_coverage_without_release_registry;
  end if;
end;
$$;

create or replace function public.record_metric_coverage(
  p_metric text,
  p_release_id text,
  p_mode text,
  p_window_from timestamptz,
  p_window_until timestamptz,
  p_coverage_status text,
  p_coverage_percent numeric,
  p_source_version text,
  p_limitation text default null,
  p_as_of timestamptz default null
)
returns void
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  if not exists (
    select 1 from public.workspace_release_registry release_record
    where release_record.release_id = p_release_id
  ) then
    raise exception using errcode = '22023', message = 'unverified_workspace_release';
  end if;
  perform public.record_metric_coverage_without_release_registry(
    p_metric, p_release_id, p_mode, p_window_from, p_window_until,
    p_coverage_status, p_coverage_percent, p_source_version, p_limitation, p_as_of
  );
end;
$$;

revoke all on function public.record_metric_coverage_without_release_registry(
  text, text, text, timestamptz, timestamptz, text, numeric, text, text, timestamptz
) from public, anon, authenticated, service_role;

do $$
begin
  if to_regprocedure(
       'public.summarize_unfrozen(timestamptz,timestamptz,text)'
     ) is null then
    alter function public.summarize(timestamptz, timestamptz, text)
      rename to summarize_unfrozen;
  end if;
end;
$$;
revoke all on function public.summarize_unfrozen(timestamptz, timestamptz, text)
  from public, anon, authenticated, service_role;
drop function if exists public.summarize(timestamptz, timestamptz, text);

drop function if exists public.create_metric_report_snapshot(
  uuid, text, timestamptz, timestamptz, timestamptz, text, text, text
);

create or replace function public.create_metric_report_snapshot(
  p_workspace_id uuid,
  p_release_id text,
  p_from timestamptz,
  p_until timestamptz,
  p_observed_from timestamptz,
  p_eligibility_coverage_status text,
  p_eligibility_source_version text default null,
  p_eligibility_limitation text default null,
  p_cutoff timestamptz default null
)
returns uuid
language plpgsql
security definer
set search_path = pg_catalog, public, auth
as $$
declare
  v_actor uuid := auth.uid();
  v_cutoff timestamptz;
  v_snapshot_id uuid;
  v_eligible bigint;
  v_workspace_accounts bigint;
  v_eligibility_status text := p_eligibility_coverage_status;
  v_eligibility_source_version text := p_eligibility_source_version;
  v_eligibility_limitation text := p_eligibility_limitation;
  v_window_until timestamptz;
  v_activity_from timestamptz;
  v_dau_from timestamptz;
  v_mau_from timestamptz;
  v_dau_value bigint;
  v_mau_value bigint;
  v_eligible_active bigint;
  v_dau_coverage text;
  v_mau_coverage text;
  v_dau_coverage_percent numeric;
  v_mau_coverage_percent numeric;
  v_dau_coverage_as_of timestamptz;
  v_mau_coverage_as_of timestamptz;
  v_dau_source_version text;
  v_mau_source_version text;
  v_dau_limitation text;
  v_mau_limitation text;
  v_eligible_active_coverage text;
  v_eligible_active_coverage_percent numeric;
  v_eligible_active_coverage_as_of timestamptz;
  v_eligible_active_source_version text;
  v_eligible_active_limitation text;
  v_registration_coverage text;
  v_registration_coverage_percent numeric;
  v_registration_coverage_as_of timestamptz;
  v_registration_source_version text;
  v_registration_limitation text;
  v_registration_count bigint;
  v_live_admitted bigint;
  v_missing_delete_proof boolean;
  v_delete_count bigint;
  v_metric text;
  v_mode text;
  v_metric_coverage public.metric_coverage%rowtype;
  v_eligibility_evidence public.workspace_metric_eligibility_snapshots%rowtype;
begin
  v_cutoff := coalesce(p_cutoff, statement_timestamp());
  if smartcampus_private.workspace_access_status() is distinct from 'active' then
    raise exception using errcode = '42501', message = 'active_workspace_session_required';
  end if;
  if v_actor is null or not exists (
    select 1
    from public.operator_acl acl
    join public.auth_profiles profile on profile.owner_key = acl.owner_key
    join auth.users user_record on user_record.id = profile.owner_key
    where acl.owner_key = v_actor
      and acl.active and acl.revoked_at is null
      and (acl.expires_at is null or acl.expires_at > v_cutoff)
      and profile.account_status = 'active' and profile.is_admin
      and user_record.email_confirmed_at is not null
      and user_record.email_confirmed_at <= v_cutoff
  ) then
    raise exception using errcode = '42501', message = 'operator_required';
  end if;
  if p_workspace_id is null or p_release_id is null
     or p_from is null or p_until is null or p_from > p_until
     or p_until - p_from > interval '90 days'
     or p_observed_from is null or p_observed_from > v_cutoff
     or v_cutoff > statement_timestamp() or p_from > v_cutoff
     or p_eligibility_coverage_status not in ('complete', 'partial', 'unavailable')
     or (p_eligibility_coverage_status <> 'unavailable'
         and nullif(btrim(p_eligibility_source_version), '') is null) then
    raise exception using errcode = '22023', message = 'invalid_metrics_snapshot';
  end if;
  if not exists (
    select 1
    from public.workspace_release_registry release_record
    where release_record.workspace_id = p_workspace_id
      and release_record.release_id = p_release_id
      and release_record.verified_at <= v_cutoff
  ) then
    raise exception using errcode = '22023', message = 'unverified_workspace_release';
  end if;
  if v_cutoff < statement_timestamp() then
    select * into v_eligibility_evidence
    from public.workspace_metric_eligibility_snapshots evidence
    where evidence.workspace_id = p_workspace_id
      and evidence.release_id = p_release_id
      and evidence.cutoff = v_cutoff;
    if found then
      v_eligibility_status := v_eligibility_evidence.coverage_status;
      v_eligible := v_eligibility_evidence.eligible_denominator;
      v_eligibility_source_version := v_eligibility_evidence.source_version;
      v_eligibility_limitation := v_eligibility_evidence.limitation;
    else
      v_eligibility_status := 'unavailable';
      v_eligible := null;
      v_eligibility_source_version := null;
      v_eligibility_limitation :=
        'no dated eligibility evidence exists for the requested historical cutoff';
    end if;
  else
  -- Eligibility is a stock at the cutoff, not an interval cohort at p_until.
  select count(distinct profile.owner_key) into v_workspace_accounts
  from public.auth_profiles profile
  join auth.users user_record on user_record.id = profile.owner_key
  join public.workspace_release_accounts release_account
    on release_account.owner_key = profile.owner_key
   and release_account.workspace_id = p_workspace_id
  join public.consent_policy policy
    on policy.policy_key = 1 and policy.current_version = profile.consent_version
  where profile.account_class = 'registered'
    and profile.account_status = 'active'
    and not profile.is_admin
    and profile.verified_consent
    and profile.consent_accepted_at is not null
    and user_record.email_confirmed_at is not null
    and user_record.email_confirmed_at <= v_cutoff
    and user_record.created_at <= v_cutoff
    and release_account.verified_at <= v_cutoff;
  v_eligible := case
    when v_eligibility_status = 'unavailable' then null
    else v_workspace_accounts
  end;
  end if;
  v_window_until := least(p_until, v_cutoff);
  v_activity_from := least(v_window_until, greatest(p_from, p_observed_from));
  v_dau_from := greatest(
    v_activity_from,
    ((v_window_until at time zone 'Asia/Almaty')::date::timestamp
      at time zone 'Asia/Almaty')
  );
  v_mau_from := greatest(
    v_activity_from,
    (((v_window_until at time zone 'Asia/Almaty')::date - 29)::timestamp
      at time zone 'Asia/Almaty')
  );
  insert into public.metric_report_snapshots(
    workspace_id, release_id, window_from, window_until, cutoff, observed_from,
    eligibility_coverage_status, eligible_denominator, eligibility_source_version,
    eligibility_limitation, created_by
  ) values (
    p_workspace_id, p_release_id, p_from, p_until, v_cutoff, p_observed_from,
    v_eligibility_status, v_eligible, v_eligibility_source_version,
    v_eligibility_limitation, v_actor
  ) returning snapshot_id into v_snapshot_id;

  insert into public.metric_report_snapshot_accounts(snapshot_id, owner_key)
  select v_snapshot_id, profile.owner_key
  from public.auth_profiles profile
  join auth.users user_record on user_record.id = profile.owner_key
  join public.workspace_release_accounts release_account
    on release_account.owner_key = profile.owner_key
   and release_account.workspace_id = p_workspace_id
  where v_eligibility_status <> 'unavailable'
    and release_account.verified_at <= v_cutoff
    and user_record.created_at <= v_cutoff
    and (
      v_cutoff < statement_timestamp()
      or (
        profile.account_class = 'registered'
        and profile.account_status = 'active'
        and not profile.is_admin
        and profile.verified_consent
        and profile.consent_accepted_at is not null
        and user_record.email_confirmed_at is not null
        and user_record.email_confirmed_at <= v_cutoff
      )
    );

  insert into public.metric_report_snapshot_values(
    snapshot_id, metric, classification, release_id, mode, value, denominator,
    coverage_status, coverage_percent, coverage_as_of, source_version, limitation
  )
  select v_snapshot_id, report.metric, report.classification, report.release_id,
         report.mode,
         case when report.metric = 'total_registered' then v_eligible else null end,
         case when report.metric in (
                    'active_accounts', 'activated_accounts', 'course_created',
                    'document_ready', 'grounded_chat', 'deadline_saved'
              ) then v_eligible else null end,
         case when report.metric = 'total_registered'
              then v_eligibility_status else 'unavailable' end,
         case when report.metric = 'total_registered'
                    and v_eligibility_status = 'complete'
              then 100 else null end,
         case when report.metric = 'total_registered'
                    and v_eligibility_status <> 'unavailable'
              then v_cutoff else null end,
         case when report.metric = 'total_registered'
              then v_eligibility_source_version else null end,
         case when report.metric = 'total_registered'
              then v_eligibility_limitation else null end
  -- The legacy rollup supplies row identities only, never observations,
  -- denominators or coverage for the frozen cutoff.
  from public.summarize_unfrozen(v_activity_from, v_window_until, p_release_id) report;

  for v_metric, v_mode in
    select snapshot_value.metric, snapshot_value.mode
    from public.metric_report_snapshot_values snapshot_value
    where snapshot_value.snapshot_id = v_snapshot_id
      and snapshot_value.metric not in (
        'total_registered', 'active_accounts', 'rolling_30_day_mau',
        'eligible_active'
      )
  loop
    select * into v_metric_coverage
    from public.metric_coverage coverage
    where coverage.metric = v_metric
      and coverage.release_id = p_release_id
      and coverage.mode = v_mode
      and coverage.window_from = v_activity_from
      and coverage.window_until = v_window_until
      and coverage.as_of <= v_cutoff;
    if v_activity_from >= v_window_until or not found then
      update public.metric_report_snapshot_values snapshot_value
      set value = null,
          denominator = case when v_metric = 'new_registered'
                             then v_eligible else snapshot_value.denominator end,
          coverage_status = 'unavailable',
          coverage_percent = null,
          coverage_as_of = v_cutoff,
          source_version = null,
          limitation = case
            when v_activity_from >= v_window_until
              then 'no elapsed effective observation interval'
            else 'metric coverage is unavailable for the effective interval'
          end
      where snapshot_value.snapshot_id = v_snapshot_id
        and snapshot_value.metric = v_metric
        and snapshot_value.mode = v_mode;
    else
      update public.metric_report_snapshot_values snapshot_value
      set value = case when v_metric_coverage.coverage_status = 'unavailable'
                       then null else snapshot_value.value end,
          denominator = case when v_metric = 'new_registered'
                             then v_eligible else snapshot_value.denominator end,
          coverage_status = v_metric_coverage.coverage_status,
          coverage_percent = v_metric_coverage.coverage_percent,
          coverage_as_of = v_metric_coverage.as_of,
          source_version = v_metric_coverage.source_version,
          limitation = v_metric_coverage.limitation
      where snapshot_value.snapshot_id = v_snapshot_id
        and snapshot_value.metric = v_metric
        and snapshot_value.mode = v_mode;
    end if;
  end loop;

  select coverage.coverage_status, coverage.coverage_percent, coverage.as_of,
         coverage.source_version, coverage.limitation
  into v_dau_coverage, v_dau_coverage_percent, v_dau_coverage_as_of,
       v_dau_source_version, v_dau_limitation
  from public.metric_coverage coverage
  where coverage.metric = 'active_accounts'
    and coverage.release_id = p_release_id
    and coverage.mode = 'live'
    and coverage.window_from = v_dau_from
    and coverage.window_until = v_window_until
    and coverage.as_of <= v_cutoff;
  if v_dau_from >= v_window_until then
    v_dau_coverage := 'unavailable';
    v_dau_coverage_percent := null;
    v_dau_coverage_as_of := v_cutoff;
    v_dau_source_version := null;
    v_dau_limitation := 'no elapsed observation coverage';
  elsif v_dau_coverage is null then
    v_dau_coverage := 'unavailable';
    v_dau_coverage_as_of := v_cutoff;
    v_dau_limitation := 'coverage is unavailable for the effective DAU interval';
  end if;
  select coverage.coverage_status, coverage.coverage_percent, coverage.as_of,
         coverage.source_version, coverage.limitation
  into v_mau_coverage, v_mau_coverage_percent, v_mau_coverage_as_of,
       v_mau_source_version, v_mau_limitation
  from public.metric_coverage coverage
  where coverage.metric = 'active_accounts'
    and coverage.release_id = p_release_id
    and coverage.mode = 'live'
    and coverage.window_from = v_mau_from
    and coverage.window_until = v_window_until
    and coverage.as_of <= v_cutoff;
  if v_mau_coverage is null then
    v_mau_coverage := 'unavailable';
    v_mau_coverage_as_of := v_cutoff;
    if v_mau_from >= v_window_until then
      v_mau_limitation := 'no elapsed observation coverage';
    else
      v_mau_limitation := 'coverage is unavailable for the effective rolling MAU interval';
    end if;
  end if;
  select coverage.coverage_status, coverage.coverage_percent, coverage.as_of,
         coverage.source_version, coverage.limitation
  into v_eligible_active_coverage, v_eligible_active_coverage_percent,
       v_eligible_active_coverage_as_of, v_eligible_active_source_version,
       v_eligible_active_limitation
  from public.metric_coverage coverage
  where coverage.metric = 'eligible_active'
    and coverage.release_id = p_release_id
    and coverage.mode = 'live'
    and coverage.window_from = v_activity_from
    and coverage.window_until = v_window_until
    and coverage.as_of <= v_cutoff;
  if v_activity_from >= v_window_until then
    v_eligible_active_coverage := 'unavailable';
    v_eligible_active_coverage_percent := null;
    v_eligible_active_coverage_as_of := v_cutoff;
    v_eligible_active_source_version := null;
    v_eligible_active_limitation := 'no elapsed observation coverage';
  elsif v_eligible_active_coverage is null then
    v_eligible_active_coverage := 'unavailable';
    v_eligible_active_coverage_as_of := v_cutoff;
    v_eligible_active_limitation :=
      'coverage is unavailable for the effective eligible-activity interval';
  end if;
  select coverage.coverage_status, coverage.coverage_percent, coverage.as_of,
         coverage.source_version, coverage.limitation
  into v_registration_coverage, v_registration_coverage_percent,
       v_registration_coverage_as_of, v_registration_source_version,
       v_registration_limitation
  from public.metric_coverage coverage
  where coverage.metric = 'new_registered'
    and coverage.release_id = p_release_id
    and coverage.mode = 'live'
    and coverage.window_from = v_activity_from
    and coverage.window_until = v_window_until
    and coverage.as_of <= v_cutoff;
  if v_activity_from >= v_window_until then
    v_registration_coverage := 'unavailable';
    v_registration_coverage_percent := null;
    v_registration_coverage_as_of := v_cutoff;
    v_registration_source_version := null;
    v_registration_limitation := 'no elapsed observation coverage';
  elsif v_registration_coverage is null then
    v_registration_coverage := 'unavailable';
    v_registration_coverage_as_of := v_cutoff;
    v_registration_limitation :=
      'registration source coverage is unavailable for the effective interval';
  end if;

  select count(distinct event.owner_key) into v_dau_value
  from public.product_events event
  where v_dau_from < v_window_until
    and event.workspace_id = p_workspace_id
    and exists (
      select 1 from public.product_event_operation_scopes scope
      where scope.operation_id = event.operation_id
        and scope.workspace_id = p_workspace_id
        and scope.release_id = p_release_id
    )
    and event.actor_class = 'registered'
    and event.mode = 'live'
    and event.eligible_at_event
    and event.event_type in ('document_ready', 'grounded_chat', 'deadline_saved')
    and event.release_id = p_release_id
    and event.occurred_at >= v_dau_from
    and event.occurred_at < v_window_until
    and event.occurred_at <= v_cutoff;
  select count(distinct event.owner_key) into v_mau_value
  from public.product_events event
  where v_mau_from < v_window_until
    and event.workspace_id = p_workspace_id
    and exists (
      select 1 from public.product_event_operation_scopes scope
      where scope.operation_id = event.operation_id
        and scope.workspace_id = p_workspace_id
        and scope.release_id = p_release_id
    )
    and event.actor_class = 'registered'
    and event.mode = 'live'
    and event.eligible_at_event
    and event.event_type in ('document_ready', 'grounded_chat', 'deadline_saved')
    and event.release_id = p_release_id
    and event.occurred_at >= v_mau_from
    and event.occurred_at < v_window_until
    and event.occurred_at <= v_cutoff;
  select count(distinct event.owner_key) into v_eligible_active
  from public.product_events event
  where v_activity_from < v_window_until
    and event.workspace_id = p_workspace_id
    and exists (
      select 1 from public.product_event_operation_scopes scope
      where scope.operation_id = event.operation_id
        and scope.workspace_id = p_workspace_id
        and scope.release_id = p_release_id
    )
    and event.actor_class = 'registered'
    and event.mode = 'live'
    and event.eligible_at_event
    and event.event_type in ('document_ready', 'grounded_chat', 'deadline_saved')
    and event.release_id = p_release_id
    and event.occurred_at >= v_activity_from
    and event.occurred_at < v_window_until
    and event.occurred_at <= v_cutoff;

  update public.metric_report_snapshot_values snapshot_value
  set value = case when v_dau_coverage = 'unavailable' then null else v_dau_value end,
      denominator = v_eligible,
      coverage_status = v_dau_coverage,
      coverage_percent = v_dau_coverage_percent,
      coverage_as_of = v_dau_coverage_as_of,
      source_version = v_dau_source_version,
      limitation = v_dau_limitation
  where snapshot_value.snapshot_id = v_snapshot_id
    and snapshot_value.metric = 'active_accounts'
    and snapshot_value.mode = 'live';

  insert into public.metric_report_snapshot_values(
    snapshot_id, metric, classification, release_id, mode, value, denominator,
    coverage_status, coverage_percent, coverage_as_of, source_version, limitation
  ) values
    (v_snapshot_id, 'rolling_30_day_mau', 'registered', p_release_id, 'live',
     case when v_mau_coverage = 'unavailable' then null else v_mau_value end,
     v_eligible, v_mau_coverage, v_mau_coverage_percent, v_mau_coverage_as_of,
     v_mau_source_version, v_mau_limitation),
    (v_snapshot_id, 'eligible_active', 'registered', p_release_id, 'live',
     case when v_eligible_active_coverage = 'unavailable'
          then null else v_eligible_active end,
     v_eligible, case when v_eligible_active_coverage = 'complete'
                      then 'observed' else v_eligible_active_coverage end,
     v_eligible_active_coverage_percent, v_eligible_active_coverage_as_of,
     v_eligible_active_source_version, v_eligible_active_limitation)
  on conflict (snapshot_id, metric, mode) do update
  set value = excluded.value, denominator = excluded.denominator,
      coverage_status = excluded.coverage_status,
      coverage_percent = excluded.coverage_percent,
      coverage_as_of = excluded.coverage_as_of,
      source_version = excluded.source_version,
      limitation = excluded.limitation;

  select exists (
    select 1
    from public.product_events missing_event
    left join public.cleanup_completion_receipts receipt
      on receipt.cleanup_job_id = missing_event.activity_id
    where missing_event.event_type = 'delete_completed'
      and missing_event.actor_class = 'automated'
      and missing_event.mode = 'ops'
      and missing_event.release_id = p_release_id
      and missing_event.activity_id is not null
      and missing_event.workspace_id = p_workspace_id
      and missing_event.occurred_at <= v_cutoff
      and (
        (receipt.completed_at >= v_activity_from
         and receipt.completed_at < v_window_until)
        -- Without a completion time, the observed delivery may summarize an
        -- operation from any prior time, including this requested interval.
        or (receipt.completed_at is null and missing_event.occurred_at >= v_activity_from)
      )
      and (receipt.cleanup_job_id is null
           or receipt.release_id is distinct from p_release_id
           or receipt.operation_proof is distinct from sha256(convert_to(
                'cleanup:v1:' || missing_event.activity_id::text || ':' ||
                missing_event.operation_id::text, 'UTF8'
              ))
           or not exists (
             select 1 from public.product_event_operation_scopes scope
             where scope.operation_id = missing_event.operation_id
               and scope.workspace_id = p_workspace_id
               and scope.release_id = p_release_id
           ))
  ) into v_missing_delete_proof;

  if v_registration_coverage <> 'unavailable' then
    if v_cutoff < statement_timestamp() then
      -- A historical cohort must survive later membership/account deletion.
      select evidence.registration_count into v_registration_count
      from public.workspace_registration_counts evidence
      where evidence.workspace_id = p_workspace_id and evidence.release_id = p_release_id
        and evidence.window_from = v_activity_from and evidence.window_until = v_window_until
        and evidence.cutoff = v_cutoff and evidence.source_version = v_registration_source_version;
      if not found then
        v_registration_coverage := 'unavailable';
        v_registration_coverage_percent := null;
        v_registration_coverage_as_of := v_cutoff;
        v_registration_source_version := null;
        v_registration_limitation := 'No dated registration count for this source version and effective interval.';
      end if;
    else
      select count(distinct user_record.id) into v_registration_count
      from public.workspace_release_accounts release_account
      join auth.users user_record on user_record.id = release_account.owner_key
      where release_account.workspace_id = p_workspace_id
        and release_account.verified_at <= v_cutoff
        and user_record.email_confirmed_at >= v_activity_from
        and user_record.email_confirmed_at < v_window_until;
    end if;
  end if;
  update public.metric_report_snapshot_values snapshot_value
  set value = v_registration_count,
      denominator = v_eligible,
      coverage_status = v_registration_coverage,
      coverage_percent = case
        when v_registration_coverage = 'complete' then 100
        else v_registration_coverage_percent end,
      coverage_as_of = v_registration_coverage_as_of,
      source_version = v_registration_source_version,
      limitation = v_registration_limitation
  where snapshot_value.snapshot_id = v_snapshot_id
    and snapshot_value.metric = 'new_registered'
    and snapshot_value.mode = 'live';

  update public.metric_report_snapshot_values snapshot_value
  set value = case when snapshot_value.coverage_status = 'unavailable'
                   then null else (
    select count(*)
    from public.product_events event
    where event.event_type = snapshot_value.metric
      and event.workspace_id = p_workspace_id
      and exists (
        select 1 from public.product_event_operation_scopes scope
        where scope.operation_id = event.operation_id
          and scope.workspace_id = p_workspace_id
          and scope.release_id = p_release_id
      )
      and event.actor_class = 'registered'
      and event.mode = 'live'
      and event.release_id = p_release_id
      and event.occurred_at >= v_activity_from
      and event.occurred_at < v_window_until
      and event.occurred_at <= v_cutoff
  ) end,
      denominator = v_eligible
  where snapshot_value.snapshot_id = v_snapshot_id
    and snapshot_value.mode = 'live'
    and snapshot_value.metric in (
      'course_created', 'document_ready', 'grounded_chat', 'deadline_saved'
    );

  update public.metric_report_snapshot_values snapshot_value
  set value = case when snapshot_value.coverage_status = 'unavailable'
                   then null else (
    select count(*)
    from (
      select event.owner_key
      from public.product_events event
      where event.actor_class = 'registered'
        and event.workspace_id = p_workspace_id
        and exists (
          select 1 from public.product_event_operation_scopes scope
          where scope.operation_id = event.operation_id
            and scope.workspace_id = p_workspace_id
            and scope.release_id = p_release_id
        )
        and event.mode = 'live'
        and event.eligible_at_event
        and event.event_type in ('document_ready', 'grounded_chat', 'deadline_saved')
        and event.release_id = p_release_id
        and event.occurred_at >= v_activity_from
        and event.occurred_at < v_window_until
        and event.occurred_at <= v_cutoff
      group by event.owner_key
      having bool_or(
        (event.occurred_at at time zone 'Asia/Almaty')::date
        = (p_from at time zone 'Asia/Almaty')::date
      )
      and count(distinct (event.occurred_at at time zone 'Asia/Almaty')::date) >= 2
    ) returning_accounts
  ) end,
      denominator = (
        select count(distinct event.owner_key)
        from public.product_events event
        where event.actor_class = 'registered'
          and event.workspace_id = p_workspace_id
          and exists (
            select 1 from public.product_event_operation_scopes scope
            where scope.operation_id = event.operation_id
              and scope.workspace_id = p_workspace_id
              and scope.release_id = p_release_id
          )
          and event.mode = 'live'
          and event.eligible_at_event
          and event.event_type in ('document_ready', 'grounded_chat', 'deadline_saved')
          and event.release_id = p_release_id
          and event.occurred_at >= v_activity_from
          and event.occurred_at < v_window_until
          and event.occurred_at <= v_cutoff
          and (event.occurred_at at time zone 'Asia/Almaty')::date
              = (p_from at time zone 'Asia/Almaty')::date
      )
  where snapshot_value.snapshot_id = v_snapshot_id
    and snapshot_value.metric = 'returned_accounts'
    and snapshot_value.mode = 'live';

  update public.metric_report_snapshot_values snapshot_value
  set value = case when snapshot_value.coverage_status = 'unavailable'
                   then null else (
    select count(distinct course.owner_key)
    from public.product_events course
    where course.event_type = 'course_created'
      and course.workspace_id = p_workspace_id
      and exists (
        select 1 from public.product_event_operation_scopes scope
        where scope.operation_id = course.operation_id
          and scope.workspace_id = p_workspace_id
          and scope.release_id = p_release_id
      )
      and course.actor_class = 'registered'
      and course.mode = 'live'
      and course.activity_id is not null
      and course.activity_course_id is not null
      and course.consent_version is not null
      and course.release_id = p_release_id
      and course.occurred_at >= v_activity_from
      and course.occurred_at < v_window_until
      and course.occurred_at <= v_cutoff
      and exists (
        select 1
        from public.product_events ready
        where ready.owner_key = course.owner_key
          and ready.workspace_id = p_workspace_id
          and exists (
            select 1 from public.product_event_operation_scopes scope
            where scope.operation_id = ready.operation_id
              and scope.workspace_id = p_workspace_id
              and scope.release_id = p_release_id
          )
          and ready.event_type = 'document_ready'
          and ready.actor_class = 'registered'
          and ready.mode = 'live'
          and ready.eligible_at_event
          and ready.activity_course_id = course.activity_course_id
          and ready.occurred_at >= course.occurred_at
          and ready.occurred_at < v_window_until
          and ready.occurred_at <= v_cutoff
          and ready.release_id = p_release_id
          and exists (
            select 1
            from public.product_events meaningful
            where meaningful.owner_key = ready.owner_key
              and meaningful.workspace_id = p_workspace_id
              and exists (
                select 1 from public.product_event_operation_scopes scope
                where scope.operation_id = meaningful.operation_id
                  and scope.workspace_id = p_workspace_id
                  and scope.release_id = p_release_id
              )
              and meaningful.event_type in ('grounded_chat', 'deadline_saved')
              and meaningful.actor_class = 'registered'
              and meaningful.mode = 'live'
              and meaningful.eligible_at_event
              and meaningful.activity_course_id = ready.activity_course_id
              and meaningful.occurred_at >= ready.occurred_at
              and meaningful.occurred_at < v_window_until
              and meaningful.occurred_at <= v_cutoff
              and meaningful.release_id = p_release_id
          )
      )
  ) end,
      denominator = v_eligible
  where snapshot_value.snapshot_id = v_snapshot_id
    and snapshot_value.metric = 'activated_accounts'
    and snapshot_value.mode = 'live';

  -- A denied request is a count, not a ratio. Match its event, scope and
  -- coverage to the same clipped interval; never inherit a wider count.
  update public.metric_report_snapshot_values snapshot_value
  set value = case when snapshot_value.coverage_status <> 'unavailable' then (
    select count(*)
    from public.product_events event
    join public.product_event_operation_scopes scope
      on scope.operation_id = event.operation_id
     and scope.workspace_id = event.workspace_id and scope.release_id = event.release_id
    where event.event_type = 'rate_limited' and event.mode = 'live'
      and event.actor_class = 'registered' and event.workspace_id = p_workspace_id
      and event.release_id = p_release_id
      and event.occurred_at >= v_activity_from and event.occurred_at < v_window_until
  ) end, denominator = null
  where snapshot_value.snapshot_id = v_snapshot_id
    and snapshot_value.metric = 'rate_limited' and snapshot_value.mode = 'live';

  select count(distinct ledger.operation_id) into v_live_admitted
  from public.ai_usage_ledger ledger
  join public.product_events event
    on event.operation_id = ledger.operation_id
   and event.event_type = 'ai_admitted'
   and event.owner_key = ledger.subject_key
   and event.release_id = p_release_id
   and event.workspace_id = p_workspace_id
   and exists (
     select 1 from public.product_event_operation_scopes scope
     where scope.operation_id = event.operation_id
       and scope.workspace_id = p_workspace_id
       and scope.release_id = p_release_id
   )
   and event.mode = 'live'
   and event.actor_class = 'registered'
   and event.occurred_at <= v_cutoff
  where ledger.actor_class = 'registered'
    and ledger.state <> 'rejected'
    and ledger.created_at >= v_activity_from
    and ledger.created_at < v_window_until
    and ledger.created_at <= v_cutoff;
  update public.metric_report_snapshot_values snapshot_value
  set value = case when snapshot_value.coverage_status = 'unavailable'
                   then null else v_live_admitted end
  where snapshot_value.snapshot_id = v_snapshot_id
    and snapshot_value.metric = 'ai_admitted'
    and snapshot_value.mode = 'live';

  update public.metric_report_snapshot_values snapshot_value
  set value = case when snapshot_value.coverage_status = 'unavailable'
                   then null else (
    select count(distinct ledger.operation_id)
    from public.ai_usage_ledger ledger
    join public.product_events event
      on event.operation_id = ledger.operation_id
     and event.event_type = 'ai_settled'
     and event.owner_key = ledger.subject_key
     and event.release_id = p_release_id
     and event.workspace_id = p_workspace_id
     and exists (
       select 1 from public.product_event_operation_scopes scope
       where scope.operation_id = event.operation_id
         and scope.workspace_id = p_workspace_id
         and scope.release_id = p_release_id
     )
     and event.mode = 'live'
     and event.actor_class = 'registered'
     and event.occurred_at <= v_cutoff
    where ledger.actor_class = 'registered'
      and ledger.state in ('settled', 'uncertain')
      and ledger.settled_at >= v_activity_from
      and ledger.settled_at < v_window_until
      and ledger.settled_at <= v_cutoff
  ) end
  where snapshot_value.snapshot_id = v_snapshot_id
    and snapshot_value.metric = 'ai_settled'
    and snapshot_value.mode = 'live';

  update public.metric_report_snapshot_values snapshot_value
  set value = case when snapshot_value.coverage_status = 'unavailable'
                   then null else (
    select count(distinct error_event.operation_id)
    from public.product_events error_event
    join public.ai_usage_ledger ledger
      on ledger.operation_id = error_event.operation_id
     and ledger.actor_class = 'registered'
     and ledger.subject_key = error_event.owner_key
     and ledger.state in ('settled', 'uncertain')
     and ledger.outcome_code = error_event.outcome_code
     and ledger.outcome_code not in ('provider_success', 'success')
    join public.product_events admission
      on admission.operation_id = ledger.operation_id
     and admission.event_type = 'ai_admitted'
     and admission.owner_key = error_event.owner_key
     and admission.release_id = p_release_id
     and admission.workspace_id = p_workspace_id
     and exists (
       select 1 from public.product_event_operation_scopes scope
       where scope.operation_id = admission.operation_id
         and scope.workspace_id = p_workspace_id
         and scope.release_id = p_release_id
     )
     and admission.mode = 'live'
     and admission.actor_class = 'registered'
     and admission.occurred_at <= v_cutoff
    where error_event.event_type = 'operation_error'
      and error_event.workspace_id = p_workspace_id
      and exists (
        select 1 from public.product_event_operation_scopes scope
        where scope.operation_id = error_event.operation_id
          and scope.workspace_id = p_workspace_id
          and scope.release_id = p_release_id
      )
      and error_event.release_id = p_release_id
      and error_event.mode = 'live'
      and error_event.actor_class = 'registered'
      and ledger.created_at >= v_activity_from
      and ledger.created_at < v_window_until
      and ledger.created_at <= v_cutoff
      and ledger.settled_at <= v_cutoff
      and error_event.occurred_at <= v_cutoff
  ) end,
      denominator = v_live_admitted
  where snapshot_value.snapshot_id = v_snapshot_id
    and snapshot_value.metric = 'operation_error'
    and snapshot_value.mode = 'live';

  -- Recreate non-live values for the same effective interval and cutoff as
  -- their coverage. A worker record can be later than its domain operation;
  -- neither an event nor a relevant settlement after cutoff is evidence yet.
  with scoped_events as materialized (
    select event.*, coalesce(scope.independently_observed, false) as source_proven
    from public.product_events event
    left join public.product_event_operation_scopes scope
      on scope.operation_id = event.operation_id
     and scope.workspace_id = event.workspace_id and scope.release_id = event.release_id
    where event.release_id = p_release_id
      and (event.workspace_id is null or event.workspace_id = p_workspace_id)
      and event.occurred_at <= v_cutoff
      and ((event.mode = 'demo' and event.actor_class = 'demo')
         or (event.mode = 'ops' and event.actor_class in ('ops', 'staff', 'automated')))
  ), nonlive_values as (
    select mode, 'demo_events'::text as metric, count(*) as value
    from scoped_events where mode = 'demo'
      and occurred_at >= v_activity_from and occurred_at < v_window_until
    group by mode
    union all
    select mode, 'rate_limited', count(*)
    from scoped_events where event_type = 'rate_limited'
      and occurred_at >= v_activity_from and occurred_at < v_window_until
    group by mode
    union all
    select event.mode, 'signup_admitted', count(distinct admission.operation_id)
    from scoped_events event join public.signup_admissions admission using (operation_id)
    where event.mode = 'ops' and event.event_type = 'signup_admitted'
      and event.source_proven
      and admission.state = 'admitted'
      and admission.admitted_at >= v_activity_from and admission.admitted_at < v_window_until
    group by event.mode
    union all
    select event.mode, 'ai_admitted', count(distinct ledger.operation_id)
    from scoped_events event join public.ai_usage_ledger ledger using (operation_id)
    where event.event_type = 'ai_admitted' and ledger.actor_class = event.mode
      and event.source_proven
      and ledger.state <> 'rejected'
      and ledger.created_at >= v_activity_from and ledger.created_at < v_window_until
    group by event.mode
    union all
    select event.mode, 'ai_settled', count(distinct ledger.operation_id)
    from scoped_events event join public.ai_usage_ledger ledger using (operation_id)
    where event.event_type = 'ai_settled' and ledger.actor_class = event.mode
      and event.source_proven
      and ledger.state in ('settled', 'uncertain')
      and ledger.settled_at >= v_activity_from and ledger.settled_at < v_window_until
    group by event.mode
    union all
    select event.mode, 'operation_error', count(distinct ledger.operation_id)
    from scoped_events event join public.ai_usage_ledger ledger using (operation_id)
    where event.event_type = 'operation_error' and ledger.actor_class = event.mode
      and event.source_proven
      and ledger.state in ('settled', 'uncertain')
      and ledger.outcome_code = event.outcome_code
      and ledger.outcome_code not in ('provider_success', 'success')
      and ledger.created_at >= v_activity_from and ledger.created_at < v_window_until
      and ledger.settled_at <= v_cutoff
      and exists (
        select from scoped_events admission
        where admission.operation_id = event.operation_id
          and admission.mode = event.mode and admission.event_type = 'ai_admitted'
          and admission.source_proven
      )
    group by event.mode
  )
  update public.metric_report_snapshot_values row_value
  set value = coalesce((
        select counted.value from nonlive_values counted
        where counted.metric = row_value.metric and counted.mode = row_value.mode
      ), 0),
      denominator = case when row_value.metric = 'operation_error' and exists (
        select from public.metric_report_snapshot_values admitted_row
        where admitted_row.snapshot_id = v_snapshot_id
          and admitted_row.mode = row_value.mode and admitted_row.metric = 'ai_admitted'
          and admitted_row.coverage_status <> 'unavailable'
      ) then coalesce((
        select admitted.value from nonlive_values admitted
        where admitted.metric = 'ai_admitted' and admitted.mode = row_value.mode
      ), 0) else null end
  where row_value.snapshot_id = v_snapshot_id and row_value.mode in ('demo', 'ops')
    and row_value.metric <> 'delete_completed' and row_value.coverage_status <> 'unavailable';

  select count(distinct event.activity_id) into v_delete_count
  from public.product_events event
  join public.cleanup_completion_receipts receipt
    on receipt.cleanup_job_id = event.activity_id
  where event.event_type = 'delete_completed'
    and event.actor_class = 'automated'
    and event.mode = 'ops'
    and event.activity_id is not null
    and receipt.completed_at >= v_activity_from
    and receipt.completed_at < v_window_until
    and receipt.completed_at <= v_cutoff
    and event.release_id = p_release_id
    and event.workspace_id = p_workspace_id
    and exists (
      select 1 from public.product_event_operation_scopes scope
      where scope.operation_id = event.operation_id
        and scope.workspace_id = p_workspace_id
        and scope.release_id = p_release_id
    )
    and event.occurred_at <= v_cutoff
    and receipt.release_id = p_release_id
    and receipt.operation_proof = sha256(convert_to(
      'cleanup:v1:' || event.activity_id::text || ':' || event.operation_id::text, 'UTF8'
    ));
  update public.metric_report_snapshot_values snapshot_value
  set value = case when v_missing_delete_proof and v_delete_count = 0
                   then null else v_delete_count end,
      coverage_status = case
        when v_missing_delete_proof and v_delete_count = 0 then 'unavailable'
        when v_missing_delete_proof then 'partial'
        else snapshot_value.coverage_status end,
      coverage_percent = case
        when v_missing_delete_proof and v_delete_count = 0 then null
        when v_missing_delete_proof
          then least(coalesce(snapshot_value.coverage_percent, 0), 99.99)
        else snapshot_value.coverage_percent end,
      limitation = case when v_missing_delete_proof then concat_ws(
        '; ', nullif(snapshot_value.limitation, ''),
        'Completion time or source proof is unavailable for one or more deletion events.'
      ) else snapshot_value.limitation end
  where snapshot_value.snapshot_id = v_snapshot_id
    and snapshot_value.metric = 'delete_completed'
    and snapshot_value.mode = 'ops'
    and snapshot_value.coverage_status <> 'unavailable';

  -- Preserve requested report envelope separately from actual per-row bounds.
  -- A stock is measured at cutoff; intervals below are half-open.
  update public.metric_report_snapshot_values row_value
  set effective_from = case
        when row_value.mode = 'live' and row_value.metric = 'total_registered' then v_cutoff
        when row_value.mode = 'live' and row_value.metric = 'active_accounts' then v_dau_from
        when row_value.mode = 'live' and row_value.metric = 'rolling_30_day_mau' then v_mau_from
        else v_activity_from end,
      effective_until = case
        when row_value.mode = 'live' and row_value.metric = 'total_registered' then v_cutoff
        else v_window_until end
  where row_value.snapshot_id = v_snapshot_id;

  delete from public.metric_report_snapshot_accounts
  where snapshot_id = v_snapshot_id;

  return v_snapshot_id;
end;
$$;

-- PostgreSQL cannot append OUT columns with CREATE OR REPLACE. Only the
-- older unshipped 005 shape needs replacement. Do not CASCADE; a third-party
-- dependent view must be explicitly migrated instead of silently destroyed.
do $append_effective_bounds$
begin
  if exists (
    select 1 from pg_proc p where p.oid = to_regprocedure('public.summarize(uuid)')
      and not ('effective_until' = any(p.proargnames))
  ) then
    drop function public.summarize(uuid);
  end if;
end;
$append_effective_bounds$;

create or replace function public.summarize(p_snapshot_id uuid)
returns table (
  snapshot_id uuid,
  workspace_id uuid,
  metric text,
  window_from timestamptz,
  window_until timestamptz,
  timezone text,
  as_of timestamptz,
  observed_from timestamptz,
  classification text,
  release_id text,
  mode text,
  value bigint,
  denominator bigint,
  coverage_status text,
  coverage_percent numeric,
  coverage_as_of timestamptz,
  source_version text,
  limitation text,
  effective_from timestamptz,
  effective_until timestamptz
)
language plpgsql
stable
security definer
set search_path = pg_catalog, public
as $$
declare
  v_actor uuid := auth.uid();
begin
  if smartcampus_private.workspace_access_status() is distinct from 'active' then
    raise exception using errcode = '42501', message = 'active_workspace_session_required';
  end if;
  if v_actor is null or not exists (
    select 1
    from public.operator_acl acl
    join public.auth_profiles profile on profile.owner_key = acl.owner_key
    join auth.users user_record on user_record.id = profile.owner_key
    where acl.owner_key = v_actor
      and acl.active and acl.revoked_at is null
      and (acl.expires_at is null or acl.expires_at > statement_timestamp())
      and profile.account_status = 'active' and profile.is_admin
      and user_record.email_confirmed_at is not null
      and user_record.email_confirmed_at <= statement_timestamp()
  ) then
    raise exception using errcode = '42501', message = 'operator_required';
  end if;
  return query
  select snapshot.snapshot_id, snapshot.workspace_id, snapshot_value.metric,
         snapshot.window_from, snapshot.window_until, 'Asia/Almaty',
         snapshot.cutoff, snapshot.observed_from, snapshot_value.classification,
         snapshot.release_id, snapshot_value.mode, snapshot_value.value, snapshot_value.denominator,
         snapshot_value.coverage_status, snapshot_value.coverage_percent, snapshot_value.coverage_as_of,
         snapshot_value.source_version, snapshot_value.limitation,
         snapshot_value.effective_from, snapshot_value.effective_until
  from public.metric_report_snapshots snapshot
  join public.metric_report_snapshot_values snapshot_value
    on snapshot_value.snapshot_id = snapshot.snapshot_id
  where snapshot.snapshot_id = p_snapshot_id;
  if not found then
    raise exception using errcode = 'P0002', message = 'metrics_snapshot_not_found';
  end if;
end;
$$;

create or replace function public.prune_completed_cleanup_receipts()
returns integer
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_deleted integer;
begin
  delete from public.cleanup_jobs job
  where job.state = 'completed'
    and job.completed_at < clock_timestamp() - interval '180 days';
  get diagnostics v_deleted = row_count;
  return v_deleted;
end;
$$;

create or replace function public.complete_cleanup(
  p_job_id uuid,
  p_lease_token uuid
)
returns text
language plpgsql
security definer
set search_path = pg_catalog, public, storage, auth
as $$
declare
  v_job public.cleanup_jobs%rowtype;
  v_completed_at timestamptz;
  v_scrub_identifiers boolean;
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  select * into v_job from public.cleanup_jobs job
  where job.id = p_job_id for update;
  if not found then
    raise exception using errcode = 'P0002', message = 'cleanup_job_not_found';
  end if;
  if v_job.state = 'completed' then
    return 'completed';
  end if;
  if v_job.state <> 'claimed' or v_job.lease_token is distinct from p_lease_token
     or v_job.lease_expires_at <= clock_timestamp() then
    raise exception using errcode = '55P03', message = 'cleanup_lease_lost';
  end if;
  if exists (
    select 1
    from public.cleanup_job_objects recorded
    left join storage.objects object
      on object.bucket_id = recorded.bucket_id and object.name = recorded.object_key
    where recorded.job_id = v_job.id
      and (recorded.verified_absent_at is null or object.id is not null)
  ) then
    raise exception using errcode = 'P0001', message = 'storage_cleanup_unverified';
  end if;
  if v_job.target_type = 'account'
     and exists (select 1 from auth.users user_record where user_record.id = v_job.owner_key) then
    raise exception using errcode = 'P0001', message = 'auth_identity_cleanup_pending';
  end if;
  v_scrub_identifiers := v_job.target_type = 'account'
    or not exists (
      select 1 from auth.users user_record where user_record.id = v_job.owner_key
    );
  update public.upload_admission_receipts receipt
  set terminal_status = 'removed',
      intent_id = null,
      course_id = null,
      document_id = null,
      bucket_id = null,
      object_key = null,
      request_fingerprint = null,
      expires_at = null,
      owner_key = case when v_job.target_type = 'account' then null else receipt.owner_key end
  where (
    receipt.owner_key = v_job.owner_key
    and (
      (v_job.target_type = 'document' and receipt.document_id = v_job.target_id)
      or (v_job.target_type = 'course' and receipt.course_id = v_job.target_id)
      or v_job.target_type = 'account'
    )
  ) or (
    v_job.target_type = 'account'
    and receipt.owner_key is null
    and left(receipt.object_key, char_length(v_job.owner_key::text) + 1)
        = v_job.owner_key::text || '/'
  );
  delete from public.upload_intents intent
  where intent.owner_key = v_job.owner_key
    and (
      (v_job.target_type = 'document' and intent.document_id = v_job.target_id)
      or (v_job.target_type = 'course' and intent.course_id = v_job.target_id)
      or v_job.target_type = 'account'
    );
  if v_job.target_type = 'document' then
    delete from public.documents document
    where document.owner_key = v_job.owner_key and document.id = v_job.target_id;
  elsif v_job.target_type = 'course' then
    delete from public.courses course
    where course.owner_key = v_job.owner_key and course.id = v_job.target_id;
  else
    delete from public.auth_profiles profile
    where profile.owner_key = v_job.owner_key and profile.account_status = 'deleting';
    update public.cleanup_jobs prior_job
    set owner_key = null,
        target_id = null,
        operation_id = null,
        error_code = null,
        updated_at = clock_timestamp()
    where prior_job.owner_key = v_job.owner_key
      and prior_job.state = 'completed';
  end if;
  v_completed_at := clock_timestamp();
  update public.cleanup_jobs
  set state = 'completed', lease_token = null, lease_expires_at = null,
      owner_key = case when v_scrub_identifiers then null else owner_key end,
      target_id = case when v_scrub_identifiers then null else target_id end,
      operation_id = case when v_scrub_identifiers then null else operation_id end,
      completed_at = v_completed_at, updated_at = v_completed_at, error_code = null
  where id = p_job_id;
  insert into public.cleanup_completion_receipts(
    cleanup_job_id, completed_at, target_type, release_id, operation_proof
  ) values (
    p_job_id, v_completed_at, v_job.target_type,
    (select release_id from public.product_source_release_evidence
     where source_kind='cleanup_jobs' and source_key=p_job_id),
    -- Job-salted correlation, no owner, target or reversible raw operation ID.
    case when v_job.operation_id is not null
           and v_job.operation_id is distinct from v_job.owner_key
           and v_job.operation_id is distinct from v_job.target_id
         then sha256(convert_to('cleanup:v1:' || p_job_id::text || ':' ||
                                v_job.operation_id::text, 'UTF8')) end
  ) on conflict (cleanup_job_id) do nothing;
  delete from public.cleanup_job_objects where job_id = p_job_id;
  return 'completed';
end;
$$;

create or replace function public.sanitize_removed_document_content()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
begin
  if old.deleted_at is null and new.deleted_at is not null then
    update public.messages message
    set content = '[Source removed]'
    where message.owner_key = new.owner_key
      and exists (
        select 1 from public.message_citations citation
        where citation.owner_key = new.owner_key
          and citation.message_id = message.id
          and citation.document_id = new.id
      );
    delete from public.message_citations citation
    where citation.owner_key = new.owner_key and citation.document_id = new.id;
  end if;
  return new;
end;
$$;

create or replace function public.sanitize_removed_course_content()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
begin
  if old.deleted_at is null and new.deleted_at is not null then
    update public.messages message
    set content = '[Source removed]'
    where message.owner_key = new.owner_key
      and exists (
        select 1
        from public.message_citations citation
        join public.documents document
          on document.owner_key = citation.owner_key
         and document.id = citation.document_id
        where citation.owner_key = new.owner_key
          and citation.message_id = message.id
          and document.course_id = new.id
      );
    delete from public.message_citations citation
    using public.documents document
    where citation.owner_key = new.owner_key
      and document.owner_key = citation.owner_key
      and document.id = citation.document_id
      and document.course_id = new.id;
  end if;
  return new;
end;
$$;

drop trigger if exists documents_sanitize_removed_content on public.documents;
create trigger documents_sanitize_removed_content
  before update of deleted_at on public.documents
  for each row execute function public.sanitize_removed_document_content();

drop trigger if exists courses_sanitize_removed_content on public.courses;
create trigger courses_sanitize_removed_content
  before update of deleted_at on public.courses
  for each row execute function public.sanitize_removed_course_content();

revoke all on function public.register_workspace_release(uuid, text, text, text)
  from public, anon, authenticated, service_role;
revoke all on function public.record_workspace_release_account(uuid, uuid, text)
  from public, anon, authenticated, service_role;
revoke all on function public.record_workspace_metric_eligibility_snapshot(
  uuid, text, timestamptz, text, bigint, text, text
) from public, anon, authenticated, service_role;
revoke all on function public.create_metric_report_snapshot(
  uuid, text, timestamptz, timestamptz, timestamptz, text, text, text, timestamptz
) from public, anon, authenticated, service_role;
revoke all on function public.summarize(uuid)
  from public, anon, authenticated, service_role;
revoke all on function public.sanitize_removed_document_content()
  from public, anon, authenticated, service_role;
revoke all on function public.sanitize_removed_course_content()
  from public, anon, authenticated, service_role;

grant execute on function public.register_workspace_release(uuid, text, text, text)
  to service_role;
grant execute on function public.record_workspace_release_account(uuid, uuid, text)
  to service_role;
grant execute on function public.record_workspace_metric_eligibility_snapshot(
  uuid, text, timestamptz, text, bigint, text, text
) to service_role;
grant execute on function public.create_metric_report_snapshot(
  uuid, text, timestamptz, timestamptz, timestamptz, text, text, text, timestamptz
) to authenticated;
grant execute on function public.summarize(uuid) to authenticated;
grant execute on function public.create_document_upload_intent(
  uuid, uuid, uuid, text, text, bigint
) to authenticated;
grant execute on function public.begin_ai_send(uuid) to service_role;
grant execute on function public.append_event(
  uuid, text, uuid, text, text, text, text, uuid
) to service_role;
grant execute on function public.record_metric_coverage(
  text, text, text, timestamptz, timestamptz, text, numeric, text, text, timestamptz
) to service_role;
grant execute on function public.complete_cleanup(uuid, uuid) to service_role;

commit;
