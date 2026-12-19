begin;

create table if not exists public.quota_lock_rows (
  scope text primary key check (char_length(scope) between 1 and 200)
);
insert into public.quota_lock_rows(scope) values ('upload:capacity:global')
on conflict (scope) do nothing;
alter table public.quota_lock_rows enable row level security;
revoke all on table public.quota_lock_rows from public, anon, authenticated, service_role;

create or replace function public.acquire_quota_lock(p_scope text)
returns void
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_scope text;
begin
  if p_scope is null or char_length(p_scope) not between 1 and 200 then
    raise exception using errcode = '22023', message = 'invalid_quota_lock';
  end if;
  insert into public.quota_lock_rows(scope)
  values (p_scope)
  on conflict (scope) do nothing;
  select lock_row.scope into v_scope
  from public.quota_lock_rows lock_row
  where lock_row.scope = p_scope
  for update;
end;
$$;

create table if not exists public.ai_usage_ledger (
  operation_id uuid primary key,
  actor_class text not null check (actor_class in ('registered', 'demo', 'ops')),
  subject_key uuid not null,
  almaty_day date not null,
  reserved_tokens integer not null check (reserved_tokens between 1 and 1500),
  charged_tokens integer not null default 0 check (charged_tokens >= 0),
  overage_tokens integer not null default 0 check (overage_tokens >= 0),
  overage_status text not null default 'none'
    check (overage_status in ('none', 'pending', 'reconciled')),
  overage_reconciled_at timestamptz,
  overage_reconciliation_code text
    check (overage_reconciliation_code is null
           or overage_reconciliation_code ~ '^[a-z0-9_]{1,80}$'),
  state text not null default 'reserved'
    check (state in ('reserved', 'sending', 'uncertain', 'settled', 'rejected')),
  outcome_code text check (outcome_code is null or outcome_code ~ '^[a-z0-9_]{1,80}$'),
  created_at timestamptz not null default now(),
  reservation_expires_at timestamptz not null default (now() + interval '2 minutes'),
  send_started_at timestamptz,
  dispatch_almaty_day date,
  settled_at timestamptz,
  check ((state in ('sending', 'uncertain', 'settled')) = (send_started_at is not null)),
  check (
    (overage_tokens = 0 and overage_status = 'none' and overage_reconciled_at is null)
    or (overage_tokens > 0 and overage_status in ('pending', 'reconciled')
        and (overage_status = 'reconciled') = (overage_reconciled_at is not null)
        and (overage_status = 'reconciled') = (overage_reconciliation_code is not null))
  )
);

alter table public.ai_usage_ledger
  add column if not exists dispatch_almaty_day date;

create index if not exists ai_usage_ledger_daily_idx
  on public.ai_usage_ledger(almaty_day, actor_class, state);
create index if not exists ai_usage_ledger_subject_daily_idx
  on public.ai_usage_ledger(almaty_day, actor_class, subject_key, created_at);

create table if not exists public.signup_admissions (
  identity_key uuid primary key,
  operation_id uuid not null unique,
  almaty_day date not null,
  admitted_at timestamptz not null default now(),
  state text not null default 'admitted' check (state in ('admitted', 'rejected'))
);

create index if not exists signup_admissions_day_idx
  on public.signup_admissions(almaty_day, state, admitted_at);

create table if not exists public.upload_admission_receipts (
  receipt_id uuid primary key default gen_random_uuid(),
  operation_id uuid not null,
  owner_key uuid,
  almaty_day date not null,
  admitted_at timestamptz not null,
  intent_id uuid unique,
  course_id uuid,
  document_id uuid,
  bucket_id text,
  object_key text,
  request_fingerprint text,
  terminal_status text not null default 'reserved'
    check (terminal_status in ('reserved', 'uploading', 'processing', 'ready',
                               'failed', 'expired', 'removed')),
  expires_at timestamptz,
  unique (owner_key, operation_id)
);

alter table public.upload_admission_receipts
  add column if not exists intent_id uuid,
  add column if not exists course_id uuid,
  add column if not exists document_id uuid,
  add column if not exists bucket_id text,
  add column if not exists object_key text,
  add column if not exists request_fingerprint text,
  add column if not exists terminal_status text not null default 'reserved',
  add column if not exists expires_at timestamptz;
alter table public.upload_admission_receipts
  alter column request_fingerprint drop not null;
create unique index if not exists upload_admission_receipts_intent_idx
  on public.upload_admission_receipts(intent_id) where intent_id is not null;

insert into public.upload_admission_receipts(
  operation_id, owner_key, almaty_day, admitted_at, intent_id,
  course_id, document_id, bucket_id, object_key, request_fingerprint,
  terminal_status, expires_at
)
select intent.operation_id, intent.owner_key,
       (intent.created_at at time zone 'Asia/Almaty')::date, intent.created_at,
       intent.id, intent.course_id, intent.document_id,
       intent.bucket_id, intent.object_key,
       md5(jsonb_build_array(
         intent.course_id, intent.document_id, intent.original_filename,
         intent.media_type, intent.reserved_bytes
       )::text),
       intent.status, intent.expires_at
from public.upload_intents intent
on conflict (owner_key, operation_id) do update
set intent_id = coalesce(public.upload_admission_receipts.intent_id, excluded.intent_id),
    course_id = coalesce(public.upload_admission_receipts.course_id, excluded.course_id),
    document_id = coalesce(public.upload_admission_receipts.document_id, excluded.document_id),
    bucket_id = coalesce(public.upload_admission_receipts.bucket_id, excluded.bucket_id),
    object_key = coalesce(public.upload_admission_receipts.object_key, excluded.object_key),
    request_fingerprint = coalesce(
      public.upload_admission_receipts.request_fingerprint, excluded.request_fingerprint
    ),
    terminal_status = excluded.terminal_status,
    expires_at = excluded.expires_at;

create index if not exists upload_admission_receipts_daily_idx
  on public.upload_admission_receipts(owner_key, admitted_at);
alter table public.upload_admission_receipts enable row level security;
revoke all on table public.upload_admission_receipts
  from public, anon, authenticated, service_role;

create or replace function public.record_upload_admission_receipt()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
begin
  insert into public.upload_admission_receipts(
    operation_id, owner_key, almaty_day, admitted_at, intent_id,
    course_id, document_id, bucket_id, object_key, request_fingerprint,
    terminal_status, expires_at
  ) values (
    new.operation_id, new.owner_key,
    (new.created_at at time zone 'Asia/Almaty')::date, new.created_at,
    new.id, new.course_id, new.document_id,
    new.bucket_id, new.object_key,
    md5(jsonb_build_array(
      new.course_id, new.document_id, new.original_filename,
      new.media_type, new.reserved_bytes
    )::text),
    new.status, new.expires_at
  )
  on conflict (owner_key, operation_id) do nothing;
  return new;
end;
$$;

drop trigger if exists upload_intents_record_admission on public.upload_intents;
create trigger upload_intents_record_admission
  after insert on public.upload_intents
  for each row execute function public.record_upload_admission_receipt();

create or replace function public.sync_upload_admission_receipt()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
begin
  update public.upload_admission_receipts receipt
  set terminal_status = new.status,
      expires_at = new.expires_at
  where receipt.owner_key = new.owner_key
    and receipt.operation_id = new.operation_id
    and receipt.intent_id = new.id;
  return new;
end;
$$;

drop trigger if exists upload_intents_sync_admission_receipt on public.upload_intents;
create trigger upload_intents_sync_admission_receipt
  after update of status on public.upload_intents
  for each row when (old.status is distinct from new.status)
  execute function public.sync_upload_admission_receipt();

create table if not exists public.product_events (
  event_id uuid primary key default gen_random_uuid(),
  operation_id uuid not null,
  event_type text not null check (event_type in (
    'course_created', 'document_ready', 'grounded_chat', 'deadline_saved',
    'ai_admitted', 'ai_settled', 'delete_completed', 'signup_admitted',
    'operation_error', 'rate_limited'
  )),
  owner_key uuid,
  actor_class text not null check (actor_class in ('registered', 'demo', 'ops', 'staff', 'automated')),
  release_id text,
  mode text not null check (mode in ('live', 'demo', 'preview', 'test', 'ops')),
  activity_id uuid,
  activity_course_id uuid,
  eligible_at_event boolean not null default false,
  consent_version text,
  consent_accepted_at timestamptz,
  outcome_code text check (outcome_code is null or outcome_code ~ '^[a-z0-9_]{1,80}$'),
  occurred_at timestamptz not null default now(),
  check (
    (actor_class = 'registered' and owner_key is not null)
    or (actor_class <> 'registered' and owner_key is null)
  ),
  foreign key (owner_key) references public.auth_profiles(owner_key) on delete set null
);

alter table public.product_events
  add column if not exists activity_id uuid,
  add column if not exists activity_course_id uuid,
  add column if not exists eligible_at_event boolean not null default false,
  add column if not exists consent_version text,
  add column if not exists consent_accepted_at timestamptz;
alter table public.product_events
  drop constraint if exists product_events_event_type_check;
alter table public.product_events
  add constraint product_events_event_type_check check (event_type in (
    'course_created', 'document_ready', 'grounded_chat', 'deadline_saved',
    'ai_admitted', 'ai_settled', 'delete_completed', 'signup_admitted',
    'operation_error', 'rate_limited'
  ));
alter table public.product_events
  drop constraint if exists product_events_operation_id_event_type_key;
create unique index if not exists product_events_release_dedup_idx
  on public.product_events(operation_id, event_type, coalesce(release_id, ''));

do $$
begin
  if not exists (
    select 1 from pg_catalog.pg_constraint
    where conname = 'product_events_consent_snapshot_check'
      and conrelid = 'public.product_events'::regclass
  ) then
    alter table public.product_events
      add constraint product_events_consent_snapshot_check check (
        ((consent_version is null) = (consent_accepted_at is null))
        and (not eligible_at_event or consent_version is not null)
      );
  end if;
end;
$$;

create index if not exists product_events_window_idx
  on public.product_events(occurred_at, event_type, actor_class);
