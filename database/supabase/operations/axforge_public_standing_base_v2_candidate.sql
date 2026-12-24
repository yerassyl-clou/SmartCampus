-- Held owner-only AxForge public/standing-base compatibility successor.
-- Exact forward overlay after R7 + R6 + standing runtime; no grant, consent,
-- quota, key, lane, standing selector or existing CF/Groq writer is changed.
begin;
set local lock_timeout='3s';
set local statement_timeout='20s';

do $preimage$
declare item record;
begin
 if current_setting('smartcampus.axforge_standing_install_ref',true) is distinct from 'xfixvobhhzdvxajjwjlj'
    or to_regclass('smartcampus_private.production_admission') is null
    or to_regclass('smartcampus_private.preview_route_receipts') is not null
    or to_regprocedure('smartcampus_private.standing_cf_v2_selected(text,bigint,bigint)') is null
    or to_regprocedure('smartcampus_private.standing_cf_day_v2_current(text,text,text,bigint,bigint,bigint,bigint)') is null
    or to_regprocedure('smartcampus_private.read_standing_cf_v2(text,text)') is null
 then raise exception using errcode='42501',message='axforge_standing_exact_production_required'; end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 if exists(select from smartcampus_personal.lane_control where provider='axforge' and not paused)
    or exists(select from smartcampus_private.axp_account where not paused)
    or exists(select from smartcampus_private.axp_turn x join smartcampus_private.assistant_operations o
      on (o.id,o.owner_key)=(x.operation_id,x.actor) where o.state in ('pending','sending'))
 then raise exception using errcode='42501',message='axforge_standing_paused_drained_required'; end if;
 for item in select * from (values
  ('axp_guard(jsonb,smartcampus_private.axp_edition)','d2a6fca2f6978769ac19e0ce52cf1d38e768746b06511849ae5274a891aed7d7'),
  ('read_axforge_public_scope(uuid,text,text,text)','d476aabefc81cc500a14bf2859aa67dc99d742de49dd5cdf8b4748d9a0e6547f'),
  ('write_axforge_public_consent(uuid,uuid,boolean,jsonb)','07084cd24d74a861c821540ed47ce96f8f25ff6450908f4e7d2f95b1502c8a1e'),
  ('axp_effective_consent(smartcampus_private.axp_edition)','a380bfb722eac063065cccd2e23f69056f811c7b6e615765b53f08d38cc9b12e'),
  ('claim_axforge_public_operation(uuid,uuid,text,text,jsonb)','92d2ef0f1fa65b6291015d2b79a8581ff0f1ec71fb5b84a90b64371d68557c50'),
  ('prior_axforge_public_admission(uuid,jsonb)','580ee3fcbca1ab4eecbac21fd620f8344e8cddf0dbe3b3fff4db3cffce4902f9'),
  ('mark_axforge_public(uuid,jsonb,text,integer,integer)','0891a55c6ac9c1ce51319fb60c4873bb26919669aeea467790cc0cbd40c69cb7'),
  ('axp_current_mark(uuid,uuid,jsonb,text,text)','8a4238c3a84834896fbece14c8ee0603d30543d2f0244273fa56b2b4b4d844d0'),
  ('cancel_axforge_public_unmarked(uuid,jsonb)','d180cd685fcb7a00af38e9f87f48712fc6b3ff77f58791fa56e2e49c16f7e50d'),
  ('read_axforge_public_result(uuid,uuid,uuid,jsonb)','105ba5dbab69717c9b379537711ce73449830bde069e538f992d847f0ef6580a'),
  ('axforge_public_admission_available(uuid,jsonb)','5fe6bb444e9afc26cb945779420ca6b4b0252e02241acdef89ed3cd8896c0f63')
 ) as pins(sig,sha)
 loop
   if (select encode(sha256(convert_to(prosrc,'UTF8')),'hex') from pg_proc
       where oid=to_regprocedure('smartcampus_private.'||item.sig)) is distinct from item.sha
   then raise exception using errcode='42501',message='axforge_standing_preimage_mismatch'; end if;
 end loop;
end $preimage$;

-- Existing consent remains V1-only. A mode change cannot silently admit an old
-- vote, and standing-day changes do NOT change consent or its epoch.
alter table smartcampus_private.axp_consent add column standing_mode boolean not null default false;
-- Existing V1 turns stay NULL; the standing-only subset is immutable to the API
-- actor and includes exact target, both watermarks, own expiry and
-- independent static signature digests. The charge table/holds are unchanged.
alter table smartcampus_private.axp_turn add column standing_base jsonb,
 add constraint axp_standing_base_shape check(standing_base is null or (
   jsonb_typeof(standing_base)='object'
   and standing_base ?& array['dpl','sha','ref','base_issue','base_revoke','base_expires','base_mode','base_issue_sha','base_revoke_sha']
   and (standing_base-array['dpl','sha','ref','base_issue','base_revoke','base_expires','base_mode','base_issue_sha','base_revoke_sha'])='{}'::jsonb
   and standing_base->>'base_mode'='standing-v2-static'));

