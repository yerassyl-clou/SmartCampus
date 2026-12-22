begin;
insert into auth.sessions(id,user_id)
 values ('55555555-5555-4555-8555-555555555555','22222222-2222-4222-8222-222222222222');
update public.auth_profiles set verified_consent=true,consent_version='privacy-v2',consent_accepted_at=now()
  where owner_key='22222222-2222-4222-8222-222222222222';
insert into smartcampus_private.assistant_release_approvals values
 ('dpl_SyntheticLock2026','issue',5,false,'fixture.issue.approval'),
 ('dpl_SyntheticLock2026','revoke',3,false,'fixture.revoke.approval');
select set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',true);
select set_config('request.jwt.claims',jsonb_build_object(
  'sub','22222222-2222-4222-8222-222222222222','session_id','55555555-5555-4555-8555-555555555555',
  'role','authenticated','aud','authenticated','iss','https://staging.supabase.co/auth/v1',
  'is_anonymous',false,'exp',extract(epoch from now())::bigint+300,'amr','[{"method":"oauth"}]'::jsonb
)::text,true);
do $acl$
begin
  if exists(select from unnest(array['anon','authenticated','service_role','smartcampus_workspace_api']) r
     where has_table_privilege(r,'smartcampus_private.assistant_release_approvals','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')
        or has_table_privilege(r,'smartcampus_private.assistant_release_approval_watermarks','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')
        or has_function_privilege(r,'smartcampus_private.configure_assistant_release_lock_grants()','EXECUTE')
        or has_function_privilege(r,'smartcampus_private.assistant_lock_release_approvals(text,bigint,bigint)','EXECUTE')
             is distinct from (r='smartcampus_workspace_api'))
  then raise exception 'Unexpected release lock grants'; end if;
end $acl$;
set local role smartcampus_workspace_api;
do $checkoff$
begin
  if smartcampus_private.assistant_lock_release_approvals('dpl_SyntheticLock2026',5,3) is not false
  then raise exception 'Off admitted lock'; end if;
end $checkoff$;
reset role;
update smartcampus_private.assistant_config set rollout='allowlist';
set local role smartcampus_workspace_api;
do $checkinvite$
begin
  if smartcampus_private.assistant_lock_release_approvals('dpl_SyntheticLock2026',5,3) is not false
  then raise exception 'Uninvited actor admitted'; end if;
end $checkinvite$;
reset role;
insert into smartcampus_private.assistant_allowlist(owner_key,synthetic,expires_at) values
 ('22222222-2222-4222-8222-222222222222',true,clock_timestamp()-interval '1 hour');
set local role smartcampus_workspace_api;
do $expiredinvite$
begin
  if smartcampus_private.assistant_lock_release_approvals('dpl_SyntheticLock2026',5,3) is not false
  then raise exception 'Expired actor admitted'; end if;
end $expiredinvite$;
reset role;
update smartcampus_private.assistant_allowlist set expires_at=clock_timestamp()+interval '1 hour';
set local role smartcampus_workspace_api;
do $good$
begin
  if smartcampus_private.assistant_lock_release_approvals('dpl_SyntheticLock2026',5,3) is not true
     or smartcampus_private.assistant_lock_release_approvals('dpl_SyntheticLock2026',5,0) is not false
     or smartcampus_private.assistant_lock_release_approvals('dpl_SyntheticLock2026',null,3) is not false
     or smartcampus_private.assistant_lock_release_approvals('dpl_SyntheticLock2026',4,3) is not false
     or smartcampus_private.assistant_lock_release_approvals('dpl_SyntheticLock2026',5,4) is not false
     or smartcampus_private.assistant_lock_release_approvals('dpl_OtherTestLock2026',5,3) is not false
  then raise exception 'Exact sequence/target mismatch'; end if;
end $good$;
reset role;
insert into smartcampus_private.assistant_release_approvals values
 ('dpl_SyntheticLock2026','issue',6,true,null);
set local role smartcampus_workspace_api;
do $issue_off$
begin
  if smartcampus_private.assistant_lock_release_approvals('dpl_SyntheticLock2026',5,3) is not false
     or smartcampus_private.assistant_lock_release_approvals('dpl_SyntheticLock2026',6,3) is not false
  then raise exception 'Disabled issue admitted'; end if;
end $issue_off$;
reset role;
insert into smartcampus_private.assistant_release_approvals values
 ('dpl_SyntheticLock2026','issue',7,false,'fixture.issue.replacement'),
 ('dpl_SyntheticLock2026','revoke',4,true,null);
set local role smartcampus_workspace_api;
do $revoke_off$
begin
  if smartcampus_private.assistant_lock_release_approvals('dpl_SyntheticLock2026',7,3) is not false
     or smartcampus_private.assistant_lock_release_approvals('dpl_SyntheticLock2026',7,4) is not false
  then raise exception 'Disabled revoke admitted'; end if;
end $revoke_off$;
reset role;
insert into smartcampus_private.assistant_release_approvals values
 ('dpl_SyntheticLock2026','revoke',5,false,'fixture.revoke.replacement');
update public.auth_profiles set verified_consent=false,consent_version=null,consent_accepted_at=null
  where owner_key='22222222-2222-4222-8222-222222222222';
set local role smartcampus_workspace_api;
do $consent_off$
begin
  if smartcampus_private.assistant_lock_release_approvals('dpl_SyntheticLock2026',7,5) is not false
  then raise exception 'Withdrawn consent admitted'; end if;
end $consent_off$;
reset role;
update public.auth_profiles set verified_consent=true,consent_version='privacy-v2',consent_accepted_at=now()
  where owner_key='22222222-2222-4222-8222-222222222222';
select set_config('request.jwt.claim.sub','44444444-4444-4444-8444-444444444444',true);
set local role smartcampus_workspace_api;
do $subject$
begin
  if smartcampus_private.assistant_lock_release_approvals('dpl_SyntheticLock2026',7,5) is not false
  then raise exception 'Mismatched subject admitted'; end if;
end $subject$;
reset role;
select set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',true);
delete from auth.sessions where id='55555555-5555-4555-8555-555555555555';
set local role smartcampus_workspace_api;
do $session_lost$
begin
  if smartcampus_private.assistant_lock_release_approvals('dpl_SyntheticLock2026',7,5) is not false
  then raise exception 'Dead session admitted'; end if;
end $session_lost$;
reset role;
delete from smartcampus_private.assistant_allowlist where owner_key='22222222-2222-4222-8222-222222222222';
update smartcampus_private.assistant_config set rollout='off';
commit;
