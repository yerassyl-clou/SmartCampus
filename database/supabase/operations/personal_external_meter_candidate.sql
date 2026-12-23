-- Exact c42ea8e candidate. Operator-reviewed migration, not auto-installed.
begin;
set local lock_timeout='3s';
set local statement_timeout='15s';
create schema smartcampus_personal;
revoke all on schema smartcampus_personal from public;

-- Touch the actor's row first, not a provider or their current calendar day.
-- This deliberately creates a write-write conflict across concurrent
-- transactions on either surface, including REPEATABLE READ (fail closed).
create table smartcampus_personal.actor_lock (
  actor uuid primary key references public.auth_profiles(owner_key) on delete cascade,
  revision bigint not null default 1
);

-- Persists one unit per launched or potentially launched logical operation.
-- All physical attempts, including safe fallback, get separate rows below.
create table smartcampus_personal.operation (
  actor uuid not null references smartcampus_personal.actor_lock on delete cascade,
  origin text not null check (origin in ('assistant','ordinary','feedback')),
  operation_id uuid not null,
  marked_at timestamptz not null,
  almaty_day date generated always as ((marked_at at time zone 'Asia/Almaty')::date) stored,
  fallback_permitted boolean not null,
  primary key (actor,origin,operation_id)
);
create index personal_operation_day_idx on smartcampus_personal.operation(actor,almaty_day);
create index personal_operation_minute_idx on smartcampus_personal.operation(actor,marked_at);

create table smartcampus_personal.attempt (
  actor uuid not null,
  origin text not null,
  operation_id uuid not null,
  ordinal smallint not null check (ordinal in (1,2)),
  receipt uuid not null,
  provider text not null check (provider in ('gemini','cloudflare','axforge','groq','zai','openrouter')),
  model text not null check (model collate "C" ~ '^[a-zA-Z0-9@][a-zA-Z0-9._:/@-]{0,119}$'),
  marked_at timestamptz not null,
  state text not null default 'marked' check (state in ('marked','known_pre_generation_rejection','terminal','uncertain')),
  primary key (actor,origin,operation_id,ordinal),
  unique (actor,origin,operation_id,receipt),
  foreign key (actor,origin,operation_id)
    references smartcampus_personal.operation(actor,origin,operation_id) on delete cascade
);
alter table smartcampus_personal.actor_lock enable row level security;
alter table smartcampus_personal.operation enable row level security;
alter table smartcampus_personal.attempt enable row level security;
revoke all on all tables in schema smartcampus_personal from public;

create function smartcampus_personal.next_reset(p_at timestamptz)
returns timestamptz language sql stable security invoker set search_path='' as $$
  select (((p_at at time zone 'Asia/Almaty')::date+1)::timestamp at time zone 'Asia/Almaty')
$$;

create function smartcampus_personal.lock_actor(p_actor uuid)
returns void language sql volatile security invoker set search_path='' as $$
  insert into smartcampus_personal.actor_lock(actor)
  values(p_actor) on conflict (actor) do update set revision=actor_lock.revision+1
$$;

create function smartcampus_personal.mark(
  p_actor uuid,p_origin text,p_operation uuid,p_ordinal integer,p_receipt uuid,
  p_provider text,p_model text,p_fallback_permitted boolean
)
returns table(result text, launch_not_after timestamptz)
language plpgsql volatile security invoker set search_path='' as $$
declare
  t timestamptz;
  o smartcampus_personal.operation%rowtype;
  a smartcampus_personal.attempt%rowtype;
  existing boolean;