create function smartcampus_private.axp_current_standing_mode()
returns boolean language sql stable security invoker set search_path='' as $$
 select smartcampus_private.standing_cf_v2_selected(a.deployment,a.issue_seq,a.revoke_seq)
   from smartcampus_personal.activation a where a.singleton
$$;

-- Return only a base seal. No provider/model/credential/CF quota grant or
-- Cloudflare lane authority can be created here.
create function smartcampus_private.axp_standing_binding(p jsonb)
returns jsonb language sql immutable security invoker set search_path='' as $$
 select case when p->>'base_mode'='standing-v2-static' then jsonb_build_object(
   'dpl',p->'dpl','sha',p->'sha','ref',p->'ref','base_issue',p->'base_issue',
   'base_revoke',p->'base_revoke','base_expires',p->'base_expires','base_mode',p->'base_mode',
   'base_issue_sha',p->'base_issue_sha','base_revoke_sha',p->'base_revoke_sha') end
$$;
create function smartcampus_private.axp_binding_matches(frozen jsonb,p jsonb)
returns boolean language sql immutable security invoker set search_path='' as $$
 select coalesce(case when frozen is null then
    not (p ?| array['base_mode','base_issue_sha','base_revoke_sha'])
 else frozen=smartcampus_private.axp_standing_binding(p) end,false)
$$;
-- Saved history compares the exact static release binding; Cloudflare
-- day/generation is not included and cannot invalidate existing history.
create function smartcampus_private.axp_saved_binding_matches(frozen jsonb,p jsonb)
returns boolean language sql immutable security invoker set search_path='' as $$
 select smartcampus_private.axp_binding_matches(frozen,p)
$$;

-- This purpose-independent reader deliberately does not seek an issue/daily
-- proof; new standing registration is not a new Ax permission. Compare the
-- exact verified static revoke digest checked by the app to native registration.
create function smartcampus_private.axp_standing_revoke_current(p jsonb)
returns boolean language plpgsql volatile security invoker set search_path='' as $$
declare s jsonb; seq bigint;
begin
 if jsonb_typeof(p) is distinct from 'object' or p->>'base_mode' is distinct from 'standing-v2-static'
    or p->>'ref' is distinct from 'xfixvobhhzdvxajjwjlj' or p->>'sha' !~ '^[a-f0-9]{40}$'
    or p->>'dpl' !~ '^dpl_[A-Za-z0-9]{8,64}$'
    or jsonb_typeof(p->'base_revoke') is distinct from 'number' or p->>'base_revoke' !~ '^[1-9][0-9]{0,17}$'
    or p->>'base_revoke_sha' !~ '^[a-f0-9]{64}$' or p->>'base_revoke_sha'=repeat('0',64)
 then return false; end if;
 seq:=(p->>'base_revoke')::bigint;
 s:=smartcampus_private.read_standing_cf_v2(p->>'dpl','revoke');
 return coalesce(s->>'format'='standing-v2'
    and (s->>'deployment_id',s->>'source_sha',s->>'prod_ref',s->>'revoke_sequence',s->>'revoke_capsule_sha256')
        =(p->>'dpl',p->>'sha',p->>'ref',seq::text,p->>'base_revoke_sha')
    and s->>'revoke_key_state' in ('active','retired')
    and exists(select from smartcampus_private.assistant_release_approval_watermarks w
        join smartcampus_private.assistant_release_approvals a
        on (a.deployment_id,a.purpose,a.sequence)=(w.deployment_id,w.purpose,w.latest_sequence)
        where (w.deployment_id,w.purpose,w.latest_sequence)=(p->>'dpl','revoke',seq)
        and not a.disabled and a.capsule is not null
        and encode(sha256(convert_to(a.capsule,'UTF8')),'hex')=p->>'base_revoke_sha'),false);
end $$;

-- Exact static current mounted release pair, not a CF provider admission.
-- The owner's global phase and current key heads still fence all egress, but
-- a CF daily budget expiry, invalidation, lane pause or wallet observation
-- cannot by itself grant or deny an independently signed, bounded Ax lane.
create function smartcampus_private.axp_static_pair_current(p jsonb)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare f smartcampus_personal.activation%rowtype;
 b smartcampus_private.standing_cf_v2_binding%rowtype;
 s smartcampus_private.standing_cf_v2_scope%rowtype;
 keys constant text[]:=array['dpl','sha','ref','base_issue','base_revoke','base_mode','base_issue_sha','base_revoke_sha'];
