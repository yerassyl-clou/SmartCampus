-- Source-only additive installer; do not seed or enable here.
-- Exact current admission preimages: production and isolated launch fixture.
begin;
set local lock_timeout = '3s';
do $guard$
declare d text; source_sha text; expected text;
begin
  if current_user <> 'postgres' then raise exception 'adult_install_owner_required'; end if;
  select encode(sha256(convert_to(p.prosrc,'UTF8')),'hex'), pg_get_functiondef(p.oid)
    into strict source_sha,d from pg_proc p
    where p.oid='smartcampus_private.workspace_access_status()'::regprocedure
      and p.prosecdef and p.provolatile='s' and pg_get_userbyid(p.proowner)='postgres';
  expected := case when to_regclass('smartcampus_private.production_admission') is not null
      then '8ad7dace2b414fe6ed155e6d2d42ff31f5e67ce20d59e524f07ac40a94aac5fc'
      else '42c5b7b804065bec91e7e979d094e4fc014fc0efc3db26dc94bb8795e2ccf5f9' end;
  if source_sha is distinct from expected
    or position('FUNCTION smartcampus_private.workspace_access_status()' in d)=0
    or to_regprocedure('smartcampus_private.workspace_adult_base_access_status()') is not null
    or to_regclass('smartcampus_private.workspace_adult_audience') is not null
    then raise exception 'adult_admission_preimage_mismatch'; end if;
  execute replace(d,'FUNCTION smartcampus_private.workspace_access_status()',
    'FUNCTION smartcampus_private.workspace_adult_base_access_status()');
end;
$guard$;
revoke all on function smartcampus_private.workspace_adult_base_access_status()
  from public,anon,authenticated,service_role,smartcampus_workspace_api;

create table smartcampus_private.workspace_adult_audience(
  singleton boolean primary key default true check(singleton),
  enabled boolean not null default false,
  notice_version text not null check(notice_version='workspace-adult-v1'),
  cohort_sha text check(cohort_sha ~ '^[a-f0-9]{64}$'),
  authority_sha text check(authority_sha ~ '^[a-f0-9]{64}$'),
  cohort_count integer check(cohort_count between 1 and 10000),
  owner_attested_cutoff timestamptz,
  activated_at timestamptz,
  check((cohort_sha is null)=(authority_sha is null)),
  check((cohort_sha is null)=(cohort_count is null)),
  check((cohort_sha is null)=(owner_attested_cutoff is null)),
  check((cohort_sha is null)=(activated_at is null)),
  check(not enabled or activated_at is not null)
);
create table smartcampus_private.workspace_adult_attestation(
  actor uuid primary key references public.auth_profiles(owner_key) on delete cascade,
  notice_version text not null check(notice_version='workspace-adult-v1'),
  basis text not null check(basis in ('owner_verified_existing','self_declared_18plus')),
  affirmed_at timestamptz not null,
  terms_accepted_at timestamptz,
  revoked_at timestamptz,
  check((basis='self_declared_18plus')=(terms_accepted_at is not null)),
  check(terms_accepted_at is null or terms_accepted_at=affirmed_at),
  check(revoked_at is null or revoked_at>=affirmed_at)
);
alter table smartcampus_private.workspace_adult_audience enable row level security;
alter table smartcampus_private.workspace_adult_attestation enable row level security;
revoke all on smartcampus_private.workspace_adult_audience, smartcampus_private.workspace_adult_attestation
  from public,anon,authenticated,service_role,smartcampus_workspace_api;
insert into smartcampus_private.workspace_adult_audience(notice_version) values('workspace-adult-v1');

-- Replace in place: all existing RLS/RPC dependencies keep their original OID.
-- An independently verified Google identity is not proof of age. Owner seed and
-- future affirmative self-declaration remain distinguishable; no DOB stored.
create or replace function smartcampus_private.workspace_access_status()
returns text language plpgsql stable security definer set search_path='' as $$
declare s text;
begin
  s := smartcampus_private.workspace_adult_base_access_status();
  if s is distinct from 'active' then return coalesce(s,'denied'); end if;
  if not exists(select 1 from smartcampus_private.workspace_adult_audience where singleton) then
    return 'denied';
  end if;
  if exists(select 1 from smartcampus_private.workspace_adult_audience where singleton and not enabled) then
    return 'active';
  end if;
  if exists(select 1 from smartcampus_private.workspace_adult_audience a
       join smartcampus_private.workspace_adult_attestation m on m.notice_version=a.notice_version
       where a.singleton and a.enabled and m.actor=auth.uid() and m.revoked_at is null
         and m.affirmed_at<=statement_timestamp()) then return 'active'; end if;
  return 'adult_required';
