-- Owner-only, scoped acceptance in the isolated protected Preview. NOT a
-- production migration or new account/age/provider authorization. Existing
-- non-QA participants keep the original Preview admission exactly.
begin;
set local lock_timeout='3s';
set local statement_timeout='15s';
do $preview$
declare
  target constant text := 'tuzspnktaesibhpecrzo';
  expected_issuer constant text := 'https://tuzspnktaesibhpecrzo.supabase.co/auth/v1';
  s8 constant uuid := 'b4f00ec9-00c7-46e2-9101-e07bf540851d';
  empty_sha constant text := 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855';
  canonical_sha constant text := '8fede0897fa8766ea7982f2504ccf179d59d5e840b2b067583376f4252378b07';
  action text := current_setting('smartcampus.adult_preview_action',true);
  qa text := current_setting('smartcampus.adult_preview_actor',true);
  run_sha text := current_setting('smartcampus.adult_preview_run_sha256',true);
  dpl text := current_setting('smartcampus.adult_preview_deployment',true);
  build text := current_setting('smartcampus.adult_preview_build',true);
  receipt text := current_setting('smartcampus.adult_preview_review_sha256',true);
  digest text; stamp timestamptz; p record; c record; a record; native record; scope record;
  -- Exact fixed router body, not a caller-supplied function or SQL fragment.
  -- If marker or exact S8 enrollment is lost, S8 fails closed. Other actors
  -- always use the same native pre-age admission they already had. No new
  -- route or privileges; production retains its ordinary global wrapper.
  router constant text := $router$
declare s text;
begin
  if auth.uid() is distinct from 'b4f00ec9-00c7-46e2-9101-e07bf540851d'::uuid then
    return smartcampus_private.workspace_adult_base_access_status();
  end if;
  if to_regclass('smartcampus_private.production_admission') is not null then return 'denied'; end if;
  s:=smartcampus_private.workspace_adult_base_access_status();
  if s is distinct from 'active' then return coalesce(s,'denied'); end if;
  if not exists(select from smartcampus_private.workspace_adult_preview_s8_scope q
     join smartcampus_private.workspace_adult_audience a on a.singleton and a.enabled
       and a.notice_version='workspace-adult-v1' and a.cohort_count=0
       and a.cohort_sha='e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'
       and a.authority_sha=q.scope_sha and a.activated_at=q.activated_at
     join smartcampus_private.launch_participants l on l.owner_key=q.actor and l.active and l.role='student'
       and l.issuer='https://tuzspnktaesibhpecrzo.supabase.co/auth/v1'
       and encode(sha256(convert_to(l.run_id,'UTF8')),'hex')=q.run_sha
     join public.auth_profiles p on p.owner_key=q.actor and p.account_class='registered'
       and p.account_status='active' and not p.is_admin
     where q.singleton and q.actor=auth.uid() and q.disabled_at is null) then return 'denied'; end if;
  return smartcampus_private.workspace_adult_preview_exact_status();