begin
 if smartcampus_private.axp_actor(true) is null or current_setting('role',true) is distinct from 'smartcampus_workspace_api'
    or current_setting('transaction_isolation',true)<>'read committed'
    or jsonb_typeof(p) is distinct from 'object'
    or not (p ?& keys) or (p-keys)<>'{}'::jsonb or p->>'base_mode' is distinct from 'standing-v2-static'
    or exists(select from unnest(array['base_issue','base_revoke']) k where jsonb_typeof(p->k) is distinct from 'number'
         or p->>k !~ '^[1-9][0-9]{0,17}$')
    or p->>'ref' is distinct from 'xfixvobhhzdvxajjwjlj'
    or p->>'sha' !~ '^[a-f0-9]{40}$' or p->>'dpl' !~ '^dpl_[A-Za-z0-9]{8,64}$'
    or exists(select from unnest(array['base_issue_sha','base_revoke_sha']) k where jsonb_typeof(p->k) is distinct from 'string'
          or p->>k !~ '^[a-f0-9]{64}$' or p->>k=repeat('0',64))
 then return false; end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 select * into f from smartcampus_personal.activation a where singleton for share;
 if not found or f.phase is distinct from 'active'
    or not f.allow_cloudflare or f.allow_groq
    or (f.deployment,f.source_sha,f.db_ref,f.issue_seq,f.revoke_seq) is distinct from
       (p->>'dpl',p->>'sha',p->>'ref',(p->>'base_issue')::bigint,(p->>'base_revoke')::bigint)
 then return false; end if;
 select * into b from smartcampus_private.standing_cf_v2_binding where singleton for share;
 if not found or (b.deployment_id,b.issue_sequence,b.revoke_sequence) is distinct from
    (f.deployment,f.issue_seq,f.revoke_seq) or not smartcampus_private.standing_cf_v2_mounted(b)
 then return false; end if;
 select * into s from smartcampus_private.standing_cf_v2_scope q where
    (q.deployment_id,q.issue_sequence,q.revoke_sequence)=(f.deployment,f.issue_seq,f.revoke_seq);
 if not found or (s.source_sha,s.prod_ref,s.issue_capsule_sha256,s.revoke_capsule_sha256) is distinct from
    (f.source_sha,f.db_ref,p->>'base_issue_sha',p->>'base_revoke_sha')
    or not smartcampus_private.standing_cf_v2_heads(f.deployment,f.issue_seq,f.revoke_seq,
         s.issue_capsule_sha256,s.revoke_capsule_sha256,s.static_proof_sha256)
 then return false; end if;
 perform 1 from smartcampus_private.standing_cf_v2_keys k where k.kid=s.issue_kid and k.purpose='issue'
    and k.key_state in ('active','retired') for share;
 if not found then return false; end if;
 perform 1 from smartcampus_private.standing_cf_v2_keys k where k.kid=s.revoke_kid and k.purpose='revoke'
    and k.key_state in ('active','retired') for share;
 return found;
exception when invalid_text_representation or numeric_value_out_of_range then return false;
end $$;

-- Native selection cannot be overridden by request/GUC. An Ax standing base
-- carries the exact static issue+revoke hashes plus independent Ax expiry,
-- never a CF daily generation. Legacy path retains its original strict guard.
create function smartcampus_private.axp_base_authorized(p jsonb)
returns boolean language plpgsql volatile security invoker set search_path='' as $$
declare f smartcampus_personal.activation%rowtype; selected boolean;
 extra constant text[]:=array['base_mode','base_issue_sha','base_revoke_sha'];
 keys constant text[]:=array['dpl','sha','ref','base_issue','base_revoke','base_expires','ax_issue','ax_revoke','ax_expires','approval_sha','notice_sha'];
begin
 if jsonb_typeof(p) is distinct from 'object' then return false; end if;
 -- Caller acquires the same lock before all state/mark operations. Static
 -- pair readers also take it, prior to row locks, to preserve lock ordering.
 if p ? 'base_mode' then perform pg_catalog.pg_advisory_xact_lock(11706031,1); end if;
 select * into f from smartcampus_personal.activation a where singleton for share;
 if not found then return false; end if;
 selected:=smartcampus_private.standing_cf_v2_selected(f.deployment,f.issue_seq,f.revoke_seq);
 if not selected then return not (p ?| extra); end if;
 if not (p ?& (keys||extra)) or (p-(keys||extra))<>'{}'::jsonb
    or jsonb_typeof(p->'base_expires') is distinct from 'number' or p->>'base_expires' !~ '^[1-9][0-9]{0,9}$'
    or p->'base_expires' is distinct from p->'ax_expires'
    or (p->>'base_expires')::bigint not between 1 and 4102444800
 then return false; end if;
 return smartcampus_private.axp_static_pair_current(
    p-array['base_expires','ax_issue','ax_revoke','ax_expires','approval_sha','notice_sha']);
