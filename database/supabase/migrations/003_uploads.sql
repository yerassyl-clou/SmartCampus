begin;

alter table public.documents
  add column if not exists source_bucket text,
  add column if not exists source_key text,
  add column if not exists source_bytes bigint,
  add column if not exists source_sha256 text,
  add column if not exists source_format text,
  add column if not exists page_count integer,
  add column if not exists ingestion_status text not null default 'pending';

alter table public.documents
  drop constraint if exists documents_ingestion_status_check,
  add constraint documents_ingestion_status_check
    check (ingestion_status in ('pending', 'uploading', 'processing', 'ready', 'failed')),
  drop constraint if exists documents_source_bytes_check,
  add constraint documents_source_bytes_check
    check (source_bytes is null or source_bytes between 1 and 10000000),
  drop constraint if exists documents_source_sha256_check,
  add constraint documents_source_sha256_check
    check (source_sha256 is null or source_sha256 ~ '^[0-9a-f]{64}$'),
  drop constraint if exists documents_source_format_check,
  add constraint documents_source_format_check
    check (source_format is null or source_format in ('pdf', 'docx')),
  drop constraint if exists documents_page_count_check,
  add constraint documents_page_count_check
    check (page_count is null or page_count between 1 and 500),
  drop constraint if exists documents_source_pair_check,
  add constraint documents_source_pair_check
    check ((source_bucket is null) = (source_key is null));

create table if not exists public.upload_intents (
  id uuid primary key default gen_random_uuid(),
  operation_id uuid not null,
  owner_key uuid not null references public.auth_profiles(owner_key) on delete cascade,
  course_id uuid not null,
  document_id uuid not null,
  bucket_id text not null default 'smartcampus-documents'
    check (bucket_id = 'smartcampus-documents'),
  object_key text not null unique,
  original_filename text not null
    check (char_length(original_filename) between 1 and 255),
  media_type text not null
    check (media_type in (
      'application/pdf',
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    )),
  reserved_bytes bigint not null check (reserved_bytes between 1 and 10000000),
    capacity_bytes bigint not null default 10000000,
    actual_bytes bigint check (actual_bytes between 1 and 10000000),
    object_absent_at timestamptz,
  sha256 text check (sha256 is null or sha256 ~ '^[0-9a-f]{64}$'),
  file_format text check (file_format is null or file_format in ('pdf', 'docx')),
  page_count integer check (page_count is null or page_count between 1 and 500),
  status text not null default 'reserved'
    check (status in ('reserved', 'uploading', 'processing', 'ready', 'failed', 'expired')),
  error_code text check (error_code is null or error_code ~ '^[a-z0-9_]{1,80}$'),
  expires_at timestamptz not null default (now() + interval '30 minutes'),
  lease_token uuid,
  lease_expires_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (owner_key, operation_id),
  foreign key (owner_key, course_id)
    references public.courses(owner_key, id) on delete cascade,
  foreign key (owner_key, document_id)
    references public.documents(owner_key, id) on delete cascade,
  check ((status = 'processing') = (lease_token is not null and lease_expires_at is not null)),
  check (object_absent_at is null or status = 'expired'),
  check (
    (status = 'ready' and actual_bytes is not null and sha256 is not null and file_format is not null)
    or (status <> 'ready' and actual_bytes is null and sha256 is null and file_format is null)
  )
);

alter table public.upload_intents
  add column if not exists capacity_bytes bigint not null default 10000000,
  add column if not exists object_absent_at timestamptz;
alter table public.upload_intents
  drop constraint if exists upload_intents_capacity_bytes_check,
  add constraint upload_intents_capacity_bytes_check
    check (capacity_bytes = 10000000),
  drop constraint if exists upload_intents_object_absent_at_check,
  add constraint upload_intents_object_absent_at_check
    check (object_absent_at is null or status = 'expired');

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
  terminal_status text not null
    check (terminal_status in ('reserved', 'uploading', 'processing', 'ready',
                               'failed', 'expired', 'removed')),
  expires_at timestamptz,
  unique (owner_key, operation_id)
);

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

drop trigger if exists upload_intents_record_admission on public.upload_intents;
create trigger upload_intents_record_admission
  after insert on public.upload_intents
  for each row execute function public.record_upload_admission_receipt();