end;
$router$;
begin
  if current_user <> 'postgres'
     or current_setting('smartcampus.adult_preview_ref',true) is distinct from target
     or action is null or action not in ('activate','disable')
     or qa is distinct from s8::text
     or coalesce(run_sha,'') !~ '^[a-f0-9]{64}$' or run_sha in (repeat('0',64),empty_sha)
     or coalesce(dpl,'') !~ '^dpl_[A-Za-z0-9]{8,64}$'
     or coalesce(build,'') !~ '^[a-f0-9]{40}$'
     or coalesce(receipt,'') !~ '^[a-f0-9]{64}$' or receipt=repeat('0',64)
     or to_regclass('smartcampus_private.production_admission') is not null
     or to_regclass('smartcampus_private.preview_route_receipts') is null
     or to_regclass('smartcampus_private.workspace_adult_audience') is null
     or to_regclass('smartcampus_private.workspace_adult_attestation') is null
     or to_regclass('smartcampus_private.workspace_adult_privacy_request') is null
  then raise exception 'adult_preview_exact_target_required'; end if;
  -- Exact reviewed original Preview base and common R2 own-subject RPCs.
  for p in select * from (values
    ('smartcampus_private.workspace_adult_base_access_status()', '42c5b7b804065bec91e7e979d094e4fc014fc0efc3db26dc94bb8795e2ccf5f9'),
    ('public.accept_workspace_adult_attestation(text,boolean,boolean)', '768583afa85616919d07ebd93e50318354d28ea2930e7dd1712c312d5a58b787'),
    ('public.workspace_adult_privacy_action(text)', '10ee81e70377a47dc49d141577b32e16c9856f0bf7ef02c97dca26d360e76198')
  ) q(signature,body_sha) loop
    if not exists(select from pg_catalog.pg_proc f where f.oid=to_regprocedure(p.signature)
       and pg_get_userbyid(f.proowner)='postgres' and f.prosecdef
       and encode(sha256(convert_to(f.prosrc,'UTF8')),'hex')=p.body_sha)
      then raise exception 'adult_preview_exact_native_preimage_required'; end if;
  end loop;
  select pg_get_functiondef(f.oid) as def, f.prosrc as body into strict native
    from pg_proc f where f.oid='smartcampus_private.workspace_access_status()'::regprocedure
      and f.prosecdef and f.provolatile='s' and pg_get_userbyid(f.proowner)='postgres';
  lock table smartcampus_private.workspace_owner in share mode;
  lock table smartcampus_private.launch_participants in share mode;
  -- Existing distinct singleton and exact S8 launch participant; leave every
  -- legacy participant untouched, including other active students/operators.
  if (select count(*) from smartcampus_private.workspace_owner)<>1
     or not exists(select from smartcampus_private.workspace_owner w
          where w.singleton and w.issuer=expected_issuer and w.owner_key<>s8)
     or not exists(select from smartcampus_private.launch_participants l
       join public.auth_profiles x on x.owner_key=l.owner_key
       join auth.users u on u.id=l.owner_key
       where l.owner_key=s8 and l.active and l.role='student' and l.issuer=expected_issuer
         and l.run_id is not null and length(l.run_id)>0
         and encode(sha256(convert_to(l.run_id,'UTF8')),'hex')=run_sha
         and x.account_class='registered' and x.account_status='active' and not x.is_admin
         and l.google_email=lower(u.email) and u.email_confirmed_at<=statement_timestamp()
         and u.deleted_at is null and (u.banned_until is null or u.banned_until<=statement_timestamp())
         and exists(select from auth.identities i where i.user_id=l.owner_key and i.provider='google'
           and i.identity_data->'email_verified'='true'::jsonb
           and nullif(i.identity_data->>'sub','') is not null
           and lower(i.identity_data->>'email')=l.google_email)
         and not exists(select from auth.identities i where i.user_id=l.owner_key
           and i.provider not in ('google','email')))
  then raise exception 'adult_preview_reviewed_s8_required'; end if;
  -- Independent optional provider lanes must separately be OFF and drained.
  -- This operation changes no provider policy, budget, consent or ledger.
  perform 1 from smartcampus_private.assistant_config where config_key=1 and rollout='off' for share;
  if not found then raise exception 'adult_preview_external_routes_must_be_off'; end if;
  lock table smartcampus_private.assistant_operations in share row exclusive mode;
  if exists(select from smartcampus_private.assistant_operations where state in ('pending','sending'))
    then raise exception 'adult_preview_inflight'; end if;
  digest:=encode(sha256(convert_to(array_to_string(array[
    'workspace-adult-preview-s8-v2',target,qa,run_sha,dpl,build,receipt],E'\n'),'UTF8')),'hex');
  select * into strict a from smartcampus_private.workspace_adult_audience where singleton for update;
  if action='activate' then
    if a.enabled or a.activated_at is not null or a.cohort_count is not null
       or exists(select from smartcampus_private.workspace_adult_attestation)
       or exists(select from smartcampus_private.workspace_adult_privacy_request)
       or to_regclass('smartcampus_private.workspace_adult_preview_s8_scope') is not null
       or to_regprocedure('smartcampus_private.workspace_adult_preview_exact_status()') is not null
      then raise exception 'adult_preview_already_initialized'; end if;
    if encode(sha256(convert_to(native.body,'UTF8')),'hex')<>canonical_sha
       or position('FUNCTION smartcampus_private.workspace_access_status()' in native.def)=0
       then raise exception 'adult_preview_exact_native_preimage_required'; end if;
    select pg_get_expr(conbin,conrelid) as expr,convalidated,contype into strict c
      from pg_constraint where conrelid='smartcampus_private.workspace_adult_audience'::regclass
        and conname='workspace_adult_audience_cohort_count_check';
    if c.expr is distinct from '((cohort_count >= 1) AND (cohort_count <= 10000))'
       or not c.convalidated or c.contype<>'c'
      then raise exception 'adult_preview_count_preimage_mismatch'; end if;
    -- Isolated empty metadata CHECK only; no user data or table deleted.
    alter table smartcampus_private.workspace_adult_audience
      drop constraint workspace_adult_audience_cohort_count_check,
      add constraint workspace_adult_audience_preview_zero_seed_check
        check(cohort_count=0 and cohort_sha='e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855');
    -- On Preview alone, prevent unsolicited age rows from *any* other actor,
    -- even if a caller invokes the existing common RPC directly while S8 tests.
    alter table smartcampus_private.workspace_adult_attestation
      add constraint workspace_adult_preview_s8_only
        check(actor='b4f00ec9-00c7-46e2-9101-e07bf540851d'::uuid and basis='self_declared_18plus');
    create table smartcampus_private.workspace_adult_preview_s8_scope(
      singleton boolean primary key default true check(singleton),
      actor uuid not null check(actor='b4f00ec9-00c7-46e2-9101-e07bf540851d'::uuid),
      run_sha text not null check(run_sha ~ '^[a-f0-9]{64}$'),
      deployment text not null check(deployment ~ '^dpl_[A-Za-z0-9]{8,64}$'),
      build_sha text not null check(build_sha ~ '^[a-f0-9]{40}$'),
      review_sha text not null check(review_sha ~ '^[a-f0-9]{64}$'),
      scope_sha text not null check(scope_sha=encode(sha256(convert_to(array_to_string(array[
        'workspace-adult-preview-s8-v2','tuzspnktaesibhpecrzo',actor::text,run_sha,deployment,build_sha,review_sha],E'\n'),'UTF8')),'hex')),
      activated_at timestamptz not null,disabled_at timestamptz check(disabled_at>=activated_at));
    alter table smartcampus_private.workspace_adult_preview_s8_scope enable row level security;
    revoke all on smartcampus_private.workspace_adult_preview_s8_scope from public,anon,authenticated,service_role,smartcampus_workspace_api;
    create function smartcampus_private.workspace_adult_preview_scope_immutable() returns trigger
    language plpgsql set search_path='' as $scopeguard$
    begin
      if tg_op='DELETE' then raise exception 'adult_preview_scope_immutable'; end if;
      if (new.singleton,new.actor,new.run_sha,new.deployment,new.build_sha,new.review_sha,new.scope_sha,new.activated_at)
         is distinct from (old.singleton,old.actor,old.run_sha,old.deployment,old.build_sha,old.review_sha,old.scope_sha,old.activated_at)
         or old.disabled_at is not null or new.disabled_at is null
         or exists(select from smartcampus_private.workspace_adult_audience where singleton and enabled)
         or not exists(select from pg_proc f where f.oid='smartcampus_private.workspace_access_status()'::regprocedure
           and encode(sha256(convert_to(f.prosrc,'UTF8')),'hex')='8fede0897fa8766ea7982f2504ccf179d59d5e840b2b067583376f4252378b07')
      then raise exception 'adult_preview_scope_immutable'; end if;
      return new;
    end;
    $scopeguard$;
    revoke all on function smartcampus_private.workspace_adult_preview_scope_immutable() from public,anon,authenticated,service_role,smartcampus_workspace_api;
    create trigger adult_preview_scope_immutable before update or delete on smartcampus_private.workspace_adult_preview_s8_scope
      for each row execute function smartcampus_private.workspace_adult_preview_scope_immutable();
    create function smartcampus_private.workspace_adult_preview_s8_insert_guard() returns trigger
    language plpgsql set search_path='' as $insertguard$
    begin
      if new.actor is distinct from 'b4f00ec9-00c7-46e2-9101-e07bf540851d'::uuid
         or auth.uid() is distinct from new.actor
         or coalesce(smartcampus_private.workspace_access_status(),'denied') not in ('adult_required','active')
      then raise exception using errcode='42501',message='adult_attestation_denied'; end if;
      return new;
    end;
    $insertguard$;
    revoke all on function smartcampus_private.workspace_adult_preview_s8_insert_guard() from public,anon,authenticated,service_role,smartcampus_workspace_api;
    create trigger adult_preview_s8_insert_guard before insert on smartcampus_private.workspace_adult_attestation
      for each row execute function smartcampus_private.workspace_adult_preview_s8_insert_guard();
    -- Clone exact canonical R2 body for S8. Existing native wrapper OID and
    -- ACL remain; no public or workspace API execute on the private clone.
    execute replace(native.def,'FUNCTION smartcampus_private.workspace_access_status()',
       'FUNCTION smartcampus_private.workspace_adult_preview_exact_status()');
    revoke all on function smartcampus_private.workspace_adult_preview_exact_status()
       from public,anon,authenticated,service_role,smartcampus_workspace_api;
    execute format('create or replace function smartcampus_private.workspace_access_status() returns text language plpgsql stable security definer set search_path='''' as %L',router);
    stamp:=clock_timestamp();
    insert into smartcampus_private.workspace_adult_preview_s8_scope(actor,run_sha,deployment,build_sha,review_sha,scope_sha,activated_at)
      values(s8,run_sha,dpl,build,receipt,digest,stamp);
    update smartcampus_private.workspace_adult_audience set enabled=true,cohort_count=0,cohort_sha=empty_sha,
      authority_sha=digest,owner_attested_cutoff=stamp,activated_at=stamp where singleton;
  else
    if native.body is distinct from router
       or not exists(select from pg_proc f where f.oid=to_regprocedure('smartcampus_private.workspace_adult_preview_exact_status()')
         and f.prosecdef and f.provolatile='s' and pg_get_userbyid(f.proowner)='postgres'
         and encode(sha256(convert_to(f.prosrc,'UTF8')),'hex')=canonical_sha)
       or to_regclass('smartcampus_private.workspace_adult_preview_s8_scope') is null
       or not a.enabled or a.cohort_count is distinct from 0 or a.cohort_sha is distinct from empty_sha
       or a.authority_sha is distinct from digest or a.activated_at is null
       or exists(select from smartcampus_private.workspace_adult_attestation where actor<>s8 or basis<>'self_declared_18plus')
      then raise exception 'adult_preview_cleanup_receipt_mismatch'; end if;
    select * into strict scope from smartcampus_private.workspace_adult_preview_s8_scope where singleton for update;
    if (scope.actor,scope.run_sha,scope.deployment,scope.build_sha,scope.review_sha,scope.scope_sha,scope.activated_at)
       is distinct from (s8,run_sha,dpl,build,receipt,digest,a.activated_at) or scope.disabled_at is not null
      then raise exception 'adult_preview_cleanup_receipt_mismatch'; end if;
    -- Restore the exact common wrapper (same OID/ACL) and disable the QA age
    -- gate in one transaction. No other actor's data or access was altered.
    execute replace(pg_get_functiondef('smartcampus_private.workspace_adult_preview_exact_status()'::regprocedure),
      'FUNCTION smartcampus_private.workspace_adult_preview_exact_status()',
      'FUNCTION smartcampus_private.workspace_access_status()');
    update smartcampus_private.workspace_adult_audience set enabled=false where singleton;
    update smartcampus_private.workspace_adult_preview_s8_scope set disabled_at=clock_timestamp() where singleton;
  end if;
end;
$preview$;
commit;