create index if not exists product_events_owner_window_idx
  on public.product_events(owner_key, occurred_at, event_type)
  where owner_key is not null;

create table if not exists public.operator_acl (
  owner_key uuid primary key references public.auth_profiles(owner_key) on delete cascade,
  granted_at timestamptz not null default now(),
  granted_by uuid,
  active boolean not null default true,
  revoked_at timestamptz,
  expires_at timestamptz
);
alter table public.operator_acl
  add column if not exists active boolean not null default true,
  add column if not exists revoked_at timestamptz,
  add column if not exists expires_at timestamptz;

create table if not exists public.metric_coverage (
  metric text not null,
  release_id text not null default '',
  mode text not null check (mode in ('live', 'demo', 'ops')),
  window_from timestamptz not null,
  window_until timestamptz not null,
  coverage_status text not null check (
    coverage_status in ('complete', 'partial', 'unavailable')
  ),
  coverage_percent numeric(5, 2),
  as_of timestamptz not null default clock_timestamp(),
  source_version text,
  limitation text,
  primary key (metric, release_id, mode, window_from, window_until),
  check (window_from < window_until),
  check (coverage_percent is null or coverage_percent between 0 and 100),
  check (
    (coverage_status = 'unavailable' and coverage_percent is null)
    or (coverage_status <> 'unavailable' and coverage_percent is not null)
  ),
  check (coverage_status <> 'complete' or coverage_percent = 100),
  check (coverage_status <> 'partial' or coverage_percent < 100)
);

alter table public.metric_coverage enable row level security;
revoke all on table public.metric_coverage
  from public, anon, authenticated, service_role;

create table if not exists public.cleanup_jobs (
  id uuid primary key default gen_random_uuid(),
  operation_id uuid not null,
  owner_key uuid not null,
  target_type text not null check (target_type in ('document', 'course', 'account')),
  target_id uuid not null,
  state text not null default 'pending'
    check (state in ('pending', 'claimed', 'failed', 'completed')),
  lease_token uuid,
  lease_expires_at timestamptz,
  error_code text check (error_code is null or error_code ~ '^[a-z0-9_]{1,80}$'),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  completed_at timestamptz,
  unique (owner_key, operation_id),
  check ((state = 'claimed') = (lease_token is not null and lease_expires_at is not null))
);

create unique index if not exists cleanup_one_pending_target_idx
  on public.cleanup_jobs(owner_key, target_type, target_id)
  where state <> 'completed';
create index if not exists cleanup_jobs_claim_idx
  on public.cleanup_jobs(state, lease_expires_at, created_at);

create table if not exists public.cleanup_job_objects (
  job_id uuid not null references public.cleanup_jobs(id) on delete cascade,
  bucket_id text not null,
  object_key text not null,
  verified_absent_at timestamptz,
  primary key (job_id, bucket_id, object_key)
);

alter table public.cleanup_job_objects enable row level security;
revoke all on table public.cleanup_job_objects
  from public, anon, authenticated, service_role;

alter table public.ai_usage_ledger
  alter column subject_key drop not null;
alter table public.cleanup_jobs
  alter column owner_key drop not null;

create table if not exists public.upload_processing_attempts (
  lease_token uuid primary key,
  intent_id uuid not null,
  owner_key uuid,
  almaty_day date not null,
  started_at timestamptz not null default now()
);

create index if not exists upload_processing_attempts_daily_idx
  on public.upload_processing_attempts(almaty_day, started_at);
create index if not exists upload_processing_attempts_owner_active_idx
  on public.upload_processing_attempts(owner_key, almaty_day);
alter table public.upload_processing_attempts enable row level security;
revoke all on table public.upload_processing_attempts from public, anon, authenticated, service_role;

create unique index if not exists messages_owner_id_key
  on public.messages(owner_key, id);
create unique index if not exists document_chunks_owner_id_document_key
  on public.document_chunks(owner_key, id, document_id);

create table if not exists public.message_citations (
  owner_key uuid not null references public.auth_profiles(owner_key) on delete cascade,
  message_id uuid not null,
  chunk_id uuid not null,
  document_id uuid not null,
  created_at timestamptz not null default now(),
  primary key (owner_key, message_id, chunk_id),
  foreign key (owner_key, message_id)
    references public.messages(owner_key, id) on delete cascade,
  foreign key (owner_key, chunk_id, document_id)
    references public.document_chunks(owner_key, id, document_id) on delete cascade
);

alter table public.message_citations enable row level security;
revoke all on table public.message_citations
  from public, anon, authenticated, service_role;
grant insert on table public.message_citations to service_role;

create or replace function public.validate_message_citation()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_message_role text;
  v_thread_course_id uuid;
  v_message_deleted_at timestamptz;
  v_thread_deleted_at timestamptz;
  v_document_course_id uuid;
  v_document_status text;
  v_document_deleted_at timestamptz;
  v_chunk_deleted_at timestamptz;
begin
  select message.role, thread.course_id, message.deleted_at, thread.deleted_at
    into v_message_role, v_thread_course_id, v_message_deleted_at, v_thread_deleted_at
  from public.messages message
  join public.threads thread
    on thread.owner_key = message.owner_key and thread.id = message.thread_id
  where message.owner_key = new.owner_key and message.id = new.message_id;
  if not found or v_message_role <> 'assistant' or v_message_deleted_at is not null
     or v_thread_deleted_at is not null or v_thread_course_id is null then
    raise exception using errcode = '22023', message = 'invalid_message_citation';
  end if;

  select document.course_id, document.ingestion_status, document.deleted_at,
         chunk.deleted_at
    into v_document_course_id, v_document_status, v_document_deleted_at,
         v_chunk_deleted_at
  from public.document_chunks chunk
  join public.documents document
    on document.owner_key = chunk.owner_key and document.id = chunk.document_id
  where chunk.owner_key = new.owner_key
    and chunk.id = new.chunk_id
    and chunk.document_id = new.document_id;
  if not found or v_document_course_id <> v_thread_course_id
     or v_document_status <> 'ready' or v_document_deleted_at is not null
     or v_chunk_deleted_at is not null then
    raise exception using errcode = '22023', message = 'invalid_message_citation';
  end if;
  return new;
end;
$$;

drop trigger if exists message_citations_validate on public.message_citations;
create trigger message_citations_validate
  before insert or update on public.message_citations
  for each row execute function public.validate_message_citation();

create or replace function public.reserve_upload_capacity()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_now timestamptz;
  v_day date;
  v_day_start timestamptz;
  v_user_starts integer;
  v_user_bytes bigint;
  v_global_bytes bigint;
begin
  new.capacity_bytes := 10000000;
  perform public.acquire_quota_lock('upload:capacity:global');
  perform public.acquire_quota_lock('upload:capacity:user:' || new.owner_key::text);
  v_now := clock_timestamp();
  v_day := (v_now at time zone 'Asia/Almaty')::date;
  v_day_start := v_day::timestamp at time zone 'Asia/Almaty';
  new.created_at := v_now;
  select count(*) into v_user_starts
  from public.upload_admission_receipts receipt
  where receipt.owner_key = new.owner_key
    and receipt.admitted_at >= v_day_start
    and receipt.admitted_at < v_day_start + interval '1 day';
  if v_user_starts >= 5 then
    raise exception using errcode = 'P0001', message = 'upload_daily_quota_reached';
  end if;

  select coalesce(sum(document.source_bytes), 0) +
         coalesce((
           select sum(intent.capacity_bytes)
           from public.upload_intents intent
           where (
             intent.status in ('reserved', 'uploading', 'processing', 'failed')
             or (
               intent.status = 'expired'
               and (
                 intent.object_absent_at is null
                 or exists (
                   select 1 from storage.objects object
                   where object.bucket_id = intent.bucket_id
                     and object.name = intent.object_key
                 )
               )
             )
           )
             and not exists (
               select 1 from public.documents document
               where document.owner_key = intent.owner_key
                 and document.id = intent.document_id
                 and document.source_bucket = intent.bucket_id
                 and document.source_key = intent.object_key
             )
         ), 0)
    into v_global_bytes
  from public.documents document
  where document.source_key is not null;
  select coalesce(sum(document.source_bytes), 0) +
         coalesce((
           select sum(intent.capacity_bytes)
           from public.upload_intents intent
           where intent.owner_key = new.owner_key
             and (
               intent.status in ('reserved', 'uploading', 'processing', 'failed')
               or (
                 intent.status = 'expired'
                 and (
                   intent.object_absent_at is null
                   or exists (
                     select 1 from storage.objects object
                     where object.bucket_id = intent.bucket_id
                       and object.name = intent.object_key
                   )
                 )
               )
             )
             and not exists (
               select 1 from public.documents owned_document
               where owned_document.owner_key = intent.owner_key
                 and owned_document.id = intent.document_id
                 and owned_document.source_bucket = intent.bucket_id
                 and owned_document.source_key = intent.object_key
             )
         ), 0)
    into v_user_bytes
  from public.documents document
  where document.owner_key = new.owner_key and document.source_key is not null;
  if v_user_bytes + new.capacity_bytes > 40000000 then
    raise exception using errcode = 'P0001', message = 'user_storage_quota_reached';
  end if;
  if v_global_bytes + new.capacity_bytes > 700000000 then
    raise exception using errcode = 'P0001', message = 'global_storage_quota_reached';
  end if;
  return new;
end;
$$;

drop trigger if exists upload_intents_reserve_capacity on public.upload_intents;
create trigger upload_intents_reserve_capacity
  before insert on public.upload_intents
  for each row execute function public.reserve_upload_capacity();

create or replace function public.record_upload_processing_attempt()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_now timestamptz;
  v_day date;
  v_global_count integer;
  v_user_count integer;