begin
  if p_actor is null or p_origin is null or p_origin not in ('assistant','ordinary','feedback')
     or p_operation is null or p_ordinal is null or p_ordinal not in (1,2) or p_receipt is null
     or p_provider is null or p_provider not in ('gemini','cloudflare','axforge','groq','zai','openrouter')
     or p_model is null or p_model collate "C" !~ '^[a-zA-Z0-9@][a-zA-Z0-9._:/@-]{0,119}$'
     or p_fallback_permitted is null then
    return query select 'invalid_marker'::text,null::timestamptz;
    return;
  end if;
  perform smartcampus_personal.lock_actor(p_actor);
  t:=clock_timestamp();

  select * into o from smartcampus_personal.operation op
  where (op.actor,op.origin,op.operation_id)=(p_actor,p_origin,p_operation);
  existing:=found;
  if existing then
    if o.fallback_permitted is distinct from p_fallback_permitted then
      return query select 'operation_conflict'::text,null::timestamptz;
      return;
    end if;
    select * into a from smartcampus_personal.attempt ar
    where (ar.actor,ar.origin,ar.operation_id,ar.ordinal)=(p_actor,p_origin,p_operation,p_ordinal);
    if found then
      if (a.receipt,a.provider,a.model)=(p_receipt,p_provider,p_model) then
        return query select 'already_marked'::text,null::timestamptz;
      else
        return query select 'operation_conflict'::text,null::timestamptz;
      end if;
      return;
    end if;
    if p_ordinal<>2 or not o.fallback_permitted or t<o.marked_at
       or t>=o.marked_at+interval '3 minutes' then
      return query select 'operation_conflict'::text,null::timestamptz;
      return;
    end if;
    select * into a from smartcampus_personal.attempt ar
    where (ar.actor,ar.origin,ar.operation_id,ar.ordinal)=(p_actor,p_origin,p_operation,1);
    if not found or a.state<>'known_pre_generation_rejection' or a.receipt=p_receipt
                or (a.provider,a.model)=(p_provider,p_model) then
      return query select 'operation_conflict'::text,null::timestamptz;
      return;
    end if;
  elsif p_ordinal<>1 then
    return query select 'operation_conflict'::text,null::timestamptz;
    return;
  end if;

  -- A first launch may be delayed by at most 5s after this marker. Do not
  -- issue overlapping local-day permission; use a 65s lookback for the
  -- personal rolling minute so launch jitter cannot admit a sixth send.
  -- These are not vendor window/deadline rules; those must also be enforced.
  if t+interval '5 seconds'>=smartcampus_personal.next_reset(t) then
    return query select 'personal_window_refresh'::text,null::timestamptz;
    return;
  end if;
  if not existing then
    if (select count(*) from smartcampus_personal.operation op
        where op.actor=p_actor and op.almaty_day=(t at time zone 'Asia/Almaty')::date)>=15 then
      return query select 'assistant_daily_limit'::text,null::timestamptz;
      return;
    end if;
    if (select count(*) from smartcampus_personal.operation op
        where op.actor=p_actor and op.marked_at>=t-interval '65 seconds')>=5 then
      return query select 'assistant_rate_limit'::text,null::timestamptz;
      return;
    end if;
    insert into smartcampus_personal.operation(actor,origin,operation_id,marked_at,fallback_permitted)
    values(p_actor,p_origin,p_operation,t,p_fallback_permitted);
  end if;
  insert into smartcampus_personal.attempt(actor,origin,operation_id,ordinal,receipt,provider,model,marked_at)
  values(p_actor,p_origin,p_operation,p_ordinal,p_receipt,p_provider,p_model,t);

  return query select 'newly_marked'::text,t+interval '5 seconds';
end
$$;

-- Trusted transport classifier only. A timeout/503/no-response is uncertain;
-- a response code alone does not establish a pre-generation rejection.
-- Lost settlement/commit ACK leaves a hold, never an automatic second award.
create function smartcampus_personal.settle(
  p_actor uuid,p_origin text,p_operation uuid,p_ordinal integer,p_receipt uuid,p_state text
)
returns text language plpgsql volatile security invoker set search_path='' as $$
declare
  a smartcampus_personal.attempt%rowtype;
begin
  if p_actor is null or p_origin is null or p_origin not in ('assistant','ordinary','feedback')
     or p_operation is null or p_ordinal is null or p_ordinal not in (1,2)
     or p_receipt is null or p_state is null
     or p_state not in ('known_pre_generation_rejection','terminal','uncertain') then
    return 'invalid_settlement';
  end if;
  perform smartcampus_personal.lock_actor(p_actor);
  select * into a from smartcampus_personal.attempt ar
  where (ar.actor,ar.origin,ar.operation_id,ar.ordinal,ar.receipt)
        =(p_actor,p_origin,p_operation,p_ordinal,p_receipt);
  if not found then return 'resource_missing'; end if;
  if a.state=p_state then return 'already_settled'; end if;
  if a.state<>'marked' then return 'operation_conflict'; end if;
  update smartcampus_personal.attempt ar set state=p_state
  where (ar.actor,ar.origin,ar.operation_id,ar.ordinal,ar.receipt)
        =(p_actor,p_origin,p_operation,p_ordinal,p_receipt);
  return 'settled';
end
$$;

create function smartcampus_personal.status(p_actor uuid)
returns table(daily_used bigint,daily_limit integer,rolling_used bigint,rolling_limit integer,resets_at timestamptz)
language sql stable security invoker set search_path='' as $$
  select count(*) filter(where op.almaty_day=(statement_timestamp() at time zone 'Asia/Almaty')::date),15,
         count(*) filter(where op.marked_at>=statement_timestamp()-interval '65 seconds'),5,
         smartcampus_personal.next_reset(statement_timestamp())
  from smartcampus_personal.operation op
  where op.actor=p_actor and (
    op.almaty_day=(statement_timestamp() at time zone 'Asia/Almaty')::date
    or op.marked_at>=statement_timestamp()-interval '65 seconds'
  )
$$;

revoke execute on all functions in schema smartcampus_personal from public;
do $acl$
declare
  role_name text;
begin
  foreach role_name in array array['anon','authenticated','service_role','smartcampus_workspace_api'] loop
    if pg_catalog.to_regrole(role_name) is not null then
      execute pg_catalog.format('revoke all on schema smartcampus_personal from %I', role_name);
      execute pg_catalog.format('revoke all on all tables in schema smartcampus_personal from %I', role_name);
      execute pg_catalog.format('revoke execute on all functions in schema smartcampus_personal from %I', role_name);
    end if;
  end loop;
