-- Exact #121 (2989410) integration trial only. DO NOT apply to a hosted database.
-- Standalone in a disposable native PostgreSQL, with no external calls.
-- A trusted existing provider mark transaction must call the private mark
-- primitive after the provider reservation/dispatch checks and before COMMIT.
-- The primitive grants no provider, account, recipient, or network authority.

begin;
do $local_only$
begin
  if current_setting('smartcampus.personal_meter_trial',true) is distinct from 'disposable_local_only'
     or current_setting('listen_addresses') is distinct from ''
     or inet_server_addr() is not null
     or current_setting('data_directory') !~ '^(/private)?/tmp/sc-meter-pg[.][a-zA-Z0-9]+/data$' then
    raise exception 'personal meter trial requires a disposable private Unix-only cluster';
  end if;
end
$local_only$;
create schema smartcampus_personal_trial;
revoke all on schema smartcampus_personal_trial from public;

-- Touch the actor's row first, not a provider or their current calendar day.
-- This deliberately creates a write-write conflict across concurrent
-- transactions on either surface, including REPEATABLE READ (fail closed).
create table smartcampus_personal_trial.actor_lock (
  actor uuid primary key,
  revision bigint not null default 1
);

-- Persists one unit per launched or potentially launched logical operation.
-- All physical attempts, including safe fallback, get separate rows below.
create table smartcampus_personal_trial.operation (
  actor uuid not null references smartcampus_personal_trial.actor_lock,
  origin text not null check (origin in ('assistant','ordinary','feedback')),
  operation_id uuid not null,
  marked_at timestamptz not null,
  almaty_day date generated always as ((marked_at at time zone 'Asia/Almaty')::date) stored,
  fallback_permitted boolean not null,
  primary key (actor,origin,operation_id)
);
create index personal_operation_day_idx on smartcampus_personal_trial.operation(actor,almaty_day);
create index personal_operation_minute_idx on smartcampus_personal_trial.operation(actor,marked_at);

create table smartcampus_personal_trial.attempt (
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
    references smartcampus_personal_trial.operation(actor,origin,operation_id)
);
alter table smartcampus_personal_trial.actor_lock enable row level security;
alter table smartcampus_personal_trial.operation enable row level security;
alter table smartcampus_personal_trial.attempt enable row level security;
revoke all on all tables in schema smartcampus_personal_trial from public;

create function smartcampus_personal_trial.next_reset(p_at timestamptz)
returns timestamptz language sql stable security invoker set search_path='' as $$
  select (((p_at at time zone 'Asia/Almaty')::date+1)::timestamp at time zone 'Asia/Almaty')
$$;

create function smartcampus_personal_trial.lock_actor(p_actor uuid)
returns void language sql volatile security invoker set search_path='' as $$
  insert into smartcampus_personal_trial.actor_lock(actor)
  values(p_actor) on conflict (actor) do update set revision=actor_lock.revision+1
$$;

create function smartcampus_personal_trial.mark(
  p_actor uuid,p_origin text,p_operation uuid,p_ordinal integer,p_receipt uuid,
  p_provider text,p_model text,p_fallback_permitted boolean
)
returns table(result text, launch_not_after timestamptz)
language plpgsql volatile security invoker set search_path='' as $$
declare
  t timestamptz;
  o smartcampus_personal_trial.operation%rowtype;
  a smartcampus_personal_trial.attempt%rowtype;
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
  perform smartcampus_personal_trial.lock_actor(p_actor);
  t:=clock_timestamp();

  select * into o from smartcampus_personal_trial.operation op
  where (op.actor,op.origin,op.operation_id)=(p_actor,p_origin,p_operation);
  existing:=found;
  if existing then
    if o.fallback_permitted is distinct from p_fallback_permitted then
      return query select 'operation_conflict'::text,null::timestamptz;
      return;
    end if;
    select * into a from smartcampus_personal_trial.attempt ar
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
    select * into a from smartcampus_personal_trial.attempt ar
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
  if t+interval '5 seconds'>=smartcampus_personal_trial.next_reset(t) then
    return query select 'personal_window_refresh'::text,null::timestamptz;
    return;
  end if;
  if not existing then
    if (select count(*) from smartcampus_personal_trial.operation op
        where op.actor=p_actor and op.almaty_day=(t at time zone 'Asia/Almaty')::date)>=15 then
      return query select 'assistant_daily_limit'::text,null::timestamptz;
      return;
    end if;
    if (select count(*) from smartcampus_personal_trial.operation op
        where op.actor=p_actor and op.marked_at>=t-interval '65 seconds')>=5 then
      return query select 'assistant_rate_limit'::text,null::timestamptz;
      return;
    end if;
    insert into smartcampus_personal_trial.operation(actor,origin,operation_id,marked_at,fallback_permitted)
    values(p_actor,p_origin,p_operation,t,p_fallback_permitted);
  end if;
  insert into smartcampus_personal_trial.attempt(actor,origin,operation_id,ordinal,receipt,provider,model,marked_at)
  values(p_actor,p_origin,p_operation,p_ordinal,p_receipt,p_provider,p_model,t);

  return query select 'newly_marked'::text,t+interval '5 seconds';
