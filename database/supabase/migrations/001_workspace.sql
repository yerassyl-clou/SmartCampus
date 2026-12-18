begin;

create table if not exists public.auth_profiles (
  owner_key uuid primary key references auth.users(id) on delete cascade,
  display_name text not null default 'Student',
  account_status text not null default 'active'
    check (account_status in ('active', 'deleting')),
  account_class text not null default 'registered'
    check (account_class in ('registered', 'staff', 'automated')),
  is_admin boolean not null default false,
  verified_consent boolean not null default false,
  consent_version text,
  consent_accepted_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  check (
    (verified_consent and consent_version is not null and consent_accepted_at is not null)
    or (not verified_consent and consent_version is null and consent_accepted_at is null)
  )
);

create table if not exists public.consent_policy (
  policy_key smallint primary key default 1 check (policy_key = 1),
  current_version text not null,
  updated_at timestamptz not null default now()
);

insert into public.consent_policy (policy_key, current_version)
values (1, 'privacy-v2')
on conflict (policy_key) do nothing;

create table if not exists public.courses (
  id uuid primary key default gen_random_uuid(),
  owner_key uuid not null references public.auth_profiles(owner_key) on delete cascade,
  title text not null check (char_length(btrim(title)) between 1 and 80),
  deleted_at timestamptz,
  created_at timestamptz not null default now(),
  unique (owner_key, id)
);

create table if not exists public.documents (
  id uuid primary key default gen_random_uuid(),
  owner_key uuid not null references public.auth_profiles(owner_key) on delete cascade,
  course_id uuid not null,
  title text not null check (char_length(btrim(title)) between 1 and 200),
  deleted_at timestamptz,
  created_at timestamptz not null default now(),
  unique (owner_key, id),
  unique (owner_key, course_id, id),
  foreign key (owner_key, course_id)
    references public.courses(owner_key, id) on delete cascade
);

create table if not exists public.document_chunks (
  id uuid primary key default gen_random_uuid(),
  owner_key uuid not null references public.auth_profiles(owner_key) on delete cascade,
  document_id uuid not null,
  chunk_index integer not null check (chunk_index >= 0),
  locator text not null,
  excerpt text not null,
  deleted_at timestamptz,
  unique (document_id, chunk_index),
  foreign key (owner_key, document_id)
    references public.documents(owner_key, id) on delete cascade
);

create table if not exists public.deadlines (
  id uuid primary key default gen_random_uuid(),
  owner_key uuid not null references public.auth_profiles(owner_key) on delete cascade,
  course_id uuid not null,
  title text not null check (char_length(btrim(title)) between 1 and 200),
  due_on date,
  status text not null default 'open' check (status in ('open', 'completed')),
  completed_at timestamptz,
  origin text not null default 'manual' check (origin in ('manual', 'extracted')),
  source_document_id uuid,
  source_locator text,
  deleted_at timestamptz,
  created_at timestamptz not null default now(),
  foreign key (owner_key, course_id)
    references public.courses(owner_key, id) on delete cascade,
  foreign key (owner_key, course_id, source_document_id)
    references public.documents(owner_key, course_id, id) on delete cascade,
  check (
    (origin = 'manual' and source_document_id is null and source_locator is null)
    or (origin = 'extracted' and source_document_id is not null and source_locator is not null)
  ),
  check ((status = 'completed') = (completed_at is not null))
);

create table if not exists public.threads (
  id uuid primary key default gen_random_uuid(),
  owner_key uuid not null references public.auth_profiles(owner_key) on delete cascade,
  course_id uuid,
  title text not null check (char_length(btrim(title)) between 1 and 200),
  deleted_at timestamptz,
  created_at timestamptz not null default now(),
  unique (owner_key, id),
  foreign key (owner_key, course_id)
    references public.courses(owner_key, id) on delete cascade
);

create table if not exists public.messages (
  id uuid primary key default gen_random_uuid(),
  owner_key uuid not null references public.auth_profiles(owner_key) on delete cascade,
  thread_id uuid not null,
  role text not null check (role in ('user', 'assistant', 'system')),
  content text not null check (char_length(content) <= 12000),
  deleted_at timestamptz,
  created_at timestamptz not null default now(),
  foreign key (owner_key, thread_id)
    references public.threads(owner_key, id) on delete cascade
);

