-- Held additive owner-forward v2 pilot. Nothing activates or mounts here.
-- The trusted owner and machine verifier must separately validate actual
-- account/digest/source evidence. SQL cannot infer billing plan or a remote DB.
begin;
set local lock_timeout='3s';
set local statement_timeout='15s';
do $guard$
begin
 if current_setting('smartcampus.standing_cf_v2_install_ref',true) is distinct from 'xfixvobhhzdvxajjwjlj'
    or to_regclass('smartcampus_private.production_admission') is null
    or to_regclass('smartcampus_private.preview_route_receipts') is not null
    or not exists(select from smartcampus_private.production_admission where singleton
        and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
    or to_regclass('smartcampus_personal.activation') is null
 then raise exception using errcode='42501',message='standing_cf_v2_exact_production_required'; end if;
 if to_regrole('smartcampus_cf_day_v2_writer') is not null then
   raise exception using errcode='42501',message='standing_cf_v2_writer_preexists';
 end if;
end $guard$;
-- No login, inheritance, membership, secrets, signer, DDL, or broad table grants.
create role smartcampus_cf_day_v2_writer nologin noinherit nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
grant usage on schema smartcampus_private to smartcampus_cf_day_v2_writer;

create table smartcampus_private.standing_cf_v2_keys (
 kid text primary key check(kid collate "C" ~ '^[a-zA-Z0-9_.-]{1,100}$'),
 purpose text not null check(purpose in ('issue','revoke')),
 key_state text not null check(key_state in ('active','retired','revoked'))
);
create function smartcampus_private.standing_cf_v2_keep_key() returns trigger
language plpgsql set search_path='' as $$
begin
 if new.kid is distinct from old.kid or new.purpose is distinct from old.purpose
     or (old.key_state='revoked' and new.key_state<>'revoked')
     or (old.key_state='retired' and new.key_state='active') then
   raise exception using errcode='42501',message='standing_v2_key_state_monotone';
 end if;
 return new;
end $$;
create trigger standing_cf_v2_keep_key before update on smartcampus_private.standing_cf_v2_keys
 for each row execute function smartcampus_private.standing_cf_v2_keep_key();
create trigger standing_cf_v2_keep_key_history before delete or truncate on smartcampus_private.standing_cf_v2_keys
 for each statement execute function smartcampus_private.keep_assistant_release_approval_history();

-- Owner registers one exact reviewed inference/withdrawal pair after signature
-- validation, using actual DB acceptance time. Existing capsules/evidence are
-- independently append-only and must already be the exact latest heads.
create table smartcampus_private.standing_cf_v2_scope (
 deployment_id text not null check(deployment_id collate "C" ~ '^dpl_[A-Za-z0-9]{8,64}$'),
 source_sha text not null check(source_sha collate "C" ~ '^[a-f0-9]{40}$'),
 prod_ref text not null check(prod_ref='xfixvobhhzdvxajjwjlj'),
 preview_ref text not null check(preview_ref='tuzspnktaesibhpecrzo'),
 issue_sequence bigint not null check(issue_sequence>0),
 revoke_sequence bigint not null check(revoke_sequence>0),
 account_id text not null check(account_id collate "C" ~ '^[a-f0-9]{32}$'),
 credential_fingerprint text not null check(credential_fingerprint collate "C" ~ '^[a-f0-9]{64}$'),
 static_proof_sha256 text not null check(static_proof_sha256 collate "C" ~ '^[a-f0-9]{64}$'),
 issue_capsule_sha256 text not null check(issue_capsule_sha256 collate "C" ~ '^[a-f0-9]{64}$'),
 revoke_capsule_sha256 text not null check(revoke_capsule_sha256 collate "C" ~ '^[a-f0-9]{64}$'),
 issue_kid text not null references smartcampus_private.standing_cf_v2_keys(kid),
 revoke_kid text not null references smartcampus_private.standing_cf_v2_keys(kid),
 accepted_at timestamptz not null,
 issue_not_before timestamptz not null,issue_accept_by timestamptz not null,
 revoke_not_before timestamptz not null,revoke_accept_by timestamptz not null,
 writer_fence_id text not null check(writer_fence_id collate "C" ~ '^[A-Za-z0-9_.-]{1,120}$'),
 free_dashboard_sha256 text not null check(free_dashboard_sha256 collate "C" ~ '^[a-f0-9]{64}$'),
 dashboard_checked_at timestamptz not null,
 exclusive_until timestamptz not null,
 prior_prod_carry_floor bigint not null check(prior_prod_carry_floor between 927 and 10000),
 prior_preview_carry_floor bigint not null check(prior_preview_carry_floor between 0 and 10000),
 primary key(deployment_id,issue_sequence,revoke_sequence),
 check(issue_not_before<=accepted_at and accepted_at<issue_accept_by and issue_accept_by<=issue_not_before+interval '10 minutes'),
 check(revoke_not_before<=accepted_at and accepted_at<revoke_accept_by and revoke_accept_by<=revoke_not_before+interval '10 minutes'),
 check(issue_kid<>revoke_kid and dashboard_checked_at<=accepted_at and accepted_at<exclusive_until and exclusive_until<=accepted_at+interval '8 days')
);
create trigger standing_cf_v2_scope_history before update or delete or truncate on smartcampus_private.standing_cf_v2_scope
 for each statement execute function smartcampus_private.keep_assistant_release_approval_history();


-- Renewable, separately reviewed real account/exclusive-writer evidence.
-- This is operational assurance, not a new signed release. Only the owner
-- may append. The guard may never infer positive Free from an empty API list.
create table smartcampus_private.standing_cf_v2_owner_witnesses (
 deployment_id text not null,issue_sequence bigint not null,revoke_sequence bigint not null,
 witness_generation bigint not null check(witness_generation>0),
 accepted_at timestamptz not null,
 free_dashboard_sha256 text not null check(free_dashboard_sha256 collate "C" ~ '^[a-f0-9]{64}$'),
 dashboard_checked_at timestamptz not null,exclusive_until timestamptz not null,
 primary key(deployment_id,issue_sequence,revoke_sequence,witness_generation),
 foreign key(deployment_id,issue_sequence,revoke_sequence)
    references smartcampus_private.standing_cf_v2_scope(deployment_id,issue_sequence,revoke_sequence),
 check(dashboard_checked_at<=accepted_at and accepted_at<exclusive_until and exclusive_until<=accepted_at+interval '8 days')
);
create trigger standing_cf_v2_witness_history before update or delete or truncate on
 smartcampus_private.standing_cf_v2_owner_witnesses for each statement
 execute function smartcampus_private.keep_assistant_release_approval_history();

create function smartcampus_private.standing_cf_v2_witness(p_deployment text,p_issue bigint,p_revoke bigint)
returns smartcampus_private.standing_cf_v2_owner_witnesses
language sql stable set search_path='' as $$
 select w from smartcampus_private.standing_cf_v2_owner_witnesses w where
   (w.deployment_id,w.issue_sequence,w.revoke_sequence)=(p_deployment,p_issue,p_revoke)
 order by w.witness_generation desc limit 1
$$;


-- Explicit owner-reviewed mount receipt. Not created by registration or by
-- daily writers. The current code-only pilot never populates this singleton.
-- Future accepted native wire hooks must actually include the v2 guard and
-- match the exact stored function-body digests before a daily write can extend
-- the effective activation expiration. A bare scope cannot renew v1.
create table smartcampus_private.standing_cf_v2_binding (
 singleton boolean primary key default true check(singleton),
 deployment_id text not null,issue_sequence bigint not null,revoke_sequence bigint not null,
 require_release_sha256 text not null check(require_release_sha256 collate "C" ~ '^[a-f0-9]{64}$'),
 reserve_sha256 text not null check(reserve_sha256 collate "C" ~ '^[a-f0-9]{64}$'),
 foreign key(deployment_id,issue_sequence,revoke_sequence)
   references smartcampus_private.standing_cf_v2_scope(deployment_id,issue_sequence,revoke_sequence)
);

create table smartcampus_private.standing_cf_v2_days (
 account_id text not null check(account_id collate "C" ~ '^[a-f0-9]{32}$'),
 generation bigint not null check(generation>0),
 deployment_id text not null,issue_sequence bigint not null,revoke_sequence bigint not null,
 day_start timestamptz not null check(day_start=date_trunc('day',day_start,'UTC')),
 observed_at timestamptz not null,accepted_at timestamptz not null,expires_at timestamptz not null,
 proof_sha256 text not null check(proof_sha256 collate "C" ~ '^[a-f0-9]{64}$'),
 prod_total bigint not null check(prod_total between 1 and 7000),
 -- Narrow, fixed-field metadata only; no raw billing API or credentials.
 evidence jsonb not null check(jsonb_typeof(evidence)='object' and octet_length(evidence::text)<=8192),
 primary key(account_id,generation),
 foreign key(deployment_id,issue_sequence,revoke_sequence)
   references smartcampus_private.standing_cf_v2_scope(deployment_id,issue_sequence,revoke_sequence),
 check(day_start<=observed_at and observed_at<=accepted_at and accepted_at<expires_at
   and expires_at<=day_start+interval '24 hours'-interval '3 minutes')
);
create index standing_cf_v2_days_lookup on smartcampus_private.standing_cf_v2_days
 (deployment_id,issue_sequence,revoke_sequence,generation desc);
create trigger standing_cf_v2_days_history before update or delete or truncate on smartcampus_private.standing_cf_v2_days
 for each statement execute function smartcampus_private.keep_assistant_release_approval_history();

-- The machine may close, but not rewrite or broaden, its current effective
-- permission on actual negative evidence or temporary evidence failure.
create table smartcampus_private.standing_cf_v2_invalidations (
 account_id text not null,generation bigint not null,
 invalidated_at timestamptz not null,
 reason text not null check(reason in ('plan_changed','evidence_unavailable','fence_lost','credential_changed','ledger_discrepancy')),
 evidence_sha256 text not null check(evidence_sha256 collate "C" ~ '^[a-f0-9]{64}$'),
 primary key(account_id,generation,reason),
 foreign key(account_id,generation) references smartcampus_private.standing_cf_v2_days(account_id,generation)
);
create trigger standing_cf_v2_invalidations_history before update or delete or truncate
 on smartcampus_private.standing_cf_v2_invalidations for each statement
 execute function smartcampus_private.keep_assistant_release_approval_history();

do $acl$
declare t text;
begin
 foreach t in array array['standing_cf_v2_keys','standing_cf_v2_scope','standing_cf_v2_owner_witnesses','standing_cf_v2_binding','standing_cf_v2_days','standing_cf_v2_invalidations'] loop
   execute format('alter table smartcampus_private.%I enable row level security',t);
   execute format('revoke all on smartcampus_private.%I from public,anon,authenticated,service_role,smartcampus_workspace_api,smartcampus_cf_day_v2_writer',t);
 end loop;
end $acl$;

create function smartcampus_private.standing_cf_v2_exact_keys(
 p jsonb,p_strings text[],p_numbers text[],p_flags text[]
) returns boolean language sql immutable set search_path='' as $$
 select coalesce(jsonb_typeof(p)='object' and
   (select count(*) from jsonb_object_keys(p))=cardinality(p_strings)+cardinality(p_numbers)+cardinality(p_flags)
   and not exists(select from unnest(p_strings) k where jsonb_typeof(p->k) is distinct from 'string')
   and not exists(select from unnest(p_numbers) k where jsonb_typeof(p->k) is distinct from 'number'
      or (p->>k) collate "C" !~ '^[0-9]{1,18}$')
   and not exists(select from unnest(p_flags) k where p->k is distinct from 'true'::jsonb),false)
$$;

-- Lock order matches native authorization: config -> current issue -> current
-- revoke. Callers do not keep the lock during network IO. Reject a latest
-- disable, supersession, wrong stored capsule digest or proof bytes.
create function smartcampus_private.standing_cf_v2_heads(
 p_deployment text,p_issue bigint,p_revoke bigint,p_issue_sha text,p_revoke_sha text,p_proof_sha text
) returns boolean language plpgsql volatile set search_path='' as $$
declare actual_issue bigint; actual_revoke bigint; actual_proof text;
begin
 select w.latest_sequence into actual_issue from smartcampus_private.assistant_release_approval_watermarks w
 where w.deployment_id=p_deployment and w.purpose='issue' for share;
 if actual_issue is distinct from p_issue then return false; end if;
 select w.latest_sequence into actual_revoke from smartcampus_private.assistant_release_approval_watermarks w
 where w.deployment_id=p_deployment and w.purpose='revoke' for share;
 if actual_revoke is distinct from p_revoke then return false; end if;
 select e.proof into actual_proof from smartcampus_private.assistant_release_evidence e
 where e.deployment_id=p_deployment and e.sequence=p_issue;
 return coalesce(encode(sha256(convert_to(actual_proof,'UTF8')),'hex')=p_proof_sha
   and actual_proof::jsonb->>'schema'='ordinary-v2-standing-cf'
   and exists(select from smartcampus_private.assistant_release_approvals a
      where a.deployment_id=p_deployment and a.sequence=p_issue and a.purpose='issue' and not a.disabled
        and encode(sha256(convert_to(a.capsule,'UTF8')),'hex')=p_issue_sha)
   and exists(select from smartcampus_private.assistant_release_approvals a
      where a.deployment_id=p_deployment and a.sequence=p_revoke and a.purpose='revoke' and not a.disabled
        and encode(sha256(convert_to(a.capsule,'UTF8')),'hex')=p_revoke_sha),false);
end $$;

-- Native acceptance cannot verify an asymmetric signature or actual account
-- ownership: trusted owner-side verifier must do that before registration.
-- No caller can supply accepted_at. Never relabel a v1 attestation.
create function smartcampus_private.register_standing_cf_v2(p jsonb)
returns timestamptz language plpgsql volatile set search_path='' as $$
declare t timestamptz;
begin
 if not smartcampus_private.standing_cf_v2_exact_keys(p,
 array['deployment_id','source_sha','prod_ref','preview_ref','account_id','credential_fingerprint',
 'static_proof_sha256','issue_capsule_sha256','revoke_capsule_sha256','issue_kid','revoke_kid',
 'writer_fence_id','free_dashboard_sha256'],
 array['issue_sequence','revoke_sequence','issue_not_before','issue_accept_by','revoke_not_before','revoke_accept_by',
 'dashboard_checked_at','exclusive_until','prior_prod_carry_floor','prior_preview_carry_floor'],array[]::text[])
 then raise exception using errcode='22023',message='standing_v2_registration_shape'; end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 perform 1 from smartcampus_private.assistant_config where config_key=1 for share;
 if not smartcampus_private.standing_cf_v2_heads(p->>'deployment_id',(p->>'issue_sequence')::bigint,
   (p->>'revoke_sequence')::bigint,p->>'issue_capsule_sha256',p->>'revoke_capsule_sha256',p->>'static_proof_sha256')
 then raise exception using errcode='42501',message='standing_v2_heads_mismatch'; end if;
 perform 1 from smartcampus_private.standing_cf_v2_keys k where k.kid=p->>'issue_kid' and k.purpose='issue'
    and k.key_state='active' for share;
 if not found then raise exception using errcode='42501',message='standing_v2_unknown_key'; end if;
 perform 1 from smartcampus_private.standing_cf_v2_keys k where k.kid=p->>'revoke_kid' and k.purpose='revoke'
    and k.key_state='active' for share;
 if not found then raise exception using errcode='42501',message='standing_v2_unknown_key'; end if;
 t:=clock_timestamp();
 -- Dashboard needs a genuine positive recent Free witness, not empty API.
 if (p->>'dashboard_checked_at')::bigint<=0 or to_timestamp((p->>'dashboard_checked_at')::bigint)<t-interval '24 hours'
 then raise exception using errcode='22023',message='standing_v2_dashboard_witness_stale'; end if;
 insert into smartcampus_private.standing_cf_v2_scope values(
 p->>'deployment_id',p->>'source_sha',p->>'prod_ref',p->>'preview_ref',
 (p->>'issue_sequence')::bigint,(p->>'revoke_sequence')::bigint,
 p->>'account_id',p->>'credential_fingerprint',p->>'static_proof_sha256',p->>'issue_capsule_sha256',
 p->>'revoke_capsule_sha256',p->>'issue_kid',p->>'revoke_kid',t,
 to_timestamp((p->>'issue_not_before')::bigint),to_timestamp((p->>'issue_accept_by')::bigint),
 to_timestamp((p->>'revoke_not_before')::bigint),to_timestamp((p->>'revoke_accept_by')::bigint),
 p->>'writer_fence_id',p->>'free_dashboard_sha256',to_timestamp((p->>'dashboard_checked_at')::bigint),
 to_timestamp((p->>'exclusive_until')::bigint),(p->>'prior_prod_carry_floor')::bigint,
 (p->>'prior_preview_carry_floor')::bigint);
 insert into smartcampus_private.standing_cf_v2_owner_witnesses
 values(p->>'deployment_id',(p->>'issue_sequence')::bigint,(p->>'revoke_sequence')::bigint,1,t,
 p->>'free_dashboard_sha256',to_timestamp((p->>'dashboard_checked_at')::bigint),to_timestamp((p->>'exclusive_until')::bigint));
 return t;
end $$;

-- Exact scope + current heads + current keys + owner-reviewed real new
-- positive dashboard and sole-writer facts. No signer or new static proof,
-- no new daily receipt, billing change, or rollout toggle.
create function smartcampus_private.renew_standing_cf_owner_witness_v2(p jsonb)
returns bigint language plpgsql volatile set search_path='' as $$
declare s smartcampus_private.standing_cf_v2_scope%rowtype;
 w smartcampus_private.standing_cf_v2_owner_witnesses%rowtype;
 t timestamptz; g bigint;
begin
 if not smartcampus_private.standing_cf_v2_exact_keys(p,
 array['deployment_id','account_id','credential_fingerprint','writer_fence_id','static_proof_sha256','free_dashboard_sha256'],
 array['issue_sequence','revoke_sequence','witness_generation','dashboard_checked_at','exclusive_until'],array[]::text[])
 then raise exception using errcode='22023',message='standing_v2_witness_shape';end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 perform 1 from smartcampus_personal.activation x where x.singleton
   and (x.deployment,x.issue_seq,x.revoke_seq)=(p->>'deployment_id',(p->>'issue_sequence')::bigint,(p->>'revoke_sequence')::bigint)
 for share;
 if not found then raise exception using errcode='42501',message='standing_v2_witness_activation';end if;
 perform 1 from smartcampus_private.assistant_config where config_key=1 for share;
 select * into s from smartcampus_private.standing_cf_v2_scope r where
 (r.deployment_id,r.issue_sequence,r.revoke_sequence)=(p->>'deployment_id',(p->>'issue_sequence')::bigint,(p->>'revoke_sequence')::bigint);
 if not found or (s.account_id,s.credential_fingerprint,s.writer_fence_id,s.static_proof_sha256)
    is distinct from (p->>'account_id',p->>'credential_fingerprint',p->>'writer_fence_id',p->>'static_proof_sha256')
   or not smartcampus_private.standing_cf_v2_heads(s.deployment_id,s.issue_sequence,s.revoke_sequence,
       s.issue_capsule_sha256,s.revoke_capsule_sha256,s.static_proof_sha256)
 then raise exception using errcode='42501',message='standing_v2_witness_scope';end if;
 perform 1 from smartcampus_private.standing_cf_v2_keys k where k.kid=s.issue_kid and k.key_state in ('active','retired') for share;
 if not found then raise exception using errcode='42501',message='standing_v2_revoked_key';end if;
 perform 1 from smartcampus_private.standing_cf_v2_keys k where k.kid=s.revoke_kid and k.key_state in ('active','retired') for share;
 if not found then raise exception using errcode='42501',message='standing_v2_revoked_key';end if;
 if exists(select from smartcampus_private.standing_cf_v2_invalidations i
   join smartcampus_private.standing_cf_v2_days d using(account_id,generation)
   where (d.deployment_id,d.issue_sequence,d.revoke_sequence)=(s.deployment_id,s.issue_sequence,s.revoke_sequence)
      and i.reason<>'evidence_unavailable')
 then raise exception using errcode='42501',message='standing_v2_owner_fence_invalidated';end if;
 select * into w from smartcampus_private.standing_cf_v2_witness(s.deployment_id,s.issue_sequence,s.revoke_sequence);
 t:=clock_timestamp();g:=(p->>'witness_generation')::bigint;
 if not found or g<>w.witness_generation+1 or (p->>'dashboard_checked_at')::bigint<=0
   or to_timestamp((p->>'dashboard_checked_at')::bigint)<t-interval '24 hours'
   or to_timestamp((p->>'dashboard_checked_at')::bigint)>t
   or to_timestamp((p->>'dashboard_checked_at')::bigint)<=w.dashboard_checked_at
   or to_timestamp((p->>'exclusive_until')::bigint)<=w.exclusive_until
 then raise exception using errcode='22023',message='standing_v2_witness_stale';end if;
 insert into smartcampus_private.standing_cf_v2_owner_witnesses
 values(s.deployment_id,s.issue_sequence,s.revoke_sequence,g,t,p->>'free_dashboard_sha256',
 to_timestamp((p->>'dashboard_checked_at')::bigint),to_timestamp((p->>'exclusive_until')::bigint));
 return g;
end $$;

-- Validate actual mounted SQL preimages. This migration does not mount
-- them or change the existing exact v1 require_release/reserve signatures.
create function smartcampus_private.standing_cf_v2_mounted(
 p smartcampus_private.standing_cf_v2_binding
) returns boolean language sql stable set search_path='' as $$
 select coalesce((
   select position('standing_cf_day_v2_current' in f.prosrc)>0
     and encode(sha256(convert_to(f.prosrc,'UTF8')),'hex')=p.require_release_sha256
   from pg_proc f where f.oid=to_regprocedure('smartcampus_personal.require_release(text,text,text,text,bigint,bigint,bigint)')),false)
 and coalesce((
   select position('standing_cf_day_v2_current' in f.prosrc)>0
     and encode(sha256(convert_to(f.prosrc,'UTF8')),'hex')=p.reserve_sha256
   from pg_proc f where f.oid=to_regprocedure('smartcampus_private.assistant_reserve_external_held(uuid,text,text,text,text,integer,integer)')),false)
$$;

-- Pure owner/verifier metadata reader. Users never see this via public API.
-- The future Python reader must validate the signature and exact metadata
-- including current key state; no inference when registration is missing.
create function smartcampus_private.read_standing_cf_v2(p_deployment text,p_purpose text)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare s smartcampus_private.standing_cf_v2_scope%rowtype; w smartcampus_private.standing_cf_v2_owner_witnesses%rowtype; ik text; rk text;
begin
 if current_setting('role',true) is distinct from 'smartcampus_workspace_api'
   or current_setting('transaction_isolation')<>'read committed'
   or p_purpose is null or p_purpose not in ('issue','revoke')
   or auth.uid() is null or (auth.jwt()->>'sub') is distinct from auth.uid()::text
   or current_setting('request.jwt.claim.sub',true) is distinct from auth.uid()::text
   or smartcampus_private.workspace_access_status() is distinct from 'active'
   or (p_purpose='issue' and public.current_user_has_active_consent() is not true) then return null; end if;
 -- Revoke is purpose-independent of daily availability and issue supersession.
 select r.* into s from smartcampus_private.standing_cf_v2_scope r
 join smartcampus_private.assistant_release_approval_watermarks wm
   on wm.deployment_id=r.deployment_id and wm.purpose=p_purpose
    and wm.latest_sequence=case when p_purpose='issue' then r.issue_sequence else r.revoke_sequence end
 join smartcampus_private.assistant_release_approvals a
   on (a.deployment_id,a.purpose,a.sequence)=(wm.deployment_id,wm.purpose,wm.latest_sequence)
 where r.deployment_id=p_deployment and not a.disabled
 order by r.accepted_at desc limit 1;
 if not found then return null; end if;
 select key_state into ik from smartcampus_private.standing_cf_v2_keys where kid=s.issue_kid;
 select key_state into rk from smartcampus_private.standing_cf_v2_keys where kid=s.revoke_kid;
 select * into w from smartcampus_private.standing_cf_v2_witness(s.deployment_id,s.issue_sequence,s.revoke_sequence);
 if not found or w.witness_generation is null then return null;end if;
 return to_jsonb(s)||jsonb_build_object('format','standing-v2','issue_key_state',ik,'revoke_key_state',rk,
   'witness_generation',w.witness_generation,'free_dashboard_sha256',w.free_dashboard_sha256,
   'dashboard_checked_at',w.dashboard_checked_at,'exclusive_until',w.exclusive_until);
end $$;

-- Existing require_release and held reserve MUST call this exact guard in
-- explicit native v2 mode. For v1 keep old expiry/sequence behavior unchanged,
-- and never call the v2 path merely because there is an expired v1 record.
create function smartcampus_private.standing_cf_day_v2_current(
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

-- Narrow machine updater; data is bounded metadata from an independent
-- trusted qualifier, NOT arbitrary browser evidence, usage endpoint,
-- signing authority, or user confirmation. No other DB writer may reopen
-- Preview or alter the current reviewed account/fence outside root's guard.
create function smartcampus_private.apply_standing_cf_day_v2(p jsonb)
returns bigint language plpgsql volatile security definer set search_path='' as $$
declare b smartcampus_private.standing_cf_v2_binding%rowtype;
 s smartcampus_private.standing_cf_v2_scope%rowtype; last_guard smartcampus_private.standing_cf_v2_days%rowtype;
 w smartcampus_private.standing_cf_v2_owner_witnesses%rowtype;
 x smartcampus_personal.activation%rowtype;
 at_time timestamptz; day_start_at timestamptz; observed timestamptz; expiry timestamptz;
 prod_gross bigint; carry bigint; prior_ceiling bigint; g bigint; n integer; rollout text;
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

-- Exact negatively observed current generation: revoke effective lease only
-- (no change to static scope, rollout, caps, historical rows or consent).
-- No drain needed to deny future wire; already marked unknown cost remains.
create function smartcampus_private.invalidate_standing_cf_day_v2(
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

-- Optional narrow, own-actor server reader for the pure verifier. No app
-- caller can write or choose the day/issue. Explicit selector ties latest
-- account row to exact current registered release.
create function smartcampus_private.read_standing_cf_day_v2(
 p_deployment text,p_issue bigint,p_revoke bigint
) returns jsonb language plpgsql stable security definer set search_path='' as $$
declare s jsonb; d smartcampus_private.standing_cf_v2_days%rowtype;
begin
 s:=smartcampus_private.read_standing_cf_v2(p_deployment,'issue');
 if s is null or (s->>'issue_sequence')::bigint is distinct from p_issue
   or (s->>'revoke_sequence')::bigint is distinct from p_revoke then return null; end if;
 select * into d from smartcampus_private.standing_cf_v2_days r where r.account_id=s->>'account_id'
 order by r.generation desc limit 1;
 if not found or d.deployment_id is distinct from p_deployment or d.issue_sequence is distinct from p_issue
   or d.revoke_sequence is distinct from p_revoke then return null; end if;
 return to_jsonb(d)||jsonb_build_object('invalidated',exists(
   select from smartcampus_private.standing_cf_v2_invalidations i
     where (i.account_id,i.generation)=(d.account_id,d.generation)));
end $$;

-- Independent machine read aggregate; no user identifiers or source bytes.
-- Static owner capsules/proof are purpose-signed public material, returned
-- only to the protected control-plane role, never the app or clients.
create function smartcampus_private.read_standing_cf_operator_v2()
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare b smartcampus_private.standing_cf_v2_binding%rowtype;
 s smartcampus_private.standing_cf_v2_scope%rowtype;
 w smartcampus_private.standing_cf_v2_owner_witnesses%rowtype;
 x smartcampus_personal.activation%rowtype;
 g smartcampus_private.standing_cf_v2_days%rowtype;
 t timestamptz:=statement_timestamp(); d timestamptz:=date_trunc('day',t,'UTC');
 gross bigint; carry bigint; pending bigint; low bigint; ik text; rk text;
 issue_capsule text; revoke_capsule text; proof text; heads boolean; exact_activation boolean; guard_active boolean;
begin
 if current_setting('role',true) is distinct from 'smartcampus_cf_day_v2_writer'
   or current_setting('transaction_isolation')<>'read committed' then return null;end if;
 select * into b from smartcampus_private.standing_cf_v2_binding where singleton;
 if not found or not smartcampus_private.standing_cf_v2_mounted(b) then return null;end if;
 select * into s from smartcampus_private.standing_cf_v2_scope r where
 (r.deployment_id,r.issue_sequence,r.revoke_sequence)=(b.deployment_id,b.issue_sequence,b.revoke_sequence);
 if not found then return null;end if;
 select * into w from smartcampus_private.standing_cf_v2_witness(s.deployment_id,s.issue_sequence,s.revoke_sequence);
 if not found or w.witness_generation is null then return null;end if;
 select * into x from smartcampus_personal.activation where singleton;
 select * into g from smartcampus_private.standing_cf_v2_days a where a.account_id=s.account_id
 order by a.generation desc limit 1;
 select a.capsule into issue_capsule from smartcampus_private.assistant_release_approvals a
 join smartcampus_private.assistant_release_approval_watermarks h
   on (h.deployment_id,h.purpose,h.latest_sequence)=(a.deployment_id,a.purpose,a.sequence)
 where (a.deployment_id,a.purpose,a.sequence)=(s.deployment_id,'issue',s.issue_sequence) and not a.disabled;
 select a.capsule into revoke_capsule from smartcampus_private.assistant_release_approvals a
 join smartcampus_private.assistant_release_approval_watermarks h
   on (h.deployment_id,h.purpose,h.latest_sequence)=(a.deployment_id,a.purpose,a.sequence)
 where (a.deployment_id,a.purpose,a.sequence)=(s.deployment_id,'revoke',s.revoke_sequence) and not a.disabled;
 select e.proof into proof from smartcampus_private.assistant_release_evidence e
 where (e.deployment_id,e.sequence)=(s.deployment_id,s.issue_sequence);
 select key_state into ik from smartcampus_private.standing_cf_v2_keys where kid=s.issue_kid;
 select key_state into rk from smartcampus_private.standing_cf_v2_keys where kid=s.revoke_kid;
 heads:=coalesce(issue_capsule is not null and revoke_capsule is not null and proof is not null
   and encode(sha256(convert_to(issue_capsule,'UTF8')),'hex')=s.issue_capsule_sha256
   and encode(sha256(convert_to(revoke_capsule,'UTF8')),'hex')=s.revoke_capsule_sha256
   and encode(sha256(convert_to(proof,'UTF8')),'hex')=s.static_proof_sha256,false);
 select coalesce(sum(a.reserved_units),0) into gross from smartcampus_private.assistant_usage_daily a
 where a.provider='cloudflare' and a.resource='neurons' and a.window_start=d;
 select greatest(s.prior_prod_carry_floor,coalesce(sum(greatest(a.reserved_units,coalesce(a.actual_units,0))),0)) into carry
 from smartcampus_private.assistant_attempts a where a.provider='cloudflare'
 and a.dispatch_marked_at<d and (a.status in ('sending','uncertain') or a.actual_units is null
   or a.settled_at>=d or a.settled_at is null);
 select (select count(*) from smartcampus_private.assistant_operations where state in ('pending','sending'))
      +(select count(*) from smartcampus_private.assistant_attempts where status='sending')
      +(select count(*) from public.ai_usage_ledger where state in ('reserved','sending')) into pending;
 select least(7000,
   coalesce((select min(a.prod_total) from smartcampus_private.standing_cf_v2_days a where a.account_id=s.account_id and a.day_start=d),7000),
   coalesce((select min(a.units_day) from smartcampus_private.assistant_provider_policy a
     where a.provider='cloudflare' and a.model='@cf/zai-org/glm-4.7-flash' and a.valid_until>=d),7000)) into low;
 -- Readback is not simply an immutable receipt digest. This is the
 -- current account-wide gate state, not an actor permission. Cold OFF
 -- staging, supersession, key/lease/policy drift or invalidation must
 -- not acknowledge an active guard after an uncertain update response.
 exact_activation:=coalesce(x.phase='active' and x.allow_cloudflare and not x.allow_groq
      and (x.deployment,x.source_sha,x.db_ref,x.issue_seq,x.revoke_seq)
          =(s.deployment_id,s.source_sha,s.prod_ref,s.issue_sequence,s.revoke_sequence),false);
 guard_active:=coalesce(heads and exact_activation and ik in ('active','retired') and rk in ('active','retired')
   and (g.deployment_id,g.issue_sequence,g.revoke_sequence)=(s.deployment_id,s.issue_sequence,s.revoke_sequence)
   and g.day_start=d and g.expires_at=x.valid_until and g.expires_at>t+interval '5 seconds'
   and g.expires_at<=w.exclusive_until and g.expires_at>d and g.expires_at<=d+interval '24 hours'-interval '3 minutes'
   and smartcampus_personal.lane_open('cloudflare')
   and exists(select from smartcampus_private.assistant_config c where c.config_key=1 and c.rollout='all')
   and not exists(select from smartcampus_private.standing_cf_v2_invalidations i
       where (i.account_id,i.generation)=(g.account_id,g.generation))
   and exists(select from smartcampus_private.assistant_provider_policy a
      where a.provider='cloudflare' and a.model='@cf/zai-org/glm-4.7-flash'
      and a.operator='cloudflare' and a.quota_scope='cloudflare-free' and a.recipient_id='cloudflare.glm47.flash.production-v1'
      and a.approved and a.verified_free and a.privacy_verified and a.account_verified and not a.synthetic_only
      and a.units_day=g.prod_total and a.valid_until=g.expires_at
      and a.requests_day=100 and a.requests_minute=5 and a.input_tokens_minute=250000
      and a.max_input_tokens=80000 and a.context_tokens=131072 and a.max_output_tokens=2000),false);
 return jsonb_build_object('scope',to_jsonb(s)||jsonb_build_object('format','standing-v2',
     'issue_key_state',ik,'revoke_key_state',rk,'witness_generation',w.witness_generation,
     'free_dashboard_sha256',w.free_dashboard_sha256,'dashboard_checked_at',w.dashboard_checked_at,'exclusive_until',w.exclusive_until),
   'issue_capsule',issue_capsule,'revoke_capsule',revoke_capsule,'proof',proof,'heads_current',heads,
   'observed_at',floor(extract(epoch from t))::bigint,'window_start',floor(extract(epoch from d))::bigint,
   'prod_gross',gross,'prod_carry',carry,'prod_pending',pending,'same_day_prod_ceiling',low,
   'generation',coalesce(g.generation,0),'current_proof_sha256',g.proof_sha256,
   'activation_exact',exact_activation,'current_guard_active',guard_active,
   'current_effective_expiry',case when exact_activation then floor(extract(epoch from x.valid_until))::bigint end,
   'current_guard_day_start',floor(extract(epoch from g.day_start))::bigint);
end $$;

revoke all on function smartcampus_private.standing_cf_v2_keep_key(),
 smartcampus_private.standing_cf_v2_exact_keys(jsonb,text[],text[],text[]),
 smartcampus_private.standing_cf_v2_heads(text,bigint,bigint,text,text,text),
 smartcampus_private.register_standing_cf_v2(jsonb),
 smartcampus_private.renew_standing_cf_owner_witness_v2(jsonb),
 smartcampus_private.standing_cf_v2_witness(text,bigint,bigint),
 smartcampus_private.standing_cf_v2_mounted(smartcampus_private.standing_cf_v2_binding),
 smartcampus_private.read_standing_cf_v2(text,text),
 smartcampus_private.standing_cf_day_v2_current(text,text,text,bigint,bigint,bigint,bigint),
 smartcampus_private.apply_standing_cf_day_v2(jsonb),
 smartcampus_private.invalidate_standing_cf_day_v2(text,bigint,text,text),
 smartcampus_private.read_standing_cf_day_v2(text,bigint,bigint),
 smartcampus_private.read_standing_cf_operator_v2()
 from public,anon,authenticated,service_role,smartcampus_workspace_api,smartcampus_cf_day_v2_writer;
grant execute on function smartcampus_private.read_standing_cf_v2(text,text),
 smartcampus_private.read_standing_cf_day_v2(text,bigint,bigint),
 smartcampus_private.standing_cf_day_v2_current(text,text,text,bigint,bigint,bigint,bigint)
 to smartcampus_workspace_api;
grant execute on function smartcampus_private.apply_standing_cf_day_v2(jsonb),
 smartcampus_private.invalidate_standing_cf_day_v2(text,bigint,text,text),
 smartcampus_private.read_standing_cf_operator_v2()
 to smartcampus_cf_day_v2_writer;
-- Registration intentionally owner-only; no binding row/key/signature is installed.
commit;