end
$$;

-- Trusted transport classifier only. A timeout/503/no-response is uncertain;
-- a response code alone does not establish a pre-generation rejection.
-- Lost settlement/commit ACK leaves a hold, never an automatic second award.
create function smartcampus_personal_trial.settle(
  p_actor uuid,p_origin text,p_operation uuid,p_ordinal integer,p_receipt uuid,p_state text
)
returns text language plpgsql volatile security invoker set search_path='' as $$
declare
  a smartcampus_personal_trial.attempt%rowtype;
begin
  if p_actor is null or p_origin is null or p_origin not in ('assistant','ordinary','feedback')
     or p_operation is null or p_ordinal is null or p_ordinal not in (1,2)
     or p_receipt is null or p_state is null
     or p_state not in ('known_pre_generation_rejection','terminal','uncertain') then
    return 'invalid_settlement';
  end if;
  perform smartcampus_personal_trial.lock_actor(p_actor);
  select * into a from smartcampus_personal_trial.attempt ar
  where (ar.actor,ar.origin,ar.operation_id,ar.ordinal,ar.receipt)
        =(p_actor,p_origin,p_operation,p_ordinal,p_receipt);
  if not found then return 'resource_missing'; end if;
  if a.state=p_state then return 'already_settled'; end if;
  if a.state<>'marked' then return 'operation_conflict'; end if;
  update smartcampus_personal_trial.attempt ar set state=p_state
  where (ar.actor,ar.origin,ar.operation_id,ar.ordinal,ar.receipt)
        =(p_actor,p_origin,p_operation,p_ordinal,p_receipt);
  return 'settled';
end
$$;

create function smartcampus_personal_trial.status(p_actor uuid)
returns table(daily_used bigint,daily_limit integer,rolling_used bigint,rolling_limit integer,resets_at timestamptz)
language sql stable security invoker set search_path='' as $$
  select count(*) filter(where op.almaty_day=(statement_timestamp() at time zone 'Asia/Almaty')::date),15,
         count(*) filter(where op.marked_at>=statement_timestamp()-interval '65 seconds'),5,
         smartcampus_personal_trial.next_reset(statement_timestamp())
  from smartcampus_personal_trial.operation op
  where op.actor=p_actor and (
    op.almaty_day=(statement_timestamp() at time zone 'Asia/Almaty')::date
    or op.marked_at>=statement_timestamp()-interval '65 seconds'
  )
$$;

revoke execute on all functions in schema smartcampus_personal_trial from public;
do $acl$
declare
  role_name text;
begin
  foreach role_name in array array['anon','authenticated','service_role','smartcampus_workspace_api'] loop
    if pg_catalog.to_regrole(role_name) is not null then
      execute pg_catalog.format('revoke all on schema smartcampus_personal_trial from %I', role_name);
      execute pg_catalog.format('revoke all on all tables in schema smartcampus_personal_trial from %I', role_name);
      execute pg_catalog.format('revoke execute on all functions in schema smartcampus_personal_trial from %I', role_name);
    end if;
  end loop;
end
$acl$;
commit;