create index if not exists courses_owner_active_idx
  on public.courses(owner_key, created_at, id) where deleted_at is null;
create index if not exists documents_owner_course_active_idx
  on public.documents(owner_key, course_id, created_at, id) where deleted_at is null;
create index if not exists chunks_owner_document_active_idx
  on public.document_chunks(owner_key, document_id, chunk_index) where deleted_at is null;
create index if not exists deadlines_owner_course_active_idx
  on public.deadlines(owner_key, course_id, due_on, id) where deleted_at is null;
create index if not exists threads_owner_course_active_idx
  on public.threads(owner_key, course_id, created_at, id) where deleted_at is null;
create index if not exists messages_owner_thread_active_idx
  on public.messages(owner_key, thread_id, created_at, id) where deleted_at is null;

create or replace function public.provision_auth_profile()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
begin
  insert into public.auth_profiles (owner_key, display_name)
  values (
    new.id,
    coalesce(nullif(btrim(new.raw_user_meta_data ->> 'name'), ''), 'Student')
  )
  on conflict (owner_key) do nothing;
  return new;
end;
$$;

drop trigger if exists smartcampus_provision_auth_profile on auth.users;
create trigger smartcampus_provision_auth_profile
  after insert on auth.users
  for each row execute function public.provision_auth_profile();

create or replace function public.current_user_has_active_consent()
returns boolean
language sql
stable
security definer
set search_path = pg_catalog, public
as $$
  select exists (
    select 1
    from public.auth_profiles profile
    join public.consent_policy policy on policy.policy_key = 1
    where profile.owner_key = auth.uid()
      and profile.account_status = 'active'
      and profile.verified_consent
      and profile.consent_version = policy.current_version
      and profile.consent_accepted_at is not null
  );
$$;

create or replace function public.accept_current_user_consent(p_version text)
returns void
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_owner_key uuid := auth.uid();
  v_version text := nullif(btrim(p_version), '');
  v_current_version text;
begin
  if v_owner_key is null then
    raise exception using errcode = '42501', message = 'authenticated_user_required';
  end if;
  if v_version is null or char_length(v_version) > 80 then
    raise exception using errcode = '22023', message = 'invalid_consent_version';
  end if;

  select policy.current_version into v_current_version
  from public.consent_policy policy
  where policy.policy_key = 1;
  if v_version is distinct from v_current_version then
    raise exception using errcode = '22023', message = 'consent_version_not_current';
  end if;

  update public.auth_profiles
  set verified_consent = true,
      consent_version = v_version,
      consent_accepted_at = clock_timestamp(),
      updated_at = clock_timestamp()
  where owner_key = v_owner_key and account_status = 'active';

  if not found then
    raise exception using errcode = '42501', message = 'active_profile_required';
  end if;
end;
$$;

create or replace function public.create_owned_course(p_title text)
returns uuid
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_owner_key uuid := auth.uid();
  v_course_id uuid;
  v_title text := nullif(btrim(p_title), '');
  v_course_count integer;
begin
  if v_owner_key is null then
    raise exception using errcode = '42501', message = 'authenticated_user_required';
  end if;
  if v_title is null or char_length(v_title) > 80 then
    raise exception using errcode = '22023', message = 'invalid_course_title';
  end if;

  perform 1
  from public.auth_profiles profile
  where profile.owner_key = v_owner_key
    and profile.account_status = 'active'
    and profile.verified_consent
  for update;
  if not found then
    raise exception using errcode = '42501', message = 'verified_consent_required';
  end if;
  if not public.current_user_has_active_consent() then
    raise exception using errcode = '42501', message = 'verified_consent_required';
  end if;

  select count(*) into v_course_count
  from public.courses course
  where course.owner_key = v_owner_key and course.deleted_at is null;
  if v_course_count >= 10 then
    raise exception using errcode = '23514',
      constraint = 'courses_owner_active_cap',
      message = 'course_cap_reached';
  end if;

  insert into public.courses (owner_key, title)
  values (v_owner_key, v_title)
  returning id into v_course_id;
  return v_course_id;
end;
$$;