end;
$$;

-- One narrow pre-admission RPC, bound to the authenticated subject, not to
-- supplied actor IDs, JWT metadata or self-selected roles. Existing data access
-- remains blocked until commit. No external AI, enrollment or quota mutation.
create function public.accept_workspace_adult_attestation(
  p_version text,p_attested_adult boolean,p_terms_accepted boolean
) returns text language plpgsql security definer set search_path='' as $$
declare v text; ts timestamptz;
begin
  if current_setting('role',true) is distinct from 'authenticated'
     or smartcampus_private.workspace_adult_base_access_status() is distinct from 'active'
     or p_attested_adult is distinct from true or p_terms_accepted is distinct from true then
    raise exception using errcode='42501',message='adult_attestation_denied';
  end if;
  select notice_version into v from smartcampus_private.workspace_adult_audience
    where singleton and enabled for share;
  if v is null or p_version is distinct from v then
    raise exception using errcode='42501',message='adult_attestation_denied';
  end if;
  ts := clock_timestamp();
  insert into smartcampus_private.workspace_adult_attestation(actor,notice_version,basis,affirmed_at,terms_accepted_at)
    values(auth.uid(),v,'self_declared_18plus',ts,ts)
  on conflict(actor) do nothing;
  -- An explicit operator revocation is never reset by a self-declaration.
  if not exists(select 1 from smartcampus_private.workspace_adult_attestation
     where actor=auth.uid() and notice_version=v and revoked_at is null) then
    raise exception using errcode='42501',message='adult_attestation_denied';
  end if;
  return 'accepted';
end;
$$;
revoke all on function public.accept_workspace_adult_attestation(text,boolean,boolean)
  from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function public.accept_workspace_adult_attestation(text,boolean,boolean) to authenticated;

-- Explicit later operator invocation only, after affirmative user approval of
-- the exact pre-existing cohort snapshot. No automatic data migration or age
-- inference from timestamps. New profiles after cutoff cannot be seeded.
-- This closes the entire functional client, not only a Gemini branch.
create function smartcampus_private.activate_workspace_adult_audience(
 p_cutoff timestamptz,p_count integer,p_cohort_sha text,p_authority_sha text
) returns void language plpgsql security invoker set search_path='' as $$
declare n integer; d text; ts timestamptz; issuer text;
begin
  if current_user <> 'postgres' or p_count is null or p_count not between 1 and 10000
      or p_cutoff is null or p_cutoff>statement_timestamp()
      or p_cohort_sha is null or p_cohort_sha !~ '^[a-f0-9]{64}$'
      or p_authority_sha is null or p_authority_sha !~ '^[a-f0-9]{64}$' then
    raise exception 'adult_cohort_authority_required'; end if;
  -- Exact verified current owner-attested production cohort, never caller
  -- selected. The only alternate is a disposable synthetic Unix fixture.
  if to_regclass('smartcampus_private.production_admission') is null then
    raise exception 'adult_cohort_target_unreviewed'; end if;
  select c.issuer into issuer from smartcampus_private.production_admission c where singleton;
  if issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1' then
    if (p_cutoff,p_count,p_cohort_sha,p_authority_sha) is distinct from
       ('2026-12-24T11:25:31Z'::timestamptz,29,
        '3f13e4b8375871eaae0ab4985805054603f66dffa40a210229a15f7284a36005'::text,
        '1bf06a19f90da9088d6764f27580b3120acd88664b5ca2875ed031dc63319095'::text)
      then raise exception 'adult_cohort_authority_mismatch'; end if;
  elsif issuer is distinct from 'https://productionlab0000001.supabase.co/auth/v1'
      or inet_server_addr() is not null then
    raise exception 'adult_cohort_target_unreviewed';
  end if;
  perform 1 from smartcampus_private.workspace_adult_audience
    where singleton and not enabled and activated_at is null for update;
  if not found or exists(select 1 from smartcampus_private.workspace_adult_attestation) then
    raise exception 'adult_cohort_already_initialized'; end if;
  lock table public.auth_profiles in share row exclusive mode;
  -- The single materialized INSERT source determines both the cohort digest
  -- and written rows. A mismatched snapshot rolls back the whole transaction.
  ts := clock_timestamp();
  with eligible as materialized (
    select p.owner_key
    from public.auth_profiles p join auth.users u on u.id=p.owner_key
    where p.account_status='active' and p.account_class='registered'
      and p.created_at<=p_cutoff and u.created_at<=p_cutoff
      and u.email_confirmed_at<=p_cutoff and u.deleted_at is null
      and (u.banned_until is null or u.banned_until<=statement_timestamp())
      and exists(select 1 from auth.identities i where i.user_id=p.owner_key
        and i.provider='google' and i.identity_data->'email_verified'='true'::jsonb
        and nullif(i.identity_data->>'sub','') is not null
        and lower(i.identity_data->>'email')=lower(u.email))
      and not exists(select 1 from auth.identities o where o.user_id=p.owner_key
        and o.provider not in ('google','email'))
  ), seeded as (
    insert into smartcampus_private.workspace_adult_attestation(actor,notice_version,basis,affirmed_at)
      select owner_key,'workspace-adult-v1','owner_verified_existing',ts from eligible
      returning actor
  )
  select count(*)::integer,encode(sha256(convert_to(coalesce(string_agg(actor::text,',' order by actor::text),''),'UTF8')),'hex')
    into n,d from seeded;
  if n is distinct from p_count or d is distinct from p_cohort_sha then
    raise exception 'adult_cohort_snapshot_mismatch'; end if;
  update smartcampus_private.workspace_adult_audience set
    enabled=true,cohort_sha=d,authority_sha=p_authority_sha,cohort_count=n,
    owner_attested_cutoff=p_cutoff,activated_at=ts where singleton;