end
$acl$;
create function smartcampus_personal.backfill()
returns bigint language plpgsql security invoker set search_path='' as $$
declare
  t timestamptz;
  start_at timestamptz;
  added bigint;
begin
  lock table smartcampus_private.assistant_operations,smartcampus_private.assistant_attempts,
             public.ai_usage_ledger in share row exclusive mode;
  if exists(select from smartcampus_private.assistant_operations where state in ('pending','sending'))
     or exists(select from public.ai_usage_ledger where state in ('reserved','sending')) then
    raise exception 'personal meter backfill requires drained dispatch writers';
  end if;
  t:=clock_timestamp();
  start_at:=least(date_trunc('day',t,'Asia/Almaty'),t-interval '65 seconds');
  -- Auditable union: one row per logical operation and namespace, anchored
  -- to FIRST durable mark (not created_at, temporary v1 first_sent_at, or
  -- latest fallback). Registered Groq proof is send_started_at only.
  create temporary table personal_backfill_scope on commit drop as
    select op.owner_key as actor,'assistant'::text as origin,op.id as operation_id,
           min(a.dispatch_marked_at) as marked_at
    from smartcampus_private.assistant_operations op join smartcampus_private.assistant_attempts a
      on a.operation_id=op.id and a.dispatch_marked_at is not null
    group by op.owner_key,op.id having min(a.dispatch_marked_at)>=start_at
    union all
    select l.subject_key,'ordinary',l.operation_id,l.send_started_at
    from public.ai_usage_ledger l join public.auth_profiles p on p.owner_key=l.subject_key
    where l.actor_class='registered' and l.send_started_at>=start_at
      and smartcampus_private.ai_counted(l);
  if exists(select from pg_temp.personal_backfill_scope where marked_at>t) then
    raise exception 'personal meter backfill found future mark';
  end if;
  if exists(select from pg_temp.personal_backfill_scope x join smartcampus_personal.operation m
      on (m.actor,m.origin,m.operation_id)=(x.actor,x.origin,x.operation_id)
      where m.marked_at is distinct from x.marked_at or m.fallback_permitted) then
    raise exception 'personal meter backfill requires a quiescent pre-switch ledger';
  end if;
  insert into smartcampus_personal.actor_lock(actor)
  select distinct s.actor from pg_temp.personal_backfill_scope s on conflict do nothing;
  insert into smartcampus_personal.operation(actor,origin,operation_id,marked_at,fallback_permitted)
  select s.actor,s.origin,s.operation_id,s.marked_at,false from pg_temp.personal_backfill_scope s on conflict do nothing;
  get diagnostics added=row_count;
  drop table pg_temp.personal_backfill_scope;
  return added;
end
$$;

-- Dormancy is a persisted lockable row, not a missing row or grant. This
-- deliberately denies stale repeatable-read snapshots across the first flip.
create table smartcampus_personal.activation (
  singleton boolean primary key check(singleton),
  phase text not null check(phase in ('dormant','active','paused')),
  deployment text check(deployment ~ '^dpl_[A-Za-z0-9]{8,64}$'),
  source_sha text check(source_sha ~ '^[a-f0-9]{40}$'),
  db_ref text check(db_ref ~ '^[a-z0-9]{20}$'),
  issue_seq bigint check(issue_seq>0),
  revoke_seq bigint check(revoke_seq>0),
  valid_until timestamptz,
  allow_cloudflare boolean not null default false,
  allow_groq boolean not null default false,
  check ((phase='dormant' and not allow_cloudflare and not allow_groq
           and deployment is null and source_sha is null and db_ref is null
           and issue_seq is null and revoke_seq is null and valid_until is null)
    or (phase<>'dormant' and deployment is not null and source_sha is not null and db_ref is not null
           and issue_seq is not null and revoke_seq is not null and valid_until is not null
           and (phase='paused' or allow_cloudflare or allow_groq)))
);
insert into smartcampus_personal.activation(singleton,phase) values(true,'dormant');
alter table smartcampus_personal.activation enable row level security;

-- Independent pauses take effect after the last positive read, not after
-- an unknown request was already emitted. A pause grants no authority,
-- never refunds a committed marker, and leaves the other active lane up.
create table smartcampus_personal.lane_control (
  provider text primary key check(provider in ('cloudflare','groq','axforge')),
  paused boolean not null
);
insert into smartcampus_personal.lane_control(provider,paused)
values('cloudflare',false),('groq',false),('axforge',true);
alter table smartcampus_personal.lane_control enable row level security;

create function smartcampus_personal.lane_open(p_provider text)
returns boolean language plpgsql volatile security invoker set search_path='' as $$
declare
  v_paused boolean;
begin
  select c.paused into v_paused from smartcampus_personal.lane_control c
    where c.provider=p_provider for share;
  return found and not v_paused;
