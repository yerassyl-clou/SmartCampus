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
  state text not null default 'reserved'
    check (state in ('reserved', 'sending', 'uncertain', 'settled', 'rejected')),
  outcome_code text check (outcome_code is null or outcome_code ~ '^[a-z0-9_]{1,80}$'),
  created_at timestamptz not null default now(),
  send_started_at timestamptz,
  settled_at timestamptz,
  check ((state in ('sending', 'uncertain', 'settled')) = (send_started_at is not null))
);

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

create table if not exists public.product_events (
  event_id uuid primary key default gen_random_uuid(),
  operation_id uuid not null,
  event_type text not null check (event_type in (
    'course_created', 'document_ready', 'grounded_chat', 'deadline_saved',
    'ai_admitted', 'ai_settled', 'delete_completed', 'signup_admitted',
    'operation_error'
  )),
  owner_key uuid,
  actor_class text not null check (actor_class in ('registered', 'demo', 'ops', 'staff', 'automated')),
  release_id text,
  mode text not null check (mode in ('live', 'demo', 'preview', 'test', 'ops')),
  outcome_code text check (outcome_code is null or outcome_code ~ '^[a-z0-9_]{1,80}$'),
  occurred_at timestamptz not null default now(),
  unique (operation_id, event_type),
  check (
    (actor_class = 'registered' and owner_key is not null)
    or (actor_class <> 'registered' and owner_key is null)
  ),
  foreign key (owner_key) references public.auth_profiles(owner_key) on delete set null
);

create index if not exists product_events_window_idx
  on public.product_events(occurred_at, event_type, actor_class);
create index if not exists product_events_owner_window_idx
  on public.product_events(owner_key, occurred_at, event_type)
  where owner_key is not null;

create table if not exists public.operator_acl (
  owner_key uuid primary key references public.auth_profiles(owner_key) on delete cascade,
  granted_at timestamptz not null default now(),
  granted_by uuid
);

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

create or replace function public.reserve_upload_capacity()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_now timestamptz := clock_timestamp();
  v_day date := (v_now at time zone 'Asia/Almaty')::date;
  v_day_start timestamptz := v_day::timestamp at time zone 'Asia/Almaty';
  v_user_starts integer;
  v_user_bytes bigint;
  v_global_bytes bigint;
begin
  new.capacity_bytes := 10000000;
  perform public.acquire_quota_lock('upload:capacity:global');
  perform public.acquire_quota_lock('upload:capacity:user:' || new.owner_key::text);
  select count(*) into v_user_starts
  from public.upload_intents intent
  where intent.owner_key = new.owner_key and intent.created_at >= v_day_start;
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
  v_day date := (clock_timestamp() at time zone 'Asia/Almaty')::date;
  v_global_count integer;
  v_user_count integer;