end $$;

-- Called only to verify an already-owned, frozen, temporary local excerpt
-- before and after reading source; never a mark, new claim or new provider.
create function smartcampus_private.axp_public_standing_local_base(p_operation uuid,p_guard jsonb)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare who uuid:=smartcampus_private.axp_actor(true); x smartcampus_private.axp_turn%rowtype;
begin
 if who is null or p_operation is null then return false; end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 select * into x from smartcampus_private.axp_turn a
   where (a.operation_id,a.actor)=(p_operation,who) for share;
 return coalesce(x.standing_base is not null and smartcampus_private.axp_binding_matches(x.standing_base,p_guard)
       and smartcampus_private.axp_base_authorized(p_guard),false);
end $$;

-- Exact anchors are checked once per replacement; the preimages above attest
-- the entire installed functions. R6 funding checks, R7 notice and existing
-- ACL/security-definer mode stay unchanged. No edit to generic CF functions.
do $overlay$
declare x record; d text;
begin
 for x in select * from (values
 ('axp_guard(jsonb,smartcampus_private.axp_edition)',
  $a$ d jsonb; funding jsonb; i bigint;$a$,
  $b$ d jsonb; funding jsonb; i bigint; standing_static boolean:=false;$b$),
 ('axp_guard(jsonb,smartcampus_private.axp_edition)',
  $a$begin
 if p_edition.edition_id is null or jsonb_typeof(p_guard) is distinct from 'object'$a$,
  $b$begin
 if not smartcampus_private.axp_base_authorized(p_guard) then return null; end if;
 standing_static:=coalesce(p_guard->>'base_mode'='standing-v2-static',false);
 p_guard:=p_guard-array['base_mode','base_issue_sha','base_revoke_sha'];
 if p_edition.edition_id is null or jsonb_typeof(p_guard) is distinct from 'object'$b$),
 ('axp_guard(jsonb,smartcampus_private.axp_edition)',
  $a$ select * into f from smartcampus_personal.activation where singleton for share;
 if f.phase$a$,
  $b$ select * into f from smartcampus_personal.activation where singleton for share;
 -- This is a local copy, never modify the global/CF activation. The bound
 -- Ax expiry is checked against its native signed manifest below.
 if standing_static then f.valid_until:=to_timestamp((p_guard->>'ax_expires')::bigint); end if;
 if f.phase$b$),
 ('axp_guard(jsonb,smartcampus_private.axp_edition)',
  $a$ d:=g.manifest::jsonb;
 select * into a$a$,
  $b$ d:=g.manifest::jsonb;
 if standing_static and d->'expires_at' is distinct from p_guard->'ax_expires' then return null; end if;
 select * into a$b$),
 ('read_axforge_public_scope(uuid,text,text,text)',
  $a$ select n.* into c from smartcampus_private.axp_consent$a$,
  $b$ perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 select n.* into c from smartcampus_private.axp_consent$b$),
 ('read_axforge_public_scope(uuid,text,text,text)',
  $a$       and (a.deployment,a.source_sha,a.db_ref)=(p_dpl,p_sha,p_ref) and a.valid_until>clock_timestamp() for share)$a$,
  $b$       and (a.deployment,a.source_sha,a.db_ref)=(p_dpl,p_sha,p_ref)
       and (case when smartcampus_private.axp_current_standing_mode() then exists(
         select from smartcampus_private.standing_cf_v2_scope z
         where (z.deployment_id,z.issue_sequence,z.revoke_sequence)=(a.deployment,a.issue_seq,a.revoke_seq)
            and smartcampus_private.axp_static_pair_current(jsonb_build_object(
             'dpl',p_dpl,'sha',p_sha,'ref',p_ref,'base_issue',a.issue_seq,'base_revoke',a.revoke_seq,
             'base_mode','standing-v2-static','base_issue_sha',z.issue_capsule_sha256,'base_revoke_sha',z.revoke_capsule_sha256)))
         else a.valid_until>clock_timestamp() end) for share)$b$),
 ('read_axforge_public_scope(uuid,text,text,text)',
  $a$            and c.base_epoch=(select p.consent_accepted_at from public.auth_profiles p where p.owner_key=who)$a$,
  $b$            and c.standing_mode=smartcampus_private.axp_current_standing_mode()
            and c.base_epoch=(select p.consent_accepted_at from public.auth_profiles p where p.owner_key=who)$b$),
 ('write_axforge_public_consent(uuid,uuid,boolean,jsonb)',
  $a$       and (c.edition_id,c.authority_sha)=(e.edition_id,e.authority_sha) and c.notice_sha=notice$a$,
  $b$       and (c.edition_id,c.authority_sha)=(e.edition_id,e.authority_sha) and c.notice_sha=notice
       and c.standing_mode=smartcampus_private.axp_current_standing_mode()$b$),
 ('write_axforge_public_consent(uuid,uuid,boolean,jsonb)',
  $a$   insert into smartcampus_private.axp_consent
   values(who,p_thread,e.edition_id,e.authority_sha,notice,base_epoch_value,epoch_value,false)
   on conflict(actor,thread_id) do update set edition_id=excluded.edition_id,authority_sha=excluded.authority_sha,
      notice_sha=excluded.notice_sha,base_epoch=excluded.base_epoch,epoch=excluded.epoch,revoked=false;$a$,
  $b$    insert into smartcampus_private.axp_consent
    values(who,p_thread,e.edition_id,e.authority_sha,notice,base_epoch_value,epoch_value,false,
           smartcampus_private.axp_current_standing_mode())
    on conflict(actor,thread_id) do update set edition_id=excluded.edition_id,authority_sha=excluded.authority_sha,
       notice_sha=excluded.notice_sha,base_epoch=excluded.base_epoch,epoch=excluded.epoch,revoked=false,
       standing_mode=excluded.standing_mode;$b$),
 ('write_axforge_public_consent(uuid,uuid,boolean,jsonb)',
  $a$   if c.epoch is null or jsonb_typeof(p_guard) is distinct from 'object'
     or not (p_guard ?& array['dpl','sha','ref','base_revoke'])$a$,
  $b$    if c.epoch is null or jsonb_typeof(p_guard) is distinct from 'object' then return 'route_unverified'; end if;
    -- Standing revoke is independently current, even without day/issue/Ax grant.
    if p_guard ? 'base_mode' then
      if not (p_guard ?& array['dpl','sha','ref','base_revoke','base_mode','base_revoke_sha'])
        or (p_guard-array['dpl','sha','ref','base_revoke','base_mode','base_revoke_sha'])<>'{}'::jsonb
        or not smartcampus_private.axp_standing_revoke_current(p_guard)
      then return 'route_unverified'; end if;
    elsif exists(select from smartcampus_private.standing_cf_v2_scope z
      where z.deployment_id=p_guard->>'dpl' and z.revoke_sequence::text=p_guard->>'base_revoke')
    then return 'route_unverified';
    end if;
    p_guard:=p_guard-array['base_mode','base_revoke_sha'];
    if not (p_guard ?& array['dpl','sha','ref','base_revoke'])$b$),
 ('axp_effective_consent(smartcampus_private.axp_edition)',
  $a$   and q.base_epoch=p.consent_accepted_at and not q.revoked$a$,
  $b$   and q.base_epoch=p.consent_accepted_at and not q.revoked
   and q.standing_mode=smartcampus_private.axp_current_standing_mode()$b$),
 ('claim_axforge_public_operation(uuid,uuid,text,text,jsonb)',
  $a$ fp text; id_value uuid; epoch_value bigint; route text; approval text;$a$,
  $b$ fp text; id_value uuid; epoch_value bigint; route text; approval text;
 fp_data jsonb; frozen jsonb;$b$),
 ('claim_axforge_public_operation(uuid,uuid,text,text,jsonb)',
  $a$ fp:=encode(sha256(convert_to(jsonb_build_array('axforge-public-course-v1',p_thread::text,
            e.source_fingerprint::text,e.edition_id::text,approval,epoch_value,p_intent,p_language)::text,'UTF8')),'hex');$a$,
  $b$ frozen:=smartcampus_private.axp_standing_binding(p_guard);
 fp_data:=jsonb_build_array('axforge-public-course-v1',p_thread::text,
             e.source_fingerprint::text,e.edition_id::text,approval,epoch_value,p_intent,p_language);
 fp:=encode(sha256(convert_to((fp_data||case when frozen is null then '[]'::jsonb
                else jsonb_build_array(frozen) end)::text,'UTF8')),'hex');$b$),
 ('claim_axforge_public_operation(uuid,uuid,text,text,jsonb)',
  $a$   if x.operation_id is null or o.request_fingerprint<>fp
   then return query select 'operation_conflict',null::uuid,null::uuid,null::text,null::uuid,null::text,null::bigint; return; end if;$a$,
  $b$    if x.operation_id is null or (o.request_fingerprint<>fp and not (
        o.state='succeeded' and x.standing_base is not null
        and smartcampus_private.axp_saved_binding_matches(x.standing_base,p_guard)
        and o.request_fingerprint=encode(sha256(convert_to(
            (fp_data||jsonb_build_array(x.standing_base))::text,'UTF8')),'hex')))
    then return query select 'operation_conflict',null::uuid,null::uuid,null::text,null::uuid,null::text,null::bigint; return; end if;$b$),
 ('claim_axforge_public_operation(uuid,uuid,text,text,jsonb)',
  $a$                 e.authority_sha,epoch_value,approval,p_intent,p_language);$a$,
  $b$                  e.authority_sha,epoch_value,approval,p_intent,p_language,frozen);$b$),
 ('prior_axforge_public_admission(uuid,jsonb)',
  $a$ if smartcampus_private.axp_guard(p_guard,e) is null$a$,
  $b$ if not smartcampus_private.axp_binding_matches(x.standing_base,p_guard)
    or smartcampus_private.axp_guard(p_guard,e) is null$b$),
 ('mark_axforge_public(uuid,jsonb,text,integer,integer)',
  $a$ if f is null or (x.document_id,x.edition_id,x.source_fingerprint,x.edition_authority_sha,x.approval_sha,x.notice_epoch)$a$,
  $b$ if f is null or not smartcampus_private.axp_binding_matches(x.standing_base,p_guard)
    or (x.document_id,x.edition_id,x.source_fingerprint,x.edition_authority_sha,x.approval_sha,x.notice_epoch)$b$),
 ('axp_current_mark(uuid,uuid,jsonb,text,text)',
  $a$ if who is null or p_stage is null or p_stage not in ('wire','publication') then return false; end if;$a$,
  $b$ if who is null or p_stage is null or p_stage not in ('wire','publication') then return false; end if;
 if p_guard ? 'base_mode' then perform pg_catalog.pg_advisory_xact_lock(11706031,1); end if;$b$),
 ('axp_current_mark(uuid,uuid,jsonb,text,text)',
  $a$ if f is null or (x.document_id,x.edition_id,x.source_fingerprint,x.edition_authority_sha,x.approval_sha,x.notice_epoch)$a$,
  $b$ if f is null or not smartcampus_private.axp_binding_matches(x.standing_base,p_guard)
    or (x.document_id,x.edition_id,x.source_fingerprint,x.edition_authority_sha,x.approval_sha,x.notice_epoch)$b$),
 ('cancel_axforge_public_unmarked(uuid,jsonb)',
  $a$ if o.id is null or x.operation_id is null or x.approval_sha is distinct from p_guard->>'approval_sha'$a$,
  $b$ if o.id is null or x.operation_id is null or x.approval_sha is distinct from p_guard->>'approval_sha'
    or not smartcampus_private.axp_binding_matches(x.standing_base,p_guard)$b$),
 ('read_axforge_public_result(uuid,uuid,uuid,jsonb)',
  $a$ if who is null then return null; end if;$a$,
  $b$ if who is null then return null; end if;
 if p_guard ? 'base_mode' then perform pg_catalog.pg_advisory_xact_lock(11706031,1); end if;$b$),
 ('read_axforge_public_result(uuid,uuid,uuid,jsonb)',
  $a$ if x.operation_id is null or smartcampus_private.axp_guard(p_guard,e) is null$a$,
  $b$ if x.operation_id is null or not smartcampus_private.axp_saved_binding_matches(x.standing_base,p_guard)
    or smartcampus_private.axp_guard(p_guard,e) is null$b$),
 ('axforge_public_admission_available(uuid,jsonb)',
  $a$ if who is null then return false; end if;$a$,
  $b$ if who is null then return false; end if;
 if p_guard ? 'base_mode' then perform pg_catalog.pg_advisory_xact_lock(11706031,1); end if;$b$)
 ) as replacements(sig,old_body,new_body)
 loop
   select pg_get_functiondef(('smartcampus_private.'||x.sig)::regprocedure) into d;
   if length(d)-length(replace(d,x.old_body,''))<>length(x.old_body)
   then raise exception using errcode='42501',message='axforge_standing_overlay_anchor_mismatch',detail=x.sig||':'||left(x.old_body,100); end if;
   execute replace(d,x.old_body,x.new_body);
 end loop;
