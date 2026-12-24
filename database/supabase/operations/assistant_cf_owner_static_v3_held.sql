-- HELD: additive static-owner Free scope, no automatic activation.
-- Requires exact reviewed current target, freshly verified initial V2 receipt,
-- exclusive production inference writer and permanently fenced/drained Preview.
-- No recurring subscription checks while the owner explicitly preserves Free.
begin;
set local lock_timeout='3s';
set local statement_timeout='20s';
do $guard$
declare v record;
begin
 if current_user<>'postgres'
  or current_setting('smartcampus.cf_static_v3_install_ref',true) is distinct from 'xfixvobhhzdvxajjwjlj'
  or not exists(select from smartcampus_private.production_admission where singleton
       and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
  or to_regclass('smartcampus_private.preview_route_receipts') is not null
  or to_regclass('smartcampus_private.standing_cf_static_v3_scope') is not null
  or not exists(select from smartcampus_private.standing_cf_v2_binding b
      where singleton and smartcampus_private.standing_cf_v2_mounted(b))
 then raise exception using errcode='42501',message='static_cf_v3_exact_target_required';end if;
 perform pg_advisory_xact_lock(11706031,1);
 if exists(select from smartcampus_private.assistant_operations where state in ('pending','sending'))
  or exists(select from smartcampus_private.assistant_attempts where status='sending')
  or exists(select from public.ai_usage_ledger where state in ('reserved','sending'))
 then raise exception using errcode='42501',message='static_cf_v3_install_drain_required';end if;
 for v in select * from (values
('smartcampus_private.standing_cf_day_v2_current(text,text,text,bigint,bigint,bigint,bigint)','4c54d4e261c8fa0f86ad1c2269a740de6e8b55ad7cfc34736e17c0cfd969ddd4',true,true,false,'v'),
('smartcampus_private.read_standing_cf_day_v2(text,bigint,bigint)','1779e67d170097d2d9b5ade45741d9cbfaa6b33b738da141d9206bf17f931960',true,true,false,'s'),
('smartcampus_private.apply_standing_cf_day_v2(jsonb)','3b776202b10860b86178ba0927941ad14082fbc83bda64dee2cbef17b78c498b',true,false,true,'v'),
('smartcampus_private.invalidate_standing_cf_day_v2(text,bigint,text,text)','d900ce407b8b2a434fa93efd8e3d34418701fcd183d438c5235976c9d881df98',true,false,true,'v'),
('smartcampus_private.cf_fair_share_v1_current_ceiling(timestamptz)','adbc839e7db179b03acedf2dfe7b08096c4cbbbb5bf18265bcd77a399fc894bd',false,false,false,'s'),
('smartcampus_private.assistant_reserve_external(uuid,text,text,text,text,integer,integer)','0876782af5d5dc4e21cf3a38ecca6157db8851d5f61cc6d0ae08724c48c5f008',true,true,false,'v'),
('smartcampus_private.cf_fair_share_v1_measure(uuid,timestamptz,bigint,uuid)','650bcda7e81b447d032b86c317b159736996e40fc71e87f674d27ca67ccf4943',false,false,false,'s')
,
 ('smartcampus_private.assistant_mark_with_personal(uuid,text,text,text,text,text,text,bigint,bigint,bigint)','cdb4ae4b9c643e0b8276bec515b4b88b7e9afe145e229c27b4abb943ce7cc628',true,true,false,'v'),
 ('smartcampus_private.assistant_check_personal_launch(uuid,text,text,text,text,text,text,text,bigint,bigint,bigint)','e1ed59170c790da227fa2a07a15ec005e4c234c205034453c14ff5ac4ccacee8',true,true,false,'v')
 ) x(signature,body_sha,definer,api,operator,volatility) loop
   if not exists(select from pg_proc p where p.oid=to_regprocedure(v.signature)
     and encode(sha256(convert_to(p.prosrc,'UTF8')),'hex')=v.body_sha
     and p.proowner='postgres'::regrole and p.proconfig=array['search_path=""']
     and p.prosecdef=v.definer and p.provolatile::text=v.volatility
     and has_function_privilege('smartcampus_workspace_api',p.oid,'EXECUTE')=v.api
     and has_function_privilege('smartcampus_cf_day_v2_writer',p.oid,'EXECUTE')=v.operator
     and not has_function_privilege('anon',p.oid,'EXECUTE')
     and not has_function_privilege('authenticated',p.oid,'EXECUTE')
     and not has_function_privilege('service_role',p.oid,'EXECUTE'))
    then raise exception using errcode='42501',message='static_cf_v3_native_preimage'; end if;
 end loop;
 -- Fair-share wrapper MUST be only learner-facing reservation function.
 if has_function_privilege('smartcampus_workspace_api',
      to_regprocedure('smartcampus_private.assistant_reserve_external_held(uuid,text,text,text,text,integer,integer)'), 'EXECUTE')
    or has_function_privilege('authenticated',
      to_regprocedure('smartcampus_private.assistant_reserve_external_held(uuid,text,text,text,text,integer,integer)'), 'EXECUTE')
 then raise exception using errcode='42501',message='static_cf_v3_held_acl';end if;
end $guard$;

-- An immutable owner selection for an exact signed release. Historical V2
-- subscription proofs remain honest and untouched. Absence selects V2;
-- a selected static scope NEVER falls back to V2 when expired/invalidated.
create table smartcampus_private.standing_cf_static_v3_scope (
 deployment_id text not null, issue_sequence bigint not null,revoke_sequence bigint not null,
 account_id text not null, seed_generation bigint not null, witness_generation bigint not null,
 accepted_at timestamptz not null, expires_at timestamptz not null,
 seed_day_start timestamptz not null check(seed_day_start=date_trunc('day',seed_day_start,'UTC')),
 frozen_prod_carry bigint not null check(frozen_prod_carry between 927 and 10000),
 max_prod_units bigint not null check(max_prod_units between 1 and 7000),
 frozen_preview_upper bigint not null check(frozen_preview_upper between 0 and 10000),
 owner_assurance_sha256 text not null check(owner_assurance_sha256 ~ '^[a-f0-9]{64}$' and owner_assurance_sha256<>repeat('0',64)),
 preview_fence_sha256 text not null check(preview_fence_sha256 ~ '^[a-f0-9]{64}$' and preview_fence_sha256<>repeat('0',64)),
 primary key(deployment_id,issue_sequence,revoke_sequence),
 foreign key(deployment_id,issue_sequence,revoke_sequence)
   references smartcampus_private.standing_cf_v2_scope(deployment_id,issue_sequence,revoke_sequence),
 foreign key(account_id,seed_generation)
   references smartcampus_private.standing_cf_v2_days(account_id,generation),
 check(accepted_at<expires_at and expires_at<=accepted_at+interval '8 days')
);
alter table smartcampus_private.standing_cf_static_v3_scope enable row level security;
revoke all on smartcampus_private.standing_cf_static_v3_scope from
 public,anon,authenticated,service_role,smartcampus_workspace_api,smartcampus_cf_day_v2_writer;
create trigger standing_cf_static_v3_history before update or delete or truncate
 on smartcampus_private.standing_cf_static_v3_scope for each statement
 execute function smartcampus_private.keep_assistant_release_approval_history();

-- Account-wide day low-water, independent of optional fair share.
create table smartcampus_private.standing_cf_static_v3_windows (
 account_id text not null check(account_id ~ '^[a-f0-9]{32}$'),
 day_start timestamptz not null check(day_start=date_trunc('day',day_start,'UTC')),
 ceiling_units bigint not null check(ceiling_units between 0 and 7000),
 primary key(account_id,day_start)
);
alter table smartcampus_private.standing_cf_static_v3_windows enable row level security;
revoke all on smartcampus_private.standing_cf_static_v3_windows from
 public,anon,authenticated,service_role,smartcampus_workspace_api,smartcampus_cf_day_v2_writer;

create function smartcampus_private.standing_cf_static_v3_selected(p_deployment text,p_issue bigint,p_revoke bigint)
returns boolean language sql stable set search_path='' as $$
 select exists(select from smartcampus_private.standing_cf_static_v3_scope z
 where (z.deployment_id,z.issue_sequence,z.revoke_sequence)=(p_deployment,p_issue,p_revoke))
$$;

-- A negative observation, if explicitly received despite no recurrent
-- observer, remains sticky. Lack of recurring evidence is not plan drift.
-- No learner or app role can write these immutable receipt tables.
create function smartcampus_private.standing_cf_static_v3_negative(
 p_deployment text,p_issue bigint,p_revoke bigint)
returns boolean language sql stable set search_path='' as $$
 select exists(select from smartcampus_private.standing_cf_v2_invalidations i
 join smartcampus_private.standing_cf_v2_days d on (d.account_id,d.generation)=(i.account_id,i.generation)
 where (d.deployment_id,d.issue_sequence,d.revoke_sequence)=(p_deployment,p_issue,p_revoke)
 and i.reason<>'evidence_unavailable')
$$;

-- Same UTC native ledger as V2. Reserve the entire final observed Preview
-- gross+carry AGAIN each UTC day; this deliberately over-reserves and
-- requires its actual account inference writer remain fenced until expiry.
-- Sum late/uncertain prior production gross, including amounts above estimate.
-- No resetting counters/unknown cost or claiming an external balance.
-- Account-scoped carry persists even if the active deployment/mode changes.
-- Compare under the quota lock at static wire admission and any subsequent
-- observed V2 positive write. No user identity, no estimated release.
create function smartcampus_private.standing_cf_static_v3_prod_exposure(
 z smartcampus_private.standing_cf_static_v3_scope,p_at timestamptz)
returns numeric language sql stable set search_path='' as $$
 select (z).frozen_prod_carry+coalesce((select
         sum(greatest(a.reserved_units,coalesce(a.actual_units,0))::numeric)
         from smartcampus_private.assistant_attempts a where a.provider='cloudflare'
         and a.dispatch_marked_at>=(z).seed_day_start and a.dispatch_marked_at<date_trunc('day',p_at,'UTC')
         and (a.status in ('sending','uncertain') or a.actual_units is null
              or a.settled_at>=date_trunc('day',p_at,'UTC') or a.settled_at is null)),0)
       -- Account deletion cascades attempt rows, not the aggregate meter.
       -- Charge unattributed prior-day gross as possible unresolved carry;
       -- only known still-present attempt reserves may offset this gap.
       +coalesce((select sum(greatest(0,u.gross-coalesce((select
          sum(greatest(a.reserved_units,coalesce(a.actual_units,0))::numeric) from smartcampus_private.assistant_attempts a
          where a.provider='cloudflare' and a.sent_at>=u.day_start
            and a.sent_at<u.day_start+interval '24 hours'
            and not (a.dispatch_marked_at is null and a.status='rejected'
                       and a.error_class is not distinct from 'not_dispatched')),0)))
         from (select ad.window_start as day_start,sum(ad.reserved_units::numeric) as gross
          from smartcampus_private.assistant_usage_daily ad
          where ad.provider='cloudflare' and ad.resource='neurons'
           and ad.window_start>=(z).seed_day_start and ad.window_start<date_trunc('day',p_at,'UTC')
          group by ad.window_start) u),0)
 where p_at>=(z).accepted_at
$$;

create function smartcampus_private.standing_cf_static_v3_cap(p_at timestamptz)
returns bigint language sql stable set search_path='' as $$
 select greatest(0,least(z.max_prod_units::numeric,7000::numeric,
     10000::numeric-300-z.frozen_preview_upper-
       smartcampus_private.standing_cf_static_v3_prod_exposure(z,p_at),
     coalesce((select min(d.prod_total)::numeric from smartcampus_private.standing_cf_v2_days d
       where d.account_id=z.account_id and d.day_start=date_trunc('day',p_at,'UTC')),7000),
     coalesce((select fs.ceiling_units::numeric from smartcampus_private.cf_fair_share_v1_windows fs
       where fs.window_start=date_trunc('day',p_at,'UTC')),7000),
     coalesce((select h.ceiling_units::numeric from smartcampus_private.standing_cf_static_v3_windows h
       where h.account_id=z.account_id and h.day_start=date_trunc('day',p_at,'UTC')),7000)))::bigint
 from smartcampus_private.standing_cf_static_v3_scope z
 join smartcampus_private.standing_cf_v2_scope s using(deployment_id,issue_sequence,revoke_sequence)
 join smartcampus_personal.activation x on x.singleton
    and (x.deployment,x.issue_seq,x.revoke_seq)=(z.deployment_id,z.issue_sequence,z.revoke_sequence)
 where x.phase='active' and x.allow_cloudflare and not x.allow_groq
 and x.valid_until>p_at and z.expires_at>p_at and p_at>=z.accepted_at
$$;

-- New-wire-only budget guard, not settlement/publication. Existing reserve,
-- marker and near-wire functions call under the same quota advisory lock.
-- Late actuals can lower cap after reserve: deny new wire even for held ops.
-- Persist zero ceiling when exhausted, no cap increase within the UTC day.
create function smartcampus_private.standing_cf_static_v3_wire_room()
returns boolean language plpgsql volatile security invoker set search_path='' as $$
declare t timestamptz; d timestamptz; cap bigint; gross numeric;
 x smartcampus_personal.activation%rowtype;
 z smartcampus_private.standing_cf_static_v3_scope%rowtype;
begin
 -- Non-static call is pure and does not introduce new legacy lock order.
 select * into x from smartcampus_personal.activation where singleton;
 if not found or not smartcampus_private.standing_cf_static_v3_selected(x.deployment,x.issue_seq,x.revoke_seq)
 then return true;end if;
 perform pg_advisory_xact_lock(11706031,1);
 select * into x from smartcampus_personal.activation where singleton for share;
 if not found or not smartcampus_private.standing_cf_static_v3_selected(x.deployment,x.issue_seq,x.revoke_seq)
 then return false;end if; -- a racing transition cannot authorize a stale wire.
 t:=clock_timestamp();d:=date_trunc('day',t,'UTC');
 if t>=d+interval '24 hours'-interval '3 minutes' then return false;end if;
 select * into z from smartcampus_private.standing_cf_static_v3_scope r
 where (r.deployment_id,r.issue_sequence,r.revoke_sequence)=(x.deployment,x.issue_seq,x.revoke_seq);
 if not found then return false;end if;
 cap:=smartcampus_private.standing_cf_static_v3_cap(t);
 if cap is null or date_trunc('day',clock_timestamp(),'UTC')<>d then return false;end if;
 insert into smartcampus_private.standing_cf_static_v3_windows as h(account_id,day_start,ceiling_units)
 values(z.account_id,d,cap)
 on conflict(account_id,day_start) do update set ceiling_units=least(h.ceiling_units,excluded.ceiling_units);
 select ceiling_units into cap from smartcampus_private.standing_cf_static_v3_windows
 where account_id=z.account_id and day_start=d;
 select coalesce(sum(a.reserved_units::numeric),0) into gross
 from smartcampus_private.assistant_usage_daily a
 where a.provider='cloudflare' and a.resource='neurons' and a.window_start=d;
 return coalesce(cap>0 and gross<=cap and clock_timestamp()<d+interval '24 hours'-interval '3 minutes',false);
end $$;

-- Only a separately reviewed owner, on the exact new backend build AFTER
-- real initial V2 qualification, may elect this bounded no-recurring-proof
-- policy. This is not an API/automatic approval. Independent evidence covers
-- Free hard cap, no paid gateway, exclusive sole production writer, Preview
-- credentials removed/fenced, and account owner no-upgrade promise.
-- No rollout enable or provider key creation. Never increase existing cap.
create function smartcampus_private.activate_cf_owner_static_v3(
 p_deployment text,p_issue bigint,p_revoke bigint,p_until timestamptz,
 p_owner_assurance_sha256 text,p_preview_fence_sha256 text
) returns void language plpgsql volatile security invoker set search_path='' as $$
declare t timestamptz; x smartcampus_personal.activation%rowtype;
 b smartcampus_private.standing_cf_v2_binding%rowtype;
 s smartcampus_private.standing_cf_v2_scope%rowtype;
 w smartcampus_private.standing_cf_v2_owner_witnesses%rowtype;
 d smartcampus_private.standing_cf_v2_days%rowtype;
 q smartcampus_private.assistant_provider_policy%rowtype;
 preview_upper numeric; prod_gross numeric; seed_carry numeric; n integer;
begin
 if current_user<>'postgres' or current_setting('smartcampus.cf_static_v3_activate_ref',true) is distinct from 'xfixvobhhzdvxajjwjlj'
 then raise exception using errcode='42501',message='static_cf_v3_owner_required';end if;
 perform pg_advisory_xact_lock(11706031,1);
 t:=clock_timestamp();
 if p_until is null or p_until<=t+interval '5 minutes' or p_until>t+interval '8 days'
   or p_until<>date_trunc('second',p_until)
   or not exists(select from smartcampus_private.assistant_config where config_key=1 and rollout='off')
   or exists(select from smartcampus_private.assistant_operations where state in ('pending','sending'))
   or exists(select from smartcampus_private.assistant_attempts where status='sending')
   or exists(select from public.ai_usage_ledger where state in ('reserved','sending'))
 then raise exception using errcode='42501',message='static_cf_v3_cold_scope_required';end if;
 select * into x from smartcampus_personal.activation where singleton for update;
 if not found or x.phase<>'active' or not x.allow_cloudflare or x.allow_groq
   or (x.deployment,x.issue_seq,x.revoke_seq) is distinct from (p_deployment,p_issue,p_revoke)
 then raise exception using errcode='42501',message='static_cf_v3_activation_mismatch';end if;
 select * into b from smartcampus_private.standing_cf_v2_binding where singleton for share;
 if not found or (b.deployment_id,b.issue_sequence,b.revoke_sequence) is distinct from (p_deployment,p_issue,p_revoke)
    or not smartcampus_private.standing_cf_v2_mounted(b)
 then raise exception using errcode='42501',message='static_cf_v3_mount_mismatch';end if;
 select * into s from smartcampus_private.standing_cf_v2_scope r
 where (r.deployment_id,r.issue_sequence,r.revoke_sequence)=(p_deployment,p_issue,p_revoke);
 if not found or (s.source_sha,s.prod_ref) is distinct from (x.source_sha,x.db_ref)
   or not smartcampus_private.standing_cf_v2_heads(p_deployment,p_issue,p_revoke,
      s.issue_capsule_sha256,s.revoke_capsule_sha256,s.static_proof_sha256)
   or smartcampus_private.standing_cf_static_v3_selected(p_deployment,p_issue,p_revoke)
   or smartcampus_private.standing_cf_static_v3_negative(p_deployment,p_issue,p_revoke)
 then raise exception using errcode='42501',message='static_cf_v3_scope_mismatch';end if;
 select * into w from smartcampus_private.standing_cf_v2_witness(p_deployment,p_issue,p_revoke);
 if not found or w.witness_generation is null or p_until>w.exclusive_until
   or not exists(select from smartcampus_private.standing_cf_v2_keys k where k.kid=s.issue_kid and k.key_state in ('active','retired'))
   or not exists(select from smartcampus_private.standing_cf_v2_keys k where k.kid=s.revoke_kid and k.key_state in ('active','retired'))
 then raise exception using errcode='42501',message='static_cf_v3_witness_mismatch';end if;
 select * into d from smartcampus_private.standing_cf_v2_days e where e.account_id=s.account_id
 order by e.generation desc limit 1 for share;
 if not found or (d.deployment_id,d.issue_sequence,d.revoke_sequence) is distinct from (p_deployment,p_issue,p_revoke)
   or d.day_start<>date_trunc('day',t,'UTC') or d.observed_at>t or d.observed_at<t-interval '5 minutes'
   or d.expires_at<=t+interval '5 seconds' or d.expires_at<>x.valid_until
   or exists(select from smartcampus_private.standing_cf_v2_invalidations i where (i.account_id,i.generation)=(d.account_id,d.generation))
   or d.evidence->'preview_off_verified' is distinct from 'true'::jsonb
   or d.evidence->'preview_expired_verified' is distinct from 'true'::jsonb
   or d.evidence->'preview_drained_verified' is distinct from 'true'::jsonb
   or d.evidence->'subscriptions_complete_empty' is distinct from 'true'::jsonb
 then raise exception using errcode='42501',message='static_cf_v3_seed_not_current';end if;
 preview_upper:=(d.evidence->>'preview_gross')::numeric+
     greatest(s.prior_preview_carry_floor::numeric,(d.evidence->>'preview_carry')::numeric);
 select greatest(s.prior_prod_carry_floor::numeric,(d.evidence->>'prod_carry')::numeric,
     coalesce(sum(greatest(a.reserved_units,coalesce(a.actual_units,0))::numeric),0)) into seed_carry
 from smartcampus_private.assistant_attempts a where a.provider='cloudflare'
   and a.dispatch_marked_at<d.day_start and (a.status in ('sending','uncertain') or a.actual_units is null
      or a.settled_at>=d.day_start or a.settled_at is null);
 if preview_upper is null or preview_upper not between 0 and 10000
   or seed_carry is null or seed_carry not between 927 and 10000
 then raise exception using errcode='42501',message='static_cf_v3_free_evidence';end if;
 select * into q from smartcampus_private.assistant_provider_policy
 where provider='cloudflare' and model='@cf/zai-org/glm-4.7-flash'
 and operator='cloudflare' and quota_scope='cloudflare-free' and recipient_id='cloudflare.glm47.flash.production-v1'
 and approved and verified_free and privacy_verified and account_verified and not synthetic_only
 and units_day=d.prod_total and valid_until=d.expires_at and requests_day=100
 and requests_minute=5 and input_tokens_minute=250000 and max_input_tokens=80000
 and context_tokens=131072 and max_output_tokens=2000 for update;
 if not found then raise exception using errcode='42501',message='static_cf_v3_policy_mismatch';end if;
 insert into smartcampus_private.standing_cf_static_v3_scope values
 (p_deployment,p_issue,p_revoke,s.account_id,d.generation,w.witness_generation,t,p_until,
  d.day_start,seed_carry::bigint,d.prod_total,preview_upper::bigint,p_owner_assurance_sha256,p_preview_fence_sha256);
 update smartcampus_private.assistant_provider_policy set valid_until=p_until
 where provider=q.provider and model=q.model and quota_scope=q.quota_scope and recipient_id=q.recipient_id;
 get diagnostics n=row_count;
 if n<>1 then raise exception using errcode='42501',message='static_cf_v3_policy_mismatch';end if;
 update smartcampus_personal.activation set valid_until=p_until where singleton and phase='active'
   and (deployment,issue_seq,revoke_seq)=(p_deployment,p_issue,p_revoke);
 get diagnostics n=row_count;
 if n<>1 then raise exception using errcode='42501',message='static_cf_v3_activation_mismatch';end if;
 select coalesce(sum(a.reserved_units::numeric),0) into prod_gross from smartcampus_private.assistant_usage_daily a
 where a.provider='cloudflare' and a.resource='neurons' and a.window_start=date_trunc('day',t,'UTC');
 if smartcampus_private.standing_cf_static_v3_wire_room() is not true
   or prod_gross>smartcampus_private.standing_cf_static_v3_cap(clock_timestamp())
 then raise exception using errcode='42501',message='static_cf_v3_insufficient_budget';end if;
end $$;

revoke all on function smartcampus_private.standing_cf_static_v3_selected(text,bigint,bigint),
 smartcampus_private.standing_cf_static_v3_negative(text,bigint,bigint),
 smartcampus_private.standing_cf_static_v3_cap(timestamptz),
 smartcampus_private.standing_cf_static_v3_prod_exposure(smartcampus_private.standing_cf_static_v3_scope,timestamptz),
 smartcampus_private.standing_cf_static_v3_wire_room(),
 smartcampus_private.activate_cf_owner_static_v3(text,bigint,bigint,timestamptz,text,text)
 from public,anon,authenticated,service_role,smartcampus_workspace_api,smartcampus_cf_day_v2_writer;

create or replace function smartcampus_private.standing_cf_day_v2_current(
 p_deployment text,p_sha text,p_ref text,p_issue bigint,p_revoke bigint,p_effective_expiry bigint,p_generation bigint
) returns boolean language plpgsql volatile security definer set search_path='' as $$
declare b smartcampus_private.standing_cf_v2_binding%rowtype;
 s smartcampus_private.standing_cf_v2_scope%rowtype; d smartcampus_private.standing_cf_v2_days%rowtype;
 w smartcampus_private.standing_cf_v2_owner_witnesses%rowtype;
 x smartcampus_personal.activation%rowtype; t timestamptz;
begin
 if current_setting('role',true) is distinct from 'smartcampus_workspace_api'
   or current_setting('transaction_isolation')<>'read committed'
   or auth.uid() is null or current_setting('request.jwt.claim.sub',true) is distinct from auth.uid()::text
   or (auth.jwt()->>'sub') is distinct from auth.uid()::text
   or public.current_user_has_active_consent() is not true then return false; end if;
 select * into x from smartcampus_personal.activation where singleton for share;
 if not found or x.phase<>'active' or not x.allow_cloudflare or x.allow_groq
   or (x.deployment,x.source_sha,x.db_ref,x.issue_seq,x.revoke_seq)
      is distinct from (p_deployment,p_sha,p_ref,p_issue,p_revoke)
 then return false; end if;
 if not smartcampus_private.assistant_lock_release_approvals(p_deployment,p_issue,p_revoke)
 then return false; end if;
 select * into b from smartcampus_private.standing_cf_v2_binding where singleton for share;
 if not found or (b.deployment_id,b.issue_sequence,b.revoke_sequence)
   is distinct from (p_deployment,p_issue,p_revoke) or not smartcampus_private.standing_cf_v2_mounted(b) then return false; end if;
 select * into s from smartcampus_private.standing_cf_v2_scope r
 where (r.deployment_id,r.issue_sequence,r.revoke_sequence)=(p_deployment,p_issue,p_revoke);
 if not found or s.source_sha is distinct from p_sha or s.prod_ref is distinct from p_ref then return false; end if;
 select * into w from smartcampus_private.standing_cf_v2_witness(s.deployment_id,s.issue_sequence,s.revoke_sequence);
 if not found or w.witness_generation is null then return false;end if;
 perform 1 from smartcampus_private.standing_cf_v2_keys k where k.kid=s.issue_kid and k.key_state in ('active','retired') for share;
 if not found then return false; end if;
 perform 1 from smartcampus_private.standing_cf_v2_keys k where k.kid=s.revoke_kid and k.key_state in ('active','retired') for share;
 if not found then return false; end if;
 -- Owner selection is exact native metadata, never a GUC or user choice.
 if smartcampus_private.standing_cf_static_v3_selected(p_deployment,p_issue,p_revoke) then
   t:=clock_timestamp();
   return coalesce(exists(select from smartcampus_private.standing_cf_static_v3_scope z
    where (z.deployment_id,z.issue_sequence,z.revoke_sequence)=(p_deployment,p_issue,p_revoke)
      and z.account_id=s.account_id and z.seed_generation=p_generation
      and z.witness_generation=w.witness_generation
      and z.expires_at=x.valid_until and z.expires_at=to_timestamp(p_effective_expiry)
      and z.expires_at>t+interval '5 seconds' and z.expires_at<=w.exclusive_until
      and not smartcampus_private.standing_cf_static_v3_negative(p_deployment,p_issue,p_revoke)
      and smartcampus_personal.lane_open('cloudflare')
      and smartcampus_private.standing_cf_v2_heads(p_deployment,p_issue,p_revoke,
        s.issue_capsule_sha256,s.revoke_capsule_sha256,s.static_proof_sha256)
      and exists(select from smartcampus_private.assistant_config where config_key=1 and rollout='all')
      and exists(select from smartcampus_private.assistant_provider_policy
        where provider='cloudflare' and model='@cf/zai-org/glm-4.7-flash'
          and operator='cloudflare' and quota_scope='cloudflare-free' and recipient_id='cloudflare.glm47.flash.production-v1'
          and approved and verified_free and privacy_verified and account_verified and not synthetic_only
          and units_day=z.max_prod_units and valid_until=z.expires_at
          and requests_day=100 and requests_minute=5 and input_tokens_minute=250000
          and max_input_tokens=80000 and context_tokens=131072 and max_output_tokens=2000)),false);
 end if;
 select * into d from smartcampus_private.standing_cf_v2_days e where e.account_id=s.account_id
    order by e.generation desc limit 1 for share;
 if not found then return false; end if;
 t:=clock_timestamp();
 return coalesce(d.generation=p_generation and (d.deployment_id,d.issue_sequence,d.revoke_sequence)
       =(p_deployment,p_issue,p_revoke)
   and d.day_start=date_trunc('day',t,'UTC') and d.expires_at=x.valid_until
   and d.expires_at=to_timestamp(p_effective_expiry) and d.expires_at>t+interval '5 seconds'
   and d.expires_at<=w.exclusive_until
   and not exists(select from smartcampus_private.standing_cf_v2_invalidations i
       where (i.account_id,i.generation)=(d.account_id,d.generation))
   and smartcampus_personal.lane_open('cloudflare')
   and smartcampus_private.standing_cf_v2_heads(p_deployment,p_issue,p_revoke,
       s.issue_capsule_sha256,s.revoke_capsule_sha256,s.static_proof_sha256)
   and exists(select from smartcampus_private.assistant_provider_policy
      where provider='cloudflare' and model='@cf/zai-org/glm-4.7-flash'
      and operator='cloudflare' and quota_scope='cloudflare-free' and recipient_id='cloudflare.glm47.flash.production-v1'
      and approved and verified_free and privacy_verified and account_verified and not synthetic_only
      and units_day=d.prod_total and valid_until=d.expires_at
      and requests_day=100 and requests_minute=5 and input_tokens_minute=250000
      and max_input_tokens=80000 and context_tokens=131072 and max_output_tokens=2000)
   and d.expires_at>clock_timestamp()+interval '5 seconds'
   and d.day_start=date_trunc('day',clock_timestamp(),'UTC'),false);
end $$;

create or replace function smartcampus_private.read_standing_cf_day_v2(
 p_deployment text,p_issue bigint,p_revoke bigint
) returns jsonb language plpgsql stable security definer set search_path='' as $$
declare s jsonb; d smartcampus_private.standing_cf_v2_days%rowtype;
begin
 s:=smartcampus_private.read_standing_cf_v2(p_deployment,'issue');
 if s is null or (s->>'issue_sequence')::bigint is distinct from p_issue
   or (s->>'revoke_sequence')::bigint is distinct from p_revoke then return null; end if;
 if smartcampus_private.standing_cf_static_v3_selected(p_deployment,p_issue,p_revoke) then
   return (select jsonb_build_object('admission_mode','owner_static_free_v3','account_id',z.account_id,
      'generation',z.seed_generation,'deployment_id',z.deployment_id,'issue_sequence',z.issue_sequence,
      'revoke_sequence',z.revoke_sequence,'expires_at',z.expires_at,'invalidated',
      smartcampus_private.standing_cf_static_v3_negative(p_deployment,p_issue,p_revoke))
    from smartcampus_private.standing_cf_static_v3_scope z
    where (z.deployment_id,z.issue_sequence,z.revoke_sequence)=(p_deployment,p_issue,p_revoke));
 end if;
 select * into d from smartcampus_private.standing_cf_v2_days r where r.account_id=s->>'account_id'
 order by r.generation desc limit 1;
 if not found or d.deployment_id is distinct from p_deployment or d.issue_sequence is distinct from p_issue
   or d.revoke_sequence is distinct from p_revoke then return null; end if;
 return to_jsonb(d)||jsonb_build_object('invalidated',exists(
   select from smartcampus_private.standing_cf_v2_invalidations i
     where (i.account_id,i.generation)=(d.account_id,d.generation)));
end $$;

create or replace function smartcampus_private.apply_standing_cf_day_v2(p jsonb)
returns bigint language plpgsql volatile security definer set search_path='' as $$
declare b smartcampus_private.standing_cf_v2_binding%rowtype;
 s smartcampus_private.standing_cf_v2_scope%rowtype; last_guard smartcampus_private.standing_cf_v2_days%rowtype;
 w smartcampus_private.standing_cf_v2_owner_witnesses%rowtype;
 x smartcampus_personal.activation%rowtype;
 at_time timestamptz; day_start_at timestamptz; observed timestamptz; expiry timestamptz;
 prod_gross bigint; carry bigint; prior_ceiling bigint; g bigint; n integer; rollout text;
 predecessor smartcampus_private.standing_cf_static_v3_scope%rowtype;
 inherited_carry numeric; inherited_ceiling bigint;
 live_policy smartcampus_private.assistant_provider_policy%rowtype;
begin
 if current_setting('role',true) is distinct from 'smartcampus_cf_day_v2_writer'
   or current_setting('transaction_isolation')<>'read committed'
 then raise exception using errcode='42501',message='standing_v2_machine_writer_required'; end if;
 if not smartcampus_private.standing_cf_v2_exact_keys(p,
 array['deployment_id','source_sha','prod_ref','preview_ref','account_id','credential_fingerprint','static_proof_sha256',
    'writer_fence_id','utc_day','proof_sha256','subscriptions_sha256','preview_receipt_sha256'],
 array['issue_sequence','revoke_sequence','observed_at','expires_at','prod_gross','preview_gross','prod_carry',
    'preview_carry','preview_total','external_upper','prod_total','margin','generation'],
 array['preview_off_verified','preview_expired_verified','preview_drained_verified','subscriptions_complete_empty'])
 then raise exception using errcode='22023',message='standing_v2_day_shape'; end if;
 if (p->>'proof_sha256') collate "C" !~ '^[a-f0-9]{64}$'
   or (p->>'subscriptions_sha256') collate "C" !~ '^[a-f0-9]{64}$'
   or (p->>'preview_receipt_sha256') collate "C" !~ '^[a-f0-9]{64}$'
 then raise exception using errcode='22023',message='standing_v2_bad_evidence_digest'; end if;
 g:=(p->>'generation')::bigint;
 observed:=to_timestamp((p->>'observed_at')::bigint); expiry:=to_timestamp((p->>'expires_at')::bigint);
 if g<=0 or (p->>'external_upper')::bigint<>0 or (p->>'margin')::bigint<>300
   or (p->>'prod_total')::bigint not between 1 and 7000
   or (p->>'preview_total')::bigint<>(p->>'preview_gross')::bigint
   or (p->>'prod_total')::bigint<(p->>'prod_gross')::bigint
   or (p->>'prod_total')::numeric+(p->>'preview_total')::numeric+
      (p->>'prod_carry')::numeric+(p->>'preview_carry')::numeric+300>10000
 then raise exception using errcode='22023',message='standing_v2_day_budget'; end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 -- Mark writers share this advisory. Status/offer readers lock activation
 -- before config and watermark; keep that relative lock order.
 select * into x from smartcampus_personal.activation where singleton for update;
 if smartcampus_private.standing_cf_static_v3_selected(x.deployment,x.issue_seq,x.revoke_seq)
 then raise exception using errcode='42501',message='static_cf_v3_no_v2_renewal';end if;
 if not found or x.phase<>'active' or not x.allow_cloudflare or x.allow_groq
    or (x.deployment,x.source_sha,x.db_ref,x.issue_seq,x.revoke_seq)
       is distinct from (p->>'deployment_id',p->>'source_sha',p->>'prod_ref',
                            (p->>'issue_sequence')::bigint,(p->>'revoke_sequence')::bigint)
 then raise exception using errcode='42501',message='standing_v2_activation_not_exact'; end if;
 select c.rollout into rollout from smartcampus_private.assistant_config c where config_key=1 for share;
 if rollout not in ('all','off') or rollout is null then raise exception using errcode='42501',message='standing_v2_rollout_off'; end if;
 select * into b from smartcampus_private.standing_cf_v2_binding where singleton for share;
 if not found or (b.deployment_id,b.issue_sequence,b.revoke_sequence) is distinct from (x.deployment,x.issue_seq,x.revoke_seq)
   or not smartcampus_private.standing_cf_v2_mounted(b) then
   raise exception using errcode='42501',message='standing_v2_runtime_not_mounted';
 end if;
 select * into s from smartcampus_private.standing_cf_v2_scope r where
    (r.deployment_id,r.issue_sequence,r.revoke_sequence)=(x.deployment,x.issue_seq,x.revoke_seq);
 if not found or (s.source_sha,s.prod_ref,s.preview_ref,s.account_id,s.credential_fingerprint,s.static_proof_sha256,s.writer_fence_id)
    is distinct from (p->>'source_sha',p->>'prod_ref',p->>'preview_ref',p->>'account_id',p->>'credential_fingerprint',
        p->>'static_proof_sha256',p->>'writer_fence_id') then raise exception using errcode='42501',message='standing_v2_wrong_scope'; end if;
 if not smartcampus_private.standing_cf_v2_heads(s.deployment_id,s.issue_sequence,s.revoke_sequence,
    s.issue_capsule_sha256,s.revoke_capsule_sha256,s.static_proof_sha256)
 then raise exception using errcode='42501',message='standing_v2_heads_mismatch'; end if;
 select * into w from smartcampus_private.standing_cf_v2_witness(s.deployment_id,s.issue_sequence,s.revoke_sequence);
 if not found or w.witness_generation is null then raise exception using errcode='42501',message='standing_v2_owner_witness_missing';end if;
 perform 1 from smartcampus_private.standing_cf_v2_keys k where k.kid=s.issue_kid and k.key_state in ('active','retired') for share;
 if not found then raise exception using errcode='42501',message='standing_v2_revoked_key'; end if;
 perform 1 from smartcampus_private.standing_cf_v2_keys k where k.kid=s.revoke_kid and k.key_state in ('active','retired') for share;
 if not found then raise exception using errcode='42501',message='standing_v2_revoked_key'; end if;
 if not smartcampus_personal.lane_open('cloudflare') then raise exception using errcode='42501',message='standing_v2_lane_paused'; end if;
 select * into live_policy from smartcampus_private.assistant_provider_policy a
 where provider='cloudflare' and model='@cf/zai-org/glm-4.7-flash' and operator='cloudflare'
   and quota_scope='cloudflare-free' and recipient_id='cloudflare.glm47.flash.production-v1'
   and approved and verified_free and privacy_verified and account_verified and not synthetic_only
   and requests_day=100 and requests_minute=5 and input_tokens_minute=250000
   and max_input_tokens=80000 and context_tokens=131072 and max_output_tokens=2000
 for update;
 if not found then raise exception using errcode='42501',message='standing_v2_policy_drift'; end if;
 select * into last_guard from smartcampus_private.standing_cf_v2_days d where d.account_id=s.account_id
   order by d.generation desc limit 1 for share;
 at_time:=clock_timestamp();
 day_start_at:=date_trunc('day',at_time,'UTC');
 if exists(select from smartcampus_private.standing_cf_v2_invalidations i
    join smartcampus_private.standing_cf_v2_days d on (d.account_id,d.generation)=(i.account_id,i.generation)
    where (d.deployment_id,d.issue_sequence,d.revoke_sequence)=(s.deployment_id,s.issue_sequence,s.revoke_sequence)
      and i.reason<>'evidence_unavailable')
 then raise exception using errcode='42501',message='standing_v2_owner_fence_invalidated'; end if;
 -- Unknown ACK: exact current immutable receipt readback only. Never extend
 -- or append by replay. No stale previous-day success even if shape is exact.
 if last_guard.generation=g and last_guard.evidence=p and last_guard.day_start=day_start_at
       and at_time<last_guard.expires_at and last_guard.expires_at=x.valid_until
       and live_policy.units_day=last_guard.prod_total and live_policy.valid_until=last_guard.expires_at
       and not exists(select from smartcampus_private.standing_cf_v2_invalidations i
          where (i.account_id,i.generation)=(last_guard.account_id,last_guard.generation))
 then return g; end if;
 -- A genuinely cold first permit for this exact bound scope may be
 -- staged under OFF. It still cannot dispatch or open rollout; owner
 -- opens rollout deliberately only after receipt verification.
 if rollout='off' and exists(select from smartcampus_private.standing_cf_v2_days d
     where (d.deployment_id,d.issue_sequence,d.revoke_sequence)=(s.deployment_id,s.issue_sequence,s.revoke_sequence))
 then raise exception using errcode='42501',message='standing_v2_rollout_off';end if;
 if g<>coalesce(last_guard.generation,0)+1 then raise exception using errcode='40001',message='standing_v2_generation_conflict'; end if;
 if p->>'utc_day'<>to_char(day_start_at at time zone 'UTC','YYYY-MM-DD')
   or observed<day_start_at or observed>at_time or at_time-observed>interval '5 minutes'
   or expiry<=at_time+interval '5 seconds' or expiry>observed+interval '20 minutes'
   or expiry>day_start_at+interval '24 hours'-interval '3 minutes'
   or expiry>w.exclusive_until
 then raise exception using errcode='22023',message='standing_v2_stale_or_future_day_evidence'; end if;
 if exists(select from smartcampus_private.assistant_operations where state in ('pending','sending'))
   or exists(select from smartcampus_private.assistant_attempts where status='sending')
   or exists(select from public.ai_usage_ledger where state in ('reserved','sending'))
 then raise exception using errcode='42501',message='standing_v2_drain_required'; end if;
 select coalesce(sum(a.reserved_units),0) into prod_gross
 from smartcampus_private.assistant_usage_daily a where a.provider='cloudflare'
   and a.resource='neurons' and a.window_start=day_start_at;
 select greatest(s.prior_prod_carry_floor,coalesce(sum(greatest(a.reserved_units,coalesce(a.actual_units,0))),0)) into carry
 from smartcampus_private.assistant_attempts a where a.provider='cloudflare'
   and a.dispatch_marked_at<day_start_at and (a.status in ('sending','uncertain') or a.actual_units is null
      or a.settled_at>=day_start_at or a.settled_at is null);
 if prod_gross<>(p->>'prod_gross')::bigint or carry>(p->>'prod_carry')::bigint
     or s.prior_preview_carry_floor>(p->>'preview_carry')::bigint
 then raise exception using errcode='40001',message='standing_v2_ledger_changed'; end if;
 -- A new signed deployment or return to observed V2 is not a reset of
 -- this same account's static history. The immutable latest predecessor
 -- already inherited its own earlier lineage. Re-read actual anonymous
 -- carry and the account-day low-water under the same quota lock.
 select * into predecessor from smartcampus_private.standing_cf_static_v3_scope z
 where z.account_id=s.account_id order by z.accepted_at desc limit 1 for share;
 if found then
   inherited_carry:=smartcampus_private.standing_cf_static_v3_prod_exposure(predecessor,at_time);
   if inherited_carry is null or inherited_carry>(p->>'prod_carry')::numeric
     or predecessor.frozen_preview_upper>((p->>'preview_total')::numeric+(p->>'preview_carry')::numeric)
   then raise exception using errcode='42501',message='static_cf_v3_inherited_carry';end if;
   select h.ceiling_units into inherited_ceiling from smartcampus_private.standing_cf_static_v3_windows h
     where h.account_id=s.account_id and h.day_start=day_start_at for share;
   if inherited_ceiling is not null and (p->>'prod_total')::bigint>inherited_ceiling
   then raise exception using errcode='42501',message='static_cf_v3_inherited_ceiling';end if;
 end if;
 select min(d.prod_total) into prior_ceiling from smartcampus_private.standing_cf_v2_days d
 where d.account_id=s.account_id and d.day_start=day_start_at;
 if (prior_ceiling is not null and (p->>'prod_total')::bigint>prior_ceiling)
    or (live_policy.valid_until>=day_start_at and (p->>'prod_total')::bigint>live_policy.units_day)
 then raise exception using errcode='42501',message='standing_v2_same_day_cap_increase'; end if;
 insert into smartcampus_private.standing_cf_v2_days
   values(s.account_id,g,s.deployment_id,s.issue_sequence,s.revoke_sequence,day_start_at,observed,at_time,
      expiry,p->>'proof_sha256',(p->>'prod_total')::bigint,p);
 update smartcampus_private.assistant_provider_policy set units_day=(p->>'prod_total')::bigint,valid_until=expiry
 where provider='cloudflare' and model='@cf/zai-org/glm-4.7-flash' and quota_scope='cloudflare-free'
       and recipient_id='cloudflare.glm47.flash.production-v1';
 get diagnostics n=row_count;
 if n<>1 then raise exception using errcode='42501',message='standing_v2_policy_drift'; end if;
 update smartcampus_personal.activation set valid_until=expiry where singleton and phase='active'
   and deployment=s.deployment_id and issue_seq=s.issue_sequence and revoke_seq=s.revoke_sequence;
 get diagnostics n=row_count;
 if n<>1 then raise exception using errcode='42501',message='standing_v2_activation_drift'; end if;
 -- Optional fair-share configuration is separately reviewed. Snapshot only
 -- within the same existing advisory lock and exact UTC effective window.
 if to_regprocedure('smartcampus_private.cf_fair_share_v1_observe(timestamptz,bigint)') is not null then
   execute 'select smartcampus_private.cf_fair_share_v1_observe($1,$2)' using at_time,(p->>'prod_total')::bigint;
 end if;
 return g;
end $$;

create or replace function smartcampus_private.invalidate_standing_cf_day_v2(
 p_account_id text,p_generation bigint,p_reason text,p_evidence_sha256 text
) returns boolean language plpgsql volatile security definer set search_path='' as $$
declare x smartcampus_personal.activation%rowtype;
 b smartcampus_private.standing_cf_v2_binding%rowtype;
 d smartcampus_private.standing_cf_v2_days%rowtype; t timestamptz; n integer;
begin
 if current_setting('role',true) is distinct from 'smartcampus_cf_day_v2_writer'
    or current_setting('transaction_isolation')<>'read committed'
    or p_account_id is null or p_account_id collate "C" !~ '^[a-f0-9]{32}$'
    or p_generation is null or p_generation<=0 or p_reason is null
    or p_reason not in ('plan_changed','evidence_unavailable','fence_lost','credential_changed','ledger_discrepancy')
    or p_evidence_sha256 is null or p_evidence_sha256 collate "C" !~ '^[a-f0-9]{64}$'
 then raise exception using errcode='42501',message='standing_v2_bad_invalidation'; end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 select * into x from smartcampus_personal.activation where singleton for update;
 select * into b from smartcampus_private.standing_cf_v2_binding where singleton for share;
 if not found or (b.deployment_id,b.issue_sequence,b.revoke_sequence) is distinct from (x.deployment,x.issue_seq,x.revoke_seq)
   or not smartcampus_private.standing_cf_v2_mounted(b) then return false; end if;
 -- Expiring an already suppressed lane is safe only on the exact bound token.
 select * into d from smartcampus_private.standing_cf_v2_days r where r.account_id=p_account_id
 order by r.generation desc limit 1 for share;
 if not found or d.generation<>p_generation
   or (d.deployment_id,d.issue_sequence,d.revoke_sequence) is distinct from (b.deployment_id,b.issue_sequence,b.revoke_sequence)
 then return false; end if;
 if exists(select from smartcampus_private.standing_cf_v2_invalidations i
       where (i.account_id,i.generation,i.reason,i.evidence_sha256)=(p_account_id,p_generation,p_reason,p_evidence_sha256))
 then return true; end if;
 if exists(select from smartcampus_private.standing_cf_v2_invalidations i where
     (i.account_id,i.generation,i.reason)=(p_account_id,p_generation,p_reason)) then return false; end if;
 t:=clock_timestamp();
 if smartcampus_private.standing_cf_static_v3_selected(b.deployment_id,b.issue_sequence,b.revoke_sequence) then
   -- Preserve actual hard plan/fence/credential/ledger observations forever.
   -- Absence of an obsolete scheduled observation is NOT plan drift.
   if p_reason='evidence_unavailable' then return false;end if;
   insert into smartcampus_private.standing_cf_v2_invalidations
     values(p_account_id,p_generation,t,p_reason,p_evidence_sha256);
   return true;
 end if;
 if x.valid_until is distinct from d.expires_at then
   -- A stronger independently observed negative reason must survive even
   -- if a transient API outage already closed this same current generation.
   -- Do not rewrite caps/leases or reactivate it.
   if x.valid_until>t or not exists(select from smartcampus_private.standing_cf_v2_invalidations i
      where (i.account_id,i.generation)=(p_account_id,p_generation)) then return false; end if;
   insert into smartcampus_private.standing_cf_v2_invalidations values(p_account_id,p_generation,t,p_reason,p_evidence_sha256);
   return true;
 end if;
 insert into smartcampus_private.standing_cf_v2_invalidations values(p_account_id,p_generation,t,p_reason,p_evidence_sha256);
 update smartcampus_private.assistant_provider_policy set valid_until=least(valid_until,t)
 where provider='cloudflare' and model='@cf/zai-org/glm-4.7-flash' and operator='cloudflare'
       and quota_scope='cloudflare-free' and recipient_id='cloudflare.glm47.flash.production-v1'
       and valid_until=d.expires_at and units_day=d.prod_total;
 get diagnostics n=row_count;
 if n<>1 then raise exception using errcode='42501',message='standing_v2_policy_drift'; end if;
 update smartcampus_personal.activation set valid_until=least(valid_until,t)
 where singleton and deployment=b.deployment_id and issue_seq=b.issue_sequence and revoke_seq=b.revoke_sequence
   and valid_until=d.expires_at;
 get diagnostics n=row_count;
 if n<>1 then raise exception using errcode='42501',message='standing_v2_activation_drift'; end if;
 return true;
end $$;

create or replace function smartcampus_private.cf_fair_share_v1_current_ceiling(p_at timestamptz)
returns bigint language sql stable set search_path='' as $$
 select case when smartcampus_private.standing_cf_static_v3_selected(x.deployment,x.issue_seq,x.revoke_seq)
   then nullif(smartcampus_private.standing_cf_static_v3_cap(p_at),0)
   else least(p.units_day,7000)::bigint end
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
  -- Independent global owner-static guard; fairness remains optional.
  if p_provider='cloudflare' and smartcampus_private.standing_cf_static_v3_wire_room() is not true
  then return 'skipped_daily_limit';end if;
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
    if p_provider='cloudflare' and smartcampus_private.standing_cf_static_v3_wire_room() is not true
    then raise exception using errcode='PZB01',message='skipped_daily_limit';end if;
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

create or replace function smartcampus_private.assistant_mark_with_personal(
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
  v_deadline timestamptz;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and v_actor is not null and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  if p_provider is distinct from 'cloudflare' or p_issue is null or p_revoke is null then
    return query select 'route_unverified'::text,null::timestamptz; return;
  end if;
  -- Seal the current low-water under the quota lock before marking.
  if smartcampus_private.standing_cf_static_v3_wire_room() is not true then
    return query select 'skipped_daily_limit'::text,null::timestamptz;return;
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
    v_deadline:=least(v_marker.launch_not_after,
      (select valid_until from smartcampus_personal.activation where singleton),
      date_trunc('minute',a.dispatch_marked_at,'UTC')+interval '1 minute',
      (select p.valid_until from smartcampus_private.assistant_provider_policy p
       where (p.provider,p.model,p.quota_scope)=(a.provider,a.model,a.quota_scope)),
      to_timestamp(p_proof_expires));
    -- Refuse in this wrapper's subtransaction, not after durable commit.
    -- Both the provider timestamp and canonical mark roll back together.
    if v_deadline is null or v_deadline < clock_timestamp()+interval '3 seconds' then
      raise exception using errcode='PZ001',message='personal_window_refresh';
    end if;
    insert into smartcampus_personal.mark_binding values('assistant',o.id,a.attempt_no,a.dispatch_marked_at,v_actor,1);
    return query select 'newly_marked'::text,v_deadline;
  exception when sqlstate 'PZ001' then return query select sqlerrm,null::timestamptz;
  end;
end
$$;

create or replace function smartcampus_private.assistant_check_personal_launch(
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
  -- Match the canonical quota->activation/receipt lock order. For legacy
  -- and observed V2 this does not add a new locking path.
  if smartcampus_private.standing_cf_static_v3_selected(p_deployment,p_issue,p_revoke)
  then perform pg_advisory_xact_lock(11706031,1);end if;
  if not coalesce(smartcampus_personal.require_release(p_provider,p_deployment,p_sha,p_ref,p_issue,p_revoke,p_proof_expires)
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
   ),false) then return false;end if;
  return smartcampus_private.standing_cf_static_v3_wire_room();
end
$$;
COMMIT;