create or replace function public.create_owned_document(p_course_id uuid, p_title text)
returns uuid
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_owner_key uuid := auth.uid();
  v_document_id uuid;
  v_title text := nullif(btrim(p_title), '');
  v_document_count integer;
begin
  if v_owner_key is null then
    raise exception using errcode = '42501', message = 'authenticated_user_required';
  end if;
  if v_title is null or char_length(v_title) > 200 then
    raise exception using errcode = '22023', message = 'invalid_document_title';
  end if;
  if not public.current_user_has_active_consent() then
    raise exception using errcode = '42501', message = 'verified_consent_required';
  end if;

  perform 1
  from public.courses course
  where course.id = p_course_id
    and course.owner_key = v_owner_key
    and course.deleted_at is null
  for update;
  if not found then
    raise exception using errcode = 'P0002', message = 'course_not_found';
  end if;
  if not public.current_user_has_active_consent() then
    raise exception using errcode = '42501', message = 'verified_consent_required';
  end if;

  select count(*) into v_document_count
  from public.documents document
  where document.owner_key = v_owner_key
    and document.course_id = p_course_id
    and document.deleted_at is null;
  if v_document_count >= 5 then
    raise exception using errcode = '23514',
      constraint = 'documents_course_active_cap',
      message = 'document_cap_reached';
  end if;

  insert into public.documents (owner_key, course_id, title)
  values (v_owner_key, p_course_id, v_title)
  returning id into v_document_id;
  return v_document_id;
end;
$$;

create or replace function public.delete_owned_document(p_document_id uuid)
returns void
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_owner_key uuid := auth.uid();
  v_course_id uuid;
  v_deleted_at timestamptz := clock_timestamp();
begin
  if v_owner_key is null or not public.current_user_has_active_consent() then
    raise exception using errcode = '42501', message = 'verified_consent_required';
  end if;

  select document.course_id into v_course_id
  from public.documents document
  where document.owner_key = v_owner_key
    and document.id = p_document_id
    and document.deleted_at is null;
  if not found then
    raise exception using errcode = 'P0002', message = 'document_not_found';
  end if;

  perform 1
  from public.courses course
  where course.owner_key = v_owner_key
    and course.id = v_course_id
    and course.deleted_at is null
  for update;
  if not found then
    raise exception using errcode = 'P0002', message = 'document_not_found';
  end if;

  perform 1
  from public.documents document
  where document.owner_key = v_owner_key
    and document.id = p_document_id
    and document.course_id = v_course_id
    and document.deleted_at is null
  for update;
  if not found then
    raise exception using errcode = 'P0002', message = 'document_not_found';
  end if;

  update public.deadlines
  set deleted_at = clock_timestamp()
  where owner_key = v_owner_key
    and source_document_id = p_document_id
    and deleted_at is null;
  if to_regclass('public.message_citations') is not null then
    execute $cleanup$
      update public.messages message
      set content = '[Source removed]'
      where message.owner_key = $1
        and message.deleted_at is null
        and exists (
          select 1
          from public.message_citations citation
          join public.document_chunks chunk
            on chunk.owner_key = citation.owner_key and chunk.id = citation.chunk_id
          where citation.owner_key = $1
            and citation.message_id = message.id
            and chunk.document_id = $2
        )
    $cleanup$ using v_owner_key, p_document_id;
    execute $cleanup$
      delete from public.message_citations citation
      where citation.owner_key = $1 and citation.document_id = $2
    $cleanup$ using v_owner_key, p_document_id;
  end if;
  update public.document_chunks
  set deleted_at = v_deleted_at
  where owner_key = v_owner_key and document_id = p_document_id and deleted_at is null;
  update public.documents
  set deleted_at = v_deleted_at
  where owner_key = v_owner_key and id = p_document_id and deleted_at is null;
  if not found then
    raise exception using errcode = 'P0002', message = 'document_not_found';
  end if;
end;
$$;

create or replace function public.delete_owned_course(p_course_id uuid)
returns void
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_owner_key uuid := auth.uid();
  v_deleted_at timestamptz := clock_timestamp();