end $overlay$;

-- Durable observed ordering for explicit public-Ax consent. The previous
-- four-argument mutation remains withdrawal-only so an older app/runtime
-- can still reduce permission but cannot submit an unseen stale positive.
-- All cursor/receipt state is owner+thread or owner+key, with no API DML.
create table smartcampus_private.axp_consent_cursor(
 actor uuid not null, thread_id uuid not null,
 revision bigint not null check(revision between 0 and 9007199254740991),
 primary key(actor,thread_id),
 foreign key(actor,thread_id) references public.threads(owner_key,id) on delete cascade);
create table smartcampus_private.axp_consent_revision_event(
 actor uuid not null references public.auth_profiles(owner_key) on delete cascade,
 nonce uuid not null, thread_id uuid not null, accepted boolean not null,
 expected_revision bigint not null check(expected_revision between 0 and 9007199254740991),
 applied_revision bigint not null check(applied_revision between 1 and 9007199254740991),
 primary key(actor,nonce));
alter table smartcampus_private.axp_consent_cursor enable row level security;
alter table smartcampus_private.axp_consent_revision_event enable row level security;
revoke all on table smartcampus_private.axp_consent_cursor,smartcampus_private.axp_consent_revision_event
 from public,anon,authenticated,service_role,smartcampus_workspace_api;

