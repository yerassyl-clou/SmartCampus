-- Exact owner-forward standing runtime mount. Install after dormant day tables.
-- No scope, key, signature, binding, mode or activation is provisioned here.
begin;
set local lock_timeout='3s';
set local statement_timeout='15s';
do $check$
begin
 if current_setting('smartcampus.standing_cf_v2_install_ref',true) is distinct from 'xfixvobhhzdvxajjwjlj'
    or not exists(select from smartcampus_private.production_admission where singleton
       and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
    or to_regclass('smartcampus_private.preview_route_receipts') is not null
    or to_regclass('smartcampus_private.standing_cf_v2_binding') is null
    or exists(select from smartcampus_private.standing_cf_v2_binding)
 then raise exception using errcode='42501',message='standing_v2_mount_environment';end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
end $check$;

-- Explicit registered current heads (or exact standing proof in a cold
-- transition before registration) select v2, never an older signed v1 row.
create function smartcampus_private.standing_cf_v2_selected(p_deployment text,p_issue bigint,p_revoke bigint)
returns boolean language sql stable set search_path='' as $$
 select exists(select from smartcampus_private.standing_cf_v2_scope s
   where (s.deployment_id,s.issue_sequence,s.revoke_sequence)=(p_deployment,p_issue,p_revoke))
 or exists(select from smartcampus_private.assistant_release_evidence e
   where (e.deployment_id,e.sequence)=(p_deployment,p_issue)
     and e.proof::jsonb->>'schema'='ordinary-v2-standing-cf')
$$;
create function smartcampus_private.standing_cf_v2_generation()
returns bigint language sql stable set search_path='' as $$
 select case when current_setting('smartcampus.standing_cf_v2_generation',true) collate "C"~'^[0-9]{1,18}$'
    then current_setting('smartcampus.standing_cf_v2_generation',true)::bigint else null::bigint end
$$;

-- Exact preimage-guarded edits; no function owner/security/ACL/signature
-- changes. The two bodies must match the separately reviewed actual v1 SQL.
do $mount$
declare require_oid regprocedure:='smartcampus_personal.require_release(text,text,text,text,bigint,bigint,bigint)'::regprocedure;
 reserve_oid regprocedure:='smartcampus_private.assistant_reserve_external_held(uuid,text,text,text,text,integer,integer)'::regprocedure;
 require_def text; reserve_def text;
 require_anchor text:=$anchor$  return smartcampus_private.assistant_lock_release_approvals(cfg.deployment,cfg.issue_seq,cfg.revoke_seq) is true$anchor$;
 reserve_anchor text:=$anchor$  ts:=clock_timestamp();$anchor$;
begin
 if (select encode(sha256(convert_to(prosrc,'UTF8')),'hex') from pg_proc where oid=require_oid)
      is distinct from '3e1666fab9e16cc599b5c5e4e5353c3531eec96eed44460ad02c6cd4d0228c63'
   or (select encode(sha256(convert_to(prosrc,'UTF8')),'hex') from pg_proc where oid=reserve_oid)
      is distinct from '35ed05f3d4b8ba7782ab9f81fe4e1ffb385163d457a837485aa7899d906a1a39'
 then raise exception using errcode='42501',message='standing_v2_mount_preimage';end if;
 require_def:=pg_get_functiondef(require_oid);
 reserve_def:=pg_get_functiondef(reserve_oid);
 if length(require_def)-length(replace(require_def,require_anchor,''))<>length(require_anchor)
   or length(reserve_def)-length(replace(reserve_def,reserve_anchor,''))<>length(reserve_anchor)
 then raise exception using errcode='42501',message='standing_v2_mount_anchor';end if;
 execute replace(require_def,require_anchor,$body$  -- Standing selection is owner-controlled current exact metadata, not a GUC.
  if smartcampus_private.standing_cf_v2_selected(cfg.deployment,cfg.issue_seq,cfg.revoke_seq) then
    return p_lane='cloudflare' and smartcampus_private.standing_cf_day_v2_current(
      p_deployment,p_sha,p_ref,p_issue,p_revoke,p_proof_expires,
      smartcampus_private.standing_cf_v2_generation()) is true;
  end if;
$body$||require_anchor);
 execute replace(reserve_def,reserve_anchor,reserve_anchor||$body$
  -- This old held procedure cannot reserve on a standing pair without
  -- the exact current native generation, even from an old app runtime.
  if exists(select from smartcampus_personal.activation x where x.singleton
       and smartcampus_private.standing_cf_v2_selected(x.deployment,x.issue_seq,x.revoke_seq)) then
    if p_provider is distinct from 'cloudflare' or not coalesce((
       select smartcampus_private.standing_cf_day_v2_current(x.deployment,x.source_sha,x.db_ref,
         x.issue_seq,x.revoke_seq,floor(extract(epoch from x.valid_until))::bigint,
         smartcampus_private.standing_cf_v2_generation())
       from smartcampus_personal.activation x where x.singleton),false) then
      return 'route_unverified';
    end if;
  end if;$body$);
end $mount$;

-- Explicit owner bind after real independent static signature registration,
-- paused old writer, current signed target pin, rollout OFF and drain. This
-- function never activates or opens anything. Empty binding remains normal.
create function smartcampus_private.bind_standing_cf_runtime_v2(p_deployment text,p_issue bigint,p_revoke bigint)
returns void language plpgsql volatile set search_path='' as $$
declare s smartcampus_private.standing_cf_v2_scope%rowtype;
 x smartcampus_personal.activation%rowtype;
 w smartcampus_private.standing_cf_v2_owner_witnesses%rowtype;
 req text; res text; rollout text;
begin
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 select * into x from smartcampus_personal.activation where singleton for update;
 if not found or x.phase<>'active' or not x.allow_cloudflare or x.allow_groq
   or (x.deployment,x.issue_seq,x.revoke_seq) is distinct from (p_deployment,p_issue,p_revoke)
 then raise exception using errcode='42501',message='standing_v2_mount_activation';end if;
 select c.rollout into rollout from smartcampus_private.assistant_config c where config_key=1 for share;
 if rollout is distinct from 'off' or exists(select from smartcampus_private.assistant_operations where state in ('pending','sending'))
   or exists(select from smartcampus_private.assistant_attempts where status='sending')
   or exists(select from public.ai_usage_ledger where state in ('reserved','sending'))
 then raise exception using errcode='42501',message='standing_v2_mount_not_cold';end if;
 select * into s from smartcampus_private.standing_cf_v2_scope r where
 (r.deployment_id,r.issue_sequence,r.revoke_sequence)=(p_deployment,p_issue,p_revoke);
 if not found or (s.source_sha,s.prod_ref) is distinct from (x.source_sha,x.db_ref)
   or not smartcampus_private.standing_cf_v2_heads(p_deployment,p_issue,p_revoke,
      s.issue_capsule_sha256,s.revoke_capsule_sha256,s.static_proof_sha256)
 then raise exception using errcode='42501',message='standing_v2_mount_heads';end if;
 select * into w from smartcampus_private.standing_cf_v2_witness(s.deployment_id,s.issue_sequence,s.revoke_sequence);
 if not found or w.witness_generation is null or w.exclusive_until<=clock_timestamp()
   or not exists(select from smartcampus_private.standing_cf_v2_keys k where k.kid=s.issue_kid and k.key_state in ('active','retired'))
   or not exists(select from smartcampus_private.standing_cf_v2_keys k where k.kid=s.revoke_kid and k.key_state in ('active','retired'))
 then raise exception using errcode='42501',message='standing_v2_mount_scope_expired';end if;
 select encode(sha256(convert_to(prosrc,'UTF8')),'hex') into req from pg_proc
 where oid=to_regprocedure('smartcampus_personal.require_release(text,text,text,text,bigint,bigint,bigint)');
 select encode(sha256(convert_to(prosrc,'UTF8')),'hex') into res from pg_proc
 where oid=to_regprocedure('smartcampus_private.assistant_reserve_external_held(uuid,text,text,text,text,integer,integer)');
 if req is distinct from 'ecfbb2f4af5c04952a889c768607b9492b7a30c837ae500c7ecbd4656a6cfcde' or res is distinct from '8147a47d7b0a08fc773bf6f64d1181e2a37a0eac4e4b14e2c3e0b5d119cda63a'
 then raise exception using errcode='42501',message='standing_v2_mount_postimage';end if;
 insert into smartcampus_private.standing_cf_v2_binding values(true,p_deployment,p_issue,p_revoke,req,res);
end $$;

revoke all on function smartcampus_private.standing_cf_v2_selected(text,bigint,bigint),
 smartcampus_private.standing_cf_v2_generation(),
 smartcampus_private.bind_standing_cf_runtime_v2(text,bigint,bigint)
 from public,anon,authenticated,service_role,smartcampus_workspace_api,smartcampus_cf_day_v2_writer;
-- Existing native SECURITY DEFINER path invokes selector/helpers as owner;
-- do not grant direct access to learners or operator.
commit;