begin
  if v_owner_key is null or not public.current_user_has_active_consent() then
    raise exception using errcode = '42501', message = 'verified_consent_required';
  end if;

  perform 1
  from public.courses course
  where course.owner_key = v_owner_key
    and course.id = p_course_id
    and course.deleted_at is null
  for update;
  if not found then
    raise exception using errcode = 'P0002', message = 'course_not_found';
  end if;

  if to_regclass('public.message_citations') is not null then
    execute $cleanup$
      update public.messages message
      set content = '[Source removed]'
      where message.owner_key = $1
        and message.deleted_at is null
        and exists (
          select 1
          from public.message_citations citation
          join public.documents document
            on document.owner_key = citation.owner_key
           and document.id = citation.document_id
          where citation.owner_key = $1
            and citation.message_id = message.id
            and document.course_id = $2
        )
    $cleanup$ using v_owner_key, p_course_id;
    execute $cleanup$
      delete from public.message_citations citation
      using public.documents document
      where citation.owner_key = $1
        and document.owner_key = citation.owner_key
        and document.id = citation.document_id
        and document.course_id = $2
    $cleanup$ using v_owner_key, p_course_id;
  end if;

  update public.messages message
  set deleted_at = v_deleted_at
  from public.threads thread
  where thread.owner_key = v_owner_key
    and thread.course_id = p_course_id
    and message.owner_key = v_owner_key
    and message.thread_id = thread.id
    and message.deleted_at is null;
  update public.threads
  set deleted_at = v_deleted_at
  where owner_key = v_owner_key and course_id = p_course_id and deleted_at is null;
  update public.deadlines
  set deleted_at = v_deleted_at
  where owner_key = v_owner_key and course_id = p_course_id and deleted_at is null;
  update public.document_chunks chunk
  set deleted_at = v_deleted_at
  from public.documents document
  where document.owner_key = v_owner_key
    and document.course_id = p_course_id
    and chunk.owner_key = v_owner_key
    and chunk.document_id = document.id
    and chunk.deleted_at is null;
  update public.documents
  set deleted_at = v_deleted_at
  where owner_key = v_owner_key and course_id = p_course_id and deleted_at is null;
  update public.courses
  set deleted_at = v_deleted_at
  where owner_key = v_owner_key and id = p_course_id;
end;
$$;

create or replace function public.delete_owned_deadline(p_deadline_id uuid)
returns void
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_owner_key uuid := auth.uid();
begin
  if v_owner_key is null or not public.current_user_has_active_consent() then
    raise exception using errcode = '42501', message = 'verified_consent_required';
  end if;

  update public.deadlines
  set deleted_at = clock_timestamp()
  where owner_key = v_owner_key and id = p_deadline_id and deleted_at is null;
  if not found then
    raise exception using errcode = 'P0002', message = 'deadline_not_found';
  end if;
end;
$$;

create or replace function public.enforce_active_lifecycle_parent()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_course_id uuid;
  v_locked_course_id uuid;