drop trigger if exists upload_intents_sync_admission_receipt on public.upload_intents;
create trigger upload_intents_sync_admission_receipt
  after update of status on public.upload_intents
  for each row when (old.status is distinct from new.status)
  execute function public.sync_upload_admission_receipt();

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
set search_path = pg_catalog, public, storage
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

create or replace function public.reserve_upload_capacity()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public, storage
as $$
declare
  v_user_bytes bigint;
  v_global_bytes bigint;
begin
  new.capacity_bytes := 10000000;
  perform public.acquire_quota_lock('upload:capacity:global');
  perform public.acquire_quota_lock('upload:capacity:user:' || new.owner_key::text);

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
               select 1 from public.documents document
               where document.owner_key = intent.owner_key
                 and document.id = intent.document_id
                 and document.source_bucket = intent.bucket_id
                 and document.source_key = intent.object_key
             )
         ), 0)
    into v_user_bytes
  from public.documents document
  where document.owner_key = new.owner_key
    and document.source_key is not null;

  if v_user_bytes + new.capacity_bytes > 40000000 then
    raise exception using errcode = 'P0001', message = 'user_storage_quota_reached';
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

create index if not exists upload_intents_owner_document_idx
  on public.upload_intents(owner_key, document_id, created_at desc);
create unique index if not exists upload_intents_one_live_document_idx
  on public.upload_intents(owner_key, document_id)
  where status in ('reserved', 'uploading', 'processing');

alter table public.upload_intents enable row level security;

drop policy if exists upload_intents_service_access on public.upload_intents;
revoke all on table public.upload_intents from public, anon, authenticated, service_role;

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
  v_extension text;
  v_existing public.upload_intents%rowtype;
  v_receipt public.upload_admission_receipts%rowtype;
  v_request_fingerprint text;
  v_intent_id uuid;
  v_object_key text;
  v_expires_at timestamptz;
