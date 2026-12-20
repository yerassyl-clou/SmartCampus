begin;
set local lock_timeout = '3s';

-- Old clients settled structured answers and skipped selections at zero.
-- Real responses without valid usage and ambiguous sends keep their full hold.
-- Do not rewrite the audit trail, including the old outcome labels.
create function smartcampus_private.ai_counted(public.ai_usage_ledger)
returns boolean language sql immutable set search_path='' as $$
  select $1.state <> 'rejected' and not (
    $1.actor_class='registered' and $1.state='settled' and $1.charged_tokens=0
    and coalesce($1.outcome_code,'') in ('local_extractive','groq'))
$$;
revoke all on function smartcampus_private.ai_counted(public.ai_usage_ledger)
  from public,anon,authenticated,service_role;

-- Apply the same predicate to all daily and rolling sums in both copies.
-- On a clean install preview_api.sql derives its copy from public afterwards.
do $patch$
declare
  f regprocedure;
  body text;
  old_filter constant text := 'ledger.state <> ''rejected''';
begin
  foreach f in array array[
    'public.reserve_ai(uuid,text,uuid,integer)'::regprocedure,
    'public.begin_ai_send(uuid)'::regprocedure,
    to_regprocedure('smartcampus_private.reserve_ai(uuid,text,uuid,integer)'),
    to_regprocedure('smartcampus_private.begin_ai_send(uuid)')
  ] loop
    continue when f is null;
    body := pg_get_functiondef(f);
    if cardinality(string_to_array(body,old_filter)) <> 7 then
      raise exception 'Unexpected quota checks in %',f;
    end if;
    execute replace(body,old_filter,'smartcampus_private.ai_counted(ledger)');
  end loop;
end $patch$;

create function smartcampus_private.chat_usage()
returns table(used integer, daily_limit integer, resets_at timestamptz, server_time timestamptz)
language sql stable security definer set search_path='' as $$
  with today as (select (statement_timestamp() at time zone 'Asia/Almaty')::date as day)
  select (select count(*)::integer from public.ai_usage_ledger l
          where l.actor_class='registered' and l.subject_key=auth.uid()
            and coalesce(l.dispatch_almaty_day,l.almaty_day)=today.day
            and smartcampus_private.ai_counted(l)),
         6, (today.day+1)::timestamp at time zone 'Asia/Almaty', statement_timestamp()
  from today where current_setting('role',true)='smartcampus_workspace_api'
    and public.current_user_has_active_consent()
$$;

-- A short rolling window, independent of the provider ledger. Commit before
-- the potentially expensive source search, even if Groq admission later fails.
create table smartcampus_private.chat_window (started_at timestamptz not null);
alter table smartcampus_private.chat_window enable row level security;
revoke all on smartcampus_private.chat_window from public,anon,authenticated,service_role;
create function smartcampus_private.start_chat()
returns boolean language plpgsql security definer set search_path='' as $$
declare
  ts timestamptz;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  perform public.acquire_quota_lock('chat:minute');
  ts := clock_timestamp();
  delete from smartcampus_private.chat_window where started_at <= ts - interval '1 minute';
  if (select count(*) from smartcampus_private.chat_window) >= 4 then
    return false;
  end if;
  -- A revoked session or terminated function cannot settle after dispatch.
  -- Past the 120s runtime plus grace, release only the concurrency slot.
  update public.ai_usage_ledger
     set state='uncertain', charged_tokens=reserved_tokens, settled_at=ts,
         outcome_code='dispatch_interrupted'
   where state='sending' and actor_class='registered'
     and send_started_at < ts - interval '3 minutes';
  insert into smartcampus_private.chat_window values (ts);
  return true;
end;
$$;
revoke all on function smartcampus_private.chat_usage(),smartcampus_private.start_chat()
  from public,anon,authenticated,service_role;
do $grant$
begin
  if to_regrole('smartcampus_workspace_api') is not null then
    grant execute on function smartcampus_private.chat_usage(),smartcampus_private.start_chat()
      to smartcampus_workspace_api;
  end if;
end $grant$;
commit;