end;
$$;
revoke all on function smartcampus_private.activate_workspace_adult_audience(timestamptz,integer,text,text)
  from public,anon,authenticated,service_role,smartcampus_workspace_api;

-- Age ineligibility must not remove privacy rights. This queue only records an
-- own-subject request for operator handling; it does not claim deletion or
-- expose data, and does not bypass the existing gated hosted cleanup worker.
create table smartcampus_private.workspace_adult_privacy_request(
  id uuid primary key default gen_random_uuid(),
  actor uuid not null references public.auth_profiles(owner_key) on delete cascade,
  action text not null check(action in ('request_delete','request_data')),
  requested_at timestamptz not null default clock_timestamp(),
  unique(actor,action)
);
alter table smartcampus_private.workspace_adult_privacy_request enable row level security;
revoke all on smartcampus_private.workspace_adult_privacy_request
  from public,anon,authenticated,service_role,smartcampus_workspace_api;

create function public.workspace_adult_privacy_action(p_action text)
returns jsonb language plpgsql volatile security definer set search_path='' as $$
declare a uuid:=auth.uid(); current_notice text; receipt uuid; ts timestamptz;
begin
  if current_setting('role',true) is distinct from 'authenticated' or a is null
     or smartcampus_private.workspace_adult_base_access_status() is distinct from 'active'
     or smartcampus_private.workspace_access_status() is distinct from 'adult_required'
     or p_action is null or p_action not in ('withdraw','request_delete','request_data') then
    raise exception using errcode='42501',message='adult_privacy_denied'; end if;
  -- Do not grant active workspace access, change the age record, restore
  -- consent, release usage holds, or invoke providers on a privacy request.
  if p_action in ('withdraw','request_delete') then
    select current_version into strict current_notice from public.consent_policy where policy_key=1 for share;
    update public.auth_profiles set verified_consent=false,consent_version=null,
        consent_accepted_at=null,declined_version=current_notice,updated_at=clock_timestamp()
      where owner_key=a and account_status='active';
    if not found then raise exception using errcode='42501',message='adult_privacy_denied'; end if;
    ts:=clock_timestamp();
    update smartcampus_private.assistant_consents set revoked_at=ts
      where owner_key=a and revoked_at is null;
  end if;
  if p_action='withdraw' then return jsonb_build_object('status','withdrawn'); end if;
  insert into smartcampus_private.workspace_adult_privacy_request(actor,action)
    values(a,p_action) on conflict(actor,action) do nothing;
  select id into strict receipt from smartcampus_private.workspace_adult_privacy_request
    where actor=a and action=p_action;
  return jsonb_build_object('status','pending','receipt_id',receipt);
end;
$$;
revoke all on function public.workspace_adult_privacy_action(text)
  from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function public.workspace_adult_privacy_action(text) to authenticated;
commit;