end
$$;

create function smartcampus_personal.set_lane_pause(p_provider text,p_paused boolean)
returns void language plpgsql volatile security invoker set search_path='' as $$
begin
  -- Never create an unverified optional route seat from a pause action.
  if p_provider not in ('cloudflare','groq') or p_provider is null or p_paused is null then
    raise exception 'personal lane not reviewed';
  end if;
  update smartcampus_personal.lane_control set paused=p_paused where provider=p_provider;
  if not found then raise exception 'personal lane missing'; end if;
end
$$;

-- Relates the exact old physical marker to the one canonical meter receipt.
-- Only the same transaction can satisfy the deferred provider-table check.
create table smartcampus_personal.mark_binding (
  origin text not null check (origin in ('assistant','ordinary')),
  operation_id uuid not null,
  native_no smallint not null check (native_no>=1),
  vendor_mark timestamptz not null,
  actor uuid not null,
  ordinal smallint not null,
  primary key(origin,operation_id,native_no),
  foreign key(actor,origin,operation_id,ordinal)
    references smartcampus_personal.attempt(actor,origin,operation_id,ordinal) on delete cascade
);
alter table smartcampus_personal.mark_binding enable row level security;
revoke all on all tables in schema smartcampus_personal
  from public,anon,authenticated,service_role,smartcampus_workspace_api;

create function smartcampus_personal.no_unseal() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
  if tg_op<>'UPDATE' then raise exception 'cannot remove common meter seal'; end if;
  if old.phase<>'dormant' and new.phase='dormant' then
    raise exception 'cannot revert common meter to legacy mode';
  end if;
  return new;
end
$$;
create trigger no_unseal before update or delete on smartcampus_personal.activation
  for each row execute function smartcampus_personal.no_unseal();
create trigger no_unseal_truncate before truncate on smartcampus_personal.activation
  for each statement execute function smartcampus_personal.no_unseal();

create function smartcampus_personal.require_canonical_mark() returns trigger
language plpgsql security definer set search_path='' as $$
declare
  binding_origin text;
  marker_provider text;
  binding_op uuid;
  binding_no smallint;
  vendor_stamp timestamptz;
  v_actor uuid;
  cfg smartcampus_personal.activation%rowtype;
begin
  if tg_table_schema='public' and tg_table_name='ai_usage_ledger' then
    if new.send_started_at is null or
       (tg_op='UPDATE' and new.send_started_at is not distinct from old.send_started_at) then return null; end if;
    binding_origin:='ordinary'; marker_provider:='groq'; binding_op:=new.operation_id; binding_no:=1;
    vendor_stamp:=new.send_started_at; v_actor:=new.subject_key;
  elsif tg_table_schema='smartcampus_private' and tg_table_name='assistant_attempts' then
    if new.dispatch_marked_at is null or
       (tg_op='UPDATE' and new.dispatch_marked_at is not distinct from old.dispatch_marked_at) then return null; end if;
    binding_origin:='assistant'; marker_provider:=new.provider; binding_op:=new.operation_id; binding_no:=new.attempt_no;
    vendor_stamp:=new.dispatch_marked_at;
    select o.owner_key into strict v_actor from smartcampus_private.assistant_operations o where o.id=binding_op;
  else
    raise exception using errcode='42501',message='personal_marker_source_unverified';
  end if;
  select * into strict cfg from smartcampus_personal.activation where singleton for share;
  if cfg.phase='dormant' then return null; end if;
  if cfg.phase<>'active' or cfg.valid_until<=clock_timestamp()
      or not smartcampus_personal.lane_open(marker_provider)
      or (binding_origin='ordinary' and not cfg.allow_groq)
      or (binding_origin='assistant' and (marker_provider<>'cloudflare' or not cfg.allow_cloudflare))
      or not exists (
        select from smartcampus_personal.mark_binding b
        where (b.origin,b.operation_id,b.native_no,b.vendor_mark,b.actor)=
              (binding_origin,binding_op,binding_no,vendor_stamp,v_actor)
      ) then raise exception using errcode='42501',message='personal_marker_required'; end if;
  return null;
end
$$;
create constraint trigger canonical_assistant_mark after insert or update of dispatch_marked_at
  on smartcampus_private.assistant_attempts deferrable initially deferred for each row
  execute function smartcampus_personal.require_canonical_mark();
create constraint trigger canonical_ordinary_mark after insert or update of send_started_at
  on public.ai_usage_ledger deferrable initially deferred for each row
  execute function smartcampus_personal.require_canonical_mark();

-- Carry only the monotone final outcome from the existing native Assistant
-- settlement. This does not adjust provider units or refund personal quota;
-- neither an invalid answer nor any generic rejection can authorize fallback.
create function smartcampus_personal.settle_bound_assistant_attempt() returns trigger
language plpgsql security definer set search_path='' as $$
declare
  b smartcampus_personal.mark_binding%rowtype;
  settled_receipt uuid;