begin
  if new.status = 'processing'
     and (tg_op = 'INSERT' or new.lease_token is distinct from old.lease_token) then
    perform public.acquire_quota_lock('upload:processing:global');
    perform public.acquire_quota_lock(
      'upload:processing:user:' || new.owner_key::text
    );
    v_now := clock_timestamp();
    v_day := (v_now at time zone 'Asia/Almaty')::date;
    select count(*) into v_global_count
    from public.upload_processing_attempts attempt
    where attempt.almaty_day = v_day;
    if v_global_count >= 40 then
      raise exception using errcode = 'P0001', message = 'global_processing_quota_reached';
    end if;
    select count(*) into v_user_count
    from public.upload_intents intent
    where intent.owner_key = new.owner_key
      and intent.status = 'processing'
      and intent.id <> new.id
      and intent.lease_expires_at > v_now;
    if v_user_count >= 1 then
      raise exception using errcode = 'P0001', message = 'user_processing_in_progress';
    end if;
    if (
      select count(*) from public.upload_intents intent
      where intent.status = 'processing' and intent.id <> new.id
        and intent.lease_expires_at > v_now
    ) >= 2 then
      raise exception using errcode = 'P0001', message = 'global_processing_in_progress';
    end if;
    insert into public.upload_processing_attempts(
      lease_token, intent_id, owner_key, almaty_day, started_at
    ) values (
      new.lease_token, new.id, new.owner_key, v_day, v_now
    );
  end if;
  return new;
end;
$$;

drop trigger if exists upload_intents_record_processing_attempt on public.upload_intents;
create trigger upload_intents_record_processing_attempt
  before insert or update of status, lease_token on public.upload_intents
  for each row execute function public.record_upload_processing_attempt();

alter table public.ai_usage_ledger enable row level security;
alter table public.signup_admissions enable row level security;
alter table public.product_events enable row level security;
alter table public.operator_acl enable row level security;
alter table public.cleanup_jobs enable row level security;

revoke all on table public.ai_usage_ledger, public.signup_admissions,
  public.upload_admission_receipts, public.product_events, public.operator_acl,
  public.cleanup_jobs, public.cleanup_job_objects
  from public, anon, authenticated, service_role;

alter table public.document_chunks
  add column if not exists search_vector tsvector;
update public.document_chunks
set search_vector = to_tsvector('simple', coalesce(excerpt, ''))
where search_vector is null;
create index if not exists document_chunks_search_vector_idx
  on public.document_chunks using gin(search_vector)
  where deleted_at is null;

create or replace function public.refresh_document_chunk_search_vector()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $$
begin
  new.search_vector := to_tsvector('simple', coalesce(new.excerpt, ''));
  return new;
end;
$$;

drop trigger if exists document_chunks_search_vector_refresh on public.document_chunks;
create trigger document_chunks_search_vector_refresh
  before insert or update of excerpt on public.document_chunks
  for each row execute function public.refresh_document_chunk_search_vector();

create or replace function public.read_context(
  p_course_id uuid,
  p_query text,
  p_limit integer default 4
)
returns table (
  chunk_id uuid,
  document_id uuid,
  course_id uuid,
  document_title text,
  locator text,
  excerpt text,
  rank real
)
language plpgsql
stable
security definer
set search_path = pg_catalog, public
as $$
declare
  v_owner_key uuid := auth.uid();
  v_query text := nullif(btrim(p_query), '');
begin
  if v_owner_key is null or not public.current_user_has_active_consent() then
    raise exception using errcode = '42501', message = 'verified_consent_required';
  end if;
  if p_course_id is null or v_query is null or char_length(v_query) > 600
     or p_limit is null or p_limit not between 1 and 4 then
    raise exception using errcode = '22023', message = 'invalid_context_query';
  end if;

  return query
  with query_terms as (
    select term
    from regexp_split_to_table(lower(v_query), '[^[:alnum:]]+') term
    where char_length(term) > 1
    limit 12
  ),
  candidates as (
    select chunk.id, chunk.document_id, document.course_id, document.title,
           chunk.locator, chunk.excerpt,
           ts_rank(
             coalesce(chunk.search_vector, to_tsvector('simple', chunk.excerpt)),
             plainto_tsquery('simple', v_query)
           ) as score
    from public.document_chunks chunk
    join public.documents document
      on document.owner_key = chunk.owner_key and document.id = chunk.document_id
    join public.courses course
      on course.owner_key = document.owner_key and course.id = document.course_id
    where chunk.owner_key = v_owner_key
      and document.owner_key = v_owner_key
      and document.course_id = p_course_id
      and course.id = p_course_id
      and chunk.deleted_at is null
      and document.deleted_at is null
      and document.ingestion_status = 'ready'
      and course.deleted_at is null
      and coalesce(chunk.search_vector, to_tsvector('simple', chunk.excerpt))
            @@ plainto_tsquery('simple', v_query)
  ),
  fallback_candidates as (
    select chunk.id, chunk.document_id, document.course_id, document.title,
           chunk.locator, chunk.excerpt, 0::real as score
    from public.document_chunks chunk
    join public.documents document
      on document.owner_key = chunk.owner_key and document.id = chunk.document_id
    join public.courses course
      on course.owner_key = document.owner_key and course.id = document.course_id
    where chunk.owner_key = v_owner_key
      and document.owner_key = v_owner_key
      and document.course_id = p_course_id
      and course.id = p_course_id
      and chunk.deleted_at is null
      and document.deleted_at is null
      and document.ingestion_status = 'ready'
      and course.deleted_at is null
      and exists (select 1 from query_terms)
      and not exists (select 1 from candidates)
      and exists (
        select 1 from query_terms term
        where position(term.term in lower(chunk.excerpt)) > 0
      )
  )
  select result.id, result.document_id, result.course_id, result.title,
         result.locator, result.excerpt, result.score
  from (
    select * from candidates
    union all
    select * from fallback_candidates
  ) result
  order by result.score desc, result.document_id, result.id
  limit p_limit;
end;
$$;

create or replace function public.reserve_ai(
  p_operation_id uuid,
  p_actor_class text,
  p_subject_key uuid,
  p_reserved_tokens integer
)
returns table (
  operation_id uuid,
  state text,
  reserved_tokens integer,
  charged_tokens integer,
  created boolean
)
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_existing public.ai_usage_ledger%rowtype;
  v_now timestamptz;
  v_day date;
  v_actor_daily_limit integer;
  v_subject_daily_limit integer;
  v_actor_count integer;
  v_subject_count integer;
  v_global_count integer;
  v_daily_tokens bigint;
  v_minute_count integer;
  v_minute_tokens bigint;
  v_subject_recent integer;
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  if p_operation_id is null or p_subject_key is null
     or p_actor_class is null or p_actor_class not in ('registered', 'demo', 'ops')
     or p_reserved_tokens is null or p_reserved_tokens not between 1 and 1500 then
    raise exception using errcode = '22023', message = 'invalid_ai_reservation';
  end if;

  perform public.acquire_quota_lock('ai:admission:global');
  v_now := clock_timestamp();
  v_day := (v_now at time zone 'Asia/Almaty')::date;
  perform public.acquire_quota_lock('ai:partition:' || v_day::text || ':' || p_actor_class);
  perform public.acquire_quota_lock(
    'ai:subject:' || v_day::text || ':' || p_actor_class || ':' || p_subject_key::text
  );
  update public.ai_usage_ledger ledger
  set state = 'rejected',
      outcome_code = 'reservation_expired',
      settled_at = v_now
  where ledger.state = 'reserved'
    and ledger.reservation_expires_at <= v_now;
  select * into v_existing
  from public.ai_usage_ledger ledger
  where ledger.operation_id = p_operation_id
  for update;
  if found then
    if v_existing.actor_class <> p_actor_class
       or v_existing.subject_key <> p_subject_key
       or v_existing.reserved_tokens <> p_reserved_tokens then
      raise exception using errcode = '23505', message = 'idempotency_conflict';
    end if;
    return query select v_existing.operation_id, v_existing.state,
      v_existing.reserved_tokens, v_existing.charged_tokens, false;
    return;
  end if;

  v_actor_daily_limit := case p_actor_class
    when 'registered' then 90
    when 'demo' then 15
    else 5
  end;
  v_subject_daily_limit := case p_actor_class
    when 'registered' then 6
    when 'demo' then 2
    else 5
  end;

  select count(*) into v_global_count
  from public.ai_usage_ledger ledger
  where coalesce(ledger.dispatch_almaty_day, ledger.almaty_day) = v_day
    and ledger.state <> 'rejected';
  select count(*) into v_actor_count
  from public.ai_usage_ledger ledger
  where coalesce(ledger.dispatch_almaty_day, ledger.almaty_day) = v_day
    and ledger.actor_class = p_actor_class
    and ledger.state <> 'rejected';
  select count(*) into v_subject_count
  from public.ai_usage_ledger ledger
  where coalesce(ledger.dispatch_almaty_day, ledger.almaty_day) = v_day
    and ledger.actor_class = p_actor_class
    and ledger.subject_key = p_subject_key
    and ledger.state <> 'rejected';
  select coalesce(sum(ledger.charged_tokens), 0) +
         coalesce(sum(case when ledger.state in ('reserved', 'sending')
                           then ledger.reserved_tokens else 0 end), 0)
    into v_daily_tokens
  from public.ai_usage_ledger ledger
  where coalesce(ledger.dispatch_almaty_day, ledger.almaty_day) = v_day
    and ledger.state <> 'rejected';
  select count(*), coalesce(sum(
    case when ledger.state in ('reserved', 'sending')
         then ledger.reserved_tokens else ledger.charged_tokens end
  ), 0)
    into v_minute_count, v_minute_tokens
  from public.ai_usage_ledger ledger
  where ledger.state <> 'rejected'
    and (
      (ledger.state = 'reserved'
       and ledger.created_at >= v_now - interval '1 minute')
      or ledger.send_started_at >= v_now - interval '1 minute'
    );

  if p_actor_class = 'demo' then
    select count(*) into v_subject_recent
    from public.ai_usage_ledger ledger
    where ledger.actor_class = 'demo'
      and ledger.subject_key = p_subject_key
      and ledger.state <> 'rejected'
      and (
        ledger.send_started_at >= v_now - interval '1 hour'
        or (
          ledger.state = 'reserved'
          and ledger.created_at >= v_now - interval '1 hour'
        )
      );
    if v_subject_recent >= 1 then
      raise exception using errcode = 'P0001', message = 'demo_hourly_quota_reached';
    end if;
  end if;
  if v_global_count >= 110 or v_actor_count >= v_actor_daily_limit
     or v_subject_count >= v_subject_daily_limit
     or v_daily_tokens + p_reserved_tokens > 165000
     or v_minute_count >= 4
     or v_minute_tokens + p_reserved_tokens > 6000 then
    raise exception using errcode = 'P0001', message = 'ai_quota_reached';
  end if;

  insert into public.ai_usage_ledger(
    operation_id, actor_class, subject_key, almaty_day,
    reserved_tokens, charged_tokens, state, created_at, reservation_expires_at
  ) values (
    p_operation_id, p_actor_class, p_subject_key, v_day,
    p_reserved_tokens, 0, 'reserved', v_now, v_now + interval '2 minutes'
  );
  return query select p_operation_id, 'reserved'::text, p_reserved_tokens, 0, true;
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
  where ledger.almaty_day = v_day
    and ledger.state <> 'rejected'
    and ledger.operation_id <> p_operation_id;
  select count(*) into v_actor_count
  from public.ai_usage_ledger ledger
  where ledger.almaty_day = v_day and ledger.actor_class = v_row.actor_class
    and ledger.state <> 'rejected'
    and ledger.operation_id <> p_operation_id;
  select count(*) into v_subject_count
  from public.ai_usage_ledger ledger
  where ledger.almaty_day = v_day
    and ledger.actor_class = v_row.actor_class
    and ledger.subject_key = v_row.subject_key
    and ledger.state <> 'rejected'
    and ledger.operation_id <> p_operation_id;
  select coalesce(sum(ledger.charged_tokens), 0) +
         coalesce(sum(case when ledger.state in ('reserved', 'sending')
                           then ledger.reserved_tokens else 0 end), 0)
    into v_daily_tokens
  from public.ai_usage_ledger ledger
  where ledger.almaty_day = v_day and ledger.state <> 'rejected'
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
  set state = 'sending', send_started_at = v_now
  where operation_id = p_operation_id and state = 'reserved';
  return found;