begin
  if v_owner_key is null then
    raise exception using errcode = '42501', message = 'authenticated_user_required';
  end if;
  if not public.current_user_has_active_consent() then
    raise exception using errcode = '42501', message = 'verified_consent_required';
  end if;
  if p_operation_id is null or p_course_id is null or p_document_id is null then
    raise exception using errcode = '22023', message = 'invalid_upload_request';
  end if;
  if p_reserved_bytes is null or p_reserved_bytes < 1 or p_reserved_bytes > 10000000 then
    raise exception using errcode = '22023', message = 'upload_size_limit_exceeded';
  end if;
  if p_filename is null or char_length(p_filename) not between 1 and 255
     or p_filename ~ '[[:cntrl:]\/\\]'
     or (v_media_type = 'application/pdf' and lower(p_filename) not like '%.pdf')
     or (v_media_type = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
         and lower(p_filename) not like '%.docx')
     or v_media_type not in (
       'application/pdf',
       'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
     ) then
    raise exception using errcode = '22023', message = 'invalid_upload_metadata';
  end if;
  v_extension := case v_media_type
    when 'application/pdf' then '.pdf'
    else '.docx'
  end;
  v_request_fingerprint := md5(jsonb_build_array(
    p_course_id, p_document_id, p_filename, v_media_type, p_reserved_bytes
  )::text);

  select * into v_existing
  from public.upload_intents intent
  where intent.owner_key = v_owner_key and intent.operation_id = p_operation_id
  for update;
  if found then
    if v_existing.course_id <> p_course_id
       or v_existing.document_id <> p_document_id
       or v_existing.original_filename <> p_filename
       or v_existing.media_type <> v_media_type
       or v_existing.reserved_bytes <> p_reserved_bytes then
      raise exception using errcode = '23505', message = 'idempotency_conflict';
    end if;
    if v_existing.status = 'expired' or v_existing.expires_at <= now() then
      select * into v_receipt
      from public.upload_admission_receipts receipt
      where receipt.owner_key = v_owner_key
        and receipt.operation_id = p_operation_id
        and receipt.intent_id = v_existing.id
      for update;
      if found and v_receipt.terminal_status in ('ready', 'failed')
         and v_receipt.bucket_id is not null and v_receipt.object_key is not null then
        return query select v_receipt.intent_id, v_receipt.bucket_id,
          v_receipt.object_key, v_receipt.terminal_status, v_receipt.expires_at;
        return;
      end if;
      raise exception using errcode = 'P0001', message = 'upload_intent_expired';
    end if;
    return query select v_existing.id, v_existing.bucket_id, v_existing.object_key,
      v_existing.status, v_existing.expires_at;
    return;
  end if;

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
    if v_receipt.terminal_status in ('ready', 'failed')
       and v_receipt.bucket_id is not null and v_receipt.object_key is not null then
      return query select v_receipt.intent_id, v_receipt.bucket_id,
        v_receipt.object_key, v_receipt.terminal_status, v_receipt.expires_at;
      return;
    end if;
    raise exception using errcode = 'P0001', message = 'upload_intent_expired';
  end if;

  perform 1
  from public.documents document
  join public.courses course
    on course.owner_key = document.owner_key and course.id = document.course_id
  where document.owner_key = v_owner_key
    and document.id = p_document_id
    and document.course_id = p_course_id
    and document.deleted_at is null
    and document.source_key is null
    and document.ingestion_status in ('pending', 'failed')
    and course.deleted_at is null
  for update of document;
  if not found then
    raise exception using errcode = 'P0002', message = 'document_not_available';
  end if;

  update public.upload_intents intent
  set status = 'expired',
      object_absent_at = clock_timestamp(),
      updated_at = clock_timestamp()
  where intent.owner_key = v_owner_key
    and intent.document_id = p_document_id
    and intent.status in ('reserved', 'uploading')
    and intent.expires_at <= now()
    and not exists (
      select 1 from storage.objects object
      where object.bucket_id = intent.bucket_id and object.name = intent.object_key
    );

  if exists (
    select 1 from public.upload_intents intent
    where intent.owner_key = v_owner_key
      and intent.document_id = p_document_id
      and intent.status in ('reserved', 'uploading', 'processing')
  ) then
    raise exception using errcode = '23505', message = 'document_upload_in_progress';
  end if;

  v_intent_id := gen_random_uuid();
  v_object_key := v_owner_key::text || '/' || p_course_id::text || '/' ||
    p_document_id::text || '/' || v_intent_id::text || v_extension;
  v_expires_at := now() + interval '30 minutes';

  insert into public.upload_intents (
    id, operation_id, owner_key, course_id, document_id, bucket_id, object_key,
    original_filename, media_type, reserved_bytes, expires_at
  ) values (
    v_intent_id, p_operation_id, v_owner_key, p_course_id, p_document_id,
    'smartcampus-documents', v_object_key, p_filename, v_media_type,
    p_reserved_bytes, v_expires_at
  );
  update public.documents
  set ingestion_status = 'uploading'
  where owner_key = v_owner_key and id = p_document_id;
  return query select v_intent_id, 'smartcampus-documents', v_object_key, 'reserved', v_expires_at;
end;
$$;

create or replace function public.can_write_document_upload(p_bucket_id text, p_object_key text)
returns boolean
language sql
stable
security definer
set search_path = pg_catalog, public
as $$
  select exists (
    select 1
    from public.upload_intents intent
    join public.documents document
      on document.owner_key = intent.owner_key and document.id = intent.document_id
    where intent.owner_key = auth.uid()
      and intent.bucket_id = p_bucket_id
      and intent.object_key = p_object_key
      and intent.status in ('reserved', 'uploading')
      and (intent.status = 'ready' or intent.expires_at > now())
      and document.deleted_at is null
      and (select public.current_user_has_active_consent())
  );
$$;

create or replace function public.can_read_document_upload(p_bucket_id text, p_object_key text)
returns boolean
language sql
stable
security definer
set search_path = pg_catalog, public
as $$
  select exists (
    select 1
    from public.upload_intents intent
    join public.documents document
      on document.owner_key = intent.owner_key and document.id = intent.document_id
    where intent.owner_key = auth.uid()
      and intent.bucket_id = p_bucket_id
      and intent.object_key = p_object_key
      and intent.status in ('reserved', 'uploading', 'processing', 'ready')
      and (intent.status = 'ready' or intent.expires_at > now())
      and document.deleted_at is null
      and (select public.current_user_has_active_consent())
  );
$$;