begin
  if new.dispatch_marked_at is null or old.status<>'sending'
      or new.status not in ('succeeded','rejected','blocked','invalid','uncertain') then return null; end if;
  select x.* into b from smartcampus_personal.mark_binding x
    where (x.origin,x.operation_id,x.native_no,x.vendor_mark)=
          ('assistant',new.operation_id,new.attempt_no,new.dispatch_marked_at);
  if not found then return null; end if; -- historical/unmounted receipts
  select a.receipt into settled_receipt from smartcampus_personal.attempt a
    where (a.actor,a.origin,a.operation_id,a.ordinal,a.provider,a.model)=
          (b.actor,b.origin,b.operation_id,b.ordinal,new.provider,new.model);
  if found then
    perform smartcampus_personal.settle(b.actor,b.origin,b.operation_id,b.ordinal,settled_receipt,
      case when new.status='uncertain' then 'uncertain' else 'terminal' end);
  end if;
  return null;
end
$$;
create trigger canonical_assistant_settlement after update of status on smartcampus_private.assistant_attempts
  for each row execute function smartcampus_personal.settle_bound_assistant_attempt();

-- Confirm an operator-reviewed binding to the same live signed release pair.
-- Runtime verifies the signed capsules, exact host and source/DLP; this locks
-- the database pins and never treats a client setting as sufficient authority.
create function smartcampus_personal.require_release(
  p_lane text,p_deployment text,p_sha text,p_ref text,p_issue bigint,p_revoke bigint,p_proof_expires bigint
)
returns boolean language plpgsql volatile security invoker set search_path='' as $$
declare
  cfg smartcampus_personal.activation%rowtype;
begin
  select * into strict cfg from smartcampus_personal.activation where singleton for share;
  if cfg.phase<>'active' or cfg.valid_until<=clock_timestamp()+interval '5 seconds'
      or not smartcampus_personal.lane_open(p_lane)
      or cfg.deployment is distinct from p_deployment or cfg.source_sha is distinct from p_sha
      or cfg.db_ref is distinct from p_ref
      or cfg.issue_seq is distinct from p_issue or cfg.revoke_seq is distinct from p_revoke
      or p_proof_expires is null or p_proof_expires not between 1 and 4102444800
      or cfg.valid_until>to_timestamp(p_proof_expires)
      or ((p_lane='cloudflare' and cfg.allow_cloudflare) or (p_lane='groq' and cfg.allow_groq)) is not true
    then return false; end if;
  return smartcampus_private.assistant_lock_release_approvals(cfg.deployment,cfg.issue_seq,cfg.revoke_seq) is true
    and cfg.valid_until>clock_timestamp()+interval '5 seconds';
end
$$;

create function smartcampus_private.assistant_mark_with_personal(
  p_operation uuid,p_provider text,p_notice text,p_source text,
  p_deployment text,p_sha text,p_ref text,p_issue bigint,p_revoke bigint,p_proof_expires bigint
)
returns table(result text,launch_not_after timestamptz)
language plpgsql security definer set search_path='' as $$
declare
  v_actor uuid:=auth.uid();
  v_outcome text;
  o smartcampus_private.assistant_operations%rowtype;
  a smartcampus_private.assistant_attempts%rowtype;
  v_marker record;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and v_actor is not null and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  if p_provider is distinct from 'cloudflare' or p_issue is null or p_revoke is null then
    return query select 'route_unverified'::text,null::timestamptz; return;
  end if;
  begin
    v_outcome:=smartcampus_private.assistant_mark_external_dispatch(p_operation,p_provider,p_notice,p_source);
    if v_outcome is distinct from 'ok' then return query select v_outcome,null::timestamptz; return; end if;
    if not smartcampus_personal.require_release(p_provider,p_deployment,p_sha,p_ref,p_issue,p_revoke,p_proof_expires) then
      raise exception using errcode='PZ001',message='assistant_disabled';
    end if;
    select * into strict o from smartcampus_private.assistant_operations op
      where op.id=p_operation and op.owner_key=v_actor;
    select * into strict a from smartcampus_private.assistant_attempts ar
      where ar.operation_id=o.id and ar.provider=p_provider and ar.dispatch_marked_at is not null;
    if a.model<>'@cf/zai-org/glm-4.7-flash' or o.routing_policy_version<>1 or exists(
      select from smartcampus_private.assistant_attempts x
      where x.operation_id=o.id and x.attempt_no<>a.attempt_no and x.dispatch_marked_at is not null
    ) then raise exception using errcode='PZ001',message='operation_conflict'; end if;
    select * into v_marker from smartcampus_personal.mark(v_actor,'assistant',o.id,1,
      gen_random_uuid(),a.provider,a.model,false);
    if v_marker.result is distinct from 'newly_marked' then
      raise exception using errcode='PZ001',message=coalesce(v_marker.result,'operation_conflict');
    end if;
    insert into smartcampus_personal.mark_binding values('assistant',o.id,a.attempt_no,a.dispatch_marked_at,v_actor,1);
    return query select 'newly_marked'::text,least(v_marker.launch_not_after,
      (select valid_until from smartcampus_personal.activation where singleton),
      date_trunc('minute',a.dispatch_marked_at,'UTC')+interval '1 minute',
      (select p.valid_until from smartcampus_private.assistant_provider_policy p
       where (p.provider,p.model,p.quota_scope)=(a.provider,a.model,a.quota_scope)),
      to_timestamp(p_proof_expires));
  exception when sqlstate 'PZ001' then return query select sqlerrm,null::timestamptz;
  end;
