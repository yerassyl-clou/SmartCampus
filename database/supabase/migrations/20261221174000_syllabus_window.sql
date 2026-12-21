begin;
set local lock_timeout = '3s';

-- Only requests guaranteed to use structured_answer enter this window.
-- Keep the existing start_chat() and AI dispatch ledger intact for older APIs.
create table smartcampus_private.syllabus_window (
  owner_key uuid not null references public.auth_profiles(owner_key) on delete cascade,
  started_at timestamptz not null
);
alter table smartcampus_private.syllabus_window enable row level security;
revoke all on smartcampus_private.syllabus_window from public,anon,authenticated,service_role;

create function smartcampus_private.start_syllabus_chat()
returns boolean language plpgsql security definer set search_path='' as $$
declare
  ts timestamptz;
  actor uuid := auth.uid();
begin
  if actor is null or not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  perform public.acquire_quota_lock('chat:syllabus:minute');
  ts := clock_timestamp();
  delete from smartcampus_private.syllabus_window where started_at <= ts - interval '1 minute';
  if (select count(*) >= 60 or count(*) filter (where owner_key=actor) >= 6
      from smartcampus_private.syllabus_window) then
    return false;
  end if;
  -- Preserve stale-dispatch recovery even on days with only syllabus questions.
  update public.ai_usage_ledger
     set state='uncertain', charged_tokens=reserved_tokens, settled_at=ts,
         outcome_code='dispatch_interrupted'
   where state='sending' and actor_class='registered'
     and send_started_at < ts - interval '3 minutes';
  insert into smartcampus_private.syllabus_window(owner_key,started_at) values (actor,ts);
  return true;
end;
$$;
revoke all on function smartcampus_private.start_syllabus_chat()
  from public,anon,authenticated,service_role;
do $grant$
begin
  if to_regrole('smartcampus_workspace_api') is not null then
    grant execute on function smartcampus_private.start_syllabus_chat() to smartcampus_workspace_api;
  end if;
end $grant$;
commit;
