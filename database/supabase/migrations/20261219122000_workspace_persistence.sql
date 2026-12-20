begin;
alter table public.auth_profiles add column if not exists declined_version text;
-- Store only opaque resource references and status flags, never workspace content.
create table if not exists smartcampus_private.workspace_requests (
  owner_key uuid not null references public.auth_profiles(owner_key) on delete cascade,
  operation_id uuid not null,
  fingerprint text not null,
  result jsonb not null,
  primary key (owner_key, operation_id)
);
alter table smartcampus_private.workspace_requests enable row level security;
revoke all on smartcampus_private.workspace_requests from public, anon, authenticated, service_role;
commit;
