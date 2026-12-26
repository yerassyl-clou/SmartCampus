-- Standalone disposable PostgreSQL fixture. The literal compact strings are
-- deliberately not valid signed tokens; only the SQL storage and visibility
-- contract are tested here.
insert into auth.sessions(id,user_id) values
  ('55555555-5555-4555-8555-555555555555','22222222-2222-4222-8222-222222222222');
update public.auth_profiles set verified_consent=true,consent_version='privacy-v2',consent_accepted_at=now()
  where owner_key='22222222-2222-4222-8222-222222222222';

do $acl$
begin
  if exists(select from unnest(array['anon','authenticated','service_role','smartcampus_workspace_api']) r
     where has_table_privilege(r,'smartcampus_private.assistant_release_approvals','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')
        or has_table_privilege(r,'smartcampus_private.assistant_release_approval_watermarks','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')
        or has_function_privilege(r,'smartcampus_private.advance_assistant_release_approval()','EXECUTE')
        or has_function_privilege(r,'smartcampus_private.configure_assistant_release_approval_grants()','EXECUTE')
        or has_function_privilege(r,'smartcampus_private.assistant_read_release_approval(text,text)','EXECUTE')
             is distinct from (r='smartcampus_workspace_api'))
  then raise exception 'Unexpected release approval grants'; end if;
end $acl$;

insert into smartcampus_private.assistant_release_approvals values
 ('dpl_Synthetic2026','issue',2,false,'header.body.before'),
 ('dpl_Synthetic2026','issue',4,true,null),
 ('dpl_Synthetic2026','revoke',1,false,'header.body.withdraw'),
 ('dpl_Another2026','issue',1,false,'header.body.other');
do $history$
begin
  begin
    insert into smartcampus_private.assistant_release_approvals values
      ('dpl_Synthetic2026','issue',3,false,'header.body.outoforder');
    raise exception 'Non-increasing sequence accepted';
  exception when check_violation then
    if sqlerrm <> 'release_approval_sequence_not_increasing' then raise; end if;
  end;
  begin
    delete from smartcampus_private.assistant_release_approvals where sequence=4;
    raise exception 'History deletion accepted';
  exception when object_not_in_prerequisite_state then null;
  end;
  begin
    update smartcampus_private.assistant_release_approvals set disabled=false where sequence=4;
    raise exception 'History update accepted';
  exception when object_not_in_prerequisite_state then null;
  end;
  begin
    truncate smartcampus_private.assistant_release_approvals;
    raise exception 'History truncate accepted';
  exception when feature_not_supported or object_not_in_prerequisite_state then null;
  end;
  begin
    insert into smartcampus_private.assistant_release_approvals values
      ('dpl_Synthetic2026','issue',8,false,'header.body.uncommitted');
    raise sqlstate 'P7771' using message='test aborted append';
  exception when sqlstate 'P7771' then null;
  end;
  if exists (select from smartcampus_private.assistant_release_approvals where sequence=8) or
     (select latest_sequence from smartcampus_private.assistant_release_approval_watermarks
      where deployment_id='dpl_Synthetic2026' and purpose='issue') <> 4
  then raise exception 'Rollback did not retain previous history and watermark'; end if;
end $history$;

select set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',true);
select set_config('request.jwt.claims',jsonb_build_object(
  'sub','22222222-2222-4222-8222-222222222222','session_id','55555555-5555-4555-8555-555555555555',
  'role','authenticated','aud','authenticated','iss','https://staging.supabase.co/auth/v1',
  'is_anonymous',false,'exp',extract(epoch from now())::bigint+300,'amr','[{"method":"oauth"}]'::jsonb
)::text,true);

set local role smartcampus_workspace_api;
do $off$
begin
  if exists(select from smartcampus_private.assistant_read_release_approval('dpl_Synthetic2026','issue'))
    or not exists(select from smartcampus_private.assistant_read_release_approval('dpl_Synthetic2026','revoke')
      where sequence=1 and not disabled and capsule='header.body.withdraw')
    then raise exception 'Off should allow revoke only'; end if;
end $off$;
reset role;
update smartcampus_private.assistant_config set rollout='allowlist';

set local role smartcampus_workspace_api;
do $uninvited$
begin
  if exists(select from smartcampus_private.assistant_read_release_approval('dpl_Synthetic2026','issue'))
    then raise exception 'Uninvited actor read issuance'; end if;
end $uninvited$;
reset role;
insert into smartcampus_private.assistant_allowlist(owner_key,synthetic,expires_at) values
 ('22222222-2222-4222-8222-222222222222',true,now()+interval '1 hour');

set local role smartcampus_workspace_api;
do $allowed$
begin
  if not exists(select from smartcampus_private.assistant_read_release_approval('dpl_Synthetic2026','issue')
              where sequence=4 and disabled and capsule is null)
    or (select count(*) from smartcampus_private.assistant_read_release_approval('dpl_Synthetic2026','issue'))<>1
    or exists(select from smartcampus_private.assistant_read_release_approval('dpl_synthetic2026','issue'))
    or exists(select from smartcampus_private.assistant_read_release_approval('dpl_Synthetic2026','Issue'))
  then raise exception 'A tombstone fell back or a mismatched key was read'; end if;
end $allowed$;
reset role;
update public.auth_profiles set verified_consent=false,consent_version=null,consent_accepted_at=null
  where owner_key='22222222-2222-4222-8222-222222222222';

set local role smartcampus_workspace_api;
do $withdraw$
begin
  if exists(select from smartcampus_private.assistant_read_release_approval('dpl_Synthetic2026','issue'))
    or not exists(select from smartcampus_private.assistant_read_release_approval('dpl_Synthetic2026','revoke')
                   where sequence=1 and not disabled)
  then raise exception 'Base consent prevented separate revocation, or issuance bypassed it'; end if;
end $withdraw$;
select set_config('request.jwt.claim.sub','44444444-4444-4444-8444-444444444444',true);
do $identity$
begin
  if exists(select from smartcampus_private.assistant_read_release_approval('dpl_Synthetic2026','revoke'))
  then raise exception 'Mismatched subject exposed evidence'; end if;
end $identity$;
reset role;

insert into smartcampus_private.assistant_release_approvals values ('dpl_Synthetic2026','revoke',2,true,null);
delete from auth.sessions where id='55555555-5555-4555-8555-555555555555';
select set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',true);
set local role smartcampus_workspace_api;
do $revoked_session$
begin
  if exists(select from smartcampus_private.assistant_read_release_approval('dpl_Synthetic2026','revoke'))
  then raise exception 'Invalid session exposed evidence'; end if;
end $revoked_session$;
reset role;