end
$$;

create function smartcampus_private.ordinary_begin_with_personal(p_operation uuid)
returns table(result text,launch_not_after timestamptz)
language plpgsql security definer set search_path='' as $$
declare
  v_actor uuid:=auth.uid();
  v_marker record;
  ledger public.ai_usage_ledger%rowtype;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
    and v_actor is not null and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  begin
    if smartcampus_private.begin_ai_send(p_operation) is distinct from true then
      return query select 'operation_conflict'::text,null::timestamptz; return;
    end if;
    if not exists(select from smartcampus_private.ordinary_groq_policy p
         where p.singleton and smartcampus_private.ordinary_groq_writer_ready(p))
       or not smartcampus_personal.require_release('groq',current_setting('smartcampus.groq_deployment_id',true),
            current_setting('smartcampus.groq_git_sha',true),current_setting('smartcampus.groq_production_ref',true),
            case when current_setting('smartcampus.personal_issue_seq',true) ~ '^[0-9]{1,18}$'
              then current_setting('smartcampus.personal_issue_seq',true)::bigint end,
            case when current_setting('smartcampus.personal_revoke_seq',true) ~ '^[0-9]{1,18}$'
              then current_setting('smartcampus.personal_revoke_seq',true)::bigint end,
            case when current_setting('smartcampus.personal_expires_epoch',true) ~ '^[0-9]{1,10}$'
              then current_setting('smartcampus.personal_expires_epoch',true)::bigint end) then
      raise exception using errcode='PZ001',message='provider_unavailable';
    end if;
    select * into strict ledger from public.ai_usage_ledger l where l.operation_id=p_operation
      and l.subject_key=v_actor and l.actor_class='registered' and l.state='sending' and l.send_started_at is not null;
    select * into v_marker from smartcampus_personal.mark(v_actor,'ordinary',p_operation,1,p_operation,
      'groq','openai/gpt-oss-20b',false);
    if v_marker.result is distinct from 'newly_marked' then
      raise exception using errcode='PZ001',message=coalesce(v_marker.result,'operation_conflict');
    end if;
    insert into smartcampus_personal.mark_binding values('ordinary',p_operation,1,ledger.send_started_at,v_actor,1);
    return query select 'newly_marked'::text,least(v_marker.launch_not_after,
      (select valid_until from smartcampus_personal.activation where singleton),
      (select valid_until from smartcampus_private.ordinary_groq_policy where singleton),
      to_timestamp(current_setting('smartcampus.personal_expires_epoch',true)::bigint));
  exception when sqlstate 'PZ001' then return query select sqlerrm,null::timestamptz;
  end;
end
$$;

-- Recheck the exact bound, committed marker near payload egress, not just
-- in the transaction that minted it. They do not reserve or extend a lease.
create function smartcampus_private.assistant_check_personal_launch(
  p_operation uuid,p_provider text,p_model text,p_notice text,p_source text,
  p_deployment text,p_sha text,p_ref text,p_issue bigint,p_revoke bigint,p_proof_expires bigint
)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare
  v_actor uuid:=auth.uid();
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and v_actor is not null and public.current_user_has_active_consent(),false)
      or p_provider is distinct from 'cloudflare' or p_model is distinct from '@cf/zai-org/glm-4.7-flash'
      or p_issue is null or p_revoke is null then return false; end if;
  return smartcampus_personal.require_release(p_provider,p_deployment,p_sha,p_ref,p_issue,p_revoke,p_proof_expires)
   and exists(
      select from smartcampus_personal.mark_binding b join smartcampus_private.assistant_operations o
       on o.id=b.operation_id and o.owner_key=b.actor
      join smartcampus_private.assistant_attempts a
       on (a.operation_id,a.attempt_no,a.dispatch_marked_at)=(b.operation_id,b.native_no,b.vendor_mark)
      join smartcampus_private.assistant_provider_policy p
       on (p.provider,p.model,p.quota_scope)=(a.provider,a.model,a.quota_scope)
      join smartcampus_private.assistant_consents c
       on c.owner_key=o.owner_key and c.accepted_at=o.consent_epoch
      where b.origin='assistant' and b.actor=v_actor and b.operation_id=p_operation
        and a.status='sending' and a.provider=p_provider and a.model=p_model
        and b.vendor_mark+interval '5 seconds'>clock_timestamp() and o.lease_until>clock_timestamp()
        and date_trunc('minute',b.vendor_mark,'UTC')=date_trunc('minute',clock_timestamp(),'UTC')
        and o.notice_version=p_notice and o.source_fingerprint=p_source
        and c.notice_version=p_notice and c.revoked_at is null and p.recipient_id=any(c.recipients)
        and p.approved and p.verified_free and p.privacy_verified and p.account_verified
        and p.valid_until>clock_timestamp()
   );
