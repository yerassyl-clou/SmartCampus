-- Optional, one-time installation on a NEW dedicated production project only.
-- Apply all migrations and operations/preview_api.sql first. Before provisioning
-- any identities or releases, independently verify the project ref in the
-- deployment inventory and SET smartcampus.production_issuer in this session
-- to its exact https://<20-character-ref>.supabase.co/auth/v1 URL. Set
-- smartcampus.preview_issuer to the separately verified Preview issuer.
-- Never use an issuer supplied by a browser. PostgreSQL cannot attest its
-- hosted project name. Reject a populated database, including closed Preview.
--
-- Register the production release and configure_producer_instance_release.
-- Enable only Google OAuth in Auth. Keep password, anonymous and other
-- providers disabled. Enable signups only when opening admission.
-- UPDATE smartcampus_private.production_admission SET mode='open';
-- 'existing' pauses first admissions, preserving prior verified students.
-- 'closed' immediately denies external sessions, including issued JWTs.
-- Disable signups in Auth too when pausing or rolling back. Explicit operators
-- and participants remain independently controlled by their private ACLs.
begin;
set local lock_timeout = '3s';
do $$
begin
  if not coalesce(current_setting('smartcampus.production_issuer',true)
      ~ '^https://[a-z0-9]{20}\.supabase\.co/auth/v1$',false)
     or not coalesce(current_setting('smartcampus.preview_issuer',true)
      ~ '^https://[a-z0-9]{20}\.supabase\.co/auth/v1$',false)
     or current_setting('smartcampus.production_issuer',true)
          = current_setting('smartcampus.preview_issuer',true)
     or exists (select from auth.users)
     or exists (select from smartcampus_private.workspace_owner)
     or exists (select from smartcampus_private.launch_participants)
     or exists (select from public.workspace_release_registry)
     or exists (select from smartcampus_private.launch_settings)
     or to_regprocedure('smartcampus_private.api_profile()') is null then
    raise exception 'fresh_dedicated_production_required';
  end if;
end;
$$;

create table smartcampus_private.production_admission (
  singleton boolean primary key default true check (singleton),
  issuer text not null check (issuer ~ '^https://[a-z0-9]{20}\.supabase\.co/auth/v1$'),
  mode text not null default 'closed' check (mode in ('closed','existing','open'))
);
alter table smartcampus_private.production_admission enable row level security;
revoke all on smartcampus_private.production_admission
  from public, anon, authenticated, service_role, smartcampus_workspace_api;
insert into smartcampus_private.production_admission(issuer)
values (current_setting('smartcampus.production_issuer'));
insert into smartcampus_private.launch_settings(text_only) values(true);

-- Keep the original session, identity and participant guards. External users
-- cannot inherit operator privileges or bypass an explicit restriction.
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
    or v_claims ->> 'sub' is distinct from v_user_id::text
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
      select profile.owner_key, lower(u.email), config.issuer
      from smartcampus_private.production_admission config
      join public.auth_profiles profile on profile.owner_key=v_user_id
      join auth.users u on u.id=profile.owner_key
      join public.producer_instance_release producer on producer.singleton
      join public.workspace_release_registry r on r.release_id=producer.release_id
        and r.release_id=public.current_verified_producer_release()
      where profile.account_status='active' and profile.account_class='registered'
        and not profile.is_admin and nullif(btrim(u.email),'') is not null
        and not exists (select from public.operator_acl where owner_key=v_user_id)
        and not exists (select from smartcampus_private.workspace_owner
                        where owner_key=v_user_id or google_email=lower(u.email))
        and not exists (select from smartcampus_private.launch_participants
                        where owner_key=v_user_id or google_email=lower(u.email))
        and (config.mode='open' or (config.mode='existing' and exists (
          select from public.workspace_release_accounts member
          join public.signup_admissions admission on admission.identity_key=member.owner_key
          where member.owner_key=v_user_id and member.workspace_id=r.workspace_id
            and member.verified_at<=statement_timestamp() and admission.state='admitted'
        )))
    ) allowed
    join smartcampus_private.production_admission policy on policy.issuer=allowed.issuer
    join auth.users account on account.id = allowed.owner_key
    join auth.identities google on google.user_id = account.id and google.provider = 'google'
    where allowed.owner_key = v_user_id and allowed.issuer = v_claims ->> 'iss'
      and allowed.google_email = lower(account.email)
      and account.email_confirmed_at <= statement_timestamp() and account.deleted_at is null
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

-- Same lock, retry semantics and minute/day quotas as 007. No SET ROLE
-- service_role, no new client-callable RPC. Only the consent trigger may
-- invoke this private copy for its own verified student.
do $install$
declare
  definition text := pg_get_functiondef('public.reserve_signup(uuid,uuid)'::regprocedure);
  original constant text := 'if current_setting(''role'', true) <> ''service_role'' then';
