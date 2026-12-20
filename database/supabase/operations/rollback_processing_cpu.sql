-- Drain the new API first. Preserve receipts, including pending holds.
begin;
set local lock_timeout='3s';
do $patch$
declare
  capacity text := pg_get_functiondef('public.reserve_upload_capacity()'::regprocedure);
begin
  if (select md5(prosrc) from pg_proc where oid='public.record_upload_processing_attempt()'::regprocedure)
       <> 'd1dedcaa195506a00078abf6ca59a0b8' then
    raise exception 'Unexpected processing trigger';
  end if;
  execute replace(capacity,'perform smartcampus_private.check_processing_budget(); return new;', 'return new;');
  if (select md5(prosrc) from pg_proc where oid='public.reserve_upload_capacity()'::regprocedure)
       <> '3910f2a156541844e390a0d3f2f5d8f5' then
    raise exception 'Unexpected capacity trigger';
  end if;
end $patch$;
create or replace function public.record_upload_processing_attempt()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_now timestamptz;
  v_day date;
  v_global_count integer;
  v_user_count integer;
begin
  if new.status = 'processing'
     and (tg_op = 'INSERT' or new.lease_token is distinct from old.lease_token) then
    perform public.acquire_quota_lock('upload:processing:global');
    perform public.acquire_quota_lock(
      'upload:processing:user:' || new.owner_key::text
    );
    v_now := clock_timestamp();
    v_day := (v_now at time zone 'Asia/Almaty')::date;
    select count(*) into v_global_count
    from public.upload_processing_attempts attempt
    where attempt.almaty_day = v_day;
    if v_global_count >= 40 then
      raise exception using errcode = 'P0001', message = 'global_processing_quota_reached';
    end if;
    select count(*) into v_user_count
    from public.upload_intents intent
    where intent.owner_key = new.owner_key
      and intent.status = 'processing'
      and intent.id <> new.id
      and intent.lease_expires_at > v_now;
    if v_user_count >= 1 then
      raise exception using errcode = 'P0001', message = 'user_processing_in_progress';
    end if;
    if (
      select count(*) from public.upload_intents intent
      where intent.status = 'processing' and intent.id <> new.id
        and intent.lease_expires_at > v_now
    ) >= 2 then
      raise exception using errcode = 'P0001', message = 'global_processing_in_progress';
    end if;
    insert into public.upload_processing_attempts(
      lease_token, intent_id, owner_key, almaty_day, started_at
    ) values (
      new.lease_token, new.id, new.owner_key, v_day, v_now
    );
  end if;
  return new;
end;
$$;
drop function smartcampus_private.settle_processing_cpu(uuid,uuid,integer);
drop function smartcampus_private.check_processing_budget();
commit;
