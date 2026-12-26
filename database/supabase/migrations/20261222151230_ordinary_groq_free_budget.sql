-- Dormant compatibility migration for ordinary (short-context) Groq, not
-- Full Syllabus Assistant. No changes to existing receipts or activity events.
begin;
set local lock_timeout = '3s';

create table smartcampus_private.ordinary_groq_policy (
  singleton boolean primary key default true check (singleton),
  enforced boolean not null default false,
  free_no_paid_verified boolean not null default false,
  account_tag text check (account_tag ~ '^[a-z0-9][a-z0-9_-]{7,63}$'),
  verified_at timestamptz,
  valid_until timestamptz,
  verified_rpd integer check (verified_rpd between 1 and 100),
  verified_rpm integer check (verified_rpm between 1 and 10),
  verified_tpd integer check (verified_tpd between 1 and 200000),
  verified_tpm integer check (verified_tpm between 1 and 8000),
  external_rpd_bound integer check (external_rpd_bound between 0 and 100),
  external_rpm_bound integer check (external_rpm_bound between 0 and 10),
  external_tpd_bound integer check (external_tpd_bound between 0 and 200000),
  external_tpm_bound integer check (external_tpm_bound between 0 and 8000),
  evidence_sha256 text check (evidence_sha256 ~ '^[0-9a-f]{64}$'),
  check ((verified_at is null and valid_until is null)
      or (verified_at is not null and valid_until > verified_at
          and valid_until <= verified_at + interval '24 hours'))
);
alter table smartcampus_private.ordinary_groq_policy enable row level security;
revoke all on smartcampus_private.ordinary_groq_policy
  from public, anon, authenticated, service_role;
insert into smartcampus_private.ordinary_groq_policy default values;

-- Existing reserve/start hold ai:admission:global before calling this helper
-- and commit the resulting 'sending' receipt before HTTP. Take a shared policy
-- lock so the trusted operator cannot change an admission mid-transaction.
-- All unexpired local holds and all actual sends consume provider capacity.
-- Provider days use a sliding 24h safety window rather than Almaty midnight.
-- Non-shared external bounds must cover their largest possible 24h/60s use,
-- not a momentary dashboard balance. Unknown evidence never increases access.
create function smartcampus_private.ordinary_groq_gate(
  p_operation_id uuid, p_tokens integer
)
returns table(global_daily integer, registered_daily integer, personal_daily integer)
language plpgsql volatile
set search_path = ''
as $groq$
declare
  policy smartcampus_private.ordinary_groq_policy%rowtype;
  ts timestamptz;
  day_rpd integer;
  min_rpm integer;
  day_tpd bigint;
  min_tpm bigint;
  cap_rpd integer;
  cap_rpm integer;
  cap_tpd integer;
  cap_tpm integer;
begin
  select * into strict policy
    from smartcampus_private.ordinary_groq_policy p where p.singleton for share;
  if not policy.enforced then
    return query select 110,90,6;
    return;
  end if;
  ts := clock_timestamp();
  if not policy.free_no_paid_verified or policy.account_tag is null
      or current_setting('smartcampus.groq_account_tag',true) is distinct from policy.account_tag
      or policy.evidence_sha256 is null
      or policy.verified_at is null or policy.verified_at > ts
      or policy.valid_until is null or policy.valid_until <= ts + interval '12 seconds'
      or policy.verified_rpd is null or policy.verified_rpm is null
      or policy.verified_tpd is null or policy.verified_tpm is null
      or policy.external_rpd_bound is null or policy.external_rpm_bound is null
      or policy.external_tpd_bound is null or policy.external_tpm_bound is null
      or p_operation_id is null or p_tokens is null or p_tokens not between 1 and 1500 then
    raise exception using errcode='P0001',message='groq_capacity_unverified';
  end if;
  cap_rpd := greatest(0,least(90,policy.verified_rpd)-policy.external_rpd_bound);
  cap_rpm := greatest(0,least(4,policy.verified_rpm)-policy.external_rpm_bound);
  cap_tpd := greatest(0,least(165000,policy.verified_tpd)-policy.external_tpd_bound);
  cap_tpm := greatest(0,least(6000,policy.verified_tpm)-policy.external_tpm_bound);

  select count(*)::integer,
         count(*) filter (where ledger.state='reserved'
             or ledger.send_started_at >= ts - interval '1 minute')::integer,
         coalesce(sum(greatest(ledger.reserved_tokens,ledger.charged_tokens)),0),
         coalesce(sum(greatest(ledger.reserved_tokens,ledger.charged_tokens)) filter (
           where ledger.state='reserved' or ledger.send_started_at >= ts - interval '1 minute'),0)
    into day_rpd,min_rpm,day_tpd,min_tpm
  from public.ai_usage_ledger ledger
  where ledger.operation_id<>p_operation_id and smartcampus_private.ai_counted(ledger)
    and ((ledger.state='reserved' and ledger.reservation_expires_at>ts)
      or ledger.send_started_at >= ts - interval '24 hours');
  if day_rpd >= cap_rpd or min_rpm >= cap_rpm
      or day_tpd + p_tokens > cap_tpd or min_tpm + p_tokens > cap_tpm then
    raise exception using errcode='P0001',message='ai_quota_reached';
  end if;
  -- App-side Almaty ceilings remain a separate constraint. Preserve 15 slots
  -- for non-student app traffic rather than promise 15 to each student.
  return query select cap_rpd,greatest(0,least(75,cap_rpd-15)),15;
