-- Dormant owner-forward operation. Never part of ordinary migrations or Preview.
-- Match the live reserve ABI/preimage; leave all upstream counters and limits alone.
begin;
set local lock_timeout='3s';
set local statement_timeout='15s';
do $guard$
begin
 if current_setting('smartcampus.cf_fair_share_install_ref',true)
      is distinct from 'xfixvobhhzdvxajjwjlj'
    or to_regclass('smartcampus_private.production_admission') is null
    or to_regclass('smartcampus_private.preview_route_receipts') is not null
    or not exists(select from smartcampus_private.production_admission
        where singleton and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
    or to_regclass('smartcampus_personal.activation') is null
    or (select encode(sha256(convert_to(p.prosrc,'UTF8')),'hex') from pg_proc p
        where p.oid=to_regprocedure('smartcampus_private.assistant_reserve_external(uuid,text,text,text,text,integer,integer)'))
       is distinct from '462d61a2d0698e58f04bd4666d1afb8c812c8ec4e4ce4a40ddfca0c09967a26b'
 then raise exception using errcode='42501',message='cf_fair_share_exact_production_preimage_required'; end if;
end $guard$;

create table smartcampus_private.cf_fair_share_v1_config (
 singleton boolean primary key default true check(singleton),
 enabled boolean not null default false,
 student_percent smallint not null default 90 check(student_percent between 50 and 100)
);
insert into smartcampus_private.cf_fair_share_v1_config default values;
create table smartcampus_private.cf_fair_share_v1_windows (
 window_start timestamptz primary key check(window_start=date_trunc('day',window_start,'UTC')),
 eligible_high_water bigint not null check(eligible_high_water>=0),
 ceiling_units bigint not null check(ceiling_units between 1 and 7000),
 student_percent smallint not null check(student_percent between 50 and 100)
);
-- Reviewed non-personal classification, not a spend ledger. Populate only
-- individually verified QA/operator accounts not already classified in the DB.
create table smartcampus_private.cf_fair_share_v1_exclusions (
 owner_key uuid primary key references public.auth_profiles(owner_key) on delete cascade
);
alter table smartcampus_private.cf_fair_share_v1_config enable row level security;
alter table smartcampus_private.cf_fair_share_v1_windows enable row level security;
alter table smartcampus_private.cf_fair_share_v1_exclusions enable row level security;
revoke all on smartcampus_private.cf_fair_share_v1_config,
 smartcampus_private.cf_fair_share_v1_windows,smartcampus_private.cf_fair_share_v1_exclusions
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
alter table smartcampus_private.assistant_attempts add column cf_fair_share_burst boolean not null default false
 check(not cf_fair_share_burst or provider='cloudflare');
-- Existing capacity index has quota_scope before sent_at. This scan counts
-- every CF scope against the same global envelope, even after policy rotation.
create index cf_fair_share_v1_attempt_day_idx
 on smartcampus_private.assistant_attempts(sent_at) where provider='cloudflare';

create function smartcampus_private.cf_fair_share_v1_nonstudent(p_owner uuid)
returns boolean language sql stable set search_path='' as $$
 select exists(select from public.auth_profiles p where p.owner_key=p_owner
                  and (p.is_admin or p.account_class<>'registered'))
    or exists(select from public.operator_acl a where a.owner_key=p_owner)
    or exists(select from smartcampus_private.workspace_owner o where o.owner_key=p_owner)
    or exists(select from smartcampus_private.launch_participants l where l.owner_key=p_owner)
    or exists(select from smartcampus_private.assistant_allowlist l where l.owner_key=p_owner and l.synthetic)
    or exists(select from smartcampus_private.assistant_synthetic_documents s where s.owner_key=p_owner)
    or exists(select from smartcampus_private.cf_fair_share_v1_exclusions e where e.owner_key=p_owner)
$$;

-- Current verified registration cohort, not activity, sessions, or AI opt-in.
-- An actor has had to complete the real production membership and signup gates.
create function smartcampus_private.cf_fair_share_v1_students(p_at timestamptz)
returns table(owner_key uuid) language sql stable set search_path='' as $$
 select m.owner_key
 from public.producer_instance_release producer
 join public.workspace_release_registry r using(release_id)
 join public.workspace_release_accounts m using(workspace_id)
 join public.signup_admissions a on a.identity_key=m.owner_key
 join public.auth_profiles p on p.owner_key=m.owner_key
 join auth.users u on u.id=m.owner_key
 join smartcampus_private.production_admission admission on admission.singleton
 where producer.singleton and r.release_id=public.current_verified_producer_release()
   and admission.mode in ('open','existing')
   and a.state='admitted' and a.admitted_at<=p_at and m.verified_at<=p_at
   and p.account_class='registered' and p.account_status='active' and not p.is_admin
   and u.email_confirmed_at<=p_at and u.deleted_at is null
   and (u.banned_until is null or u.banned_until<=p_at)
   and exists(select from auth.identities g where g.user_id=u.id and g.provider='google'
       and g.identity_data->'email_verified'='true'::jsonb
       and lower(g.identity_data->>'email')=lower(u.email)
       and nullif(g.identity_data->>'sub','') is not null)
   and not exists(select from auth.identities g where g.user_id=u.id and g.provider not in ('email','google'))
   and not smartcampus_private.cf_fair_share_v1_nonstudent(m.owner_key)
   and not exists(select from smartcampus_private.workspace_owner o where o.google_email=lower(u.email))
   and not exists(select from smartcampus_private.launch_participants l where l.google_email=lower(u.email))
$$;

create function smartcampus_private.cf_fair_share_v1_current_ceiling(p_at timestamptz)
returns bigint language sql stable set search_path='' as $$
 select least(p.units_day,7000)::bigint
 from smartcampus_private.assistant_provider_policy p
 join smartcampus_personal.activation x on x.singleton
 where p.provider='cloudflare' and p.model='@cf/zai-org/glm-4.7-flash'
   and p.operator='cloudflare' and p.quota_scope='cloudflare-free'
   and p.recipient_id='cloudflare.glm47.flash.production-v1'
   and not p.synthetic_only and p.approved and p.verified_free and p.privacy_verified and p.account_verified
   and p.valid_until>p_at and p.units_day>0
   and x.phase='active' and x.allow_cloudflare and x.valid_until>p_at
   and smartcampus_personal.lane_open('cloudflare')
$$;

-- Caller holds the existing CF/global advisory lock. Keep the low-water
-- ceiling and high-water N across delete/ban/rollout changes in this window.
create function smartcampus_private.cf_fair_share_v1_observe(p_at timestamptz,p_cap bigint)
returns void language sql volatile set search_path='' as $$
 insert into smartcampus_private.cf_fair_share_v1_windows as w
    (window_start,eligible_high_water,ceiling_units,student_percent)
 select date_trunc('day',p_at,'UTC'),(select count(*) from smartcampus_private.cf_fair_share_v1_students(p_at)),
   p_cap,c.student_percent from smartcampus_private.cf_fair_share_v1_config c where c.singleton and c.enabled
   and p_at<=clock_timestamp() and date_trunc('day',p_at,'UTC')=date_trunc('day',clock_timestamp(),'UTC')
 on conflict(window_start) do update
 set eligible_high_water=greatest(w.eligible_high_water,excluded.eligible_high_water),
     ceiling_units=least(w.ceiling_units,excluded.ceiling_units)
$$;

-- On actual first admission, preserve the denominator even if the actor
-- disappears before the next request. No new membership writer or signup gate.
create function smartcampus_private.cf_fair_share_v1_on_membership()
returns trigger language plpgsql security definer set search_path='' as $$
declare at_time timestamptz; cap bigint;
begin
 if not exists(select from smartcampus_private.cf_fair_share_v1_config where singleton and enabled)
 then return new; end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 at_time:=clock_timestamp();
 cap:=smartcampus_private.cf_fair_share_v1_current_ceiling(at_time);
 if cap is not null and exists(select from smartcampus_private.cf_fair_share_v1_students(at_time) s
   where s.owner_key=new.owner_key)
 then perform smartcampus_private.cf_fair_share_v1_observe(at_time,cap); end if;
 return new;
end $$;
create trigger cf_fair_share_v1_on_membership after insert on public.workspace_release_accounts
 for each row execute function smartcampus_private.cf_fair_share_v1_on_membership();

-- Control-plane cap writes should already own the existing quota lock.
-- If a competing writer has it, abort the cap mutation rather than acquire
-- a conflicting lock while this UPDATE holds a policy row (no deadlock wait).
create function smartcampus_private.cf_fair_share_v1_on_policy()
returns trigger language plpgsql security definer set search_path='' as $$
declare t timestamptz; cap bigint;
begin
 if new.provider<>'cloudflare' or new.model<>'@cf/zai-org/glm-4.7-flash'
    or not exists(select from smartcampus_private.cf_fair_share_v1_config where singleton and enabled)
 then return new; end if;
 if not pg_catalog.pg_try_advisory_xact_lock(11706031,1) then
   raise exception using errcode='40001',message='cf_policy_change_requires_quota_lock';
 end if;
 t:=clock_timestamp(); cap:=smartcampus_private.cf_fair_share_v1_current_ceiling(t);
 if cap is not null then perform smartcampus_private.cf_fair_share_v1_observe(t,cap); end if;
 return new;
end $$;
create trigger cf_fair_share_v1_on_policy after update of units_day,valid_until on smartcampus_private.assistant_provider_policy
 for each row execute function smartcampus_private.cf_fair_share_v1_on_policy();

-- Derived view over the EXISTING attempt rows. p_new is the as-yet uncommitted
-- native attempt; include it in reconciliation against provider gross, but not
-- personal/shared usage before evaluating its proposed allocation.
create function smartcampus_private.cf_fair_share_v1_measure(
 p_actor uuid,p_at timestamptz,p_cap bigint,p_new uuid
)
returns table(eligible boolean,entitlement bigint,spent bigint,held bigint,
             gross bigint,ceiling bigint,burst_used bigint,burst_pool bigint,actor_burst boolean)
language sql stable set search_path='' as $$
 with clock as (select date_trunc('day',p_at,'UTC') as lo),
 students as materialized (select owner_key from smartcampus_private.cf_fair_share_v1_students(p_at)),
 bounds as (
   select c.lo,w.ceiling_units as cap,w.eligible_high_water as n,w.student_percent
   from clock c cross join smartcampus_private.cf_fair_share_v1_config cfg
   join smartcampus_private.cf_fair_share_v1_windows w on w.window_start=c.lo
   where cfg.singleton and cfg.enabled and w.ceiling_units<=p_cap
    and w.eligible_high_water>=(select count(*) from students)
 ), limits as (
   select b.*,b.cap*b.student_percent/100 as base,
     (b.cap*b.student_percent/100)/greatest(b.n,1) as share
   from bounds b
 ), attempts as materialized (
   select o.owner_key,a.operation_id,a.actual_units,a.reserved_units,a.cf_fair_share_burst
   from clock c cross join smartcampus_private.assistant_attempts a
   join smartcampus_private.assistant_operations o on o.id=a.operation_id
   where a.provider='cloudflare' and a.sent_at>=c.lo and a.sent_at<c.lo+interval '24 hours'
     -- Confirmed pre-wire reversals are the only fully refundable records.
     and not (a.dispatch_marked_at is null and a.status='rejected'
               and a.error_class is not distinct from 'not_dispatched')
 ), provider_gross as (
   select coalesce(sum(d.reserved_units),0)::bigint as units
   from clock c cross join smartcampus_private.assistant_usage_daily d
   where d.provider='cloudflare' and d.resource='neurons' and d.window_start=c.lo
 ), charges as (
   select a.owner_key,coalesce(sum(a.actual_units),0)::bigint as spent,
     coalesce(sum(a.reserved_units) filter(where a.actual_units is null),0)::bigint as held,
     bool_or(a.cf_fair_share_burst) as burst
   from attempts a where a.operation_id is distinct from p_new group by a.owner_key
 )
 select exists(select from students s where s.owner_key=p_actor),
   l.share,coalesce(w.spent,0),coalesce(w.held,0),g.units,l.cap,
   -- Native gross is cumulative. Unknown/erased accounting is never refunded
   -- or mistaken for a student's spend. It consumes the operational pool.
   greatest(0,g.units-coalesce((select sum(greatest(a.reserved_units,coalesce(a.actual_units,0)))
     from attempts a),0))::bigint
   +coalesce((select sum(greatest(0,q.spent+q.held-
         case when s.owner_key is not null then l.share else 0 end))
      from charges q left join students s using(owner_key)),0)::bigint,
   l.cap-l.base,coalesce(w.burst,false)
 from limits l cross join provider_gross g left join charges w on w.owner_key=p_actor
$$;

-- Same ABI, authenticated actor proof, consent, lock order, and ABI-preserving
-- CREATE OR REPLACE. Rejecting fair-share rolls the reservation, request and
-- token buckets back together inside the nested block.
create or replace function smartcampus_private.assistant_reserve_external(
  p_operation uuid,p_provider text,p_model text,p_notice_version text,p_source_fingerprint text,
  p_input integer,p_output integer)
returns text language plpgsql security definer set search_path='' as $$
declare
  actor uuid:=auth.uid();
  first_before timestamptz;
  consent_at timestamptz;
  result text;
  at_time timestamptz;
  cap bigint;
  v_attempt smartcampus_private.assistant_attempts%rowtype;
  m record;
  delta bigint;
  fair_share_enabled boolean:=false;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api' and actor is not null
      and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  select first_sent_at,consent_epoch into first_before,consent_at
    from smartcampus_private.assistant_operations
    where id=p_operation and owner_key=actor for update;
  if not found then return 'resource_missing'; end if;
  if consent_at is null or not exists (
    select 1 from smartcampus_private.assistant_consents a where a.owner_key=actor
      and a.notice_version=p_notice_version and a.revoked_at is null and a.accepted_at=consent_at
  ) then return 'assistant_consent_required'; end if;
  -- Durable observation belongs outside the reservation's nested
  -- rollback. For native denials the server may commit observation only
  -- after a known prewire result, never infer dispatch from this marker.
  if p_provider='cloudflare' and exists(select from smartcampus_private.cf_fair_share_v1_config
       where singleton and enabled for share) then
    fair_share_enabled:=true;
    at_time:=clock_timestamp();
    cap:=smartcampus_private.cf_fair_share_v1_current_ceiling(at_time);
    if cap is null or p_model is distinct from '@cf/zai-org/glm-4.7-flash' then return 'assistant_disabled'; end if;
    perform smartcampus_private.cf_fair_share_v1_observe(at_time,cap);
    perform set_config('smartcampus.cf_fair_share_v1_observed','1',true);
  end if;
  begin
    result:=smartcampus_private.assistant_reserve_external_held(
      p_operation,p_provider,p_model,p_notice_version,p_source_fingerprint,p_input,p_output);
    if result is distinct from 'ok' then return result; end if;
    if fair_share_enabled then
      if date_trunc('day',clock_timestamp(),'UTC')<>date_trunc('day',at_time,'UTC') then
       raise exception using errcode='PZB01',message='assistant_disabled'; end if;
      select * into strict v_attempt from smartcampus_private.assistant_attempts ar
        where ar.operation_id=p_operation and ar.provider=p_provider;
      if cap is null or v_attempt.quota_scope<>'cloudflare-free' or v_attempt.model<>'@cf/zai-org/glm-4.7-flash'
         or date_trunc('day',v_attempt.sent_at,'UTC')<>date_trunc('day',at_time,'UTC')
      then raise exception using errcode='PZB01',message='assistant_disabled'; end if;
      select * into m from smartcampus_private.cf_fair_share_v1_measure(actor,at_time,cap,p_operation);
      if not found then raise exception using errcode='PZB01',message='assistant_personal_budget_limit'; end if;
      if m.gross>m.ceiling then
        raise exception using errcode='PZB01',message='skipped_daily_limit';
      end if;
      if m.eligible then
        delta:=v_attempt.reserved_units-least(v_attempt.reserved_units,greatest(0,m.entitlement-m.spent-m.held));
        if delta>0 then
          if m.actor_burst or delta>greatest(0,m.burst_pool-m.burst_used) then
            raise exception using errcode='PZB01',message='assistant_personal_budget_limit';
          end if;
          update smartcampus_private.assistant_attempts set cf_fair_share_burst=true
            where (operation_id,attempt_no)=(v_attempt.operation_id,v_attempt.attempt_no);
        end if;
      elsif not smartcampus_private.cf_fair_share_v1_nonstudent(actor)
         or v_attempt.reserved_units>greatest(0,m.burst_pool-m.burst_used) then
        raise exception using errcode='PZB01',message='assistant_personal_budget_limit';
      end if;
    end if;
    update smartcampus_private.assistant_operations set first_sent_at=first_before
    where id=p_operation and owner_key=actor;
    return result;
  exception when sqlstate 'PZB01' then return sqlerrm;
  end;
end
$$;

-- Status is advisory only. Check the same conservative request and input
-- buckets for known exhaustion before advertising a positive percentage.
create function smartcampus_private.cf_fair_share_v1_provider_room(p_at timestamptz)
returns boolean language sql stable set search_path='' as $$
 select exists(
   select from smartcampus_private.assistant_provider_policy p
   where p.provider='cloudflare' and p.model='@cf/zai-org/glm-4.7-flash'
     and p.quota_scope='cloudflare-free'
     and (p.requests_day is null or p.requests_day>coalesce((
       select sum(q.reserved_units) from smartcampus_private.assistant_usage_daily q
       where q.provider='cloudflare' and q.resource='requests'
         and q.window_start>=date_trunc('day',p_at,'UTC')),0))
     and (p.requests_minute is null or p.requests_minute>coalesce((
       select sum(q.reserved_units) from smartcampus_private.assistant_usage_daily q
       where q.provider='cloudflare' and q.resource='requests_minute'
         and q.window_start>=date_trunc('minute',p_at,'UTC')-interval '1 minute'),0))
     and (p.input_tokens_minute is null or p.input_tokens_minute>coalesce((
       select sum(q.reserved_units) from smartcampus_private.assistant_usage_daily q
       where q.provider='cloudflare' and q.resource='input_tokens_minute'
         and q.window_start>=date_trunc('minute',p_at,'UTC')-interval '1 minute'),0)))
$$;

-- Own meter only, never another student's identity, share inputs, or ledger.
-- A null response means legacy/dormant/non-student; no pretend balance for
-- stale proof or no AI consent. Host eligibility stays an additional app gate.
create function smartcampus_private.api_cf_fair_share_v1(p_notice text)
returns jsonb language plpgsql volatile security definer set search_path='' as $$
declare actor uuid:=auth.uid(); at_time timestamptz;
  cap bigint; m record; provider_room boolean; available_burst boolean; remaining bigint;
  reset_iso text;

begin
 if not coalesce(current_setting('role',true)='smartcampus_workspace_api' and actor is not null
      and public.current_user_has_active_consent(),false) then
   raise exception using errcode='42501',message='actor_required';
 end if;
 if not exists(select from smartcampus_private.cf_fair_share_v1_config where singleton and enabled)
    or smartcampus_private.cf_fair_share_v1_nonstudent(actor) then return null; end if;
 -- Persist a real current denominator before exposing even the first GET.
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 at_time:=clock_timestamp();
 reset_iso:=to_char(((date_trunc('day',at_time,'UTC')+interval '24 hours') at time zone 'UTC'),
     'YYYY-MM-DD"T"HH24:MI:SS"Z"');
 if not (exists(select from smartcampus_private.assistant_consents c where c.owner_key=actor and c.revoked_at is null
       and c.notice_version=p_notice and 'cloudflare.glm47.flash.production-v1'=any(c.recipients))
     and exists(select from smartcampus_private.assistant_config c where c.config_key=1 and c.rollout='all'))
 then return jsonb_build_object('version',1,'provider','cloudflare','resource','neurons','state','unavailable',
     'remaining_percent',null,'entitlement_units',null,'accounted_units',null,'held_units',null,
     'shared_burst_available',false,'resets_at',reset_iso); end if;
 cap:=smartcampus_private.cf_fair_share_v1_current_ceiling(at_time);
 if cap is not null then
   perform smartcampus_private.cf_fair_share_v1_observe(at_time,cap);
   select * into m from smartcampus_private.cf_fair_share_v1_measure(actor,at_time,cap,null);
   if found and m.eligible then
     remaining:=greatest(0,m.entitlement-m.spent-m.held);
     provider_room:=m.gross<m.ceiling and smartcampus_private.cf_fair_share_v1_provider_room(at_time);
     available_burst:=provider_room and not m.actor_burst and m.burst_used<m.burst_pool;
     return jsonb_build_object('version',1,'provider','cloudflare','resource','neurons',
       'state',case when provider_room and (remaining>0 or available_burst) then 'available' else 'limited' end,
       'remaining_percent',least(100,100*remaining/greatest(1,m.entitlement)),
       'entitlement_units',m.entitlement,'accounted_units',m.spent,'held_units',m.held,
       'shared_burst_available',available_burst,'resets_at',reset_iso);
   end if;
 end if;
 return jsonb_build_object('version',1,'provider','cloudflare','resource','neurons','state','unavailable',
     'remaining_percent',null,'entitlement_units',null,'accounted_units',null,'held_units',null,
     'shared_burst_available',false,'resets_at',reset_iso);
end $$;

revoke all on function smartcampus_private.cf_fair_share_v1_nonstudent(uuid),
 smartcampus_private.cf_fair_share_v1_students(timestamptz),
 smartcampus_private.cf_fair_share_v1_current_ceiling(timestamptz),
 smartcampus_private.cf_fair_share_v1_observe(timestamptz,bigint),
 smartcampus_private.cf_fair_share_v1_on_membership(),
 smartcampus_private.cf_fair_share_v1_on_policy(),
 smartcampus_private.cf_fair_share_v1_measure(uuid,timestamptz,bigint,uuid),
 smartcampus_private.cf_fair_share_v1_provider_room(timestamptz),
 smartcampus_private.api_cf_fair_share_v1(text)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function smartcampus_private.api_cf_fair_share_v1(text) to smartcampus_workspace_api;
commit;
