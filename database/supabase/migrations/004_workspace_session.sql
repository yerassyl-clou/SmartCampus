begin;

create schema if not exists smartcampus_private;
revoke all on schema smartcampus_private from public, anon, authenticated, service_role;
grant usage on schema smartcampus_private to authenticated;

-- A deployment operator grants access to one pre-created Supabase user.
create table if not exists smartcampus_private.workspace_owner (
  singleton boolean primary key default true check (singleton),
  owner_key uuid not null references auth.users(id) on delete cascade,
  google_email text not null check (google_email <> '' and google_email = lower(btrim(google_email))),
  issuer text not null check (issuer ~ '^https://[a-z0-9]+\.supabase\.co/auth/v1$')
);
alter table smartcampus_private.workspace_owner enable row level security;
revoke all on smartcampus_private.workspace_owner from public, anon, authenticated, service_role;

create or replace function smartcampus_private.workspace_access_status()
returns text
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_user_id uuid := auth.uid();
  v_claims jsonb := auth.jwt();
  v_session text := v_claims ->> 'session_id';
  v_expires text := v_claims ->> 'exp';
begin
  if v_user_id is null
    or v_session is null
    or v_session !~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
    or v_claims ->> 'role' is distinct from 'authenticated'
    or v_claims -> 'is_anonymous' is distinct from 'false'::jsonb
    or not coalesce(v_claims -> 'aud' in ('"authenticated"'::jsonb, '["authenticated"]'::jsonb), false)
    or jsonb_typeof(v_claims -> 'exp') is distinct from 'number'
    or v_expires !~ '^[0-9]{1,14}$'
  then
    return 'invalid';
  end if;

  if v_expires::numeric <= extract(epoch from now()) or not exists (
    select 1 from auth.sessions session
    where session.id = v_session::uuid and session.user_id = v_user_id
      and (session.not_after is null or session.not_after > now())
  ) then
    return 'invalid';
  end if;

  -- GoTrue marks the browser's Google sign-in with OAuth AMR. Keep Google as
  -- the sole social provider in the workspace project.
  if v_claims -> 'amr' @> '[{"method":"oauth"}]'::jsonb and exists (
    select 1
    from smartcampus_private.workspace_owner allowed
    join auth.users account on account.id = allowed.owner_key
    join auth.identities google on google.user_id = account.id and google.provider = 'google'
    where allowed.owner_key = v_user_id and allowed.issuer = v_claims ->> 'iss'
      and allowed.google_email = lower(account.email)
      and account.email_confirmed_at is not null and account.deleted_at is null
      and (account.banned_until is null or account.banned_until <= now())
      and google.identity_data -> 'email_verified' = 'true'::jsonb
      and allowed.google_email = lower(google.identity_data ->> 'email')
      and nullif(google.identity_data ->> 'sub', '') is not null
      and not exists (
        select 1 from auth.identities other_identity
        where other_identity.user_id = account.id and other_identity.provider not in ('email', 'google')
      )
  ) then
    return 'active';
  end if;
  return 'denied';
end;
$$;

create or replace function public.workspace_session_access()
returns text
language sql
stable
security invoker
set search_path = ''
as $$
  select smartcampus_private.workspace_access_status();
$$;

revoke all on function smartcampus_private.workspace_access_status() from public, anon, authenticated, service_role;
revoke all on function public.workspace_session_access() from public, anon, authenticated, service_role;
grant execute on function smartcampus_private.workspace_access_status() to authenticated;
grant execute on function public.workspace_session_access() to authenticated;

commit;