end
$groq$;
revoke all on function smartcampus_private.ordinary_groq_gate(uuid,integer)
  from public, anon, authenticated, service_role;

-- Maintain both the service and actor-constrained versions. Fresh installs
-- provision the private copies from public afterward; upgraded installs
-- are patched in place. Anchor checks refuse unknown routine definitions.
do $replace$
declare
  routine regprocedure;
  def text;
  scalar text;
  anchor text;
  old_cases constant text[] := array[
    '  v_now timestamptz;',
    '  v_actor_daily_limit := case ',
    'when ''registered'' then 90',
    'when ''registered'' then 6',
    'if v_global_count >= 110 or'
  ];
begin
  foreach routine in array array[
    'public.reserve_ai(uuid,text,uuid,integer)'::regprocedure,
    'public.begin_ai_send(uuid)'::regprocedure,
    to_regprocedure('smartcampus_private.reserve_ai(uuid,text,uuid,integer)'),
    to_regprocedure('smartcampus_private.begin_ai_send(uuid)')
  ] loop
    continue when routine is null;
    if (select pg_get_userbyid(proowner)<>current_user from pg_catalog.pg_proc where oid=routine) then
      raise exception 'Unreviewed ordinary budget function owner for %',routine;
    end if;
    def:=pg_get_functiondef(routine);
    foreach anchor in array old_cases loop
      if cardinality(string_to_array(def,anchor))<>2 then
        raise exception 'Unexpected ordinary budget anchor in %',routine;
      end if;
    end loop;
    if position('smartcampus_private.ai_counted(ledger)' in def)=0
       or position('ai:admission:global' in def)=0 then
      raise exception 'Expected quota lock/predicate not found in %',routine;
    end if;
    scalar := case when position('p_reserved_tokens integer' in def)>0
                    then 'p_reserved_tokens' else 'v_row.reserved_tokens' end;
    def:=replace(def,old_cases[1],old_cases[1]||E'\n  v_groq record;');
    def:=replace(def,old_cases[2], '  select * into strict v_groq from '
      ||'smartcampus_private.ordinary_groq_gate(p_operation_id,'||scalar||');'
      ||E'\n'||old_cases[2]);
    def:=replace(def,old_cases[3],'when ''registered'' then v_groq.registered_daily');
    def:=replace(def,old_cases[4],'when ''registered'' then v_groq.personal_daily');
    def:=replace(def,old_cases[5],'if v_global_count >= v_groq.global_daily or');
    execute def;
  end loop;
end
$replace$;

create or replace function smartcampus_private.chat_usage()
returns table(used integer, daily_limit integer, resets_at timestamptz, server_time timestamptz)
language sql stable security definer set search_path='' as $usage$
  with today as (select (statement_timestamp() at time zone 'Asia/Almaty')::date as day)
  select (select count(*)::integer from public.ai_usage_ledger l
          where l.actor_class='registered' and l.subject_key=auth.uid()
            and coalesce(l.dispatch_almaty_day,l.almaty_day)=today.day
            and smartcampus_private.ai_counted(l)),
         case when p.enforced then 15 else 6 end,
         (today.day+1)::timestamp at time zone 'Asia/Almaty',statement_timestamp()
  from today cross join smartcampus_private.ordinary_groq_policy p
  where p.singleton and current_setting('role',true)='smartcampus_workspace_api'
    and public.current_user_has_active_consent()
$usage$;
commit;