begin
  if new.status = 'processing'
     and (tg_op = 'INSERT' or new.lease_token is distinct from old.lease_token) then
    perform public.acquire_quota_lock('upload:processing:global:' || v_day::text);
    perform public.acquire_quota_lock(
      'upload:processing:user:' || v_day::text || ':' || new.owner_key::text
    );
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
      and intent.lease_expires_at > now();
    if v_user_count >= 1 then
      raise exception using errcode = 'P0001', message = 'user_processing_in_progress';
    end if;
    if (
      select count(*) from public.upload_intents intent
      where intent.status = 'processing' and intent.id <> new.id
        and intent.lease_expires_at > now()
    ) >= 2 then
      raise exception using errcode = 'P0001', message = 'global_processing_in_progress';
    end if;
    insert into public.upload_processing_attempts(lease_token, intent_id, owner_key, almaty_day)
    values (new.lease_token, new.id, new.owner_key, v_day);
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
  public.product_events, public.operator_acl, public.cleanup_jobs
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
  v_now timestamptz := clock_timestamp();
  v_day date := (v_now at time zone 'Asia/Almaty')::date;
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

  perform public.acquire_quota_lock('ai:global:' || v_day::text);
  perform public.acquire_quota_lock('ai:partition:' || v_day::text || ':' || p_actor_class);
  perform public.acquire_quota_lock(
    'ai:subject:' || v_day::text || ':' || p_actor_class || ':' || p_subject_key::text
  );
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
  where ledger.almaty_day = v_day and ledger.state <> 'rejected';
  select count(*) into v_actor_count
  from public.ai_usage_ledger ledger
  where ledger.almaty_day = v_day
    and ledger.actor_class = p_actor_class
    and ledger.state <> 'rejected';
  select count(*) into v_subject_count
  from public.ai_usage_ledger ledger
  where ledger.almaty_day = v_day
    and ledger.actor_class = p_actor_class
    and ledger.subject_key = p_subject_key
    and ledger.state <> 'rejected';
  select coalesce(sum(ledger.charged_tokens), 0) +
         coalesce(sum(case when ledger.state in ('reserved', 'sending')
                           then ledger.reserved_tokens else 0 end), 0)
    into v_daily_tokens
  from public.ai_usage_ledger ledger
  where ledger.almaty_day = v_day and ledger.state <> 'rejected';
  select count(*), coalesce(sum(
    case when ledger.state in ('reserved', 'sending')
         then ledger.reserved_tokens else ledger.charged_tokens end
  ), 0)
    into v_minute_count, v_minute_tokens
  from public.ai_usage_ledger ledger
  where ledger.created_at >= v_now - interval '1 minute'
    and ledger.state <> 'rejected';

  if p_actor_class = 'demo' then
    select count(*) into v_subject_recent
    from public.ai_usage_ledger ledger
    where ledger.actor_class = 'demo'
      and ledger.subject_key = p_subject_key
      and ledger.created_at >= v_now - interval '1 hour'
      and ledger.state <> 'rejected';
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
    reserved_tokens, charged_tokens, state, created_at
  ) values (
    p_operation_id, p_actor_class, p_subject_key, v_day,
    p_reserved_tokens, 0, 'reserved', v_now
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
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  update public.ai_usage_ledger
  set state = 'sending', send_started_at = clock_timestamp()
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
returns table (operation_id uuid, state text, charged_tokens integer)
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_row public.ai_usage_ledger%rowtype;
  v_state text;
  v_charged integer;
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
    return query select v_row.operation_id, v_row.state, v_row.charged_tokens;
    return;
  end if;
  if v_row.state <> 'sending' then
    raise exception using errcode = 'P0001', message = 'ai_send_not_started';
  end if;
  v_state := case when p_uncertain then 'uncertain' else 'settled' end;
  v_charged := case when p_uncertain
                    then v_row.reserved_tokens
                    else p_consumed_tokens end;
  update public.ai_usage_ledger ledger
  set state = v_state,
      charged_tokens = v_charged,
      outcome_code = p_outcome_code,
      settled_at = clock_timestamp()
  where ledger.operation_id = p_operation_id;
  return query select p_operation_id, v_state, v_charged;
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
  v_now timestamptz := clock_timestamp();
  v_day date := (v_now at time zone 'Asia/Almaty')::date;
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
  perform public.acquire_quota_lock('signup:global:' || v_day::text);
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

create or replace function public.append_event(
  p_operation_id uuid,
  p_event_type text,
  p_owner_key uuid default null,
  p_actor_class text default null,
  p_release_id text default null,
  p_mode text default 'live',
  p_outcome_code text default null
)
returns uuid
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_actor_class text := p_actor_class;
  v_event_id uuid;
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
  if p_operation_id is null or p_event_type not in (
    'course_created', 'document_ready', 'grounded_chat', 'deadline_saved',
    'ai_admitted', 'ai_settled', 'delete_completed', 'signup_admitted',
    'operation_error'
  ) or p_mode not in ('live', 'demo', 'preview', 'test', 'ops')
     or (p_release_id is not null and char_length(p_release_id) > 120)
     or (p_outcome_code is not null and p_outcome_code !~ '^[a-z0-9_]{1,80}$') then
    raise exception using errcode = '22023', message = 'invalid_product_event';
  end if;
  if p_owner_key is not null then
    select profile.account_class into v_actor_class
    from public.auth_profiles profile
    where profile.owner_key = p_owner_key;
    if not found then
      raise exception using errcode = 'P0002', message = 'event_owner_not_found';
    end if;
  elsif v_actor_class not in ('demo', 'ops', 'staff', 'automated') then
    raise exception using errcode = '22023', message = 'invalid_event_actor';
  end if;

  insert into public.product_events(
    operation_id, event_type, owner_key, actor_class, release_id, mode, outcome_code
  ) values (
    p_operation_id, p_event_type, p_owner_key, v_actor_class,
    p_release_id, p_mode, p_outcome_code
  )
  on conflict (operation_id, event_type) do nothing
  returning event_id into v_event_id;
  if v_event_id is null then
    if exists (
      select 1 from public.product_events event
      where event.operation_id = p_operation_id
        and event.event_type = p_event_type
        and (event.owner_key is distinct from p_owner_key
          or event.actor_class is distinct from v_actor_class
          or event.release_id is distinct from p_release_id
          or event.mode is distinct from p_mode
          or event.outcome_code is distinct from p_outcome_code)
    ) then
      raise exception using errcode = '23505', message = 'idempotency_conflict';
    end if;
    select event.event_id into v_event_id
    from public.product_events event
    where event.operation_id = p_operation_id and event.event_type = p_event_type;
  end if;
  return v_event_id;
end;
$$;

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
  value bigint,
  denominator bigint,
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
  v_returned bigint;
  v_activated bigint;
  v_demo bigint;
  v_course bigint;
  v_document bigint;
  v_grounded bigint;
  v_deadline bigint;
  v_deletes bigint;
  v_errors bigint;
  v_snapshot timestamptz := clock_timestamp();
  v_release text := p_release_id;
begin
  if v_actor is null or not exists (
    select 1 from public.operator_acl acl where acl.owner_key = v_actor
  ) then
    raise exception using errcode = '42501', message = 'operator_required';
  end if;
  if p_from is null or p_until is null or p_from >= p_until
     or p_until - p_from > interval '90 days'
     or (p_release_id is not null and char_length(p_release_id) > 120) then
    raise exception using errcode = '22023', message = 'invalid_metrics_window';
  end if;

  select count(distinct profile.owner_key) into v_eligible
  from public.auth_profiles profile
  where profile.account_class = 'registered'
    and profile.account_status = 'active'
    and profile.created_at < p_until;
  select count(distinct profile.owner_key) into v_new
  from public.auth_profiles profile
  where profile.account_class = 'registered'
    and profile.account_status = 'active'
    and profile.created_at >= p_from and profile.created_at < p_until;

  select count(distinct event.owner_key) into v_active
  from public.product_events event
  where event.actor_class = 'registered'
    and event.mode = 'live'
    and event.owner_key is not null
    and event.event_type in ('document_ready', 'grounded_chat', 'deadline_saved')
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and (v_release is null or event.release_id = v_release);
  select count(*) into v_returned
  from (
    select event.owner_key
    from public.product_events event
    where event.actor_class = 'registered'
      and event.mode = 'live'
      and event.owner_key is not null
      and event.event_type in ('document_ready', 'grounded_chat', 'deadline_saved')
      and event.occurred_at >= p_from and event.occurred_at < p_until
      and (v_release is null or event.release_id = v_release)
    group by event.owner_key
    having count(distinct (event.occurred_at at time zone 'Asia/Almaty')::date) >= 2
  ) returning_accounts;
  select count(*) into v_activated
  from public.auth_profiles profile
  where profile.account_class = 'registered'
    and exists (
      select 1 from public.product_events course
      where course.owner_key = profile.owner_key and course.event_type = 'course_created'
        and course.actor_class = 'registered'
        and course.mode = 'live'
        and course.occurred_at >= p_from and course.occurred_at < p_until
        and (v_release is null or course.release_id = v_release)
        and exists (
          select 1 from public.product_events ready
          where ready.owner_key = profile.owner_key and ready.event_type = 'document_ready'
            and ready.actor_class = 'registered' and ready.mode = 'live'
            and ready.occurred_at >= course.occurred_at
            and ready.occurred_at < p_until
            and (v_release is null or ready.release_id = v_release)
            and exists (
              select 1 from public.product_events meaningful
              where meaningful.owner_key = profile.owner_key
                and meaningful.event_type in ('grounded_chat', 'deadline_saved')
                and meaningful.actor_class = 'registered'
                and meaningful.mode = 'live'
                and meaningful.occurred_at >= ready.occurred_at
                and meaningful.occurred_at < p_until
                and (v_release is null or meaningful.release_id = v_release)
            )
        )
    );
  select count(*) into v_demo from public.product_events event
  where event.actor_class = 'demo' and event.mode = 'demo'
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and (v_release is null or event.release_id = v_release);
  select count(*) into v_course from public.product_events event
  where event.actor_class = 'registered' and event.mode = 'live'
    and event.event_type = 'course_created'
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and (v_release is null or event.release_id = v_release);
  select count(*) into v_document from public.product_events event
  where event.actor_class = 'registered' and event.mode = 'live'
    and event.event_type = 'document_ready'
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and (v_release is null or event.release_id = v_release);
  select count(*) into v_grounded from public.product_events event
  where event.actor_class = 'registered' and event.mode = 'live'
    and event.event_type = 'grounded_chat'
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and (v_release is null or event.release_id = v_release);
  select count(*) into v_deadline from public.product_events event
  where event.actor_class = 'registered' and event.mode = 'live'
    and event.event_type = 'deadline_saved'
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and (v_release is null or event.release_id = v_release);
  select count(*) into v_deletes from public.product_events event
  where event.actor_class = 'registered' and event.mode = 'live'
    and event.event_type = 'delete_completed'
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and (v_release is null or event.release_id = v_release);
  select count(*) into v_errors from public.product_events event
  where event.event_type = 'operation_error'
    and event.actor_class in ('registered', 'demo', 'ops')
    and event.mode in ('live', 'demo', 'ops')
    and event.occurred_at >= p_from and event.occurred_at < p_until
    and (v_release is null or event.release_id = v_release);

  return query
  select metrics.metric, p_from, p_until, 'Asia/Almaty', v_snapshot,
         metrics.classification, v_release, metrics.value, metrics.denominator,
         'DATA_OPS_V2/1.0', metrics.limitation
  from (values
    ('total_registered', 'registered', v_eligible, null::bigint, 'Active registered profiles are an account proxy; no external person count is available.'),
    ('new_registered', 'registered', v_new, null::bigint, 'Profile creation time is used as first account observation.'),
    ('active_accounts', 'registered', v_active, v_eligible, 'Distinct eligible accounts with meaningful persisted events in the half-open window.'),
    ('returned_accounts', 'registered', v_returned, v_active, 'Distinct eligible accounts active on at least two Almaty calendar dates.'),
    ('activated_accounts', 'registered', v_activated, v_eligible, 'Course, ready-document, then grounded-chat or saved-deadline sequence.'),
    ('demo_events', 'demo', v_demo, null::bigint, 'Synthetic demo events are reported separately and excluded from registered metrics.'),
    ('course_created', 'registered', v_course, v_eligible, 'Persisted registered-owner event count; duplicate operation/type pairs are suppressed.'),
    ('document_ready', 'registered', v_document, v_eligible, 'Persisted registered-owner event count; excludes demo, staff and automated actors.'),
    ('grounded_chat', 'registered', v_grounded, v_eligible, 'Count of persisted grounded-chat events; no prompt or response text is stored.'),
    ('deadline_saved', 'registered', v_deadline, v_eligible, 'Persisted registered-owner event count.'),
    ('delete_completed', 'registered', v_deletes, v_eligible, 'Completed deletion receipts only.'),
    ('operation_error', 'aggregate', v_errors, null::bigint, 'Operational errors are counts, not inferred rates; admitted-attempt denominator is unavailable.')
  ) metrics(metric, classification, value, denominator, limitation);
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
    set owner_key = null, actor_class = 'automated', mode = 'ops'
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
  elsif p_target_type = 'course' then
    perform public.delete_owned_course(p_target_id);
    if not exists (
      select 1 from public.courses course
      where course.owner_key = v_owner_key and course.id = p_target_id
        and course.deleted_at is not null
    ) then
      raise exception using errcode = 'P0002', message = 'cleanup_target_not_found';
    end if;
  else
    perform public.delete_owned_document(p_target_id);
    if not exists (
      select 1 from public.documents document
      where document.owner_key = v_owner_key and document.id = p_target_id
        and document.deleted_at is not null
    ) then
      raise exception using errcode = 'P0002', message = 'cleanup_target_not_found';
    end if;
    update public.messages message
    set deleted_at = clock_timestamp()
    from public.threads thread, public.documents document
    where document.owner_key = v_owner_key and document.id = p_target_id
      and message.owner_key = v_owner_key and message.deleted_at is null
      and thread.owner_key = v_owner_key and thread.id = message.thread_id
      and thread.course_id = document.course_id;
    update public.threads thread
    set deleted_at = clock_timestamp()
    from public.documents document
    where document.owner_key = v_owner_key and document.id = p_target_id
      and thread.owner_key = v_owner_key and thread.course_id = document.course_id
      and thread.deleted_at is null;
  end if;

  insert into public.cleanup_jobs(owner_key, operation_id, target_type, target_id)
  values (v_owner_key, p_operation_id, p_target_type, p_target_id)
  returning id into v_job_id;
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
  object_keys jsonb,
  lease_token uuid,
  lease_expires_at timestamptz
)
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_job public.cleanup_jobs%rowtype;
  v_keys jsonb;
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception using errcode = '42501', message = 'trusted_service_required';
  end if;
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

  select coalesce(jsonb_agg(distinct source.object_key), '[]'::jsonb) into v_keys
  from (
    select document.source_key as object_key
    from public.documents document
    where document.owner_key = v_job.owner_key
      and document.source_key is not null
      and (
        (v_job.target_type = 'document' and document.id = v_job.target_id)
        or (v_job.target_type = 'course' and document.course_id = v_job.target_id)
        or v_job.target_type = 'account'
      )
    union all
    select intent.object_key
    from public.upload_intents intent
    where intent.owner_key = v_job.owner_key
      and (
        (v_job.target_type = 'document' and intent.document_id = v_job.target_id)
        or (v_job.target_type = 'course' and intent.course_id = v_job.target_id)
        or v_job.target_type = 'account'
      )
  ) source;

  update public.cleanup_jobs
  set state = 'claimed',
      lease_token = p_lease_token,
      lease_expires_at = now() + make_interval(secs => p_lease_seconds),
      error_code = null,
      updated_at = clock_timestamp()
  where id = p_job_id
  returning * into v_job;
  return query select v_job.id, v_job.owner_key, v_job.target_type, v_job.target_id,
    v_job.state, v_keys, v_job.lease_token, v_job.lease_expires_at;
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
  v_document_ids uuid[];
  v_course_ids uuid[];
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
     or v_job.lease_expires_at <= now() then
    raise exception using errcode = '55P03', message = 'cleanup_lease_lost';
  end if;

  select array_agg(distinct document.id) into v_document_ids
  from public.documents document
  where document.owner_key = v_job.owner_key
    and (
      (v_job.target_type = 'document' and document.id = v_job.target_id)
      or (v_job.target_type = 'course' and document.course_id = v_job.target_id)
      or v_job.target_type = 'account'
    );
  select array_agg(distinct course.id) into v_course_ids
  from public.courses course
  where course.owner_key = v_job.owner_key
    and (
      (v_job.target_type = 'course' and course.id = v_job.target_id)
      or v_job.target_type = 'account'
    );
  if exists (
    select 1
    from storage.objects object
    join public.upload_intents intent
      on intent.bucket_id = object.bucket_id and intent.object_key = object.name
    where intent.owner_key = v_job.owner_key
      and (
        (v_job.target_type = 'document' and intent.document_id = v_job.target_id)
        or (v_job.target_type = 'course' and intent.course_id = v_job.target_id)
        or v_job.target_type = 'account'
      )
  ) or exists (
    select 1
    from storage.objects object
    join public.documents document
      on document.source_bucket = object.bucket_id and document.source_key = object.name
    where document.owner_key = v_job.owner_key
      and (
        (v_job.target_type = 'document' and document.id = v_job.target_id)
        or (v_job.target_type = 'course' and document.course_id = v_job.target_id)
        or v_job.target_type = 'account'
      )
  ) then
    raise exception using errcode = 'P0001', message = 'storage_cleanup_pending';
  end if;

  if v_job.target_type = 'account'
     and exists (select 1 from auth.users user_record where user_record.id = v_job.owner_key) then
    raise exception using errcode = 'P0001', message = 'auth_identity_cleanup_pending';
  end if;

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
  where id = p_job_id and state = 'claimed' and lease_token = p_lease_token;
  if not found then
    raise exception using errcode = '55P03', message = 'cleanup_lease_lost';
  end if;