begin
  if position(original in definition)=0 or position('FUNCTION public.reserve_signup(' in definition)=0 then
    raise exception 'unexpected_signup_contract';
  end if;
  definition := replace(definition,'FUNCTION public.reserve_signup(','FUNCTION smartcampus_private.reserve_signup(');
  definition := replace(definition,original,
    'if current_setting(''role'', true) is distinct from ''smartcampus_workspace_api''
     or auth.uid() is distinct from p_identity_key or not public.current_user_has_active_consent() then');
  execute definition;
end;
$install$;
revoke all on function smartcampus_private.reserve_signup(uuid,uuid)
  from public, anon, authenticated, service_role, smartcampus_workspace_api;

-- Cover all membership writers, including the older service RPC which
-- otherwise checks only profile and confirmed email. Do not allow a caller
-- to choose another workspace or backdate the first verification.
create function smartcampus_private.require_verified_membership() returns trigger
language plpgsql security definer set search_path='' as $$
begin
  if current_setting('role',true) is distinct from 'smartcampus_workspace_api'
      or new.owner_key is distinct from auth.uid()
      or not public.current_user_has_active_consent()
      or not exists (
        select from public.workspace_release_registry r
        join public.producer_instance_release p using(release_id)
        join public.auth_profiles a on a.owner_key=new.owner_key
        where p.singleton and r.release_id=public.current_verified_producer_release()
          and r.workspace_id=new.workspace_id and a.account_class='registered' and not a.is_admin
      ) then
    raise exception using errcode='42501', message='verified_student_required';
  end if;
  new.verified_at := statement_timestamp();
  return new;
end;
$$;
revoke all on function smartcampus_private.require_verified_membership()
  from public, anon, authenticated, service_role, smartcampus_workspace_api;
create trigger require_verified_membership before insert on public.workspace_release_accounts
for each row execute function smartcampus_private.require_verified_membership();

-- No membership on Auth creation or browsing the consent screen. The existing
-- API also records accepted consent; its ON CONFLICT preserves this first time.
create function smartcampus_private.enroll_verified_student() returns trigger
language plpgsql security definer set search_path='' as $$
declare
  workspace uuid;
  operation uuid;
  gate text;
begin
  if new.is_admin or new.account_class <> 'registered' or exists (
      select from smartcampus_private.launch_participants where owner_key=new.owner_key
  ) then
    return new;
  end if;
  select mode into gate from smartcampus_private.production_admission for share;
  if gate is null or gate='closed' or new.owner_key is distinct from auth.uid()
      or not public.current_user_has_active_consent() then
    raise exception using errcode='42501', message='verified_student_required';
  end if;
  select r.workspace_id into strict workspace
  from public.workspace_release_registry r join public.producer_instance_release p using(release_id)
  where p.singleton and r.release_id=public.current_verified_producer_release();
  select operation_id into operation from public.signup_admissions where identity_key=new.owner_key;
  if not (select admitted from smartcampus_private.reserve_signup(
      coalesce(operation,gen_random_uuid()),new.owner_key)) then
    raise exception using errcode='P0001', message='signup_quota_reached';
  end if;
  insert into public.workspace_release_accounts(workspace_id,owner_key,evidence_ref,verified_at)
  values (workspace,new.owner_key,'Verified Google session and current consent',statement_timestamp())
  on conflict (workspace_id,owner_key) do nothing;
  return new;
end;
$$;
revoke all on function smartcampus_private.enroll_verified_student()
  from public, anon, authenticated, service_role, smartcampus_workspace_api;
create trigger enroll_verified_student after update of verified_consent,consent_version on public.auth_profiles
for each row when (new.verified_consent)
execute function smartcampus_private.enroll_verified_student();

-- Frontend uses Auth directly. Its only required Data API call is the
-- authenticated session RPC made with the user's bearer token by the backend.
-- 005 is SECURITY INVOKER and needs owner_key under the existing profile RLS.
revoke all on public.auth_profiles, public.courses, public.documents, public.document_chunks,
  public.deadlines, public.threads, public.messages from public, anon, authenticated;
grant select(owner_key) on public.auth_profiles to authenticated;
revoke execute on function
  -- Supabase default privileges can also expose new overloads to the Data API.
  -- These service-only and trigger functions have no browser callers.
  public.append_event(uuid,text,uuid,text,text,text,text,uuid),
  public.record_metric_coverage(text,text,text,timestamptz,timestamptz,text,numeric,text,text,timestamptz),
  public.record_upload_processing_attempt(),
  public.accept_current_user_consent(text), public.create_owned_course(text),
  public.create_owned_document(uuid,text), public.delete_owned_document(uuid),
  public.delete_owned_course(uuid), public.delete_owned_deadline(uuid),
  public.create_document_upload_intent(uuid,uuid,uuid,text,text,bigint),
  public.can_write_document_upload(text,text), public.can_read_document_upload(text,text),
  public.read_context(uuid,text,integer), public.request_cleanup(text,uuid,uuid),
  public.create_metric_report_snapshot(uuid,text,timestamptz,timestamptz,timestamptz,text,text,text,timestamptz),
  public.summarize(uuid)
  from public, anon, authenticated;
commit;