end;
$$;

create or replace function public.settle_ai(
  p_operation_id uuid,
  p_consumed_tokens integer,
  p_outcome_code text default null,
  p_uncertain boolean default false
)
returns table (
  operation_id uuid,
  state text,
  charged_tokens integer,
  overage_tokens integer,
  overage_status text
)
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_row public.ai_usage_ledger%rowtype;
  v_state text;
  v_charged integer;
  v_overage integer;
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  if p_consumed_tokens is null or p_consumed_tokens < 0 or p_consumed_tokens > 100000
     or (p_outcome_code is not null and p_outcome_code !~ '^[a-z0-9_]{1,80}$') then
    raise exception using errcode = '22023', message = 'invalid_ai_settlement';
  end if;
  select * into v_row
  from public.ai_usage_ledger ledger
  where ledger.operation_id = p_operation_id
  for update;
  if not found then
    raise exception using errcode = 'P0002', message = 'ai_reservation_not_found';
  end if;
  if v_row.state in ('settled', 'uncertain') then
    return query select v_row.operation_id, v_row.state, v_row.charged_tokens,
      v_row.overage_tokens, v_row.overage_status;
    return;
  end if;
  if v_row.state <> 'sending' then
    raise exception using errcode = 'P0001', message = 'ai_send_not_started';
  end if;
  v_state := case when p_uncertain then 'uncertain' else 'settled' end;
  v_charged := case when p_uncertain
                    then v_row.reserved_tokens
                    else p_consumed_tokens end;
  v_overage := greatest(v_charged - v_row.reserved_tokens, 0);
  update public.ai_usage_ledger ledger
  set state = v_state,
      charged_tokens = v_charged,
      overage_tokens = v_overage,
      overage_status = case when v_overage > 0 then 'pending' else 'none' end,
      outcome_code = p_outcome_code,
      settled_at = clock_timestamp()
  where ledger.operation_id = p_operation_id;
  return query select p_operation_id, v_state, v_charged, v_overage,
    case when v_overage > 0 then 'pending'::text else 'none'::text end;
end;
$$;

create or replace function public.reconcile_ai_overage(
  p_operation_id uuid,
  p_reconciliation_code text
)
returns table (operation_id uuid, overage_tokens integer, overage_status text)
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_row public.ai_usage_ledger%rowtype;
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  if p_reconciliation_code is null
     or p_reconciliation_code !~ '^[a-z0-9_]{1,80}$' then
    raise exception using errcode = '22023', message = 'invalid_overage_reconciliation';
  end if;
  select * into v_row
  from public.ai_usage_ledger ledger
  where ledger.operation_id = p_operation_id
  for update;
  if not found then
    raise exception using errcode = 'P0002', message = 'ai_reservation_not_found';
  end if;
  if v_row.overage_tokens = 0 then
    return query select v_row.operation_id, 0, 'none'::text;
    return;
  end if;
  update public.ai_usage_ledger ledger
  set overage_status = 'reconciled',
      overage_reconciled_at = coalesce(overage_reconciled_at, clock_timestamp()),
      overage_reconciliation_code = coalesce(
        overage_reconciliation_code, p_reconciliation_code
      )
  where ledger.operation_id = p_operation_id
  returning * into v_row;
  return query select v_row.operation_id, v_row.overage_tokens, v_row.overage_status;
end;
$$;

create or replace function public.reserve_signup(
  p_operation_id uuid,
  p_identity_key uuid
)
returns table (admitted boolean, created boolean, retry_after_seconds integer)
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_now timestamptz;
  v_day date;
  v_existing public.signup_admissions%rowtype;
  v_day_count integer;
  v_minute_count integer;
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  if p_operation_id is null or p_identity_key is null then
    raise exception using errcode = '22023', message = 'invalid_signup_admission';
  end if;
  perform public.acquire_quota_lock('signup:admission:global');
  v_now := clock_timestamp();
  v_day := (v_now at time zone 'Asia/Almaty')::date;
  select * into v_existing
  from public.signup_admissions admission
  where admission.identity_key = p_identity_key
     or admission.operation_id = p_operation_id
  for update;
  if found then
    if v_existing.identity_key <> p_identity_key
       or v_existing.operation_id <> p_operation_id then
      raise exception using errcode = '23505', message = 'idempotency_conflict';
    end if;
    return query select v_existing.state = 'admitted', false, null::integer;
    return;
  end if;
  select count(*) into v_day_count
  from public.signup_admissions admission
  where admission.almaty_day = v_day and admission.state = 'admitted';
  select count(*) into v_minute_count
  from public.signup_admissions admission
  where admission.admitted_at >= v_now - interval '1 minute'
    and admission.state = 'admitted';
  if v_day_count >= 60 or v_minute_count >= 5 then
    return query select false, false, 60;
    return;
  end if;
  insert into public.signup_admissions(identity_key, operation_id, almaty_day, admitted_at)
  values (p_identity_key, p_operation_id, v_day, v_now);
  return query select true, true, null::integer;
end;
$$;

