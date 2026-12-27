-- New optional private student worksheet only. No hosted activation here.
begin;

create table smartcampus_private.course_grade_drafts (
  owner_key uuid not null,
  course_id uuid not null,
  revision bigint not null check (revision between 1 and 9007199254740990),
  draft jsonb,
  updated_at timestamptz not null default now(),
  primary key (owner_key,course_id),
  foreign key (owner_key,course_id) references public.courses(owner_key,id) on delete cascade,
  check (draft is null or (jsonb_typeof(draft)='object' and coalesce(draft->>'version'='1',false)
         and octet_length(draft::text)<=65536))
);
alter table smartcampus_private.course_grade_drafts enable row level security;
revoke all on smartcampus_private.course_grade_drafts from public,anon,authenticated,service_role;

-- Existing course deletion is a tombstone before physical cleanup. Remove
-- only this new private worksheet immediately; no changes to existing courses
-- or cleanup functions. Account hard deletion also cascades through courses.
create function smartcampus_private.discard_course_grade_draft() returns trigger
language plpgsql security definer set search_path='' as $$
begin
  delete from smartcampus_private.course_grade_drafts
  where owner_key=new.owner_key and course_id=new.id;
  return new;
end;
$$;
revoke all on function smartcampus_private.discard_course_grade_draft()
  from public,anon,authenticated,service_role;
create trigger discard_course_grade_draft
after update of deleted_at on public.courses
for each row when (old.deleted_at is null and new.deleted_at is not null)
execute function smartcampus_private.discard_course_grade_draft();

-- Existing production/preview operator provisioning is intentionally untouched.
-- Local isolated setup calls this once after the standard API role exists.
create function smartcampus_private.configure_course_grade_drafts_grants() returns void
language plpgsql security invoker set search_path='' as $$
begin
  if pg_catalog.to_regrole('smartcampus_workspace_api') is null then return; end if;
  grant select,insert,update(revision,draft,updated_at)
    on smartcampus_private.course_grade_drafts to smartcampus_workspace_api;
  if not exists(select 1 from pg_catalog.pg_policies
      where schemaname='smartcampus_private' and tablename='course_grade_drafts'
        and policyname='course_grade_owner_api') then
    create policy course_grade_owner_api on smartcampus_private.course_grade_drafts
      to smartcampus_workspace_api
      using (owner_key=(select auth.uid()) and (select public.current_user_has_active_consent())
        and exists(select from public.courses c where (c.owner_key,c.id)=
          (course_grade_drafts.owner_key,course_grade_drafts.course_id) and c.deleted_at is null))
      with check (owner_key=(select auth.uid()) and (select public.current_user_has_active_consent())
        and exists(select from public.courses c where (c.owner_key,c.id)=
          (course_grade_drafts.owner_key,course_grade_drafts.course_id) and c.deleted_at is null));
  end if;
end;
$$;
revoke all on function smartcampus_private.configure_course_grade_drafts_grants()
  from public,anon,authenticated,service_role;
select smartcampus_private.configure_course_grade_drafts_grants();

commit;