create or replace function public.claim_document_upload(
  p_intent_id uuid,
  p_owner_key uuid,
  p_lease_token uuid,
  p_lease_seconds integer default 120
)
returns public.upload_intents
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_intent public.upload_intents%rowtype;
begin
  if p_lease_token is null or p_lease_seconds not between 1 and 600 then
    raise exception using errcode = '22023', message = 'invalid_processing_lease';
  end if;
  select * into v_intent
  from public.upload_intents intent
  where intent.id = p_intent_id and intent.owner_key = p_owner_key
  for update;
  if not found then
    raise exception using errcode = 'P0002', message = 'upload_intent_not_found';
  end if;
  if v_intent.status = 'ready' then
    return v_intent;
  end if;
  if v_intent.status = 'expired'
     or (v_intent.status <> 'processing' and v_intent.expires_at <= now()) then
    raise exception using errcode = 'P0001', message = 'upload_intent_expired';
  end if;
  if v_intent.status = 'processing' and v_intent.lease_expires_at > now() then
    raise exception using errcode = '55P03', message = 'upload_processing_in_progress';
  end if;
  if v_intent.status not in ('reserved', 'uploading', 'processing') then
    raise exception using errcode = 'P0001', message = 'upload_not_retryable';
  end if;

  update public.upload_intents
  set status = 'processing',
      lease_token = p_lease_token,
      lease_expires_at = now() + make_interval(secs => p_lease_seconds),
      expires_at = greatest(expires_at, now() + interval '30 minutes'),
      updated_at = clock_timestamp()
  where id = p_intent_id
  returning * into v_intent;
  update public.documents
  set ingestion_status = 'processing'
  where owner_key = v_intent.owner_key and id = v_intent.document_id;
  return v_intent;
end;
$$;

drop function if exists public.complete_document_upload(uuid, uuid, bigint, text, text, integer, jsonb);
create function public.complete_document_upload(
  p_intent_id uuid,
  p_lease_token uuid,
  p_actual_bytes bigint,
  p_sha256 text,
  p_file_format text,
  p_page_count integer,
  p_chunks jsonb
)
returns public.upload_intents
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_intent public.upload_intents%rowtype;
  v_chunk_count integer;
begin
  select * into v_intent
  from public.upload_intents intent
  where intent.id = p_intent_id
  for update;
  if not found then
    raise exception using errcode = 'P0002', message = 'upload_intent_not_found';
  end if;
  if v_intent.status = 'ready' then
    return v_intent;
  end if;
  if v_intent.status <> 'processing'
     or v_intent.lease_token is distinct from p_lease_token
     or v_intent.lease_expires_at <= now() then
    raise exception using errcode = '55P03', message = 'processing_lease_lost';
  end if;
  if p_actual_bytes is null or p_actual_bytes < 1
     or p_actual_bytes > v_intent.reserved_bytes
     or p_actual_bytes > 10000000 then
    raise exception using errcode = '22023', message = 'upload_size_reservation_mismatch';
  end if;
  if p_sha256 is null or p_sha256 !~ '^[0-9a-f]{64}$'
     or p_file_format is null or p_file_format not in ('pdf', 'docx')
     or (v_intent.media_type = 'application/pdf' and p_file_format <> 'pdf')
     or (v_intent.media_type <> 'application/pdf' and p_file_format <> 'docx') then
    raise exception using errcode = '22023', message = 'invalid_ingestion_metadata';
  end if;
  if (p_file_format = 'pdf' and p_page_count is null)
     or (p_file_format = 'docx' and p_page_count is not null) then
    raise exception using errcode = '22023', message = 'invalid_page_count';
  end if;
  if p_page_count is not null and p_page_count not between 1 and 500 then
    raise exception using errcode = '22023', message = 'invalid_page_count';
  end if;
  if p_chunks is null or jsonb_typeof(p_chunks) <> 'array'
     or jsonb_array_length(p_chunks) not between 1 and 500 then
    raise exception using errcode = '22023', message = 'invalid_ingestion_chunks';
  end if;
  select count(*) into v_chunk_count
  from jsonb_array_elements(p_chunks) chunk
  where jsonb_typeof(chunk) <> 'object'
     or nullif(chunk ->> 'locator', '') is null
     or char_length(chunk ->> 'locator') > 200
     or nullif(chunk ->> 'excerpt', '') is null
     or char_length(chunk ->> 'excerpt') > 1200;
  if v_chunk_count > 0 then
    raise exception using errcode = '22023', message = 'invalid_ingestion_chunks';
  end if;

  delete from public.document_chunks
  where owner_key = v_intent.owner_key and document_id = v_intent.document_id;
  insert into public.document_chunks(owner_key, document_id, chunk_index, locator, excerpt)
  select v_intent.owner_key, v_intent.document_id, chunk.ordinality::integer - 1,
         chunk.value ->> 'locator', chunk.value ->> 'excerpt'
  from jsonb_array_elements(p_chunks) with ordinality as chunk(value, ordinality);

  update public.documents
  set source_bucket = v_intent.bucket_id,
      source_key = v_intent.object_key,
      source_bytes = p_actual_bytes,
      source_sha256 = p_sha256,
      source_format = p_file_format,
      page_count = p_page_count,
      ingestion_status = 'ready'
  where owner_key = v_intent.owner_key
    and id = v_intent.document_id
    and deleted_at is null;
  if not found then
    raise exception using errcode = 'P0002', message = 'document_not_found';
  end if;

  update public.upload_intents
  set actual_bytes = p_actual_bytes,
      sha256 = p_sha256,
      file_format = p_file_format,
      page_count = p_page_count,
      status = 'ready',
      lease_token = null,
      lease_expires_at = null,
      error_code = null,
      updated_at = clock_timestamp()
  where id = p_intent_id
  returning * into v_intent;
  return v_intent;