drop function if exists public.append_event(uuid, text, uuid, text, text, text, text);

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
  if p_owner_key is not null then
    select profile.account_class, profile.consent_version, profile.consent_accepted_at
      into v_actor_class, v_consent_version, v_consent_accepted_at
    from public.auth_profiles profile
    join auth.users user_record on user_record.id = profile.owner_key
    join public.consent_policy policy on policy.policy_key = 1
    where profile.owner_key = p_owner_key
      and profile.account_status = 'active'
      and user_record.email_confirmed_at is not null
      and user_record.email_confirmed_at <= clock_timestamp()
      and profile.verified_consent
      and profile.consent_version = policy.current_version
      and profile.consent_accepted_at is not null
      and profile.consent_accepted_at <= clock_timestamp();
    if not found then
      raise exception using errcode = '42501', message = 'verified_consent_required';
    end if;
    if p_actor_class is not null and p_actor_class <> v_actor_class then
      raise exception using errcode = '22023', message = 'invalid_event_actor';
    end if;
  elsif v_actor_class is null
     or v_actor_class not in ('demo', 'ops', 'staff', 'automated') then
    raise exception using errcode = '22023', message = 'invalid_event_actor';
  end if;

  if p_mode = 'live' and (p_owner_key is null or v_actor_class <> 'registered') then
    raise exception using errcode = '22023', message = 'invalid_event_mode';
  end if;
  if (v_actor_class = 'demo' and p_mode <> 'demo')
     or (v_actor_class in ('staff', 'automated', 'ops') and p_mode <> 'ops') then
    raise exception using errcode = '22023', message = 'invalid_event_mode';
  end if;

  if p_event_type = 'course_created' then
    select course.id into v_activity_course_id
    from public.courses course
    where course.owner_key = p_owner_key and course.id = p_activity_id
      and course.deleted_at is null;
    v_activity_verified := found;
  elsif p_event_type = 'document_ready' then
    select document.course_id into v_activity_course_id
    from public.documents document
    join public.courses course
      on course.owner_key = document.owner_key and course.id = document.course_id
    where document.owner_key = p_owner_key and document.id = p_activity_id
      and document.ingestion_status = 'ready'
      and document.deleted_at is null and course.deleted_at is null
      and document.source_bucket is not null and document.source_key is not null
      and document.source_bytes is not null;
    v_activity_verified := found;
  elsif p_event_type = 'grounded_chat' then
    select thread.course_id into v_activity_course_id
    from public.messages message
    join public.threads thread
      on thread.owner_key = message.owner_key and thread.id = message.thread_id
    where message.owner_key = p_owner_key and message.id = p_activity_id
      and message.role = 'assistant' and message.deleted_at is null
      and thread.course_id is not null and thread.deleted_at is null
      and exists (
        select 1
        from public.message_citations citation
        join public.document_chunks chunk
          on chunk.owner_key = citation.owner_key and chunk.id = citation.chunk_id
        join public.documents document
          on document.owner_key = chunk.owner_key and document.id = chunk.document_id
        where citation.owner_key = p_owner_key and citation.message_id = message.id
          and document.course_id = thread.course_id
          and document.ingestion_status = 'ready'
          and document.deleted_at is null and chunk.deleted_at is null
      );
    v_activity_verified := found;
  elsif p_event_type = 'deadline_saved' then
    select deadline.course_id into v_activity_course_id
    from public.deadlines deadline
    join public.courses course
      on course.owner_key = deadline.owner_key and course.id = deadline.course_id
    where deadline.owner_key = p_owner_key and deadline.id = p_activity_id
      and deadline.deleted_at is null and course.deleted_at is null;
    v_activity_verified := found;
  elsif p_event_type = 'delete_completed' then
    select true into v_activity_verified
    from public.cleanup_jobs job
    where job.id = p_activity_id and job.state = 'completed'
      and job.operation_id = p_operation_id
      and (p_owner_key is null or job.owner_key = p_owner_key
           or (job.target_type = 'account' and job.owner_key is null));
  elsif p_event_type = 'ai_admitted' then
    select true into v_activity_verified
    from public.ai_usage_ledger ledger
    where ledger.operation_id = p_operation_id and ledger.state <> 'rejected'
      and (
        (ledger.actor_class = 'registered' and p_owner_key = ledger.subject_key
         and v_actor_class = 'registered' and p_mode = 'live')
        or (ledger.actor_class = 'demo' and p_owner_key is null
            and v_actor_class = 'demo' and p_mode = 'demo')
        or (ledger.actor_class = 'ops' and p_owner_key is null
            and v_actor_class in ('ops', 'staff', 'automated') and p_mode = 'ops')
      );
  elsif p_event_type = 'ai_settled' then
    select true into v_activity_verified
    from public.ai_usage_ledger ledger
    where ledger.operation_id = p_operation_id
      and ledger.state in ('settled', 'uncertain')
      and (
        (ledger.actor_class = 'registered' and p_owner_key = ledger.subject_key
         and v_actor_class = 'registered' and p_mode = 'live')
        or (ledger.actor_class = 'demo' and p_owner_key is null
            and v_actor_class = 'demo' and p_mode = 'demo')
        or (ledger.actor_class = 'ops' and p_owner_key is null
            and v_actor_class in ('ops', 'staff', 'automated') and p_mode = 'ops')
      );
  elsif p_event_type = 'signup_admitted' then
    select true into v_activity_verified
    from public.signup_admissions admission
    where admission.operation_id = p_operation_id and admission.state = 'admitted';
  elsif p_event_type = 'operation_error' then
    select true into v_activity_verified
    from public.product_events admission
    where admission.operation_id = p_operation_id
      and admission.event_type = 'ai_admitted'
      and admission.owner_key is not distinct from p_owner_key
      and admission.release_id is not distinct from p_release_id
      and admission.mode = p_mode
      and admission.occurred_at <= clock_timestamp();
  elsif p_event_type = 'rate_limited' then
    v_activity_verified := true;
  end if;

  if p_event_type in ('course_created', 'document_ready', 'grounded_chat', 'deadline_saved')
     and p_mode = 'live'
     and v_activity_verified is not true then
    raise exception using errcode = 'P0002', message = 'event_activity_not_found';
  end if;
  if p_event_type in (
       'ai_admitted', 'ai_settled', 'signup_admitted', 'delete_completed',
       'operation_error', 'rate_limited'
     )
     and v_activity_verified is not true then
    raise exception using errcode = 'P0002', message = 'event_admission_not_found';
  end if;
  v_eligible_at_event := coalesce(v_activity_verified, false)
    and p_owner_key is not null
    and v_actor_class = 'registered'
    and p_mode = 'live'
    and p_event_type in ('document_ready', 'grounded_chat', 'deadline_saved');

  insert into public.product_events(
    operation_id, event_type, owner_key, actor_class, release_id, mode,
    activity_id, activity_course_id, eligible_at_event, consent_version,
    consent_accepted_at, outcome_code
  ) values (
    p_operation_id, p_event_type, p_owner_key, v_actor_class,
    p_release_id, p_mode, p_activity_id, v_activity_course_id,
    v_eligible_at_event, v_consent_version, v_consent_accepted_at, p_outcome_code
  )
  on conflict do nothing
  returning event_id into v_event_id;
  if v_event_id is null then
    if exists (
      select 1 from public.product_events event
      where event.operation_id = p_operation_id
        and event.event_type = p_event_type
        and event.release_id is not distinct from p_release_id
        and (event.owner_key is distinct from p_owner_key
          or event.actor_class is distinct from v_actor_class
          or event.mode is distinct from p_mode
          or event.activity_id is distinct from p_activity_id
          or event.activity_course_id is distinct from v_activity_course_id
          or event.eligible_at_event is distinct from v_eligible_at_event
          or event.consent_version is distinct from v_consent_version
          or event.consent_accepted_at is distinct from v_consent_accepted_at
          or event.outcome_code is distinct from p_outcome_code)
    ) then
      raise exception using errcode = '23505', message = 'idempotency_conflict';
    end if;
    select event.event_id into v_event_id
    from public.product_events event
    where event.operation_id = p_operation_id and event.event_type = p_event_type
      and event.release_id is not distinct from p_release_id;
  end if;
  return v_event_id;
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
  if p_metric is null or p_mode is null or p_coverage_status is null
    or p_metric not in (
    'total_registered', 'new_registered', 'active_accounts', 'eligible_active',
    'returned_accounts',
    'activated_accounts', 'demo_events', 'course_created', 'document_ready',
    'grounded_chat', 'deadline_saved', 'delete_completed', 'ai_admitted',
    'ai_settled', 'signup_admitted', 'operation_error', 'rate_limited'
  ) or p_mode not in ('live', 'demo', 'ops')
    or p_release_id is null or btrim(p_release_id) = ''
    or char_length(p_release_id) > 120
    or p_window_from is null or p_window_until is null
    or p_window_from >= p_window_until
    or p_coverage_status not in ('complete', 'partial', 'unavailable')
    or (p_coverage_status = 'unavailable' and p_coverage_percent is not null)
    or (p_coverage_status = 'complete' and p_coverage_percent is distinct from 100)
    or (p_coverage_status = 'partial'
        and (p_coverage_percent is null or p_coverage_percent < 0
             or p_coverage_percent >= 100))
    or (p_coverage_status <> 'unavailable'
        and nullif(btrim(p_source_version), '') is null)
    or (p_as_of is not null and p_as_of > clock_timestamp()) then
    raise exception using errcode = '22023', message = 'invalid_metric_coverage';
  end if;

  insert into public.metric_coverage(
    metric, release_id, mode, window_from, window_until,
    coverage_status, coverage_percent, as_of, source_version, limitation
  ) values (
    p_metric, coalesce(p_release_id, ''), p_mode, p_window_from, p_window_until,
    p_coverage_status, p_coverage_percent, coalesce(p_as_of, clock_timestamp()),
    p_source_version, p_limitation
  )
  on conflict (metric, release_id, mode, window_from, window_until)
  do update set coverage_status = excluded.coverage_status,
                coverage_percent = excluded.coverage_percent,
                as_of = excluded.as_of,
                source_version = excluded.source_version,
                limitation = excluded.limitation;
end;
$$;

drop function if exists public.summarize(timestamptz, timestamptz, text);