create function smartcampus_private.axforge_public_consent_revision(p_thread uuid)
returns bigint language plpgsql volatile security definer set search_path='' as $$
declare who uuid:=smartcampus_private.axp_actor(false); v bigint;
begin
 if who is null or p_thread is null then return null; end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 if not exists(select from public.threads where (owner_key,id)=(who,p_thread) for share) then return null; end if;
 select revision into v from smartcampus_private.axp_consent_cursor where (actor,thread_id)=(who,p_thread) for share;
 return coalesce(v,0);
end $$;

alter function smartcampus_private.write_axforge_public_consent(uuid,uuid,boolean,jsonb)
 rename to axp_write_consent_internal;
revoke all on function smartcampus_private.axp_write_consent_internal(uuid,uuid,boolean,jsonb)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;

-- A withdrawal with no accepted consent still has to advance the durable
-- cursor, to invalidate an already-in-flight older positive. Validate the
-- same native purpose-independent release guard as real withdrawal.
create function smartcampus_private.axp_empty_withdrawal_guard(p jsonb)
returns boolean language plpgsql volatile security invoker set search_path='' as $$
declare seq bigint;
begin
 if jsonb_typeof(p) is distinct from 'object' then return false; end if;
 if p ? 'base_mode' then
   return (p ?& array['dpl','sha','ref','base_revoke','base_mode','base_revoke_sha'])
    and (p-array['dpl','sha','ref','base_revoke','base_mode','base_revoke_sha'])='{}'::jsonb
    and smartcampus_private.axp_standing_revoke_current(p);
 end if;
 if not (p ?& array['dpl','sha','ref','base_revoke'])
   or (p-array['dpl','sha','ref','base_revoke'])<>'{}'::jsonb
   or p->>'ref' is distinct from 'xfixvobhhzdvxajjwjlj'
   or p->>'dpl' !~ '^dpl_[A-Za-z0-9]{8,64}$' or p->>'sha' !~ '^[a-f0-9]{40}$'
   or p->>'base_revoke' !~ '^[1-9][0-9]{0,17}$'
   or exists(select from smartcampus_private.standing_cf_v2_scope z
       where z.deployment_id=p->>'dpl' and z.revoke_sequence::text=p->>'base_revoke')
 then return false; end if;
 select latest_sequence into seq from smartcampus_private.assistant_release_approval_watermarks
   where deployment_id=p->>'dpl' and purpose='revoke' for share;
 return coalesce(seq=(p->>'base_revoke')::bigint and exists(select from smartcampus_private.assistant_release_approvals a
   where (a.deployment_id,a.purpose,a.sequence)=(p->>'dpl','revoke',seq) and not a.disabled and a.capsule is not null),false);