end;
$$;

create or replace function public.fail_document_upload(
  p_intent_id uuid,
  p_lease_token uuid,
  p_error_code text
)
returns void
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_owner_key uuid;
  v_document_id uuid;
begin
  update public.upload_intents
  set status = 'failed',
      error_code = case when p_error_code ~ '^[a-z0-9_]{1,80}$' then p_error_code
                        else 'document_processing_failed' end,
      lease_token = null,
      lease_expires_at = null,
      updated_at = clock_timestamp()
  where id = p_intent_id
    and status = 'processing'
    and lease_token = p_lease_token
    and lease_expires_at > now()
  returning owner_key, document_id into v_owner_key, v_document_id;
  if not found then
    raise exception using errcode = '55P03', message = 'processing_lease_lost';
  end if;
  update public.documents
  set ingestion_status = 'failed'
  where owner_key = v_owner_key and id = v_document_id and deleted_at is null;
end;
$$;

create or replace function public.release_expired_document_upload(p_intent_id uuid)
returns boolean
language plpgsql
security definer
set search_path = pg_catalog, public, storage
as $$
declare
  v_intent public.upload_intents%rowtype;
  v_document_status text;
begin
  select * into v_intent
  from public.upload_intents intent
  where intent.id = p_intent_id
  for update;
  if not found then
    raise exception using errcode = 'P0002', message = 'upload_intent_not_found';
  end if;
  if v_intent.status = 'expired' and v_intent.object_absent_at is not null then
    return false;
  end if;
  if v_intent.status not in ('reserved', 'uploading', 'failed', 'expired')
     or v_intent.expires_at > now() then
    return false;
  end if;
  if exists (
    select 1 from storage.objects object
    where object.bucket_id = v_intent.bucket_id and object.name = v_intent.object_key
  ) then
    return false;
  end if;
  v_document_status := v_intent.status;
  update public.upload_intents
  set status = 'expired',
      object_absent_at = coalesce(object_absent_at, clock_timestamp()),
      updated_at = clock_timestamp()
  where id = p_intent_id
  returning * into v_intent;
  if v_document_status = 'expired' then
    return true;
  end if;
  update public.documents
  set ingestion_status = case when v_document_status = 'failed' then 'failed' else 'pending' end
  where owner_key = v_intent.owner_key
    and id = v_intent.document_id
    and deleted_at is null
    and source_key is null
    and ingestion_status = case
      when v_document_status = 'failed' then 'failed'
      else 'uploading'
    end;
  return true;
end;
$$;

revoke all on function public.acquire_quota_lock(text)
  from public, anon, authenticated, service_role;
