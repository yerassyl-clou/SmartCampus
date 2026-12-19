-- Run after tools/closed_stage/bootstrap.sql and all migrations on a fresh
-- disposable local database. Do not apply the stage accounts override.
begin;
insert into auth.users(id,email,email_confirmed_at)
select gen_random_uuid(), name || '@example.test', now()
from unnest(array['owner','student','operator','stranger']) name;
insert into auth.sessions(id,user_id) select gen_random_uuid(), id from auth.users;
insert into auth.identities
select id,'google',jsonb_build_object('email',email,'email_verified',true,'sub',id) from auth.users;
insert into smartcampus_private.workspace_owner(owner_key,google_email,issuer)
select id,email,'https://preview.supabase.co/auth/v1' from auth.users where email='owner@example.test';
insert into smartcampus_private.launch_participants(owner_key,google_email,issuer,role,active)
select id,email,'https://preview.supabase.co/auth/v1',split_part(email,'@',1),true from auth.users
where email in ('student@example.test','operator@example.test');

create function pg_temp.login(name text, overrides jsonb default '{}')
returns void language sql as $$
  select set_config('request.jwt.claims', (jsonb_build_object(
    'sub',u.id,'session_id',s.id,'iss','https://preview.supabase.co/auth/v1',
    'role','authenticated','aud','authenticated','is_anonymous',false,
    'exp',extract(epoch from now())::bigint+600,'amr','[{"method":"oauth"}]'::jsonb
  ) || overrides)::text,true) from auth.users u join auth.sessions s on u.id=s.user_id
  where u.email=name||'@example.test';
$$;
do $$
declare
  student uuid := (select id from auth.users where email='student@example.test');
  operator_id uuid := (select id from auth.users where email='operator@example.test');
  course uuid;
  document uuid;
  object_path text;
begin
  assert not has_table_privilege('authenticated','smartcampus_private.launch_participants','SELECT,INSERT,UPDATE,DELETE');
  assert not has_table_privilege('anon','smartcampus_private.launch_settings','SELECT,INSERT,UPDATE,DELETE');
  perform pg_temp.login('owner');
  assert public.workspace_session_access()='active';
  insert into smartcampus_private.launch_participants(owner_key,google_email,issuer,role)
  select owner_key,google_email,issuer,'student' from smartcampus_private.workspace_owner;
  assert public.workspace_session_access()='denied';
  perform pg_temp.login('stranger');
  assert public.workspace_session_access()='denied';
  perform pg_temp.login('operator');
  update public.auth_profiles set is_admin=true where owner_key=operator_id;
  assert public.workspace_session_access()='denied';
  insert into public.operator_acl(owner_key) values(operator_id);
  assert public.workspace_session_access()='active';
  perform pg_temp.login('student','{"is_anonymous":true}');
  assert public.workspace_session_access()='invalid';
  perform pg_temp.login('student','{"iss":"https://other.supabase.co/auth/v1"}');
  assert public.workspace_session_access()='denied';
  perform pg_temp.login('student');
  update smartcampus_private.launch_participants set google_email='unapproved@example.test' where owner_key=student;
  assert public.workspace_session_access()='denied';
  update smartcampus_private.launch_participants set google_email='student@example.test' where owner_key=student;
  update auth.identities set identity_data=identity_data||'{"email_verified":false}' where user_id=student;
  assert public.workspace_session_access()='denied';
  update auth.identities set identity_data=identity_data||'{"email_verified":true}' where user_id=student;
  set local role authenticated;
  assert public.workspace_session_access()='active';
  assert not public.current_user_has_active_consent();
  reset role;
  perform public.accept_current_user_consent((select current_version from public.consent_policy));
  set local role authenticated;
  assert public.current_user_has_active_consent();
  course := public.create_owned_course('Test');
  document := public.create_owned_document(course,'Fixture');
  select object_key into object_path from public.create_document_upload_intent(
    course,document,gen_random_uuid(),'fixture.pdf','application/pdf',1024);
  reset role;
  insert into smartcampus_private.launch_settings(text_only) values(true);
  set local role authenticated;
  begin
    insert into storage.objects(bucket_id,name) values('smartcampus-documents', object_path);
    raise exception 'text-only insert succeeded';
  exception when insufficient_privilege then null;
  end;
  reset role;
  update smartcampus_private.launch_settings set text_only=false;
  set local role authenticated;
  insert into storage.objects(bucket_id,name) values('smartcampus-documents', object_path);
  reset role;
  -- Simulate otherwise permissive UPDATE access in this rolled-back lab only.
  drop policy smartcampus_document_delivery_only on storage.objects;
  drop policy smartcampus_document_upload_update_guard on storage.objects;
  drop policy smartcampus_document_upload_read_guard on storage.objects;
  create policy lab_access on storage.objects for all to authenticated using(true) with check(true);
  set local role authenticated;
  update storage.objects set metadata='{}' where name=object_path;
  assert found;
  reset role;
  update smartcampus_private.launch_settings set text_only=true;
  set local role authenticated;
  update storage.objects set metadata='{}' where name=object_path;
  assert not found;
  reset role;
  delete from auth.sessions where user_id=student;
  assert public.workspace_session_access()='invalid';
end;
$$;
rollback;
