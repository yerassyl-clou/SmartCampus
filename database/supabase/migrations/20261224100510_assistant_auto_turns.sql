begin;
set local lock_timeout = '3s';

-- First-party orchestration receipts only, NOT another provider/usage ledger.
-- The gate is disabled unless the application explicitly mounts Auto v1.
create table smartcampus_private.auto_chat_turns (
    id uuid primary key default gen_random_uuid(),
    owner_key uuid not null references public.auth_profiles(owner_key) on delete cascade,
    thread_id uuid not null,
    request_key uuid not null,
    fingerprint text not null check (fingerprint ~ '^[a-f0-9]{64}$'),
    child_key uuid not null default gen_random_uuid(),
    child_fingerprint text check (child_fingerprint ~ '^[a-f0-9]{64}$'),
    document_id uuid,
    source_fingerprint text check (source_fingerprint ~ '^[a-f0-9]{64}$'),
    question text check (char_length(question) between 1 and 600),
    locale text not null check (locale in ('en','ru','kk')),
    state text not null check (state in ('generating','completed','needs_input','rejected','uncertain')),
    route text not null check (route in ('local','external','none')),
    error_code text check (error_code ~ '^[a-z][a-z0-9_]{0,63}$'),
    next_action text check (next_action in ('check_status','choose_source','wait_source',
        'upload_original','grant_consent','local_only','new_question')),
    budget text not null check (budget in ('local_zero','external_metered','unknown','none')),
    user_message_id uuid references public.messages(id) on delete set null,
    assistant_message_id uuid references public.messages(id) on delete set null,
    created_at timestamptz not null default clock_timestamp(),
    -- Exceeds the reviewed request and hosted function bounds; no send is
    -- reclaimed or replayed, even after this owner-lane admission fence ends.
    check_until timestamptz not null default clock_timestamp() + interval '3 minutes',
    unique (owner_key, request_key),
    unique (owner_key, child_key),
    foreign key (owner_key, thread_id) references public.threads(owner_key,id) on delete cascade,
    foreign key (owner_key, document_id) references public.documents(owner_key,id)
      on delete set null (document_id),
    check ((child_fingerprint is null) = (source_fingerprint is null)),
    check (route <> 'external' or child_fingerprint is not null),
    -- A known failed child may bind the existing local writer atomically.
    -- Keep the original key and both fingerprints for durable audit/replay.
    check (route = 'external' or child_fingerprint is null or
           (route = 'local' and state = 'completed')),

    check (request_key <> child_key)
);
create index auto_chat_turn_owner_recent_idx on smartcampus_private.auto_chat_turns
    (owner_key,thread_id,created_at desc,id);
create index auto_chat_turn_owner_live_idx on smartcampus_private.auto_chat_turns
    (owner_key,check_until) where state='generating';

alter table smartcampus_private.auto_chat_turns enable row level security;
revoke all on smartcampus_private.auto_chat_turns from public, anon, authenticated, service_role;
-- Fresh local test installations create the non-login API role after migrating.
create function smartcampus_private.configure_auto_chat_turn_grants() returns void
language plpgsql security invoker set search_path='' as $grant$
begin
    if pg_catalog.to_regrole('smartcampus_workspace_api') is null then
        return;
    end if;
    grant select, insert, update(state, route, error_code, next_action, budget,
        question, user_message_id, assistant_message_id)
      on smartcampus_private.auto_chat_turns to smartcampus_workspace_api;
    if not exists (select 1 from pg_catalog.pg_policies
        where schemaname='smartcampus_private' and tablename='auto_chat_turns'
          and policyname='auto_chat_turn_owner') then
        create policy auto_chat_turn_owner on smartcampus_private.auto_chat_turns
          for all to smartcampus_workspace_api
          using (owner_key=auth.uid() and public.current_user_has_active_consent())
          with check (owner_key=auth.uid() and public.current_user_has_active_consent());
    end if;
end
$grant$;
revoke all on function smartcampus_private.configure_auto_chat_turn_grants()
    from public, anon, authenticated, service_role;
select smartcampus_private.configure_auto_chat_turn_grants();
commit;
