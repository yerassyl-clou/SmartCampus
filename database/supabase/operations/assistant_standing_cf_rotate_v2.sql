-- Forward-only owner operation. Installs a cold CAS for the already mounted
-- Standing Cloudflare scope. No activation, budget, key, signature, receipt,
-- scope, witness or binding is changed by installing this function.
begin;
set local lock_timeout='3s';
set local statement_timeout='15s';
set local smartcampus.standing_cf_v2_rotate_install_ref='xfixvobhhzdvxajjwjlj';
do $install$
begin
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 if current_setting('smartcampus.standing_cf_v2_rotate_install_ref',true) is distinct from 'xfixvobhhzdvxajjwjlj'
    or to_regclass('smartcampus_private.preview_route_receipts') is not null
    or not exists(select from smartcampus_private.production_admission where singleton
       and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
    or current_user is distinct from (select pg_get_userbyid(relowner) from pg_class
       where oid=to_regclass('smartcampus_private.standing_cf_v2_binding'))
    or to_regprocedure('smartcampus_private.rotate_standing_cf_runtime_v2(text,bigint,bigint,bigint,text,bigint,bigint,text,text)') is not null
    or not exists(select from smartcampus_private.standing_cf_v2_binding b where b.singleton
       and b.require_release_sha256='ecfbb2f4af5c04952a889c768607b9492b7a30c837ae500c7ecbd4656a6cfcde'
       and b.reserve_sha256='8147a47d7b0a08fc773bf6f64d1181e2a37a0eac4e4b14e2c3e0b5d119cda63a'
       and smartcampus_private.standing_cf_v2_mounted(b))
    or (select encode(sha256(convert_to(prosrc,'UTF8')),'hex') from pg_proc where oid=
       to_regprocedure('smartcampus_private.bind_standing_cf_runtime_v2(text,bigint,bigint)'))
       is distinct from '51ebb296998c23b4343b168fcba55ec407a7b7fc2fecab48196e8e21d5e78148'
    or (select encode(sha256(convert_to(prosrc,'UTF8')),'hex') from pg_proc where oid=
       to_regprocedure('smartcampus_private.apply_standing_cf_day_v2(jsonb)'))
       is distinct from '3b776202b10860b86178ba0927941ad14082fbc83bda64dee2cbef17b78c498b'
    or (select encode(sha256(convert_to(prosrc,'UTF8')),'hex') from pg_proc where oid=
       to_regprocedure('smartcampus_private.standing_cf_day_v2_current(text,text,text,bigint,bigint,bigint,bigint)'))
       is distinct from '4c54d4e261c8fa0f86ad1c2269a740de6e8b55ad7cfc34736e17c0cfd969ddd4'
 then raise exception using errcode='42501',message='standing_v2_rotate_install_exact_prod'; end if;
end $install$;

-- The owner must first independently verify and register the NEW static
-- cryptographic pair (including its exact deployment/code/DB/credential) and
-- resume the canonical meter on that new pair with rollout OFF. Then rotate
-- the previous binding and last account generation as an atomic CAS. Do not
-- re-use a former registration for rollback: independently re-issue it.
create function smartcampus_private.rotate_standing_cf_runtime_v2(
 p_old_deployment text,p_old_issue bigint,p_old_revoke bigint,p_old_generation bigint,
 p_new_deployment text,p_new_issue bigint,p_new_revoke bigint,p_new_sha text,p_new_proof_sha text
) returns void language plpgsql volatile security invoker set search_path='' as $$
declare
 x smartcampus_personal.activation%rowtype; b smartcampus_private.standing_cf_v2_binding%rowtype;
 prev smartcampus_private.standing_cf_v2_scope%rowtype; nxt smartcampus_private.standing_cf_v2_scope%rowtype;
 w smartcampus_private.standing_cf_v2_owner_witnesses%rowtype;
 pol smartcampus_private.assistant_provider_policy%rowtype;
 rollout text; t timestamptz; d timestamptz; g bigint; low bigint; pc bigint; qc bigint; n integer;
begin
 -- No caller can rely on implicit default EXECUTE, role elevation or an old
 -- serializable snapshot. Actual table owner only; still invoker privileges.
 if current_user is distinct from (select pg_get_userbyid(relowner) from pg_class
       where oid=to_regclass('smartcampus_private.standing_cf_v2_binding'))
    or current_setting('transaction_isolation')<>'read committed'
    or to_regclass('smartcampus_private.preview_route_receipts') is not null
    or not exists(select from smartcampus_private.production_admission where singleton
       and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
    or p_old_deployment is null or p_old_issue is null or p_old_revoke is null or p_old_generation is null
    or p_old_issue<=0 or p_old_revoke<=0 or p_old_generation<0
    or p_new_deployment is null or p_new_issue is null or p_new_revoke is null
    or p_new_issue<=0 or p_new_revoke<=0 or p_new_sha is null or p_new_proof_sha is null
    or (p_old_deployment,p_old_issue,p_old_revoke)=(p_new_deployment,p_new_issue,p_new_revoke)
 then raise exception using errcode='42501',message='standing_v2_rotate_owner_exact_required'; end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 -- Same ordering and dispatch advisory as the existing day apply path.
 select * into x from smartcampus_personal.activation where singleton for update;
 if not found or x.phase<>'active' or x.allow_cloudflare is not true or x.allow_groq is not false
    or (x.deployment,x.issue_seq,x.revoke_seq,x.source_sha,x.db_ref)
       is distinct from (p_new_deployment,p_new_issue,p_new_revoke,p_new_sha,'xfixvobhhzdvxajjwjlj')
    or x.valid_until<=clock_timestamp()+interval '5 seconds'
 then raise exception using errcode='42501',message='standing_v2_rotate_activation'; end if;
 select c.rollout into rollout from smartcampus_private.assistant_config c where c.config_key=1 for share;
 if rollout is distinct from 'off'
    or exists(select from smartcampus_private.assistant_operations where state in ('pending','sending'))
    or exists(select from smartcampus_private.assistant_attempts where status in ('reserved','sending'))
    or exists(select from public.ai_usage_ledger where state in ('reserved','sending'))
 then raise exception using errcode='42501',message='standing_v2_rotate_not_cold_drained'; end if;
 select * into b from smartcampus_private.standing_cf_v2_binding where singleton for update;
 if not found or (b.deployment_id,b.issue_sequence,b.revoke_sequence)
      is distinct from (p_old_deployment,p_old_issue,p_old_revoke)
    or b.require_release_sha256 is distinct from 'ecfbb2f4af5c04952a889c768607b9492b7a30c837ae500c7ecbd4656a6cfcde'
    or b.reserve_sha256 is distinct from '8147a47d7b0a08fc773bf6f64d1181e2a37a0eac4e4b14e2c3e0b5d119cda63a'
    or not smartcampus_private.standing_cf_v2_mounted(b)
 then raise exception using errcode='42501',message='standing_v2_rotate_old_binding_cas'; end if;
 select * into strict prev from smartcampus_private.standing_cf_v2_scope s
 where (s.deployment_id,s.issue_sequence,s.revoke_sequence)=(p_old_deployment,p_old_issue,p_old_revoke);
 select * into nxt from smartcampus_private.standing_cf_v2_scope s
 where (s.deployment_id,s.issue_sequence,s.revoke_sequence)=(p_new_deployment,p_new_issue,p_new_revoke);
 if not found or nxt.source_sha is distinct from p_new_sha or nxt.static_proof_sha256 is distinct from p_new_proof_sha
    or (nxt.prod_ref,nxt.preview_ref,nxt.account_id,nxt.credential_fingerprint,nxt.writer_fence_id)
       is distinct from (prev.prod_ref,prev.preview_ref,prev.account_id,prev.credential_fingerprint,prev.writer_fence_id)
    or nxt.accepted_at<=prev.accepted_at
    or exists(select from smartcampus_private.standing_cf_v2_days a where
       (a.deployment_id,a.issue_sequence,a.revoke_sequence)=(p_new_deployment,p_new_issue,p_new_revoke))
 then raise exception using errcode='42501',message='standing_v2_rotate_new_scope'; end if;
 if not smartcampus_private.standing_cf_v2_heads(nxt.deployment_id,nxt.issue_sequence,nxt.revoke_sequence,
       nxt.issue_capsule_sha256,nxt.revoke_capsule_sha256,nxt.static_proof_sha256)
 then raise exception using errcode='42501',message='standing_v2_rotate_new_heads'; end if;
 perform 1 from smartcampus_private.standing_cf_v2_keys k where k.kid=nxt.issue_kid and k.purpose='issue'
    and k.key_state in ('active','retired') for share;
 if not found then raise exception using errcode='42501',message='standing_v2_rotate_revoked_key'; end if;
 perform 1 from smartcampus_private.standing_cf_v2_keys k where k.kid=nxt.revoke_kid and k.purpose='revoke'
    and k.key_state in ('active','retired') for share;
 if not found then raise exception using errcode='42501',message='standing_v2_rotate_revoked_key'; end if;
 select * into w from smartcampus_private.standing_cf_v2_witness(nxt.deployment_id,nxt.issue_sequence,nxt.revoke_sequence);
 t:=clock_timestamp(); d:=date_trunc('day',t,'UTC');
 if not found or w.witness_generation is null or w.exclusive_until<=t+interval '5 seconds'
 then raise exception using errcode='42501',message='standing_v2_rotate_witness_expired'; end if;
 -- A new deployment is NOT remediation of a known plan/fence/credential or
 -- ledger breach. Refuse movement on the same fenced account until a
 -- separate owner-reviewed resolution. A transient evidence outage can
 -- receive a new current-day proof, never a restored old day.
 if exists(select from smartcampus_private.standing_cf_v2_invalidations i
    join smartcampus_private.standing_cf_v2_days a on (a.account_id,a.generation)=(i.account_id,i.generation)
    join smartcampus_private.standing_cf_v2_scope s on (s.deployment_id,s.issue_sequence,s.revoke_sequence)
      =(a.deployment_id,a.issue_sequence,a.revoke_sequence)
    where (s.account_id,s.credential_fingerprint,s.writer_fence_id)
        =(prev.account_id,prev.credential_fingerprint,prev.writer_fence_id) and i.reason<>'evidence_unavailable')
 then raise exception using errcode='42501',message='standing_v2_rotate_fence_invalidated'; end if;
 select coalesce(max(a.generation),0), min(a.prod_total) filter(where a.day_start=d),
       max((a.evidence->>'prod_carry')::bigint) filter(where a.day_start=d),
       max((a.evidence->>'preview_carry')::bigint) filter(where a.day_start=d)
 into g,low,pc,qc from smartcampus_private.standing_cf_v2_days a where a.account_id=prev.account_id;
 if g is distinct from p_old_generation then raise exception using errcode='40001',message='standing_v2_rotate_generation_cas'; end if;
 if nxt.prior_prod_carry_floor<greatest(prev.prior_prod_carry_floor,coalesce(pc,0))
    or nxt.prior_preview_carry_floor<greatest(prev.prior_preview_carry_floor,coalesce(qc,0))
 then raise exception using errcode='42501',message='standing_v2_rotate_carry_floor'; end if;
 select * into pol from smartcampus_private.assistant_provider_policy a
 where provider='cloudflare' and model='@cf/zai-org/glm-4.7-flash' and operator='cloudflare'
   and quota_scope='cloudflare-free' and recipient_id='cloudflare.glm47.flash.production-v1'
   and approved and verified_free and privacy_verified and account_verified and not synthetic_only
   and requests_day=100 and requests_minute=5 and input_tokens_minute=250000
   and max_input_tokens=80000 and context_tokens=131072 and max_output_tokens=2000 for share;
 if not found or pol.units_day not between 1 and least(7000,coalesce(low,7000))
 then raise exception using errcode='42501',message='standing_v2_rotate_policy_or_cap'; end if;
 -- Only change the exact current identity. All grant/history/day/carry,
 -- personal quotas, policy and activation bytes remain untouched. Existing
 -- native account-wide generation/CAP checks reject a reset or increase.
 update smartcampus_private.standing_cf_v2_binding set deployment_id=nxt.deployment_id,
  issue_sequence=nxt.issue_sequence,revoke_sequence=nxt.revoke_sequence where singleton
  and (deployment_id,issue_sequence,revoke_sequence)=(p_old_deployment,p_old_issue,p_old_revoke);
 get diagnostics n=row_count;
 if n<>1 then raise exception using errcode='40001',message='standing_v2_rotate_old_binding_cas'; end if;
end $$;
revoke all on function smartcampus_private.rotate_standing_cf_runtime_v2(text,bigint,bigint,bigint,text,bigint,bigint,text,text)
 from public,anon,authenticated,service_role,smartcampus_workspace_api,smartcampus_cf_day_v2_writer;
commit;
