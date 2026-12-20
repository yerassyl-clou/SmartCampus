begin;
set local lock_timeout='3s';

-- The existing receipt survives deletion and anonymization. Pre-rollout
-- rows keep their daily count. Historical CPU is covered by team headroom.
alter table public.upload_processing_attempts
  add column if not exists budget_ms integer check (budget_ms > 0),
  add column if not exists measured_ms integer check (measured_ms >= 0);
create index if not exists processing_budget_window on public.upload_processing_attempts(started_at)
  where budget_ms is not null;

-- Protect both databases sharing one Hobby team. A fresh deployment starts
-- with the smaller allocation until production admission is installed.
create function smartcampus_private.check_processing_budget()
returns void language plpgsql security definer set search_path='' as $$
declare
  ts timestamptz;
  spent bigint;
  ceiling_ms integer := case when to_regclass('smartcampus_private.production_admission')
    is null then 1200000 else 7200000 end;
begin
  perform public.acquire_quota_lock('upload:processing:global');
  ts := clock_timestamp();
  if (select count(*) from public.upload_processing_attempts
      where almaty_day=(ts at time zone 'Asia/Almaty')::date) >= 150 then
    raise exception using errcode='P0001',message='global_processing_quota_reached';
  end if;
  -- Include the whole lifetime of a function at the sliding boundary.
  select coalesce(sum(budget_ms),0) into spent from public.upload_processing_attempts
    where budget_ms is not null and started_at >= ts - interval '720 hours 2 minutes';
  if spent + 125000 > ceiling_ms then
    raise exception using errcode='P0001',message='processing_cpu_quota_reached';
  end if;
end;
$$;
revoke all on function smartcampus_private.check_processing_budget()
  from public,anon,authenticated,service_role;

-- Fail early before consuming a personal start. Recheck and reserve atomically
-- at the actual lease grant. Old API workers leave the full hold in place.
do $patch$
declare
  capacity text := pg_get_functiondef('public.reserve_upload_capacity()'::regprocedure);
begin
  if (select md5(prosrc) from pg_proc where oid='public.reserve_upload_capacity()'::regprocedure)
       <> '3910f2a156541844e390a0d3f2f5d8f5'
     or (select md5(prosrc) from pg_proc where oid='public.record_upload_processing_attempt()'::regprocedure)
       <> 'b7e9d9067aba82e6d4b965d468f64770' then
    raise exception 'Unexpected upload admission functions';
  end if;
  execute replace(capacity,'return new;',
    'perform smartcampus_private.check_processing_budget(); return new;');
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
    perform smartcampus_private.check_processing_budget();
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
      lease_token, intent_id, owner_key, almaty_day, started_at, budget_ms
    ) values (
      new.lease_token, new.id, new.owner_key, v_day, v_now, 125000
    );
  end if;
  return new;
end;
$$;

-- Only the workspace server can reconcile a live lease, once, in the same
-- transaction that commits success or failure. No client-supplied costs.
create function smartcampus_private.settle_processing_cpu(p_intent uuid,p_lease uuid,p_ms integer)
returns void language plpgsql security definer set search_path='' as $$
begin
  if current_setting('role',true) is distinct from 'smartcampus_workspace_api'
     or public.current_user_has_active_consent() is not true then
    raise exception using errcode='42501',message='actor_required';
  end if;
  if p_ms is null or p_ms<0 or p_ms>1000000 then return; end if;
  update public.upload_processing_attempts a
    set measured_ms=p_ms, budget_ms=1250+ceil(1.35*p_ms)::integer
    from public.upload_intents i
    where i.id=p_intent and i.lease_token=p_lease and i.status='processing'
      and i.lease_expires_at>clock_timestamp() and i.owner_key=auth.uid()
      and a.intent_id=i.id and a.owner_key=i.owner_key and a.lease_token=p_lease
      and a.measured_ms is null and a.budget_ms=125000;
end;
$$;
revoke all on function smartcampus_private.settle_processing_cpu(uuid,uuid,integer)
  from public,anon,authenticated,service_role;
do $grant$
begin
  if to_regrole('smartcampus_workspace_api') is not null then
    grant execute on function smartcampus_private.settle_processing_cpu(uuid,uuid,integer)
      to smartcampus_workspace_api;
  end if;
end $grant$;
commit;
