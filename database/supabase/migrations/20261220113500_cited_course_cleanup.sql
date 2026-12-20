begin;

-- Document removal redacts cited messages. The message lifecycle trigger
-- requires an active parent thread even when updating a tombstoned message.
-- Keep the course lock and close its threads only after document redaction.
create or replace function public.delete_owned_course(p_course_id uuid)
returns void
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_owner_key uuid := auth.uid();
  v_deleted_at timestamptz := clock_timestamp();
begin
  if v_owner_key is null or not public.current_user_has_active_consent() then
    raise exception using errcode = '42501', message = 'verified_consent_required';
  end if;

  perform 1
  from public.courses course
  where course.owner_key = v_owner_key
    and course.id = p_course_id
    and course.deleted_at is null
  for update;
  if not found then
    raise exception using errcode = 'P0002', message = 'course_not_found';
  end if;

  update public.messages message
  set deleted_at = v_deleted_at
  from public.threads thread
  where thread.owner_key = v_owner_key
    and thread.course_id = p_course_id
    and message.owner_key = v_owner_key
    and message.thread_id = thread.id
    and message.deleted_at is null;
  update public.deadlines
  set deleted_at = v_deleted_at
  where owner_key = v_owner_key and course_id = p_course_id and deleted_at is null;
  update public.document_chunks chunk
  set deleted_at = v_deleted_at
  from public.documents document
  where document.owner_key = v_owner_key
    and document.course_id = p_course_id
    and chunk.owner_key = v_owner_key
    and chunk.document_id = document.id
    and chunk.deleted_at is null;
  update public.documents
  set deleted_at = v_deleted_at
  where owner_key = v_owner_key and course_id = p_course_id and deleted_at is null;
  update public.threads
  set deleted_at = v_deleted_at
  where owner_key = v_owner_key and course_id = p_course_id and deleted_at is null;
  update public.courses
  set deleted_at = v_deleted_at
  where owner_key = v_owner_key and id = p_course_id;
end;
$$;

commit;