begin
  if tg_table_name = 'document_chunks' then
    if tg_op = 'UPDATE' then
      if new.owner_key is distinct from old.owner_key
         or new.document_id is distinct from old.document_id then
        raise exception using errcode = '23503', message = 'lifecycle_parent_change_not_supported';
      end if;

      select document.course_id into v_course_id
      from public.documents document
      where document.owner_key = new.owner_key
        and document.id = new.document_id
        and document.deleted_at is null;
      if not found then
        raise exception using errcode = '23503', message = 'active_source_document_required';
      end if;
      perform 1
      from public.courses course
      where course.owner_key = new.owner_key
        and course.id = v_course_id
        and course.deleted_at is null;
      if not found then
        raise exception using errcode = '23503', message = 'active_course_required';
      end if;
      return new;
    end if;

    select document.course_id into v_course_id
    from public.documents document
    where document.owner_key = new.owner_key
      and document.id = new.document_id;
    if not found then
      raise exception using errcode = '23503', message = 'active_source_document_required';
    end if;
    perform 1
    from public.courses course
    where course.owner_key = new.owner_key
      and course.id = v_course_id
      and course.deleted_at is null
    for update;
    if not found then
      raise exception using errcode = '23503', message = 'active_course_required';
    end if;
    perform 1
    from public.documents document
    where document.owner_key = new.owner_key
      and document.course_id = v_course_id
      and document.id = new.document_id
      and document.deleted_at is null
    for update;
    if not found then
      raise exception using errcode = '23503', message = 'active_source_document_required';
    end if;
  elsif tg_table_name = 'deadlines' then
    if tg_op = 'UPDATE' then
      if new.owner_key is distinct from old.owner_key
         or new.course_id is distinct from old.course_id
         or new.source_document_id is distinct from old.source_document_id then
        raise exception using errcode = '23503', message = 'lifecycle_parent_change_not_supported';
      end if;

      perform 1
      from public.courses course
      where course.owner_key = new.owner_key
        and course.id = new.course_id
        and course.deleted_at is null;
      if not found then
        raise exception using errcode = '23503', message = 'active_course_required';
      end if;
      if new.source_document_id is not null then
        perform 1
        from public.documents document
        where document.owner_key = new.owner_key
          and document.course_id = new.course_id
          and document.id = new.source_document_id
          and document.deleted_at is null;
        if not found then
          raise exception using errcode = '23503', message = 'active_source_document_required';
        end if;
      end if;
      return new;
    end if;

    perform 1
    from public.courses course
    where course.owner_key = new.owner_key
      and course.id = new.course_id
      and course.deleted_at is null
    for update;
    if not found then
      raise exception using errcode = '23503', message = 'active_course_required';
    end if;
    if new.source_document_id is not null then
      perform 1
      from public.documents document
      where document.owner_key = new.owner_key
        and document.course_id = new.course_id
        and document.id = new.source_document_id
        and document.deleted_at is null
      for update;
      if not found then
        raise exception using errcode = '23503', message = 'active_source_document_required';
      end if;
    end if;
  elsif tg_table_name = 'threads' then
    if tg_op = 'UPDATE' then
      if new.owner_key is distinct from old.owner_key
         or new.course_id is distinct from old.course_id then
        raise exception using errcode = '23503', message = 'lifecycle_parent_change_not_supported';
      end if;
      if new.course_id is not null then
        perform 1
        from public.courses course
        where course.owner_key = new.owner_key
          and course.id = new.course_id
          and course.deleted_at is null;
        if not found then
          raise exception using errcode = '23503', message = 'active_course_required';
        end if;
      end if;
      return new;
    end if;

    if new.course_id is not null then
      perform 1
      from public.courses course
      where course.owner_key = new.owner_key
        and course.id = new.course_id
        and course.deleted_at is null
      for update;
      if not found then
        raise exception using errcode = '23503', message = 'active_course_required';
      end if;
    end if;
  elsif tg_table_name = 'messages' then
    if tg_op = 'UPDATE' then
      if new.owner_key is distinct from old.owner_key
         or new.thread_id is distinct from old.thread_id then
        raise exception using errcode = '23503', message = 'lifecycle_parent_change_not_supported';
      end if;
      select thread.course_id into v_course_id
      from public.threads thread
      where thread.owner_key = new.owner_key
        and thread.id = new.thread_id
        and thread.deleted_at is null;
      if not found then
        raise exception using errcode = '23503', message = 'active_thread_required';
      end if;
      if v_course_id is not null then
        perform 1
        from public.courses course
        where course.owner_key = new.owner_key
          and course.id = v_course_id
          and course.deleted_at is null;
        if not found then
          raise exception using errcode = '23503', message = 'active_course_required';
        end if;
      end if;
      return new;
    end if;

    select thread.course_id into v_course_id
    from public.threads thread
    where thread.owner_key = new.owner_key
      and thread.id = new.thread_id;
    if not found then
      raise exception using errcode = '23503', message = 'active_thread_required';
    end if;
    if v_course_id is not null then
      perform 1
      from public.courses course
      where course.owner_key = new.owner_key
        and course.id = v_course_id
        and course.deleted_at is null
      for update;
      if not found then
        raise exception using errcode = '23503', message = 'active_course_required';
      end if;
    end if;

    select thread.course_id into v_locked_course_id
    from public.threads thread
    where thread.owner_key = new.owner_key
      and thread.id = new.thread_id
      and thread.deleted_at is null
    for update;
    if not found or v_locked_course_id is distinct from v_course_id then
      raise exception using errcode = '23503', message = 'active_thread_required';
    end if;
  end if;
  return new;