end
$$;

create function smartcampus_private.ordinary_check_personal_launch(p_operation uuid)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare
  v_actor uuid:=auth.uid();
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and v_actor is not null and public.current_user_has_active_consent(),false) then return false; end if;
  return smartcampus_personal.require_release('groq',current_setting('smartcampus.groq_deployment_id',true),
          current_setting('smartcampus.groq_git_sha',true),current_setting('smartcampus.groq_production_ref',true),
          case when current_setting('smartcampus.personal_issue_seq',true) ~ '^[0-9]{1,18}$'
            then current_setting('smartcampus.personal_issue_seq',true)::bigint end,
          case when current_setting('smartcampus.personal_revoke_seq',true) ~ '^[0-9]{1,18}$'
            then current_setting('smartcampus.personal_revoke_seq',true)::bigint end,
          case when current_setting('smartcampus.personal_expires_epoch',true) ~ '^[0-9]{1,10}$'
            then current_setting('smartcampus.personal_expires_epoch',true)::bigint end)
    and exists(select from smartcampus_private.ordinary_groq_policy p
      where p.singleton and p.valid_until>clock_timestamp()
        and smartcampus_private.ordinary_groq_writer_ready(p))
    and exists(select from public.ai_usage_ledger l join smartcampus_personal.mark_binding b
       on (b.operation_id,b.actor,b.vendor_mark)=(l.operation_id,l.subject_key,l.send_started_at)
       where b.origin='ordinary' and l.operation_id=p_operation and l.subject_key=v_actor
         and l.actor_class='registered' and l.state='sending'
         and b.vendor_mark+interval '5 seconds'>clock_timestamp());
end
$$;

create function smartcampus_private.ordinary_settle_with_personal(p_operation uuid,p_state text)
returns text language plpgsql security definer set search_path='' as $$
declare
  v_actor uuid:=auth.uid();
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
       and v_actor is not null and smartcampus_private.workspace_access_status()='active',false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  if p_state not in ('terminal','uncertain') or p_state is null or not exists(
      select from public.ai_usage_ledger l join smartcampus_personal.mark_binding b
       on (b.operation_id,b.actor,b.vendor_mark)=(l.operation_id,l.subject_key,l.send_started_at)
      where b.origin='ordinary' and l.operation_id=p_operation and l.subject_key=v_actor
        and l.state=case when p_state='terminal' then 'settled' else 'uncertain' end
  ) then return 'operation_conflict'; end if;
  return smartcampus_personal.settle(v_actor,'ordinary',p_operation,1,p_operation,p_state);
end
$$;

-- Used for the positive offer and acceptance, never for revocation.
-- Like the dispatch path it verifies exact active cohort, not presence of
-- a historical usage row. The caller verifies the actual signed capsules.
create function smartcampus_private.assistant_personal_offer(
  p_deployment text,p_sha text,p_ref text,p_issue bigint,p_revoke bigint,p_proof_expires bigint
)
returns boolean language plpgsql volatile security definer set search_path='' as $$
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api' and auth.uid() is not null
       and public.current_user_has_active_consent(),false) then return false; end if;
  return smartcampus_personal.require_release('cloudflare',p_deployment,p_sha,p_ref,
    p_issue,p_revoke,p_proof_expires) and exists(
      select from smartcampus_private.assistant_provider_policy p
      where p.provider='cloudflare' and p.model='@cf/zai-org/glm-4.7-flash'
       and p.approved and p.verified_free and p.privacy_verified and p.account_verified
       and not p.synthetic_only and p.valid_until>clock_timestamp() for share);
end
$$;

create function smartcampus_private.personal_usage()
returns table(daily_used bigint,daily_limit integer,rolling_used bigint,rolling_limit integer,resets_at timestamptz)
language sql stable security definer set search_path='' as $$
  select u.* from smartcampus_personal.status(auth.uid()) u
  where current_setting('role',true)='smartcampus_workspace_api' and auth.uid() is not null
    and public.current_user_has_active_consent()
    and exists(select from smartcampus_personal.activation
      where singleton and phase='active' and valid_until>statement_timestamp())
$$;

-- Owner-only first cutover. App ingress must first be quiesced and old
-- acknowledgments accounted; writer locks and the backfill refuse any
-- lingering/vendor-reserved state. Once sealed, rollback means pause/local
-- only, not letting an older deployment bypass the canonical meter.
create function smartcampus_personal.activate_first(
  p_deployment text,p_sha text,p_ref text,p_issue bigint,p_revoke bigint,p_expires timestamptz,
  p_cloudflare boolean,p_groq boolean
)
returns bigint language plpgsql security invoker set search_path='' as $$
declare
  added bigint;