end;
$$;

revoke all on function public.acquire_quota_lock(text) from public, anon, authenticated, service_role;
revoke all on function public.refresh_document_chunk_search_vector() from public, anon, authenticated, service_role;
revoke all on function public.read_context(uuid, text, integer) from public, anon, authenticated, service_role;
revoke all on function public.reserve_ai(uuid, text, uuid, integer) from public, anon, authenticated, service_role;
revoke all on function public.begin_ai_send(uuid) from public, anon, authenticated, service_role;
revoke all on function public.settle_ai(uuid, integer, text, boolean) from public, anon, authenticated, service_role;
revoke all on function public.reserve_signup(uuid, uuid) from public, anon, authenticated, service_role;
revoke all on function public.append_event(uuid, text, uuid, text, text, text, text) from public, anon, authenticated, service_role;
revoke all on function public.summarize(timestamptz, timestamptz, text) from public, anon, authenticated, service_role;
revoke all on function public.request_cleanup(text, uuid, uuid) from public, anon, authenticated, service_role;
revoke all on function public.claim_cleanup(uuid, uuid, integer) from public, anon, authenticated, service_role;
revoke all on function public.complete_cleanup(uuid, uuid) from public, anon, authenticated, service_role;
revoke all on function public.fail_cleanup(uuid, uuid, text) from public, anon, authenticated, service_role;

grant execute on function public.read_context(uuid, text, integer) to authenticated;
grant execute on function public.reserve_ai(uuid, text, uuid, integer) to service_role;
grant execute on function public.begin_ai_send(uuid) to service_role;
grant execute on function public.settle_ai(uuid, integer, text, boolean) to service_role;
grant execute on function public.reserve_signup(uuid, uuid) to service_role;
grant execute on function public.append_event(uuid, text, uuid, text, text, text, text) to service_role;
grant execute on function public.summarize(timestamptz, timestamptz, text) to authenticated;
grant execute on function public.request_cleanup(text, uuid, uuid) to authenticated;
grant execute on function public.claim_cleanup(uuid, uuid, integer) to service_role;
grant execute on function public.complete_cleanup(uuid, uuid) to service_role;
grant execute on function public.fail_cleanup(uuid, uuid, text) to service_role;

commit;