create or replace function public.summarize(
  p_from timestamptz,
  p_until timestamptz,
  p_release_id text default null
)
returns table (
  metric text,
  window_from timestamptz,
  window_until timestamptz,
  timezone text,
  as_of timestamptz,
  classification text,
  release_id text,
  mode text,
  value bigint,
  denominator bigint,
  coverage_status text,
  coverage_percent numeric,
  coverage_as_of timestamptz,
  source_version text,
  limitation text
)
language plpgsql
stable
security definer
set search_path = pg_catalog, public
as $$
declare
  v_actor uuid := auth.uid();
  v_eligible bigint;
  v_new bigint;
  v_active bigint;
  v_first_day_active bigint;
  v_returned bigint;
  v_activated bigint;
  v_demo bigint;
  v_course bigint;
  v_document bigint;
  v_grounded bigint;
  v_deadline bigint;
  v_deletes bigint;
  v_errors_live bigint;
  v_errors_demo bigint;
  v_errors_ops bigint;
  v_admitted_live bigint;
  v_admitted_demo bigint;
  v_admitted_ops bigint;
  v_settled_live bigint;
  v_settled_demo bigint;
  v_settled_ops bigint;
  v_signup bigint;
  v_rate_limited_live bigint;
  v_rate_limited_demo bigint;
  v_rate_limited_ops bigint;
  v_snapshot timestamptz := statement_timestamp();
  v_release text := p_release_id;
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
      and (acl.expires_at is null or acl.expires_at > v_snapshot)
      and profile.account_status = 'active' and profile.is_admin
      and user_record.email_confirmed_at is not null
      and user_record.email_confirmed_at <= v_snapshot
  ) then
    raise exception using errcode = '42501', message = 'operator_required';
  end if;
  if p_from is null or p_until is null or p_from > p_until
     or p_until - p_from > interval '90 days'
     or p_release_id is null or btrim(p_release_id) = ''
     or char_length(p_release_id) > 120 then
    raise exception using errcode = '22023', message = 'invalid_metrics_window';
  end if;

  select count(distinct profile.owner_key) into v_eligible
  from public.auth_profiles profile
  join auth.users user_record on user_record.id = profile.owner_key
  where profile.account_class = 'registered'
    and profile.account_status = 'active'
    and not profile.is_admin
    and user_record.email_confirmed_at is not null
    and user_record.email_confirmed_at <= v_snapshot
    and user_record.created_at < p_until
    and user_record.created_at <= v_snapshot;
  select count(distinct profile.owner_key) into v_new
  from public.auth_profiles profile
  join auth.users user_record on user_record.id = profile.owner_key
  where profile.account_class = 'registered'
    and profile.account_status = 'active'
    and not profile.is_admin
    and user_record.email_confirmed_at is not null
    and user_record.email_confirmed_at >= p_from
    and user_record.email_confirmed_at < p_until
    and user_record.email_confirmed_at <= v_snapshot;

  select count(distinct event.owner_key) into v_active
  from public.product_events event
  join public.auth_profiles profile on profile.owner_key = event.owner_key
  join auth.users user_record on user_record.id = profile.owner_key
  where event.actor_class = 'registered'
    and event.mode = 'live'
    and event.eligible_at_event
    and event.owner_key is not null
    and event.event_type in ('document_ready', 'grounded_chat', 'deadline_saved')
    and profile.account_status = 'active' and profile.account_class = 'registered'
    and not profile.is_admin and user_record.email_confirmed_at is not null
    and user_record.email_confirmed_at <= v_snapshot
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and event.release_id = v_release;
  select count(distinct event.owner_key) into v_first_day_active
  from public.product_events event
  join public.auth_profiles profile on profile.owner_key = event.owner_key
  join auth.users user_record on user_record.id = profile.owner_key
  where event.actor_class = 'registered' and event.mode = 'live'
    and event.eligible_at_event
    and event.event_type in ('document_ready', 'grounded_chat', 'deadline_saved')
    and profile.account_status = 'active' and profile.account_class = 'registered'
    and not profile.is_admin and user_record.email_confirmed_at is not null
    and user_record.email_confirmed_at <= v_snapshot
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and (event.occurred_at at time zone 'Asia/Almaty')::date
        = (p_from at time zone 'Asia/Almaty')::date
    and event.release_id = v_release;
  select count(*) into v_returned
  from (
    select event.owner_key
    from public.product_events event
    join public.auth_profiles profile on profile.owner_key = event.owner_key
    join auth.users user_record on user_record.id = profile.owner_key
    where event.actor_class = 'registered'
      and event.mode = 'live'
      and event.eligible_at_event
      and event.event_type in ('document_ready', 'grounded_chat', 'deadline_saved')
      and profile.account_status = 'active' and profile.account_class = 'registered'
      and not profile.is_admin and user_record.email_confirmed_at is not null
      and user_record.email_confirmed_at <= v_snapshot
      and event.occurred_at >= p_from and event.occurred_at < p_until
      and event.release_id = v_release
    group by event.owner_key
    having bool_or(
             (event.occurred_at at time zone 'Asia/Almaty')::date
             = (p_from at time zone 'Asia/Almaty')::date
           )
       and count(distinct (event.occurred_at at time zone 'Asia/Almaty')::date) >= 2
  ) returning_accounts;
  select count(*) into v_activated
  from public.auth_profiles profile
  join auth.users user_record on user_record.id = profile.owner_key
  where profile.account_class = 'registered'
    and profile.account_status = 'active' and not profile.is_admin
    and user_record.email_confirmed_at is not null
    and user_record.email_confirmed_at <= v_snapshot
    and exists (
      select 1 from public.product_events course
      where course.owner_key = profile.owner_key and course.event_type = 'course_created'
        and course.actor_class = 'registered'
        and course.mode = 'live'
        and course.activity_id is not null and course.consent_version is not null
        and course.occurred_at >= p_from and course.occurred_at < p_until
        and course.release_id = v_release
        and exists (
          select 1 from public.product_events ready
          where ready.owner_key = profile.owner_key and ready.event_type = 'document_ready'
            and ready.actor_class = 'registered' and ready.mode = 'live'
            and ready.eligible_at_event
            and ready.activity_course_id = course.activity_course_id
            and ready.occurred_at >= course.occurred_at
            and ready.occurred_at < p_until
            and ready.release_id = v_release
            and exists (
              select 1 from public.product_events meaningful
              where meaningful.owner_key = profile.owner_key
                and meaningful.event_type in ('grounded_chat', 'deadline_saved')
                and meaningful.actor_class = 'registered'
                and meaningful.mode = 'live'
                and meaningful.eligible_at_event
                and meaningful.activity_course_id = ready.activity_course_id
                and meaningful.occurred_at >= ready.occurred_at
                and meaningful.occurred_at < p_until
                and meaningful.release_id = v_release
            )
        )
    );
  select count(*) into v_demo from public.product_events event
  where event.actor_class = 'demo' and event.mode = 'demo'
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and event.release_id = v_release;
  select count(*) into v_course from public.product_events event
  where event.actor_class = 'registered' and event.mode = 'live'
    and event.event_type = 'course_created'
    and event.activity_id is not null and event.consent_version is not null
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and event.release_id = v_release;
  select count(*) into v_document from public.product_events event
  where event.actor_class = 'registered' and event.mode = 'live'
    and event.event_type = 'document_ready'
    and event.eligible_at_event
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and event.release_id = v_release;
  select count(*) into v_grounded from public.product_events event
  where event.actor_class = 'registered' and event.mode = 'live'
    and event.event_type = 'grounded_chat'
    and event.eligible_at_event
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and event.release_id = v_release;
  select count(*) into v_deadline from public.product_events event
  where event.actor_class = 'registered' and event.mode = 'live'
    and event.event_type = 'deadline_saved'
    and event.eligible_at_event
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and event.release_id = v_release;
  select count(*) into v_deletes
  from public.product_events event
  join public.cleanup_jobs job
    on job.id = event.activity_id
   and job.operation_id = event.operation_id
   and job.state = 'completed'
   and job.completed_at <= v_snapshot
  where event.actor_class = 'automated' and event.mode = 'ops'
    and event.event_type = 'delete_completed'
    and job.completed_at >= p_from and job.completed_at < p_until
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and event.occurred_at <= v_snapshot
    and event.release_id = v_release;
  select count(*) into v_admitted_live
  from public.product_events event
  join public.ai_usage_ledger ledger
    on ledger.operation_id = event.operation_id
   and ledger.actor_class = 'registered'
   and ledger.state <> 'rejected'
   and event.owner_key = ledger.subject_key
   and ledger.created_at <= v_snapshot
  where event.event_type = 'ai_admitted'
    and event.mode = 'live' and event.actor_class = 'registered'
    and ledger.created_at >= p_from and ledger.created_at < p_until
    and event.occurred_at <= v_snapshot
    and event.release_id = v_release;
  select count(*) into v_admitted_demo
  from public.product_events event
  join public.ai_usage_ledger ledger
    on ledger.operation_id = event.operation_id
   and ledger.actor_class = 'demo'
   and ledger.state <> 'rejected'
   and ledger.created_at <= v_snapshot
  where event.event_type = 'ai_admitted'
    and event.mode = 'demo' and event.actor_class = 'demo'
    and ledger.created_at >= p_from and ledger.created_at < p_until
    and event.occurred_at <= v_snapshot
    and event.release_id = v_release;
  select count(*) into v_admitted_ops
  from public.product_events event
  join public.ai_usage_ledger ledger
    on ledger.operation_id = event.operation_id
   and ledger.actor_class = 'ops'
   and ledger.state <> 'rejected'
   and ledger.created_at <= v_snapshot
  where event.event_type = 'ai_admitted'
    and event.mode = 'ops' and event.actor_class in ('ops', 'staff', 'automated')
    and ledger.created_at >= p_from and ledger.created_at < p_until
    and event.occurred_at <= v_snapshot
    and event.release_id = v_release;
  select count(*) into v_settled_live
  from public.product_events event
  join public.ai_usage_ledger ledger
    on ledger.operation_id = event.operation_id
   and ledger.actor_class = 'registered'
   and ledger.state in ('settled', 'uncertain')
   and event.owner_key = ledger.subject_key
   and ledger.settled_at <= v_snapshot
  where event.event_type = 'ai_settled' and event.mode = 'live'
    and event.actor_class = 'registered'
    and ledger.settled_at >= p_from and ledger.settled_at < p_until
    and event.occurred_at <= v_snapshot and event.release_id = v_release;
  select count(*) into v_settled_demo
  from public.product_events event
  join public.ai_usage_ledger ledger
    on ledger.operation_id = event.operation_id
   and ledger.actor_class = 'demo'
   and ledger.state in ('settled', 'uncertain')
   and ledger.settled_at <= v_snapshot
  where event.event_type = 'ai_settled' and event.mode = 'demo'
    and event.actor_class = 'demo'
    and ledger.settled_at >= p_from and ledger.settled_at < p_until
    and event.occurred_at <= v_snapshot and event.release_id = v_release;
  select count(*) into v_settled_ops
  from public.product_events event
  join public.ai_usage_ledger ledger
    on ledger.operation_id = event.operation_id
   and ledger.actor_class = 'ops'
   and ledger.state in ('settled', 'uncertain')
   and ledger.settled_at <= v_snapshot
  where event.event_type = 'ai_settled' and event.mode = 'ops'
    and event.actor_class in ('ops', 'staff', 'automated')
    and ledger.settled_at >= p_from and ledger.settled_at < p_until
    and event.occurred_at <= v_snapshot and event.release_id = v_release;
  select count(*) into v_signup
  from public.product_events event
  join public.signup_admissions admission
    on admission.operation_id = event.operation_id
   and admission.state = 'admitted'
   and admission.admitted_at <= v_snapshot
  where event.event_type = 'signup_admitted'
    and event.mode = 'ops' and event.actor_class in ('ops', 'staff', 'automated')
    and admission.admitted_at >= p_from and admission.admitted_at < p_until
    and event.occurred_at <= v_snapshot and event.release_id = v_release;
  select count(distinct event.operation_id) into v_errors_live
  from public.product_events event
  where event.event_type = 'operation_error'
    and event.mode = 'live' and event.actor_class = 'registered'
    and exists (
      select 1
      from public.product_events admission
      join public.ai_usage_ledger ledger
        on ledger.operation_id = admission.operation_id
       and ledger.actor_class = 'registered'
       and ledger.state in ('settled', 'uncertain')
       and ledger.subject_key = admission.owner_key
       and ledger.outcome_code = event.outcome_code
       and ledger.outcome_code not in ('provider_success', 'success')
      where admission.operation_id = event.operation_id
        and admission.event_type = 'ai_admitted'
        and admission.owner_key is not distinct from event.owner_key
        and admission.release_id is not distinct from event.release_id
        and admission.mode = event.mode
        and ledger.created_at >= p_from and ledger.created_at < p_until
        and ledger.created_at <= v_snapshot
        and admission.occurred_at <= v_snapshot
    )
    and event.occurred_at <= v_snapshot
    and event.release_id = v_release;
  select count(distinct event.operation_id) into v_errors_demo
  from public.product_events event
  where event.event_type = 'operation_error'
    and event.mode = 'demo' and event.actor_class = 'demo'
    and exists (
      select 1
      from public.product_events admission
      join public.ai_usage_ledger ledger
        on ledger.operation_id = admission.operation_id
       and ledger.actor_class = 'demo'
       and ledger.state in ('settled', 'uncertain')
       and ledger.outcome_code = event.outcome_code
       and ledger.outcome_code not in ('provider_success', 'success')
      where admission.operation_id = event.operation_id
        and admission.event_type = 'ai_admitted'
        and admission.owner_key is not distinct from event.owner_key
        and admission.release_id is not distinct from event.release_id
        and admission.mode = event.mode
        and ledger.created_at >= p_from and ledger.created_at < p_until
        and ledger.created_at <= v_snapshot
        and admission.occurred_at <= v_snapshot
    )
    and event.occurred_at <= v_snapshot
    and event.release_id = v_release;
  select count(distinct event.operation_id) into v_errors_ops
  from public.product_events event
  where event.event_type = 'operation_error'
    and event.mode = 'ops' and event.actor_class in ('ops', 'staff', 'automated')
    and exists (
      select 1
      from public.product_events admission
      join public.ai_usage_ledger ledger
        on ledger.operation_id = admission.operation_id
       and ledger.actor_class = 'ops'
       and ledger.state in ('settled', 'uncertain')
       and ledger.outcome_code = event.outcome_code
       and ledger.outcome_code not in ('provider_success', 'success')
      where admission.operation_id = event.operation_id
        and admission.event_type = 'ai_admitted'
        and admission.owner_key is not distinct from event.owner_key
        and admission.release_id is not distinct from event.release_id
        and admission.mode = event.mode
        and ledger.created_at >= p_from and ledger.created_at < p_until
        and ledger.created_at <= v_snapshot
        and admission.occurred_at <= v_snapshot
    )
    and event.occurred_at <= v_snapshot
    and event.release_id = v_release;
  select count(*) into v_rate_limited_live from public.product_events event
  where event.event_type = 'rate_limited'
    and event.mode = 'live' and event.actor_class = 'registered'
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and event.release_id = v_release;
  select count(*) into v_rate_limited_demo from public.product_events event
  where event.event_type = 'rate_limited'
    and event.mode = 'demo' and event.actor_class = 'demo'
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and event.release_id = v_release;
  select count(*) into v_rate_limited_ops from public.product_events event
  where event.event_type = 'rate_limited'
    and event.mode = 'ops' and event.actor_class in ('ops', 'staff', 'automated')
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and event.release_id = v_release;

  return query
  with metrics(metric, classification, mode, value, denominator, limitation) as (
    values
      ('total_registered', 'registered', 'live', v_eligible, null::bigint, 'Distinct active registered Auth accounts with verified provider email; accounts are not unique people.'),
      ('new_registered', 'registered', 'live', v_new, null::bigint, 'First confirmed Auth account creation within the half-open window.'),
      ('active_accounts', 'registered', 'live', v_active, v_eligible, 'Distinct eligible verified accounts with server-confirmed ready documents, cited grounded chats or saved deadlines.'),
      ('returned_accounts', 'registered', 'live', v_returned, v_first_day_active, 'First-Almaty-day active cohort returning on at least two Almaty dates.'),
      ('activated_accounts', 'registered', 'live', v_activated, v_eligible, 'Course, ready document and cited grounded chat or saved deadline in the same course.'),
      ('demo_events', 'demo', 'demo', v_demo, null::bigint, 'Synthetic demo events; excluded from registered-user metrics.'),
      ('course_created', 'registered', 'live', v_course, v_eligible, 'Server-confirmed owned course creation.'),
      ('document_ready', 'registered', 'live', v_document, v_eligible, 'Server-confirmed ready owned document with source bytes.'),
      ('grounded_chat', 'registered', 'live', v_grounded, v_eligible, 'Successful assistant message with at least one valid same-course citation.'),
      ('deadline_saved', 'registered', 'live', v_deadline, v_eligible, 'Server-confirmed active owned deadline.'),
      ('ai_admitted', 'aggregate', 'live', v_admitted_live, null::bigint, 'Persisted AI reservations admitted for live registered accounts.'),
      ('ai_admitted', 'aggregate', 'demo', v_admitted_demo, null::bigint, 'Persisted AI reservations admitted for synthetic demo actors.'),
      ('ai_admitted', 'aggregate', 'ops', v_admitted_ops, null::bigint, 'Persisted AI reservations admitted for operator and automated actors.'),
      ('ai_settled', 'aggregate', 'live', v_settled_live, null::bigint, 'AI settlements backed by settled or uncertain registered ledger rows.'),
      ('ai_settled', 'aggregate', 'demo', v_settled_demo, null::bigint, 'Synthetic AI settlements backed by settled or uncertain ledger rows.'),
      ('ai_settled', 'aggregate', 'ops', v_settled_ops, null::bigint, 'Ops AI settlements backed by settled or uncertain ledger rows.'),
      ('signup_admitted', 'aggregate', 'ops', v_signup, null::bigint, 'Signup admissions backed by durable admitted identity records.'),
      ('delete_completed', 'aggregate', 'ops', v_deletes, null::bigint, 'Anonymized completed deletion receipts.'),
      ('operation_error', 'aggregate', 'live', v_errors_live, v_admitted_live, 'AI provider operation errors over admitted AI reservations; rate limits are excluded.'),
      ('operation_error', 'aggregate', 'demo', v_errors_demo, v_admitted_demo, 'Synthetic AI provider operation errors over admitted reservations; rate limits are excluded.'),
      ('operation_error', 'aggregate', 'ops', v_errors_ops, v_admitted_ops, 'Operator and automated AI provider errors over admitted reservations; rate limits are excluded.'),
      ('rate_limited', 'aggregate', 'live', v_rate_limited_live, null::bigint, 'Rejected rate-limited requests; reported separately and excluded from admitted-attempt denominator.'),
      ('rate_limited', 'aggregate', 'demo', v_rate_limited_demo, null::bigint, 'Synthetic rejected rate-limited requests, reported separately.'),
      ('rate_limited', 'aggregate', 'ops', v_rate_limited_ops, null::bigint, 'Operator and automated rejected rate-limited requests, reported separately.')
  )
  select metrics.metric, p_from, p_until, 'Asia/Almaty', v_snapshot,
         metrics.classification, v_release, metrics.mode,
         case when coalesce(coverage.coverage_status, 'unavailable') = 'unavailable'
              then null else metrics.value end,
         metrics.denominator,
         coalesce(coverage.coverage_status, 'unavailable'),
         coverage.coverage_percent, coverage.as_of, coverage.source_version,
         coalesce(coverage.limitation,
                  metrics.limitation || ' Coverage has not been verified for this exact window.')
  from metrics
  left join public.metric_coverage coverage
    on coverage.metric = metrics.metric
   and coverage.release_id = coalesce(v_release, '')
   and coverage.mode = metrics.mode
   and coverage.window_from = p_from
   and coverage.window_until = p_until;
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
    and job.completed_at < clock_timestamp() - interval '30 days';
  get diagnostics v_deleted = row_count;
  return v_deleted;