exception when invalid_text_representation or numeric_value_out_of_range then return false;
end $$;

create function smartcampus_private.write_axforge_public_consent_revision(
 p_thread uuid,p_key uuid,p_accepted boolean,p_guard jsonb,p_expected bigint)
returns text language plpgsql volatile security definer set search_path='' as $$
declare who uuid:=smartcampus_private.axp_actor(false); rev bigint; applied bigint; outcome text;
 old smartcampus_private.axp_consent_revision_event%rowtype;
 legacy smartcampus_private.axp_consent_event%rowtype; c smartcampus_private.axp_consent%rowtype;
begin
 if who is null or p_thread is null or p_key is null or p_accepted is null
    or p_key='00000000-0000-0000-0000-000000000000' or p_expected is null
    or p_expected not between 0 and 9007199254740991
 then return 'route_unverified'; end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 rev:=smartcampus_private.axforge_public_consent_revision(p_thread);
 if rev is null then return 'route_unverified'; end if;
 select * into old from smartcampus_private.axp_consent_revision_event
   where (actor,nonce)=(who,p_key) for share;
 if found then
   if (old.thread_id,old.accepted,old.expected_revision,old.applied_revision) is distinct from
      (p_thread,p_accepted,p_expected,rev) then return 'operation_conflict'; end if;
   if p_accepted then
     -- Legacy internal replay checks current owner, source, notice, scope and
     -- exact epoch, never reapplies the stored accepted event.
     return smartcampus_private.axp_write_consent_internal(p_thread,p_key,true,p_guard);
   end if;
   return case when smartcampus_private.axp_empty_withdrawal_guard(p_guard) and not exists(
     select from smartcampus_private.axp_consent where (actor,thread_id)=(who,p_thread) and not revoked)
     then 'revoked' else 'operation_conflict' end;
 end if;
 -- A pre-overlay nonce can be recognized but can never become a fresh vote.
 select * into legacy from smartcampus_private.axp_consent_event where (actor,nonce)=(who,p_key) for share;
 if found then
   if legacy.thread_id=p_thread and not legacy.accepted and not p_accepted
       and smartcampus_private.axp_empty_withdrawal_guard(p_guard)
       and exists(select from smartcampus_private.axp_consent x where (x.actor,x.thread_id,x.epoch)=(who,p_thread,legacy.epoch)
            and x.revoked)
    then return 'revoked'; end if;
   return 'operation_conflict';
 end if;
 if p_accepted and p_expected<>rev then return 'operation_conflict'; end if;
 if rev=9007199254740991 then return 'operation_conflict'; end if;
 select * into c from smartcampus_private.axp_consent where (actor,thread_id)=(who,p_thread) for share;
 if not p_accepted and c.epoch is null then
   if not smartcampus_private.axp_empty_withdrawal_guard(p_guard) then return 'route_unverified';end if;
   outcome:='revoked';
 else
   outcome:=smartcampus_private.axp_write_consent_internal(p_thread,p_key,p_accepted,p_guard);
 end if;
 if outcome is distinct from (case when p_accepted then 'accepted' else 'revoked' end) then return outcome;end if;
 applied:=rev+1;
 insert into smartcampus_private.axp_consent_cursor values(who,p_thread,applied)
 on conflict(actor,thread_id) do update set revision=excluded.revision;
 insert into smartcampus_private.axp_consent_revision_event
 values(who,p_key,p_thread,p_accepted,p_expected,applied);
 return outcome;