revoke all on function public.reserve_upload_capacity()
  from public, anon, authenticated, service_role;
revoke all on function public.create_document_upload_intent(uuid, uuid, uuid, text, text, bigint)
  from public, anon, authenticated, service_role;
revoke all on function public.can_write_document_upload(text, text)
  from public, anon, authenticated, service_role;
revoke all on function public.can_read_document_upload(text, text)
  from public, anon, authenticated, service_role;
revoke all on function public.claim_document_upload(uuid, uuid, uuid, integer)
  from public, anon, authenticated, service_role;
revoke all on function public.complete_document_upload(uuid, uuid, bigint, text, text, integer, jsonb)
  from public, anon, authenticated, service_role;
revoke all on function public.fail_document_upload(uuid, uuid, text)
  from public, anon, authenticated, service_role;
revoke all on function public.release_expired_document_upload(uuid)
  from public, anon, authenticated, service_role;

grant execute on function public.create_document_upload_intent(uuid, uuid, uuid, text, text, bigint)
  to authenticated;
grant execute on function public.can_write_document_upload(text, text)
  to authenticated;
grant execute on function public.can_read_document_upload(text, text)
  to authenticated;
grant execute on function public.claim_document_upload(uuid, uuid, uuid, integer)
  to service_role;
grant execute on function public.complete_document_upload(uuid, uuid, bigint, text, text, integer, jsonb)
  to service_role;
grant execute on function public.fail_document_upload(uuid, uuid, text)
  to service_role;
grant execute on function public.release_expired_document_upload(uuid)
  to service_role;

revoke all on table public.documents from service_role;
grant update (
  source_bucket, source_key, source_bytes, source_sha256, source_format, page_count, ingestion_status
) on public.documents to service_role;

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
  'smartcampus-documents',
  'smartcampus-documents',
  false,
  10000000,
  array[
    'application/pdf',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
  ]::text[]
)
on conflict (id) do update
set name = excluded.name,
    public = false,
    file_size_limit = 10000000,
    allowed_mime_types = excluded.allowed_mime_types;

drop policy if exists smartcampus_document_upload_insert on storage.objects;
drop policy if exists smartcampus_document_upload_insert_guard on storage.objects;
create policy smartcampus_document_upload_insert on storage.objects
  for insert to authenticated
  with check (
    bucket_id = 'smartcampus-documents'
    and public.can_write_document_upload(bucket_id, name)
  );
create policy smartcampus_document_upload_insert_guard on storage.objects
  as restrictive for insert to public
  with check (
    bucket_id <> 'smartcampus-documents'
    or public.can_write_document_upload(bucket_id, name)
  );

drop policy if exists smartcampus_document_upload_update on storage.objects;
drop policy if exists smartcampus_document_upload_update_guard on storage.objects;
create policy smartcampus_document_upload_update on storage.objects
  for update to authenticated
  using (
    bucket_id = 'smartcampus-documents'
    and public.can_write_document_upload(bucket_id, name)
  )
  with check (
    bucket_id = 'smartcampus-documents'
    and public.can_write_document_upload(bucket_id, name)
  );
create policy smartcampus_document_upload_update_guard on storage.objects
  as restrictive for update to public
  using (
    bucket_id <> 'smartcampus-documents'
    or public.can_write_document_upload(bucket_id, name)
  )
  with check (
    bucket_id <> 'smartcampus-documents'
    or public.can_write_document_upload(bucket_id, name)
  );

drop policy if exists smartcampus_document_upload_read on storage.objects;
drop policy if exists smartcampus_document_upload_read_guard on storage.objects;
create policy smartcampus_document_upload_read on storage.objects
  for select to authenticated
  using (
    bucket_id = 'smartcampus-documents'
    and public.can_read_document_upload(bucket_id, name)
  );
create policy smartcampus_document_upload_read_guard on storage.objects
  as restrictive for select to public
  using (
    bucket_id <> 'smartcampus-documents'
    or public.can_read_document_upload(bucket_id, name)
  );

drop policy if exists smartcampus_document_upload_delete_guard on storage.objects;
create policy smartcampus_document_upload_delete_guard on storage.objects
  as restrictive for delete to public
  using (bucket_id <> 'smartcampus-documents');

commit;