end;
$$;

create or replace function public.request_cleanup(
  p_target_type text,
  p_target_id uuid,
  p_operation_id uuid
)
returns table (job_id uuid, state text, created boolean)
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_owner_key uuid := auth.uid();
  v_existing public.cleanup_jobs%rowtype;
  v_job_id uuid;
begin
  if smartcampus_private.workspace_access_status() is distinct from 'active' then
    raise exception using errcode = '42501', message = 'active_workspace_session_required';
  end if;
  perform public.prune_completed_cleanup_receipts();
  if v_owner_key is null then
    raise exception using errcode = '42501', message = 'verified_consent_required';
  end if;
  if p_operation_id is null or p_target_id is null
     or p_target_type not in ('document', 'course', 'account') then
    raise exception using errcode = '22023', message = 'invalid_cleanup_request';
  end if;
  select * into v_existing
  from public.cleanup_jobs job
  where job.owner_key = v_owner_key and job.operation_id = p_operation_id
  for update;
  if found then
    if v_existing.target_type <> p_target_type or v_existing.target_id <> p_target_id then
      raise exception using errcode = '23505', message = 'idempotency_conflict';
    end if;
    return query select v_existing.id, v_existing.state, false;
    return;
  end if;
  if not public.current_user_has_active_consent() then
    raise exception using errcode = '42501', message = 'verified_consent_required';
  end if;

  if p_target_type = 'account' then
    if p_target_id <> v_owner_key then
      raise exception using errcode = 'P0002', message = 'cleanup_target_not_found';
    end if;
    update public.auth_profiles
    set account_status = 'deleting',
        verified_consent = false,
        consent_version = null,
        consent_accepted_at = null,
        updated_at = clock_timestamp()
    where owner_key = v_owner_key and account_status = 'active';
    if not found then
      raise exception using errcode = 'P0002', message = 'cleanup_target_not_found';
    end if;
    update public.product_events event
    set owner_key = null, actor_class = 'automated', mode = 'ops',
        activity_id = null, activity_course_id = null
    where event.owner_key = v_owner_key;
    update public.ai_usage_ledger ledger
    set subject_key = null
    where ledger.actor_class = 'registered' and ledger.subject_key = v_owner_key;
    update public.signup_admissions admission
    set identity_key = gen_random_uuid()
    where admission.identity_key = v_owner_key;
    update public.upload_processing_attempts attempt
    set owner_key = null
    where attempt.owner_key = v_owner_key;
    update public.upload_admission_receipts receipt
    set owner_key = null,
        intent_id = null,
        course_id = null,
        document_id = null,
        request_fingerprint = null,
        terminal_status = 'removed',
        expires_at = null
    where receipt.owner_key = v_owner_key;
  elsif p_target_type = 'course' then
    update public.product_events
    set activity_id = null, activity_course_id = null
    where owner_key = v_owner_key and activity_course_id = p_target_id;
    perform public.delete_owned_course(p_target_id);
    if not exists (
      select 1 from public.courses course
      where course.owner_key = v_owner_key and course.id = p_target_id
        and course.deleted_at is not null
    ) then
      raise exception using errcode = 'P0002', message = 'cleanup_target_not_found';
    end if;
  else
    update public.product_events event
    set activity_id = null, activity_course_id = null
    where event.owner_key = v_owner_key
      and (
        event.activity_id = p_target_id
        or event.activity_id in (
          select citation.message_id
          from public.message_citations citation
          join public.document_chunks chunk
            on chunk.owner_key = citation.owner_key and chunk.id = citation.chunk_id
          where citation.owner_key = v_owner_key and chunk.document_id = p_target_id
        )
      );
    perform public.delete_owned_document(p_target_id);
    if not exists (
      select 1 from public.documents document
      where document.owner_key = v_owner_key and document.id = p_target_id
        and document.deleted_at is not null
    ) then
      raise exception using errcode = 'P0002', message = 'cleanup_target_not_found';
    end if;
  end if;

  insert into public.cleanup_jobs(owner_key, operation_id, target_type, target_id)
  values (v_owner_key, p_operation_id, p_target_type, p_target_id)
  returning id into v_job_id;
  insert into public.cleanup_job_objects(job_id, bucket_id, object_key)
  select v_job_id, source.bucket_id, source.object_key
  from (
    select document.source_bucket as bucket_id, document.source_key as object_key
    from public.documents document
    where document.owner_key = v_owner_key and document.source_key is not null
      and (
        (p_target_type = 'document' and document.id = p_target_id)
        or (p_target_type = 'course' and document.course_id = p_target_id)
        or p_target_type = 'account'
      )
    union
    select intent.bucket_id, intent.object_key
    from public.upload_intents intent
    where intent.owner_key = v_owner_key
      and (
        (p_target_type = 'document' and intent.document_id = p_target_id)
        or (p_target_type = 'course' and intent.course_id = p_target_id)
        or p_target_type = 'account'
      )
  ) source;
  return query select v_job_id, 'pending'::text, true;