end $$;

-- Preserve cold withdrawal compatibility, never legacy positive acceptance.
create function smartcampus_private.write_axforge_public_consent(
 p_thread uuid,p_key uuid,p_accepted boolean,p_guard jsonb)
returns text language sql volatile security definer set search_path='' as $$
 select case when p_accepted is false then
    smartcampus_private.write_axforge_public_consent_revision(p_thread,p_key,false,p_guard,0)
    else 'route_unverified' end
$$;
-- Narrow owner-only privacy read: no provider, document, edition, manifest,
-- account, quota or positive marker access. Valid cold static revoke is
-- independently checked regardless of provider/lane or CF-day availability.
create function smartcampus_private.axforge_public_privacy_status(p_thread uuid,p_guard jsonb)
returns table(withdrawable boolean,consent_revision bigint)
language plpgsql volatile security definer set search_path='' as $$
declare who uuid:=smartcampus_private.axp_actor(false); revision bigint;
begin
 if who is null or p_thread is null then return;end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 if smartcampus_private.axp_empty_withdrawal_guard(p_guard) is not true then return;end if;
 revision:=smartcampus_private.axforge_public_consent_revision(p_thread);
 if revision is null then return;end if;
 return query select exists(select from smartcampus_private.axp_consent c
    where (c.actor,c.thread_id)=(who,p_thread) and not c.revoked),revision;
end $$;

revoke all on function smartcampus_private.axp_empty_withdrawal_guard(jsonb),
 smartcampus_private.axforge_public_consent_revision(uuid),smartcampus_private.axforge_public_privacy_status(uuid,jsonb),
 smartcampus_private.write_axforge_public_consent_revision(uuid,uuid,boolean,jsonb,bigint),
 smartcampus_private.write_axforge_public_consent(uuid,uuid,boolean,jsonb)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function smartcampus_private.axforge_public_consent_revision(uuid),smartcampus_private.axforge_public_privacy_status(uuid,jsonb),
 smartcampus_private.write_axforge_public_consent_revision(uuid,uuid,boolean,jsonb,bigint),
 smartcampus_private.write_axforge_public_consent(uuid,uuid,boolean,jsonb) to smartcampus_workspace_api;

revoke all on function smartcampus_private.axp_current_standing_mode(),
 smartcampus_private.axp_standing_binding(jsonb),smartcampus_private.axp_binding_matches(jsonb,jsonb),
 smartcampus_private.axp_saved_binding_matches(jsonb,jsonb),smartcampus_private.axp_standing_revoke_current(jsonb),
 smartcampus_private.axp_base_authorized(jsonb),smartcampus_private.axp_static_pair_current(jsonb),smartcampus_private.axp_public_standing_local_base(uuid,jsonb)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function smartcampus_private.axp_static_pair_current(jsonb),smartcampus_private.axp_public_standing_local_base(uuid,jsonb)
 to smartcampus_workspace_api;
commit;