end;
$$;

drop trigger if exists deadlines_active_parent on public.deadlines;
create trigger deadlines_active_parent
  before insert or update on public.deadlines
  for each row execute function public.enforce_active_lifecycle_parent();

drop trigger if exists document_chunks_active_parent on public.document_chunks;
create trigger document_chunks_active_parent
  before insert or update on public.document_chunks
  for each row execute function public.enforce_active_lifecycle_parent();

drop trigger if exists threads_active_parent on public.threads;
create trigger threads_active_parent
  before insert or update on public.threads
  for each row execute function public.enforce_active_lifecycle_parent();

drop trigger if exists messages_active_parent on public.messages;
create trigger messages_active_parent
  before insert or update on public.messages
  for each row execute function public.enforce_active_lifecycle_parent();

revoke all on function public.provision_auth_profile() from public, anon, authenticated, service_role;
revoke all on function public.current_user_has_active_consent() from public, anon, authenticated;
revoke all on function public.enforce_active_lifecycle_parent() from public, anon, authenticated, service_role;
revoke all on function public.accept_current_user_consent(text) from public, anon, authenticated, service_role;
revoke all on function public.create_owned_course(text) from public, anon, authenticated, service_role;
revoke all on function public.create_owned_document(uuid, text) from public, anon, authenticated, service_role;
revoke all on function public.delete_owned_document(uuid) from public, anon, authenticated, service_role;
revoke all on function public.delete_owned_course(uuid) from public, anon, authenticated, service_role;
revoke all on function public.delete_owned_deadline(uuid) from public, anon, authenticated, service_role;

alter table public.auth_profiles enable row level security;
alter table public.courses enable row level security;
alter table public.documents enable row level security;
alter table public.document_chunks enable row level security;
alter table public.deadlines enable row level security;
alter table public.threads enable row level security;
alter table public.messages enable row level security;

drop policy if exists auth_profile_owner_read on public.auth_profiles;
create policy auth_profile_owner_read on public.auth_profiles
  for select to authenticated
  using (owner_key = (select auth.uid()));

drop policy if exists courses_owner_access on public.courses;
create policy courses_owner_access on public.courses
  for all to authenticated
  using (
    owner_key = (select auth.uid())
    and deleted_at is null
    and (select public.current_user_has_active_consent())
  )
  with check (
    owner_key = (select auth.uid())
    and deleted_at is null
    and (select public.current_user_has_active_consent())
  );

drop policy if exists documents_owner_access on public.documents;
create policy documents_owner_access on public.documents
  for all to authenticated
  using (
    owner_key = (select auth.uid())
    and deleted_at is null
    and (select public.current_user_has_active_consent())
  )
  with check (
    owner_key = (select auth.uid())
    and deleted_at is null
    and (select public.current_user_has_active_consent())
  );

drop policy if exists document_chunks_owner_access on public.document_chunks;
create policy document_chunks_owner_access on public.document_chunks
  for select to authenticated
  using (
    owner_key = (select auth.uid())
    and deleted_at is null
    and (select public.current_user_has_active_consent())
  );

drop policy if exists deadlines_owner_access on public.deadlines;
create policy deadlines_owner_access on public.deadlines
  for all to authenticated
  using (
    owner_key = (select auth.uid())
    and deleted_at is null
    and (select public.current_user_has_active_consent())
  )
  with check (
    owner_key = (select auth.uid())
    and deleted_at is null
    and (select public.current_user_has_active_consent())
  );

drop policy if exists threads_owner_access on public.threads;
create policy threads_owner_access on public.threads
  for all to authenticated
  using (
    owner_key = (select auth.uid())
    and deleted_at is null
    and (select public.current_user_has_active_consent())
  )
  with check (
    owner_key = (select auth.uid())
    and deleted_at is null
    and (select public.current_user_has_active_consent())
  );

drop policy if exists messages_owner_read on public.messages;
create policy messages_owner_read on public.messages
  for select to authenticated
  using (
    owner_key = (select auth.uid())
    and deleted_at is null
    and (select public.current_user_has_active_consent())
  );

commit;