end;
$$;

create or replace function public.claim_cleanup(
  p_job_id uuid,
  p_lease_token uuid,
  p_lease_seconds integer default 120
)
returns table (
  job_id uuid,
  owner_key uuid,
  target_type text,
  target_id uuid,
  state text,
  objects jsonb,
  lease_token uuid,
  lease_expires_at timestamptz
)
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_job public.cleanup_jobs%rowtype;
  v_objects jsonb;
  v_now timestamptz;
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  perform public.prune_completed_cleanup_receipts();
  if p_lease_token is null or p_lease_seconds not between 1 and 600 then
    raise exception using errcode = '22023', message = 'invalid_cleanup_lease';
  end if;
  select * into v_job from public.cleanup_jobs job
  where job.id = p_job_id for update;
  if not found then
    raise exception using errcode = 'P0002', message = 'cleanup_job_not_found';
  end if;
  if v_job.state = 'completed' then
    return query select v_job.id, v_job.owner_key, v_job.target_type, v_job.target_id,
      v_job.state, '[]'::jsonb, null::uuid, null::timestamptz;
    return;
  end if;
  if v_job.state = 'claimed' and v_job.lease_expires_at > now() then
    raise exception using errcode = '55P03', message = 'cleanup_in_progress';
  end if;

  select coalesce(
    jsonb_agg(
      jsonb_build_object('bucket_id', object_record.bucket_id,
                         'object_key', object_record.object_key)
      order by object_record.bucket_id, object_record.object_key
    ),
    '[]'::jsonb
  ) into v_objects
  from public.cleanup_job_objects object_record
  where object_record.job_id = v_job.id;

  v_now := clock_timestamp();
  update public.cleanup_jobs
  set state = 'claimed',
      lease_token = p_lease_token,
      lease_expires_at = v_now + make_interval(secs => p_lease_seconds),
      error_code = null,
      updated_at = v_now
  where id = p_job_id
  returning * into v_job;
  return query select v_job.id, v_job.owner_key, v_job.target_type, v_job.target_id,
    v_job.state, v_objects, v_job.lease_token, v_job.lease_expires_at;
end;
$$;

create or replace function public.verify_cleanup_storage(
  p_job_id uuid,
  p_lease_token uuid
)
returns boolean
language plpgsql
security definer
set search_path = pg_catalog, public, storage
as $$
declare
  v_job public.cleanup_jobs%rowtype;
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  select * into v_job from public.cleanup_jobs job
  where job.id = p_job_id for update;
  if not found then
    raise exception using errcode = 'P0002', message = 'cleanup_job_not_found';
  end if;
  if v_job.state <> 'claimed' or v_job.lease_token is distinct from p_lease_token
     or v_job.lease_expires_at <= clock_timestamp() then
    raise exception using errcode = '55P03', message = 'cleanup_lease_lost';
  end if;
  if exists (
    select 1
    from public.cleanup_job_objects recorded
    join storage.objects object
      on object.bucket_id = recorded.bucket_id and object.name = recorded.object_key
    where recorded.job_id = v_job.id
  ) then
    return false;
  end if;
  update public.cleanup_job_objects
  set verified_absent_at = coalesce(verified_absent_at, clock_timestamp())
  where job_id = v_job.id;
  return true;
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
  end if;

  update public.cleanup_jobs
  set state = 'completed', lease_token = null, lease_expires_at = null,
      owner_key = case when v_job.target_type = 'account' then null else owner_key end,
      completed_at = clock_timestamp(), updated_at = clock_timestamp(), error_code = null
  where id = p_job_id;
  delete from public.cleanup_job_objects
  where job_id = p_job_id;
  return 'completed';
end;
$$;

create or replace function public.fail_cleanup(
  p_job_id uuid,
  p_lease_token uuid,
  p_error_code text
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
  update public.cleanup_jobs
  set state = 'failed',
      lease_token = null,
      lease_expires_at = null,
      error_code = case when p_error_code ~ '^[a-z0-9_]{1,80}$'
                        then p_error_code else 'cleanup_failed' end,
      updated_at = clock_timestamp()
  where id = p_job_id and state = 'claimed' and lease_token = p_lease_token
    and lease_expires_at > clock_timestamp();
  if not found then
    raise exception using errcode = '55P03', message = 'cleanup_lease_lost';
  end if;
end;
$$;

revoke all on function public.acquire_quota_lock(text) from public, anon, authenticated, service_role;
revoke all on function public.record_upload_admission_receipt() from public, anon, authenticated, service_role;
revoke all on function public.sync_upload_admission_receipt() from public, anon, authenticated, service_role;
revoke all on function public.validate_message_citation() from public, anon, authenticated, service_role;
revoke all on function public.refresh_document_chunk_search_vector() from public, anon, authenticated, service_role;
revoke all on function public.read_context(uuid, text, integer) from public, anon, authenticated, service_role;
revoke all on function public.reserve_ai(uuid, text, uuid, integer) from public, anon, authenticated, service_role;
revoke all on function public.begin_ai_send(uuid) from public, anon, authenticated, service_role;
revoke all on function public.settle_ai(uuid, integer, text, boolean) from public, anon, authenticated, service_role;
revoke all on function public.reconcile_ai_overage(uuid, text) from public, anon, authenticated, service_role;
revoke all on function public.reserve_signup(uuid, uuid) from public, anon, authenticated, service_role;
revoke all on function public.append_event(uuid, text, uuid, text, text, text, text, uuid) from public, anon, authenticated, service_role;
revoke all on function public.record_metric_coverage(text, text, text, timestamptz, timestamptz, text, numeric, text, text, timestamptz) from public, anon, authenticated, service_role;
revoke all on function public.summarize(timestamptz, timestamptz, text) from public, anon, authenticated, service_role;
revoke all on function public.prune_completed_cleanup_receipts() from public, anon, authenticated, service_role;
revoke all on function public.request_cleanup(text, uuid, uuid) from public, anon, authenticated, service_role;
revoke all on function public.claim_cleanup(uuid, uuid, integer) from public, anon, authenticated, service_role;
revoke all on function public.verify_cleanup_storage(uuid, uuid) from public, anon, authenticated, service_role;
revoke all on function public.complete_cleanup(uuid, uuid) from public, anon, authenticated, service_role;
revoke all on function public.fail_cleanup(uuid, uuid, text) from public, anon, authenticated, service_role;

grant execute on function public.read_context(uuid, text, integer) to authenticated;
grant execute on function public.reserve_ai(uuid, text, uuid, integer) to service_role;
grant execute on function public.begin_ai_send(uuid) to service_role;
grant execute on function public.settle_ai(uuid, integer, text, boolean) to service_role;
grant execute on function public.reconcile_ai_overage(uuid, text) to service_role;
grant execute on function public.reserve_signup(uuid, uuid) to service_role;
grant execute on function public.append_event(uuid, text, uuid, text, text, text, text, uuid) to service_role;
grant execute on function public.record_metric_coverage(text, text, text, timestamptz, timestamptz, text, numeric, text, text, timestamptz) to service_role;
grant execute on function public.summarize(timestamptz, timestamptz, text) to authenticated;
grant execute on function public.request_cleanup(text, uuid, uuid) to authenticated;
grant execute on function public.prune_completed_cleanup_receipts() to service_role;
grant execute on function public.claim_cleanup(uuid, uuid, integer) to service_role;
grant execute on function public.verify_cleanup_storage(uuid, uuid) to service_role;
grant execute on function public.complete_cleanup(uuid, uuid) to service_role;
grant execute on function public.fail_cleanup(uuid, uuid, text) to service_role;

commit;
