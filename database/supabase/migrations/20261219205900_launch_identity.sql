begin;

-- Isolated Preview only. Keep Auth signups disabled and Google the sole OAuth
-- provider. A trusted operator pre-creates each user and approves its UUID,
-- email and project issuer together. No login hook or automatic enrollment.
-- For new invitees, first record the exact approved email and issuer in the
-- restricted operator roster. Provision that email through Auth administration.
-- Access stays denied until the operator matches the returned UUID against
-- the roster and inserts its active row before first Google sign-in.
-- To revert, restore only the private function body from 004 (leave 005
-- intact), then drop launch_participants. Retain the text-only guard until
-- storage has separately been cleared for binary uploads.
create table smartcampus_private.launch_participants (
  owner_key uuid primary key references auth.users(id) on delete cascade,
  run_id text,
  role text not null check (role in ('student', 'operator')),
  active boolean not null default false,
  google_email text not null check (google_email <> '' and google_email = lower(btrim(google_email))),
  issuer text not null check (issuer ~ '^https://[a-z0-9]+\.supabase\.co/auth/v1$'),
  unique (issuer, google_email)
);
alter table smartcampus_private.launch_participants enable row level security;
revoke all on smartcampus_private.launch_participants from public, anon, authenticated, service_role;

-- Keep 004's session validation and 005's active profile / consent flow.
-- Deactivate participants to close Preview. An explicit row always overrides
-- singleton access, even after revocation. Removing that row restores 004
-- behavior for that owner. Never grant operator privileges via enrollment.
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
    from (
      select p.owner_key, p.google_email, p.issuer
      from smartcampus_private.launch_participants p
      join public.auth_profiles profile on profile.owner_key = p.owner_key
      where p.active and profile.account_status = 'active'
        and profile.is_admin = (p.role = 'operator')
        and (p.role = 'student' or exists (
          select 1 from public.operator_acl acl
          where acl.owner_key = p.owner_key and acl.active and acl.revoked_at is null
            and (acl.expires_at is null or acl.expires_at > statement_timestamp())
        ))
      union all
      select w.owner_key, w.google_email, w.issuer
      from smartcampus_private.workspace_owner w
      where not exists (
        select 1 from smartcampus_private.launch_participants p where p.owner_key = w.owner_key
      )
    ) allowed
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

-- Enable before admitting users. This blocks direct RLS-subject writes only.
-- Do not provision signed uploads or service-role writes in text-only mode.
-- Disabling the switch leaves all existing Storage guards in force.
create table smartcampus_private.launch_settings (
  singleton boolean primary key default true check (singleton),
  text_only boolean not null default false
);
alter table smartcampus_private.launch_settings enable row level security;
revoke all on smartcampus_private.launch_settings from public, anon, authenticated, service_role;

create function smartcampus_private.binary_uploads_enabled()
returns boolean language sql stable security definer set search_path = '' as $$
  select not exists (select 1 from smartcampus_private.launch_settings where text_only);
$$;
revoke all on function smartcampus_private.binary_uploads_enabled() from public, anon, authenticated, service_role;
grant execute on function smartcampus_private.binary_uploads_enabled() to authenticated, anon;

create policy launch_documents_insert_guard on storage.objects
  as restrictive for insert to public
  with check (bucket_id <> 'smartcampus-documents' or (select smartcampus_private.binary_uploads_enabled()));
create policy launch_documents_update_guard on storage.objects
  as restrictive for update to public
  using (bucket_id <> 'smartcampus-documents' or (select smartcampus_private.binary_uploads_enabled()))
  with check (bucket_id <> 'smartcampus-documents' or (select smartcampus_private.binary_uploads_enabled()));

commit;