begin
  if p_expires is null or p_expires<=clock_timestamp()+interval '5 minutes'
     or p_expires>clock_timestamp()+interval '24 hours'
     or (p_cloudflare is true or p_groq is true) is not true
     or (select count(*) from smartcampus_private.assistant_release_approval_watermarks w
         join smartcampus_private.assistant_release_approvals a
          on (a.deployment_id,a.purpose,a.sequence)=(w.deployment_id,w.purpose,w.latest_sequence)
         where w.deployment_id=p_deployment and not a.disabled and a.capsule is not null
           and (w.purpose,w.latest_sequence) in (('issue',p_issue),('revoke',p_revoke)))<>2 then
    raise exception 'personal meter needs an approved exact deployment and a bounded expiry';
  end if;
  added:=smartcampus_personal.backfill();
  update smartcampus_personal.activation set phase='active',
    deployment=p_deployment,source_sha=p_sha,db_ref=p_ref,issue_seq=p_issue,revoke_seq=p_revoke,
    valid_until=p_expires,allow_cloudflare=p_cloudflare,allow_groq=p_groq
  where singleton and phase='dormant';
  if not found then raise exception 'personal meter already sealed'; end if;
  return added;
end
$$;
create function smartcampus_personal.pause() returns void
language sql volatile security invoker set search_path='' as $$
  update smartcampus_personal.activation set phase='paused',allow_cloudflare=false,allow_groq=false
  where singleton and phase='active'
$$;

-- Resuming a sealed deployment re-pins the operator-reviewed binding
-- without re-importing old receipts or losing either rolling window.
create function smartcampus_personal.resume_reviewed(
  p_deployment text,p_sha text,p_ref text,p_issue bigint,p_revoke bigint,p_expires timestamptz,
  p_cloudflare boolean,p_groq boolean
)
returns void language plpgsql security invoker set search_path='' as $$
declare
  cfg smartcampus_personal.activation%rowtype;
begin
  lock table smartcampus_private.assistant_operations,smartcampus_private.assistant_attempts,
             public.ai_usage_ledger in share row exclusive mode;
  select * into strict cfg from smartcampus_personal.activation where singleton for update;
  if cfg.phase<>'paused' or p_expires is null or p_expires<=clock_timestamp()+interval '5 minutes'
     or p_expires>clock_timestamp()+interval '24 hours'
     or (p_cloudflare is true or p_groq is true) is not true
     or exists(select from smartcampus_private.assistant_operations where state in ('pending','sending'))
     or exists(select from public.ai_usage_ledger where state in ('reserved','sending'))
     or (select count(*) from smartcampus_private.assistant_release_approval_watermarks w
         join smartcampus_private.assistant_release_approvals a
          on (a.deployment_id,a.purpose,a.sequence)=(w.deployment_id,w.purpose,w.latest_sequence)
         where w.deployment_id=p_deployment and not a.disabled and a.capsule is not null
           and (w.purpose,w.latest_sequence) in (('issue',p_issue),('revoke',p_revoke)))<>2 then
    raise exception 'personal meter resume needs a paused drained exact deployment and reviewed expiry';
  end if;
  update smartcampus_personal.activation set phase='active',
    deployment=p_deployment,source_sha=p_sha,db_ref=p_ref,issue_seq=p_issue,revoke_seq=p_revoke,
    valid_until=p_expires,allow_cloudflare=p_cloudflare,allow_groq=p_groq where singleton;
end
$$;

revoke execute on all functions in schema smartcampus_personal
  from public,anon,authenticated,service_role,smartcampus_workspace_api;
revoke execute on function
  smartcampus_private.assistant_mark_with_personal(uuid,text,text,text,text,text,text,bigint,bigint,bigint),
  smartcampus_private.ordinary_begin_with_personal(uuid),
  smartcampus_private.assistant_check_personal_launch(uuid,text,text,text,text,text,text,text,bigint,bigint,bigint),
  smartcampus_private.ordinary_check_personal_launch(uuid),
  smartcampus_private.ordinary_settle_with_personal(uuid,text),
  smartcampus_private.assistant_personal_offer(text,text,text,bigint,bigint,bigint),
  smartcampus_private.personal_usage()
  from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function
  smartcampus_private.assistant_mark_with_personal(uuid,text,text,text,text,text,text,bigint,bigint,bigint),
  smartcampus_private.ordinary_begin_with_personal(uuid),
  smartcampus_private.assistant_check_personal_launch(uuid,text,text,text,text,text,text,text,bigint,bigint,bigint),
  smartcampus_private.ordinary_check_personal_launch(uuid),
  smartcampus_private.ordinary_settle_with_personal(uuid,text),
  smartcampus_private.assistant_personal_offer(text,text,text,bigint,bigint,bigint),
  smartcampus_private.personal_usage()
  to smartcampus_workspace_api;
commit;
