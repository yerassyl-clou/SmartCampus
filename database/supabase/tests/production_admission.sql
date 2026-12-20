-- Disposable Unix-socket PostgreSQL only. Apply bootstrap, migrations, preview_api, profile_api,
-- then production_admission with the synthetic issuer below and closed_stage/release.sql.
begin;
set local plpgsql.check_asserts=on;
do $$
begin
  if inet_server_addr() is not null or exists(select from auth.users) or not exists (
    select from smartcampus_private.production_admission
    where issuer='https://productionlab0000001.supabase.co/auth/v1' and mode='closed'
  ) then raise exception 'disposable_production_fixture_required'; end if;
end;
$$;

insert into auth.users(id,email,email_confirmed_at)
select gen_random_uuid(),name||'@example.test',now()
from unnest(array['student','second','denied','operator']) name;
insert into auth.sessions(id,user_id) select gen_random_uuid(),id from auth.users;
insert into auth.identities select id,'google',
  jsonb_build_object('email',email,'email_verified',true,'sub',id) from auth.users;
insert into smartcampus_private.launch_participants(owner_key,role,active,google_email,issuer)
select id,case when email='operator@example.test' then 'operator' else 'student' end,
  email='operator@example.test',email,issuer
from auth.users cross join smartcampus_private.production_admission
where email in ('operator@example.test','denied@example.test');
update public.auth_profiles set is_admin=true where owner_key=(
  select id from auth.users where email='operator@example.test');

create function pg_temp.login(name text, overrides jsonb default '{}') returns void
language sql as $$
  select set_config('request.jwt.claims',(jsonb_build_object(
    'sub',u.id,'session_id',s.id,'iss','https://productionlab0000001.supabase.co/auth/v1',
    'role','authenticated','aud','authenticated','is_anonymous',false,
    'exp',extract(epoch from now())::bigint+600,'amr','[{"method":"oauth"}]'::jsonb
  ) || overrides)::text,true) from auth.users u join auth.sessions s on u.id=s.user_id
  where u.email=name||'@example.test';
$$;
do $$
declare
  student uuid := (select id from auth.users where email='student@example.test');
  other_id uuid := (select id from auth.users where email='second@example.test');
  version text := (select current_version from public.consent_policy);
  first_verified timestamptz;
  workspace uuid := (select workspace_id from public.workspace_release_registry);
