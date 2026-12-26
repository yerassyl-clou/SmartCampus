-- Gemini-specific static base only, additive after existing exact Standing V2
-- native mount code and dormant Gemini Main R4 operation. No provider rows,
-- key, budget, daily lease, activation/binding/global or CF/Ax edits.
begin;
set local lock_timeout='3s';
set local statement_timeout='15s';
do $guard$
declare v record;
begin
 if current_user<>'postgres'
  or current_setting('smartcampus.gemini_main_standing_v2_install_ref',true) is distinct from 'xfixvobhhzdvxajjwjlj'
  or not exists(select from smartcampus_private.production_admission where singleton
     and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
  or to_regclass('smartcampus_private.preview_route_receipts') is not null
  or to_regclass('sc_gemini_main.project') is null
  or to_regclass('smartcampus_private.standing_cf_v2_binding') is null
  or to_regclass('smartcampus_private.standing_cf_v2_scope') is null
  or to_regclass('smartcampus_private.standing_cf_v2_keys') is null
  or to_regprocedure('sc_gemini_main.standing_static_current(jsonb)') is not null
 then raise exception using errcode='42501',message='gemini_standing_install_environment'; end if;
 -- Exact reviewed shared native helper bodies, not a broad replacement or
 -- grant to generic require_release. The mounted function separately
 -- re-verifies actual require/reserve postimages on each positive boundary.
 for v in select * from (values
  ('smartcampus_private.standing_cf_v2_mounted(smartcampus_private.standing_cf_v2_binding)','68ca307bb24798f3799eb762084ff98c62c2c114e94de9b236c5dac0690c7cfe'),
  ('smartcampus_private.standing_cf_v2_heads(text,bigint,bigint,text,text,text)','265b7ce377abbe5fdd2d188ca4619d8e69d8c48cd44e05a38cb8c30c396e0c6d'),
  ('smartcampus_private.assistant_lock_release_approvals(text,bigint,bigint)','aa8b34e4d1050471a2e31a0c1cf34e11c6bc3d3454ac4ee59d17f3230f44740b')
 ) x(signature,body_sha) loop
  if (select encode(sha256(convert_to(p.prosrc,'UTF8')),'hex') from pg_proc p where p.oid=to_regprocedure(v.signature))
      is distinct from v.body_sha then
    raise exception using errcode='42501',message='gemini_standing_static_preimage'; end if;
 end loop;
 perform pg_advisory_xact_lock(11706031,1);
end
$guard$;
create function sc_gemini_main.standing_static_current(p jsonb)
returns boolean language plpgsql volatile security invoker set search_path='' as $$
declare a uuid:=sc_gemini_main.actor(); x smartcampus_personal.activation%rowtype;
 b smartcampus_private.standing_cf_v2_binding%rowtype;
 s smartcampus_private.standing_cf_v2_scope%rowtype;
begin
 if a is null or current_setting('transaction_isolation',true) is distinct from 'read committed'
  or smartcampus_private.workspace_access_status() is distinct from 'active'
  or public.current_user_has_active_consent() is not true
  or jsonb_typeof(p) is distinct from 'object'
  or p->>'mode' is distinct from 'standing-v2'
  or p->>'db' is distinct from 'xfixvobhhzdvxajjwjlj'
  or p->>'deployment' is null or p->>'deployment' !~ '^dpl_[A-Za-z0-9]{8,64}$'
  or p->>'sha' is null or p->>'sha' !~ '^[a-f0-9]{40}$'
  or p->>'issue' is null or p->>'issue' !~ '^[1-9][0-9]{0,17}$'
  or p->>'revoke' is null or p->>'revoke' !~ '^[1-9][0-9]{0,17}$'
 then return false; end if;
 perform pg_advisory_xact_lock(11706031,1);
 select * into x from smartcampus_personal.activation where singleton for share;
 -- V2 current exact global standing host/mount, not the CF-specific daily
 -- valid_until. A real global pause/host change denies. CF lane pause,
 -- exhausted or expired CF day cannot create or deny Gemini's independent
 -- provider lease. Generic CF require_release is untouched.
 if not found or x.phase<>'active' or not x.allow_cloudflare or x.allow_groq
   or (x.deployment,x.source_sha,x.db_ref,x.issue_seq,x.revoke_seq)
      is distinct from (p->>'deployment',p->>'sha',p->>'db',(p->>'issue')::bigint,(p->>'revoke')::bigint)
 then return false; end if;
 if not smartcampus_private.assistant_lock_release_approvals(x.deployment,x.issue_seq,x.revoke_seq)
 then return false; end if;
 select * into b from smartcampus_private.standing_cf_v2_binding where singleton for share;
 if not found or (b.deployment_id,b.issue_sequence,b.revoke_sequence)
    is distinct from (x.deployment,x.issue_seq,x.revoke_seq)
    or not smartcampus_private.standing_cf_v2_mounted(b) then return false; end if;
 select * into s from smartcampus_private.standing_cf_v2_scope r
 where (r.deployment_id,r.issue_sequence,r.revoke_sequence)=(x.deployment,x.issue_seq,x.revoke_seq) for share;
 if not found or (s.source_sha,s.prod_ref) is distinct from (x.source_sha,x.db_ref)
   or p is distinct from jsonb_build_object('mode','standing-v2','deployment',s.deployment_id,'sha',s.source_sha,
        'db',s.prod_ref,'issue',s.issue_sequence,'revoke',s.revoke_sequence,'issue_capsule',s.issue_capsule_sha256,
        'revoke_capsule',s.revoke_capsule_sha256,'static_proof',s.static_proof_sha256,'issue_kid',s.issue_kid,'revoke_kid',s.revoke_kid)
 then return false; end if;
 perform 1 from smartcampus_private.standing_cf_v2_keys k where k.kid=s.issue_kid and k.purpose='issue'
   and k.key_state in ('active','retired') for share;
 if not found then return false; end if;
 perform 1 from smartcampus_private.standing_cf_v2_keys k where k.kid=s.revoke_kid and k.purpose='revoke'
   and k.key_state in ('active','retired') for share;
 if not found then return false; end if;
 return smartcampus_private.standing_cf_v2_heads(s.deployment_id,s.issue_sequence,s.revoke_sequence,
    s.issue_capsule_sha256,s.revoke_capsule_sha256,s.static_proof_sha256) is true;
end
$$;
create function smartcampus_private.main_gemini_standing_base(p jsonb)
returns boolean language sql volatile security definer set search_path='' as $$
 select sc_gemini_main.standing_static_current(p)
$$;
revoke all on function sc_gemini_main.standing_static_current(jsonb),
 smartcampus_private.main_gemini_standing_base(jsonb) from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function smartcampus_private.main_gemini_standing_base(jsonb) to smartcampus_workspace_api;
commit;