begin
  assert not has_table_privilege('smartcampus_workspace_api','smartcampus_private.production_admission','UPDATE');
  assert not has_function_privilege('authenticated','public.request_cleanup(text,uuid,uuid)','EXECUTE');
  assert not has_function_privilege('authenticated','public.create_document_upload_intent(uuid,uuid,uuid,text,text,bigint)','EXECUTE');
  assert not has_any_column_privilege('authenticated','public.courses','UPDATE');
  assert not has_column_privilege('authenticated','public.auth_profiles','display_name','SELECT');
  assert not has_function_privilege('anon','public.workspace_session_access()','EXECUTE');
  assert not exists (
    select from pg_proc p join pg_namespace n on n.oid=p.pronamespace
    where n.nspname='public' and p.proname in
      ('append_event','record_metric_coverage','record_upload_processing_attempt','create_document_upload_intent')
      and (has_function_privilege('anon',p.oid,'EXECUTE')
           or has_function_privilege('authenticated',p.oid,'EXECUTE'))
  );
  assert has_function_privilege('smartcampus_workspace_api','public.request_cleanup(text,uuid,uuid)','EXECUTE');
  assert not has_function_privilege('smartcampus_workspace_api','smartcampus_private.reserve_signup(uuid,uuid)','EXECUTE');
  perform pg_temp.login('student');
  assert public.workspace_session_access()='denied';
  update smartcampus_private.production_admission set mode='open';
  perform pg_temp.login('denied');
  assert public.workspace_session_access()='denied';
  perform pg_temp.login('operator');
  assert public.workspace_session_access()='denied';
  insert into public.operator_acl(owner_key) values(auth.uid());
  assert public.workspace_session_access()='active';
  perform pg_temp.login('student','{"iss":"https://other.supabase.co/auth/v1"}');
  assert public.workspace_session_access()='denied';
  perform pg_temp.login('student','{"amr":[{"method":"password"}]}');
  assert public.workspace_session_access()='denied';
  perform pg_temp.login('student','{"is_anonymous":true}');
  assert public.workspace_session_access()='invalid';
  perform pg_temp.login('student');
  update auth.identities set identity_data=identity_data||'{"email_verified":false}' where user_id=student;
  assert public.workspace_session_access()='denied';
  update auth.identities set identity_data=identity_data||'{"email_verified":true}' where user_id=student;
  update auth.users set email_confirmed_at=null where id=student;
  assert public.workspace_session_access()='denied';
  update auth.users set email_confirmed_at=now() where id=student;
  set local role authenticated;
  assert public.workspace_session_access()='active';
  reset role;
  assert not exists(select from public.workspace_release_accounts);
  set local role smartcampus_workspace_api;
  assert not public.current_user_has_active_consent();
  update public.auth_profiles set verified_consent=true,consent_version=version,consent_accepted_at=now()
    where owner_key=student;
  assert public.current_user_has_active_consent();
  perform smartcampus_private.record_workspace_release_account(workspace,student,'Verified workspace consent');
  insert into public.courses(owner_key,title) values(student,'Mine');
  reset role;
  select verified_at into strict first_verified from public.workspace_release_accounts where owner_key=student;
  assert first_verified>=now() and first_verified<=clock_timestamp();
  assert (select count(*) from public.signup_admissions)=1;
  begin
    set local role service_role;
    perform public.record_workspace_release_account(workspace,student,'No verified student session');
    raise exception 'service_membership_accepted';
  exception when insufficient_privilege then null;
  end;
  update smartcampus_private.production_admission set mode='existing';
  perform pg_temp.login('second');
  assert public.workspace_session_access()='denied';
  perform pg_temp.login('student');
  assert public.workspace_session_access()='active';
  update public.consent_policy set current_version='next';
  set local role smartcampus_workspace_api;
  assert not public.current_user_has_active_consent();
  assert not exists(select from public.courses);
  update public.auth_profiles set verified_consent=true,consent_version='next',consent_accepted_at=now()
    where owner_key=student;
  assert exists(select from public.courses);
  reset role;
  assert (select verified_at from public.workspace_release_accounts where owner_key=student)=first_verified;
  assert (select count(*) from public.signup_admissions)=1;
  update smartcampus_private.production_admission set mode='closed';
  assert public.workspace_session_access()='denied';
  assert not public.current_user_has_active_consent();
  perform pg_temp.login('operator');
  assert public.workspace_session_access()='active';
  update smartcampus_private.production_admission set mode='open';
  perform pg_temp.login('second');
  set local role smartcampus_workspace_api;
  assert not exists(select from public.courses);
  reset role;
  insert into public.signup_admissions(identity_key,operation_id,almaty_day)
  select gen_random_uuid(),gen_random_uuid(),(now() at time zone 'Asia/Almaty')::date from generate_series(1,4);
  begin
    set local role smartcampus_workspace_api;
    update public.auth_profiles set verified_consent=true,consent_version='next',consent_accepted_at=now()
      where owner_key=other_id;
    raise exception 'quota_not_enforced';
  exception when raise_exception then
    if sqlerrm <> 'signup_quota_reached' then raise; end if;
  end;
  assert not exists(select from public.workspace_release_accounts where owner_key=other_id);
  assert not public.current_user_has_active_consent();
  delete from auth.sessions where user_id=other_id;
  assert public.workspace_session_access()='invalid';
end;
$$;
-- Only currently admitted non-roster students have names on an old live page.
do $$
declare
  student uuid := (select id from auth.users where email='student@example.test');
  sid uuid;
begin
  perform pg_temp.login('operator');
  update public.auth_profiles set verified_consent=true,consent_version='next',consent_accepted_at=now()
    where owner_key=auth.uid();
  insert into public.metric_report_snapshots(workspace_id,release_id,window_from,window_until,
      cutoff,observed_from,eligibility_coverage_status,created_by)
    select workspace_id,release_id,now(),now(),now(),now(),'unavailable',auth.uid()
    from public.workspace_release_registry returning snapshot_id into sid;
  insert into smartcampus_private.report_extensions(snapshot_id,counts,has_roster) values(sid,'{}',true);
  insert into smartcampus_private.report_accounts values(sid,student,1,2);
  update public.auth_profiles set name_override='Example' where owner_key=student;
  assert exists(select from smartcampus_private.profile_names(array[student],sid) where manual_name='Example');
  update smartcampus_private.production_admission set mode='existing';
  assert exists(select from smartcampus_private.profile_names(array[student],sid) where manual_name='Example');
  update smartcampus_private.production_admission set mode='closed';
  assert not exists(select from smartcampus_private.profile_names(array[student],sid));
end;
$$;
rollback;
