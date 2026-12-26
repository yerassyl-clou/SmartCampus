-- Dormant, Groq-specific ordinary standing bridge. No grants, rows, catalogue,
-- provider settings or existing live admissions are activated by installation.
-- Apply only after exact R1/R2/R3 and minimum lease + Standing V2 mount.
begin;
set local lock_timeout='3s';
set local statement_timeout='15s';
do $guard$
declare v record;
begin
 if current_user<>'postgres'
  or current_setting('smartcampus.groq_standing_install_ref',true) is distinct from 'xfixvobhhzdvxajjwjlj'
  or not exists(select from smartcampus_private.production_admission where singleton
      and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
  or to_regclass('smartcampus_private.preview_route_receipts') is not null
  or to_regclass('smartcampus_private.workspace_adult_audience') is null
  or to_regclass('smartcampus_private.standing_cf_v2_binding') is null
  or to_regclass('smartcampus_private.groq_professional_adult_entitlement') is null
  or to_regprocedure('smartcampus_private.ordinary_groq_local_recovery_source(uuid,uuid,uuid,text)') is null
  or to_regclass('smartcampus_private.ordinary_groq_public_help_catalog') is null
  or exists(select from smartcampus_personal.activation where singleton and allow_groq)
  or exists(select from public.ai_usage_ledger where state='sending')
  or to_regprocedure('smartcampus_private.ordinary_groq_standing_base(jsonb)') is not null
 then raise exception using errcode='42501',message='groq_standing_install_environment'; end if;
 for v in select * from (values
  ('smartcampus_private.standing_cf_v2_mounted(smartcampus_private.standing_cf_v2_binding)','68ca307bb24798f3799eb762084ff98c62c2c114e94de9b236c5dac0690c7cfe',false,false,'s'),
  ('smartcampus_private.standing_cf_v2_heads(text,bigint,bigint,text,text,text)','265b7ce377abbe5fdd2d188ca4619d8e69d8c48cd44e05a38cb8c30c396e0c6d',false,false,'v'),
  ('smartcampus_private.assistant_lock_release_approvals(text,bigint,bigint)','aa8b34e4d1050471a2e31a0c1cf34e11c6bc3d3454ac4ee59d17f3230f44740b',true,true,'v'),
  ('smartcampus_personal.require_release(text,text,text,text,bigint,bigint,bigint)','ecfbb2f4af5c04952a889c768607b9492b7a30c837ae500c7ecbd4656a6cfcde',false,false,'v'),
  ('smartcampus_private.ordinary_groq_professional_help_epoch(text,text)','81d2111fde5f692fa62ede4880dce59c2ea6bf3334218aed92f41e9a44585249',true,true,'v'),
  ('smartcampus_private.ordinary_groq_attach_public_help(uuid)','feb21d8591f597724daf59aefa78b0eb5ec7f61159029d6eef85e529b93e8771',true,true,'v'),
  ('smartcampus_private.ordinary_groq_consent_available()','5ea7d56240ac97777ae5e86eaaf9b61e47efeee1633996e9ae1d06bc2bee9a11',true,true,'v'),
  ('smartcampus_private.ordinary_groq_bind_recipient(uuid,uuid,uuid,uuid,text,text,text)','dd7f6b6df995c31c370c9bcfc37003511e79104b3d748172d95f36e18efb487f',true,true,'v'),
  ('smartcampus_private.ordinary_groq_recipient_live(uuid)','1e8e1e95f0fcaf035fadcf2d9d32ee0b46ba39f505de52044d7753b4334dfcda',true,true,'v'),
  ('smartcampus_private.require_ordinary_groq_recipient_scope()','6883379ad17d90934b39fe94a2fb0f62076fdcdb21b6c770934254ba2770ef4e',true,false,'v'),
  ('smartcampus_personal.require_canonical_mark()','99ea61d49cbde0634906db9dfc1447026cebad1afcdbc78630721bf805c524cc',true,false,'v'),
  ('smartcampus_private.ordinary_begin_with_personal(uuid)','584ec823fdabf94e135a9257b566b725f387ecf8eb689304068ff2a2b736e343',true,true,'v'),
  ('smartcampus_private.ordinary_check_personal_launch(uuid)','0f8148fcc874f8549d930b96a2b2f60fa6d170b9bc9705870b812cf133bb2b6c',true,true,'v'),
  ('smartcampus_private.ordinary_groq_write_consent(boolean,text,text)','220326327dd0af698a75749f3067a350d428e902f0ae58965a82f6e3d90da0fc',true,true,'v')
 ) x(signature,body_sha,definer,api,volatility) loop
  if not exists(select from pg_proc p where p.oid=to_regprocedure(v.signature)
    and encode(sha256(convert_to(p.prosrc,'UTF8')),'hex')=v.body_sha
    and p.proowner=(select oid from pg_roles where rolname=current_user)
    and p.proconfig=ARRAY['search_path=""'] and p.prosecdef=v.definer and p.provolatile::text=v.volatility
    and has_function_privilege('smartcampus_workspace_api',p.oid,'EXECUTE')=v.api
    and not has_function_privilege('anon',p.oid,'EXECUTE')
    and not has_function_privilege('authenticated',p.oid,'EXECUTE')
    and not has_function_privilege('service_role',p.oid,'EXECUTE'))
  then raise exception using errcode='42501',message='groq_standing_native_preimage'; end if;
 end loop;
 perform pg_advisory_xact_lock(11706031,1);
end
$guard$;

alter table smartcampus_private.ordinary_groq_dispatch_scope
 add column standing_pin jsonb check(standing_pin is null or
   (jsonb_typeof(standing_pin)='object' and octet_length(standing_pin::text)<=4096));

-- Select by canonical current durable mount, not a GUC or caller mode.
create function smartcampus_private.groq_standing_selected()
returns boolean language sql stable security invoker set search_path='' as $$
 select coalesce((select smartcampus_private.standing_cf_v2_selected(x.deployment,x.issue_seq,x.revoke_seq)
 from smartcampus_personal.activation x where x.singleton),false)
$$;

create function smartcampus_private.ordinary_groq_standing_base(p jsonb)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare x smartcampus_personal.activation%rowtype;
 b smartcampus_private.standing_cf_v2_binding%rowtype;
 s smartcampus_private.standing_cf_v2_scope%rowtype;
 q smartcampus_private.ordinary_groq_policy%rowtype;
 v jsonb; m jsonb; cutoff timestamptz;
begin
 if current_setting('role',true) is distinct from 'smartcampus_workspace_api'
  or current_setting('transaction_isolation',true) is distinct from 'read committed'
  or auth.uid() is null or current_setting('request.jwt.claim.sub',true) is distinct from auth.uid()::text
  or (auth.jwt()->>'sub') is distinct from auth.uid()::text
  or (auth.jwt()->>'iss') is distinct from 'https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1'
  or smartcampus_private.workspace_access_status() is distinct from 'active'
  or public.current_user_has_active_consent() is not true
  or jsonb_typeof(p) is distinct from 'object'
  or jsonb_typeof(p->'base') is distinct from 'object'
  or p->>'sequence' is null or p->>'sequence' !~ '^[1-9][0-9]{0,17}$'
  or p->>'expiry' is null or p->>'expiry' !~ '^[1-9][0-9]{0,9}$'
  or p->>'capsule' is null or p->>'capsule' !~ '^[a-f0-9]{64}$' or p->>'capsule'=repeat('0',64)
  or p->>'manifest' is null or p->>'manifest' !~ '^[a-f0-9]{64}$' or p->>'manifest'=repeat('0',64)
 then return false; end if;
 v:=p->'base';
 if v->>'mode' is distinct from 'groq-standing-v2'
  or v->>'db' is distinct from 'xfixvobhhzdvxajjwjlj'
  or v->>'deployment' is null or v->>'deployment' !~ '^dpl_[A-Za-z0-9]{8,64}$'
  or v->>'sha' is null or v->>'sha' !~ '^[a-f0-9]{40}$'
  or v->>'issue' is null or v->>'issue' !~ '^[1-9][0-9]{0,17}$'
  or v->>'revoke' is null or v->>'revoke' !~ '^[1-9][0-9]{0,17}$'
  or (p->>'expiry')::bigint>4102444800
 then return false; end if;
 cutoff:=to_timestamp((p->>'expiry')::bigint);
 if cutoff<=clock_timestamp() or cutoff>clock_timestamp()+interval '24 hours' then return false; end if;

 -- Whole main client adult gate independently enabled; own professional
 -- entitlement, verified rights, opt-in and quota are checked below by R2.
 perform 1 from smartcampus_private.workspace_adult_audience a
  join smartcampus_private.workspace_adult_attestation t on t.notice_version=a.notice_version
  where a.singleton and a.enabled and t.actor=auth.uid() and t.revoked_at is null
        and t.affirmed_at<=clock_timestamp() for share of a,t;
 if not found then return false; end if;

 perform pg_advisory_xact_lock(11706031,1);
 select * into x from smartcampus_personal.activation where singleton for share;
 -- Global current exact standing host and phase. Never require a CF day,
 -- generation, CF lease valid_until, usage, or Cloudflare lane_open().
 if not found or x.phase<>'active' or not x.allow_cloudflare or x.allow_groq
  or (x.deployment,x.source_sha,x.db_ref,x.issue_seq,x.revoke_seq) is distinct from
     (v->>'deployment',v->>'sha',v->>'db',(v->>'issue')::bigint,(v->>'revoke')::bigint)
  or smartcampus_personal.lane_open('groq') is not true then return false; end if;
 if smartcampus_private.assistant_lock_release_approvals(x.deployment,x.issue_seq,x.revoke_seq) is not true
 then return false; end if;
 select * into b from smartcampus_private.standing_cf_v2_binding where singleton for share;
 if not found or (b.deployment_id,b.issue_sequence,b.revoke_sequence) is distinct from
    (x.deployment,x.issue_seq,x.revoke_seq) or not smartcampus_private.standing_cf_v2_mounted(b)
 then return false; end if;
 select * into s from smartcampus_private.standing_cf_v2_scope r
  where (r.deployment_id,r.issue_sequence,r.revoke_sequence)=(x.deployment,x.issue_seq,x.revoke_seq) for share;
 if not found or v is distinct from jsonb_build_object('mode','groq-standing-v2','deployment',s.deployment_id,
       'sha',s.source_sha,'db',s.prod_ref,'issue',s.issue_sequence,'revoke',s.revoke_sequence,
       'issue_capsule',s.issue_capsule_sha256,'revoke_capsule',s.revoke_capsule_sha256,
       'static_proof',s.static_proof_sha256,'issue_kid',s.issue_kid,'revoke_kid',s.revoke_kid)
 then return false; end if;
 perform 1 from smartcampus_private.standing_cf_v2_keys k where k.kid=s.issue_kid
   and k.purpose='issue' and k.key_state in ('active','retired') for share;
 if not found then return false; end if;
 perform 1 from smartcampus_private.standing_cf_v2_keys k where k.kid=s.revoke_kid
   and k.purpose='revoke' and k.key_state in ('active','retired') for share;
 if not found or smartcampus_private.standing_cf_v2_heads(s.deployment_id,s.issue_sequence,s.revoke_sequence,
       s.issue_capsule_sha256,s.revoke_capsule_sha256,s.static_proof_sha256) is not true then return false; end if;

 select a.manifest::jsonb into m
 from smartcampus_private.ordinary_groq_recipient_heads h
 join smartcampus_private.ordinary_groq_recipient_approvals a using(deployment,sequence)
 where h.deployment=x.deployment and h.sequence=(p->>'sequence')::bigint and not a.disabled
   and encode(sha256(convert_to(a.capsule,'UTF8')),'hex')=p->>'capsule'
   and encode(sha256(convert_to(a.manifest,'UTF8')),'hex')=p->>'manifest'
 for share of h,a;
 if not found or p is distinct from jsonb_build_object('base',v,'sequence',(p->>'sequence')::bigint,
        'capsule',p->>'capsule','manifest',p->>'manifest','expiry',(p->>'expiry')::bigint)
  or m->'canonical_standing' is distinct from v
  or m->'canonical_expires_epoch' is distinct from to_jsonb((p->>'expiry')::bigint)
  or m->>'schema' is distinct from 'groq-ordinary-professional-public-help-v2'
  or m->>'provider' is distinct from 'groq' or m->>'model' is distinct from 'openai/gpt-oss-20b'
  or m->>'operator' is distinct from 'Groq LLC'
  or m->>'notice' is distinct from 'ordinary-groq-professional-public-help-v2'
  or m->>'proof_class' is distinct from 'approved_public_nonpersonal'
  or m->'free_no_paid' is distinct from 'true'::jsonb or m->'inference_zdr' is distinct from 'true'::jsonb
 then return false; end if;
 select * into q from smartcampus_private.ordinary_groq_policy where singleton for share;
 if not found or not q.enforced or not q.free_no_paid_verified or not q.ordinary_privacy_verified
  or q.verified_at is null or q.verified_at>clock_timestamp() or q.valid_until is null
  or q.valid_until<=clock_timestamp() or cutoff>q.valid_until
  or (q.production_deployment_id,q.production_git_sha,q.production_ref,q.account_tag,q.production_key_sha256,q.evidence_sha256)
    is distinct from (x.deployment,x.source_sha,x.db_ref,m->>'account_tag',m->>'key_sha256',m->>'evidence_sha256')
 then return false; end if;
 return true;
exception when invalid_text_representation or numeric_value_out_of_range or datetime_field_overflow then return false;
end $$;

-- Internal exact binding for all R2 positive operations and legacy compatibility.
create function smartcampus_private.ordinary_groq_base_current()
returns boolean language plpgsql volatile security invoker set search_path='' as $$
declare p jsonb; v jsonb;
begin
 if smartcampus_private.groq_standing_selected() then
   p:=nullif(current_setting('smartcampus.groq_standing_pin',true),'')::jsonb;
   v:=p->'base';
   if p is null or (v->>'deployment',v->>'sha',v->>'db',v->>'issue',v->>'revoke',p->>'expiry')
      is distinct from (current_setting('smartcampus.groq_deployment_id',true),
       current_setting('smartcampus.groq_git_sha',true),current_setting('smartcampus.groq_production_ref',true),
       current_setting('smartcampus.personal_issue_seq',true),current_setting('smartcampus.personal_revoke_seq',true),
       current_setting('smartcampus.personal_expires_epoch',true))
    or (p->>'sequence',p->>'capsule',p->>'manifest',p->>'expiry') is distinct from
       (current_setting('smartcampus.groq_recipient_seq',true),current_setting('smartcampus.groq_capsule_sha256',true),
        current_setting('smartcampus.groq_manifest_sha256',true),current_setting('smartcampus.groq_recipient_expires',true))
   then return false; end if;
   return smartcampus_private.ordinary_groq_standing_base(p);
 end if;
 if nullif(current_setting('smartcampus.groq_standing_pin',true),'') is not null then return false; end if;
 return smartcampus_personal.require_release('groq',current_setting('smartcampus.groq_deployment_id',true),
     current_setting('smartcampus.groq_git_sha',true),current_setting('smartcampus.groq_production_ref',true),
     case when current_setting('smartcampus.personal_issue_seq',true) ~ '^[0-9]{1,18}$'
          then current_setting('smartcampus.personal_issue_seq',true)::bigint end,
     case when current_setting('smartcampus.personal_revoke_seq',true) ~ '^[0-9]{1,18}$'
          then current_setting('smartcampus.personal_revoke_seq',true)::bigint end,
     case when current_setting('smartcampus.personal_expires_epoch',true) ~ '^[0-9]{1,10}$'
          then current_setting('smartcampus.personal_expires_epoch',true)::bigint end);
exception when invalid_text_representation or numeric_value_out_of_range then return false;
end $$;

create function smartcampus_private.groq_standing_mark_current(p_operation uuid,p_actor uuid,p_stamp timestamptz)
returns boolean language plpgsql volatile security invoker set search_path='' as $$
begin
 if not smartcampus_private.groq_standing_selected() or p_actor is distinct from auth.uid()
  or smartcampus_private.ordinary_groq_base_current() is not true then return false; end if;
 return exists(select from smartcampus_private.ordinary_groq_dispatch_scope s
   join smartcampus_personal.mark_binding b on (b.operation_id,b.actor,b.vendor_mark)=(s.operation_id,s.actor,s.vendor_mark)
   join smartcampus_personal.attempt a on (a.actor,a.origin,a.operation_id,a.ordinal)=(b.actor,b.origin,b.operation_id,b.ordinal)
   where (s.operation_id,s.actor,s.vendor_mark)=(p_operation,p_actor,p_stamp)
    and b.origin='ordinary' and b.native_no=1 and b.ordinal=1 and a.receipt=p_operation
    and a.provider='groq' and a.model='openai/gpt-oss-20b' and a.state='marked'
    and s.standing_pin=nullif(current_setting('smartcampus.groq_standing_pin',true),'')::jsonb
    and s.professional_epoch is not null and s.professional_use_class is not null
    and s.recipient_expires>clock_timestamp()
    and smartcampus_private.ordinary_groq_recipient_live(p_operation));
end $$;

revoke all on function smartcampus_private.groq_standing_selected(),
 smartcampus_private.ordinary_groq_base_current(),
 smartcampus_private.groq_standing_mark_current(uuid,uuid,timestamptz),
 smartcampus_private.ordinary_groq_standing_base(jsonb)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function smartcampus_private.ordinary_groq_standing_base(jsonb) to smartcampus_workspace_api;


create or replace function smartcampus_private.ordinary_groq_professional_help_epoch(p_catalog text,p_purpose text) RETURNS uuid
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $$
DECLARE epoch uuid;
BEGIN
 IF current_setting('role',true) IS DISTINCT FROM 'smartcampus_workspace_api'
    OR current_setting('transaction_isolation',true) IS DISTINCT FROM 'read committed'
    OR auth.uid() IS NULL OR smartcampus_private.workspace_access_status() IS DISTINCT FROM 'active'
    OR public.current_user_has_active_consent() IS NOT TRUE OR p_catalog IS NULL
    OR p_catalog IS DISTINCT FROM current_setting('smartcampus.groq_public_catalog_sha256',true)
    OR p_purpose IS NULL OR p_purpose NOT IN ('institutional_education','professional_qa')
    OR p_purpose IS DISTINCT FROM current_setting('smartcampus.groq_professional_use_class',true)
    OR current_setting('smartcampus.groq_proof_class',true) IS DISTINCT FROM 'approved_public_nonpersonal'
 THEN RETURN NULL; END IF;
 epoch:=smartcampus_private.ordinary_groq_professional_adult_epoch(p_purpose);
 IF epoch IS NULL OR smartcampus_private.ordinary_groq_base_current() IS NOT TRUE
 THEN RETURN NULL; END IF;
 PERFORM 1 FROM smartcampus_private.ordinary_groq_recipient_heads h
 JOIN smartcampus_private.ordinary_groq_recipient_approvals a USING(deployment,sequence)
 JOIN smartcampus_private.ordinary_groq_notice n ON n.singleton
 JOIN smartcampus_private.ordinary_groq_policy q ON q.singleton
 JOIN smartcampus_private.ordinary_groq_public_help_catalog e ON e.manifest_sha256=p_catalog
 WHERE h.deployment=current_setting('smartcampus.groq_deployment_id',true)
   AND h.sequence::text=current_setting('smartcampus.groq_recipient_seq',true) AND NOT a.disabled
   AND encode(sha256(convert_to(a.capsule,'UTF8')),'hex')=current_setting('smartcampus.groq_capsule_sha256',true)
   AND encode(sha256(convert_to(a.manifest,'UTF8')),'hex')=current_setting('smartcampus.groq_manifest_sha256',true)
   AND a.manifest::jsonb->>'public_catalog_sha256'=p_catalog
   AND a.manifest::jsonb->>'schema'='groq-ordinary-professional-public-help-v2'
   AND a.manifest::jsonb->>'provider'='groq'
   AND a.manifest::jsonb->>'model'='openai/gpt-oss-20b'
   AND a.manifest::jsonb->>'url'='https://api.groq.com/openai/v1/chat/completions'
   AND a.manifest::jsonb->>'service_tier'='on_demand'
   AND a.manifest::jsonb->'free_no_paid'='true'::jsonb
   AND a.manifest::jsonb->'inference_zdr'='true'::jsonb
   AND a.manifest::jsonb->>'prefix_cache'='volatile_2h_idle_automatic'
   AND a.manifest::jsonb->'source_limit_bytes'='600'::jsonb
   AND a.manifest::jsonb->'max_input_tokens'='1200'::jsonb
   AND a.manifest::jsonb->'max_output_tokens'='300'::jsonb
   AND a.manifest::jsonb->>'account_tag'=current_setting('smartcampus.groq_account_tag',true)
   AND a.manifest::jsonb->>'key_sha256'=current_setting('smartcampus.groq_key_sha256',true)
   AND a.manifest::jsonb->>'evidence_sha256'=q.evidence_sha256
   AND a.manifest::jsonb->>'operator'='Groq LLC'
   AND a.manifest::jsonb->>'recipient'='groq-professional-inference-public-help-v2'
   AND a.manifest::jsonb->>'agreement_version'='2026-06-22'
   AND a.manifest::jsonb->'adult_and_nonconsumer_required'='true'::jsonb
   AND a.manifest::jsonb->>'eligibility_policy'='reviewed-adult-nonconsumer-epoch-v1'
   AND a.manifest::jsonb->>'professional_use_class'=p_purpose
   AND a.manifest::jsonb->>'agreement_evidence_sha256'=current_setting('smartcampus.groq_agreement_evidence_sha256',true)
   AND a.manifest::jsonb->>'agreement_evidence_sha256' ~ '^[a-f0-9]{64}$'
   AND a.manifest::jsonb->>'agreement_evidence_sha256'<>repeat('0',64)
   AND a.manifest::jsonb->>'notice'='ordinary-groq-professional-public-help-v2'
   AND a.manifest::jsonb->>'notice_sha256'='3716afb2800d6b38e539031e0eb7864cd691de26b3a593f4714e0677c4d13301'
   AND n.version='ordinary-groq-professional-public-help-v2' AND n.notice_sha256='3716afb2800d6b38e539031e0eb7864cd691de26b3a593f4714e0677c4d13301'
   AND a.manifest::jsonb->>'proof_class'='approved_public_nonpersonal'
   AND n.version=current_setting('smartcampus.groq_notice_version',true)
   AND n.notice_sha256=current_setting('smartcampus.groq_notice_sha256',true)
   AND q.evidence_sha256=current_setting('smartcampus.groq_evidence_sha256',true)
   AND smartcampus_private.ordinary_groq_writer_ready(q) AND q.valid_until>clock_timestamp()
   AND CASE WHEN current_setting('smartcampus.groq_recipient_expires',true) ~ '^[0-9]{1,10}$'
     THEN to_timestamp(current_setting('smartcampus.groq_recipient_expires',true)::bigint)>clock_timestamp()
     ELSE false END
   AND e.revoked_at IS NULL AND e.reviewed_at<=clock_timestamp() AND e.expires_at>clock_timestamp()
 FOR SHARE OF h,a,n,q,e;
 IF NOT FOUND THEN RETURN NULL; END IF;
 RETURN epoch;
END $$;

CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_groq_attach_public_help(p_course uuid) RETURNS text
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $$
DECLARE who uuid:=auth.uid(); active_catalog text:=nullif(current_setting('smartcampus.groq_public_catalog_sha256',true),'');
        bind record; source record; ts timestamptz; professional uuid; purpose text:=current_setting('smartcampus.groq_professional_use_class',true);
BEGIN
 IF current_setting('role',true) IS DISTINCT FROM 'smartcampus_workspace_api'
     OR current_setting('transaction_isolation',true) IS DISTINCT FROM 'read committed'
     OR who IS NULL OR active_catalog IS NULL OR p_course IS NULL
     OR smartcampus_private.workspace_access_status() IS DISTINCT FROM 'active'
     OR public.current_user_has_active_consent() IS NOT TRUE
     OR NOT EXISTS(SELECT FROM public.auth_profiles p WHERE p.owner_key=who AND p.account_class='registered'
        AND p.account_status='active' AND NOT p.is_admin FOR SHARE)
 THEN RETURN 'unavailable'; END IF;
 professional:=smartcampus_private.ordinary_groq_professional_help_epoch(nullif(current_setting('smartcampus.groq_public_catalog_sha256',true),''),current_setting('smartcampus.groq_professional_use_class',true));
 IF professional IS NULL THEN RETURN 'unavailable'; END IF;
 -- Enabling link alone grants no Groq consent; its live provider writer
 -- evidence is the same separately signed lane used by existing pilot.
 IF smartcampus_private.ordinary_groq_base_current() IS NOT TRUE
 THEN RETURN 'unavailable'; END IF;
 SELECT e.manifest,e.expires_at INTO bind
 FROM smartcampus_private.ordinary_groq_recipient_heads h
 JOIN smartcampus_private.ordinary_groq_recipient_approvals a USING(deployment,sequence)
 JOIN smartcampus_private.ordinary_groq_notice n ON n.singleton
 JOIN smartcampus_private.ordinary_groq_policy q ON q.singleton
 JOIN smartcampus_private.ordinary_groq_public_help_catalog e ON e.manifest_sha256=active_catalog
 WHERE h.deployment=current_setting('smartcampus.groq_deployment_id',true)
   AND h.sequence::text=current_setting('smartcampus.groq_recipient_seq',true) AND NOT a.disabled
   AND encode(sha256(convert_to(a.capsule,'UTF8')),'hex')=current_setting('smartcampus.groq_capsule_sha256',true)
   AND encode(sha256(convert_to(a.manifest,'UTF8')),'hex')=current_setting('smartcampus.groq_manifest_sha256',true)
   AND a.manifest::jsonb->>'public_catalog_sha256'=active_catalog
   AND a.manifest::jsonb->>'schema'='groq-ordinary-professional-public-help-v2'
   AND a.manifest::jsonb->>'proof_class'='approved_public_nonpersonal'
   AND current_setting('smartcampus.groq_proof_class',true)='approved_public_nonpersonal'
   AND n.version=current_setting('smartcampus.groq_notice_version',true)
   AND n.notice_sha256=current_setting('smartcampus.groq_notice_sha256',true)
   AND q.evidence_sha256=current_setting('smartcampus.groq_evidence_sha256',true)
   AND smartcampus_private.ordinary_groq_writer_ready(q) AND q.valid_until>clock_timestamp()
   AND case when current_setting('smartcampus.groq_recipient_expires',true) ~ '^[0-9]{1,10}$'
       then to_timestamp(current_setting('smartcampus.groq_recipient_expires',true)::bigint)>clock_timestamp()
       else false end
   AND e.revoked_at IS NULL AND e.reviewed_at<=clock_timestamp() AND e.expires_at>clock_timestamp()
 FOR SHARE OF h,a,n,q,e;
 IF NOT FOUND THEN RETURN 'unavailable'; END IF;
 SELECT d.id AS document_id,x.id AS chunk_id INTO source
 FROM public.documents d JOIN public.document_chunks x ON (x.owner_key,x.document_id)=(d.owner_key,d.id)
 WHERE (d.owner_key,d.course_id)=(who,p_course) AND d.source_sha256=bind.manifest::jsonb->>'original_sha256'
  AND d.deleted_at IS NULL AND d.ingestion_status='ready' AND x.deleted_at IS NULL AND x.chunk_index=0
  AND smartcampus_private.ordinary_groq_public_help_source(who,d.id,x.id,p_course,active_catalog)
 ORDER BY d.id LIMIT 1 FOR SHARE OF d,x;
 IF NOT FOUND THEN RETURN 'unavailable'; END IF;
 ts:=clock_timestamp();
 IF ts>=bind.expires_at THEN RETURN 'unavailable'; END IF;
 INSERT INTO smartcampus_private.ordinary_groq_payload_permits(actor,document_id,chunk_id,locale,question_sha256,
       quote_sha256,chunk_sha256,deployment_id,git_sha,production_ref,proof_class,evidence_sha256,approved_at,expires_at,
       public_catalog_sha256,professional_epoch,professional_use_class)
 VALUES(who,source.document_id,source.chunk_id,'en',bind.manifest::jsonb->>'question_sha256',
        bind.manifest::jsonb->>'quote_sha256',bind.manifest::jsonb->>'quote_sha256',
        current_setting('smartcampus.groq_deployment_id',true),current_setting('smartcampus.groq_git_sha',true),
        current_setting('smartcampus.groq_production_ref',true),'approved_public_nonpersonal',active_catalog,
        ts,bind.expires_at,active_catalog,professional,purpose)
 ON CONFLICT (actor,document_id,chunk_id,locale,question_sha256,quote_sha256,deployment_id)
 DO UPDATE SET professional_epoch=excluded.professional_epoch,
               professional_use_class=excluded.professional_use_class,
               approved_at=excluded.approved_at,expires_at=excluded.expires_at,revoked_at=NULL
 WHERE ordinary_groq_payload_permits.public_catalog_sha256=excluded.public_catalog_sha256
   AND ordinary_groq_payload_permits.proof_class=excluded.proof_class
   AND ordinary_groq_payload_permits.git_sha=excluded.git_sha
   AND ordinary_groq_payload_permits.production_ref=excluded.production_ref
   AND ordinary_groq_payload_permits.professional_epoch IS NOT NULL
   AND ordinary_groq_payload_permits.professional_epoch<>excluded.professional_epoch
   AND EXISTS(SELECT FROM smartcampus_private.groq_professional_adult_entitlement prior
         WHERE (prior.actor,prior.epoch)=(ordinary_groq_payload_permits.actor,ordinary_groq_payload_permits.professional_epoch)
           AND (prior.revoked_at IS NOT NULL OR prior.expires_at<=clock_timestamp()));
 IF FOUND THEN RETURN 'linked'; END IF;
 -- Never overwrite, renew or reinterpret an existing manual grant.
 IF EXISTS(SELECT FROM smartcampus_private.ordinary_groq_payload_permits e
    WHERE (e.actor,e.document_id,e.chunk_id,e.deployment_id,e.public_catalog_sha256)=
        (who,source.document_id,source.chunk_id,current_setting('smartcampus.groq_deployment_id',true),active_catalog)
      AND e.professional_epoch=professional AND e.professional_use_class=purpose
      AND e.locale='en' AND e.question_sha256=bind.manifest::jsonb->>'question_sha256'
      AND e.quote_sha256=bind.manifest::jsonb->>'quote_sha256' AND e.revoked_at IS NULL AND e.expires_at>ts)
 THEN RETURN 'already_linked'; END IF;
 RETURN 'unavailable';
END $$;

CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_groq_consent_available()
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare candidate record;
begin
 if current_setting('role',true) is distinct from 'smartcampus_workspace_api'
    or current_setting('transaction_isolation',true) is distinct from 'read committed'
    or auth.uid() is null or smartcampus_private.workspace_access_status() is distinct from 'active'
    or public.current_user_has_active_consent() is not true then return false; end if;
 if smartcampus_private.ordinary_groq_professional_help_epoch(nullif(current_setting('smartcampus.groq_public_catalog_sha256',true),''),current_setting('smartcampus.groq_professional_use_class',true)) IS NULL then return false; end if;
 if smartcampus_private.ordinary_groq_base_current() is not true
 then return false; end if;
 perform 1 from smartcampus_private.ordinary_groq_recipient_heads h
 join smartcampus_private.ordinary_groq_recipient_approvals a using(deployment,sequence)
 join smartcampus_private.ordinary_groq_notice n on n.singleton
 join smartcampus_private.ordinary_groq_policy q on q.singleton
 where h.deployment=current_setting('smartcampus.groq_deployment_id',true)
   and h.sequence::text=current_setting('smartcampus.groq_recipient_seq',true) and not a.disabled
   and encode(sha256(convert_to(a.capsule,'UTF8')),'hex')=current_setting('smartcampus.groq_capsule_sha256',true)
   and encode(sha256(convert_to(a.manifest,'UTF8')),'hex')=current_setting('smartcampus.groq_manifest_sha256',true)
   and n.version=current_setting('smartcampus.groq_notice_version',true)
   and n.notice_sha256=current_setting('smartcampus.groq_notice_sha256',true)
   and q.evidence_sha256=current_setting('smartcampus.groq_evidence_sha256',true)
   and smartcampus_private.ordinary_groq_writer_ready(q) and q.valid_until>clock_timestamp()
   and case when current_setting('smartcampus.groq_recipient_expires',true) ~ '^[0-9]{1,10}$'
     then to_timestamp(current_setting('smartcampus.groq_recipient_expires',true)::bigint)>clock_timestamp()
     else false end
 for share of h,a,n,q;
 if not found then return false; end if;
 for candidate in select e.document_id,e.chunk_id,e.locale,e.question_sha256,e.quote_sha256
   from smartcampus_private.ordinary_groq_payload_permits e
   join public.documents d on (d.id,d.owner_key)=(e.document_id,e.actor)
   join public.courses c on (c.id,c.owner_key)=(d.course_id,d.owner_key)
   join public.document_chunks x on (x.id,x.owner_key,x.document_id)=(e.chunk_id,e.actor,e.document_id)
   where e.actor=auth.uid() and e.deployment_id=current_setting('smartcampus.groq_deployment_id',true)
     and e.git_sha=current_setting('smartcampus.groq_git_sha',true)
     and e.production_ref=current_setting('smartcampus.groq_production_ref',true)
     and e.proof_class=current_setting('smartcampus.groq_proof_class',true)
     and e.public_catalog_sha256 IS NOT DISTINCT FROM nullif(current_setting('smartcampus.groq_public_catalog_sha256',true),'')
     and e.revoked_at is null and e.approved_at<=clock_timestamp() and e.expires_at>clock_timestamp()
     and d.deleted_at is null and d.ingestion_status='ready' and c.deleted_at is null and x.deleted_at is null
     and e.chunk_sha256=encode(sha256(convert_to(x.excerpt,'UTF8')),'hex')
     and smartcampus_private.ordinary_groq_payload_eligible(e.document_id,e.chunk_id,e.locale,
         e.question_sha256,e.quote_sha256)
   limit 1 for share of e,c,d,x
 loop
   return true;
 end loop;
 return false;
end $$;

CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_groq_recipient_live(p_operation uuid)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare s smartcampus_private.ordinary_groq_dispatch_scope%rowtype; ep uuid; professional uuid;
begin
 professional:=smartcampus_private.ordinary_groq_professional_help_epoch(nullif(current_setting('smartcampus.groq_public_catalog_sha256',true),''),current_setting('smartcampus.groq_professional_use_class',true));
 IF professional IS NULL THEN RETURN false; END IF;
 ep:=smartcampus_private.ordinary_groq_recipient_epoch();
 if ep is null or not smartcampus_private.ordinary_groq_base_current()
 then return false; end if;
 select x.* into s from smartcampus_private.ordinary_groq_dispatch_scope x
 join public.ai_usage_ledger l on (l.operation_id,l.subject_key,l.send_started_at)=(x.operation_id,x.actor,x.vendor_mark)
 where x.operation_id=p_operation and x.actor=auth.uid() and l.state in ('sending','settled')
 for share of x;
 if not found or s.standing_pin is distinct from (case when smartcampus_private.groq_standing_selected() then nullif(current_setting('smartcampus.groq_standing_pin',true),'')::jsonb else null::jsonb end) or s.professional_epoch IS DISTINCT FROM professional
   OR s.professional_use_class IS DISTINCT FROM current_setting('smartcampus.groq_professional_use_class',true)
   or s.consent_epoch is distinct from ep or s.recipient_expires<=clock_timestamp()
   or s.recipient_sequence::text is distinct from current_setting('smartcampus.groq_recipient_seq',true)
   or s.capsule_sha256 is distinct from current_setting('smartcampus.groq_capsule_sha256',true)
   or s.manifest_sha256 is distinct from current_setting('smartcampus.groq_manifest_sha256',true)
   or s.notice_version is distinct from current_setting('smartcampus.groq_notice_version',true)
   or s.notice_sha256 is distinct from current_setting('smartcampus.groq_notice_sha256',true)
   or s.proof_class is distinct from current_setting('smartcampus.groq_proof_class',true) then return false; end if;
 return s.permit_evidence_sha256 is not distinct from smartcampus_private.ordinary_groq_permit_evidence(
   s.document_id,s.chunk_id,s.locale,s.question_sha256,s.quote_sha256)
   and s.recipient_expires>clock_timestamp();
end $$;

CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_groq_bind_recipient(
 p_operation uuid,p_epoch uuid,p_doc uuid,p_chunk uuid,p_locale text,p_question text,p_quote text
)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare stamp timestamptz; evidence text; who uuid:=auth.uid(); professional uuid;
begin
 if current_setting('role',true) is distinct from 'smartcampus_workspace_api' or who is null
    or p_epoch is null or smartcampus_private.ordinary_groq_recipient_epoch() is distinct from p_epoch
 then return false; end if;
 professional:=smartcampus_private.ordinary_groq_professional_help_epoch(nullif(current_setting('smartcampus.groq_public_catalog_sha256',true),''),current_setting('smartcampus.groq_professional_use_class',true));
 IF professional IS NULL THEN RETURN false; END IF;
 evidence:=smartcampus_private.ordinary_groq_permit_evidence(p_doc,p_chunk,p_locale,p_question,p_quote);
 if evidence is null then return false; end if;
 select l.send_started_at into stamp from public.ai_usage_ledger l
 join smartcampus_personal.mark_binding b on (b.operation_id,b.actor,b.vendor_mark)=(l.operation_id,l.subject_key,l.send_started_at)
 join smartcampus_personal.attempt a on (a.actor,a.origin,a.operation_id,a.ordinal)=(b.actor,b.origin,b.operation_id,b.ordinal)
 where l.operation_id=p_operation and l.subject_key=who and l.actor_class='registered' and l.state='sending'
  and b.origin='ordinary' and b.native_no=1 and b.ordinal=1 and a.receipt=p_operation
  and a.provider='groq' and a.model='openai/gpt-oss-20b' and a.state='marked';
 if stamp is null then return false; end if;
 insert into smartcampus_private.ordinary_groq_dispatch_scope (
   operation_id,actor,vendor_mark,recipient_sequence,capsule_sha256,manifest_sha256,recipient_expires,
   consent_epoch,notice_version,notice_sha256,proof_class,permit_evidence_sha256,document_id,chunk_id,
   locale,question_sha256,quote_sha256,professional_epoch,professional_use_class,standing_pin) values(
   p_operation,who,stamp,current_setting('smartcampus.groq_recipient_seq',true)::bigint,
   current_setting('smartcampus.groq_capsule_sha256',true),current_setting('smartcampus.groq_manifest_sha256',true),
   to_timestamp(current_setting('smartcampus.groq_recipient_expires',true)::bigint),p_epoch,
   current_setting('smartcampus.groq_notice_version',true),current_setting('smartcampus.groq_notice_sha256',true),
   current_setting('smartcampus.groq_proof_class',true),evidence,p_doc,p_chunk,p_locale,p_question,p_quote,professional,current_setting('smartcampus.groq_professional_use_class',true),case when smartcampus_private.groq_standing_selected() then nullif(current_setting('smartcampus.groq_standing_pin',true),'')::jsonb else null::jsonb end)
 on conflict do nothing;
 return found;
end $$;

create or replace function smartcampus_private.ordinary_begin_with_personal(p_operation uuid)
returns table(result text,launch_not_after timestamptz)
language plpgsql security definer set search_path='' as $$
declare
  v_actor uuid:=auth.uid();
  v_marker record;
  ledger public.ai_usage_ledger%rowtype;
  v_deadline timestamptz;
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
       or not smartcampus_private.ordinary_groq_base_current() then
      raise exception using errcode='PZ001',message='provider_unavailable';
    end if;
    select * into strict ledger from public.ai_usage_ledger l where l.operation_id=p_operation
      and l.subject_key=v_actor and l.actor_class='registered' and l.state='sending' and l.send_started_at is not null;
    select * into v_marker from smartcampus_personal.mark(v_actor,'ordinary',p_operation,1,p_operation,
      'groq','openai/gpt-oss-20b',false);
    if v_marker.result is distinct from 'newly_marked' then
      raise exception using errcode='PZ001',message=coalesce(v_marker.result,'operation_conflict');
    end if;
    v_deadline:=least(v_marker.launch_not_after,
      (case when smartcampus_private.groq_standing_selected() then to_timestamp(current_setting('smartcampus.personal_expires_epoch',true)::bigint) else (select valid_until from smartcampus_personal.activation where singleton) end),
      (select valid_until from smartcampus_private.ordinary_groq_policy where singleton),
      to_timestamp(current_setting('smartcampus.personal_expires_epoch',true)::bigint));
    -- Refuse in this wrapper's subtransaction, not after durable commit.
    -- Both the provider timestamp and canonical mark roll back together.
    if v_deadline is null or v_deadline < clock_timestamp()+interval '3 seconds' then
      raise exception using errcode='PZ001',message='personal_window_refresh';
    end if;
    insert into smartcampus_personal.mark_binding values('ordinary',p_operation,1,ledger.send_started_at,v_actor,1);
    return query select 'newly_marked'::text,v_deadline;
  exception when sqlstate 'PZ001' then return query select sqlerrm,null::timestamptz;
  end;
end
$$;

create or replace function smartcampus_private.ordinary_check_personal_launch(p_operation uuid)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare
  v_actor uuid:=auth.uid();
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and v_actor is not null and public.current_user_has_active_consent(),false) then return false; end if;
  return smartcampus_private.ordinary_groq_base_current()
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

create or replace function smartcampus_personal.require_canonical_mark() returns trigger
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
  if binding_origin='ordinary' and smartcampus_private.groq_standing_selected() then
    if smartcampus_private.groq_standing_mark_current(binding_op,v_actor,vendor_stamp) is not true then
      raise exception using errcode='42501',message='groq_standing_marker_required';
    end if;
    return null;
  end if;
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

CREATE OR REPLACE FUNCTION smartcampus_private.require_ordinary_groq_recipient_scope() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 if new.send_started_at is null or (tg_op='UPDATE' and new.send_started_at is not distinct from old.send_started_at)
 then return null; end if;
 if smartcampus_private.groq_standing_selected() then
   if smartcampus_private.groq_standing_mark_current(new.operation_id,new.subject_key,new.send_started_at) is not true
   then raise exception using errcode='42501',message='groq_standing_recipient_required'; end if;
   return null;
 end if;
 if not exists(select from smartcampus_personal.activation where singleton and phase='active' and allow_groq)
 then return null; end if;
 if not exists(select from smartcampus_private.ordinary_groq_dispatch_scope s
   join smartcampus_personal.mark_binding b on (b.operation_id,b.actor,b.vendor_mark)=(s.operation_id,s.actor,s.vendor_mark)
   where (s.operation_id,s.actor,s.vendor_mark)=(new.operation_id,new.subject_key,new.send_started_at)
     and b.origin='ordinary' and b.ordinal=1 and b.native_no=1
     and s.recipient_expires>clock_timestamp()
     and s.professional_epoch IS NOT NULL AND s.professional_use_class IS NOT NULL
     AND smartcampus_private.ordinary_groq_recipient_live(new.operation_id))
 then raise exception using errcode='42501',message='groq_recipient_scope_required'; end if;
 return null;
end $$;


-- Ordered explicit consent. Preserve own revocation even without a live
-- provider grant. Historic direct signature is now false-only, not positive.
create table smartcampus_private.groq_consent_cursor (
 actor uuid primary key references public.auth_profiles(owner_key) on delete cascade,
 revision bigint not null check(revision between 1 and 9007199254740991)
);
create table smartcampus_private.groq_consent_operation (
 actor uuid not null references public.auth_profiles(owner_key) on delete cascade,
 operation_key uuid not null, accepted boolean not null,
 version text, digest text, expected_revision bigint not null,
 applied_revision bigint not null check(applied_revision between 1 and 9007199254740991),
 primary key(actor,operation_key), unique(actor,applied_revision),
 check(expected_revision between 0 and 9007199254740990 and expected_revision<applied_revision),
 check(not accepted or (version is not null and digest is not null and applied_revision=expected_revision+1))
);
alter table smartcampus_private.groq_consent_cursor enable row level security;
alter table smartcampus_private.groq_consent_operation enable row level security;
revoke all on smartcampus_private.groq_consent_cursor,smartcampus_private.groq_consent_operation
 from public,anon,authenticated,service_role,smartcampus_workspace_api;

CREATE FUNCTION smartcampus_private.ordinary_groq_write_consent_internal(p_accept boolean,p_version text,p_digest text)
returns text language plpgsql security definer set search_path='' as $$
declare n smartcampus_private.ordinary_groq_notice%rowtype; base timestamptz; who uuid:=auth.uid(); professional uuid;
begin
 if current_setting('role',true) is distinct from 'smartcampus_workspace_api' or who is null
    or smartcampus_private.workspace_access_status() is distinct from 'active' or p_accept is null
 then return 'forbidden'; end if;
 select p.consent_accepted_at into base from public.auth_profiles p where p.owner_key=who for update;
 if not p_accept then
   delete from smartcampus_private.ordinary_groq_consent c where c.actor=who;
   return 'revoked';
 end if;
 if public.current_user_has_active_consent() is not true or base is null then return 'stale'; end if;
 professional:=smartcampus_private.ordinary_groq_professional_help_epoch(nullif(current_setting('smartcampus.groq_public_catalog_sha256',true),''),current_setting('smartcampus.groq_professional_use_class',true));
 if professional IS NULL OR NOT smartcampus_private.ordinary_groq_consent_available() THEN RETURN 'unavailable'; END IF;
 select * into n from smartcampus_private.ordinary_groq_notice where singleton for share;
 if not found or (n.version,n.notice_sha256) is distinct from (p_version,p_digest) OR n.version<>'ordinary-groq-professional-public-help-v2' OR n.notice_sha256<>'3716afb2800d6b38e539031e0eb7864cd691de26b3a593f4714e0677c4d13301'
 then return 'stale'; end if;
 insert into smartcampus_private.ordinary_groq_consent(actor,version,notice_sha256,workspace_epoch,professional_epoch,professional_use_class)
 values(who,n.version,n.notice_sha256,base,professional,current_setting('smartcampus.groq_professional_use_class',true))
 on conflict(actor) do update set version=excluded.version,notice_sha256=excluded.notice_sha256,
     workspace_epoch=excluded.workspace_epoch,professional_epoch=excluded.professional_epoch,
     professional_use_class=excluded.professional_use_class,epoch=gen_random_uuid(),accepted_at=clock_timestamp()
 where (ordinary_groq_consent.version,ordinary_groq_consent.notice_sha256,ordinary_groq_consent.workspace_epoch,
       ordinary_groq_consent.professional_epoch,ordinary_groq_consent.professional_use_class)
       is distinct from (excluded.version,excluded.notice_sha256,excluded.workspace_epoch,
         excluded.professional_epoch,excluded.professional_use_class);
 return 'accepted';
end $$;

revoke all on function smartcampus_private.ordinary_groq_write_consent_internal(boolean,text,text)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;

create function smartcampus_private.ordinary_groq_consent_revision()
returns bigint language sql stable security definer set search_path='' as $$
 select case when current_setting('role',true)='smartcampus_workspace_api'
   and auth.uid() is not null and smartcampus_private.workspace_access_status()='active'
 then coalesce((select c.revision from smartcampus_private.groq_consent_cursor c where c.actor=auth.uid()),0)
 else null::bigint end
$$;
create function smartcampus_private.ordinary_groq_write_consent_revision(
 p_accept boolean,p_version text,p_digest text,p_expected bigint,p_key uuid)
returns text language plpgsql volatile security definer set search_path='' as $$
declare who uuid:=auth.uid(); r bigint; prior smartcampus_private.groq_consent_operation%rowtype; result text;
begin
 if current_setting('role',true) is distinct from 'smartcampus_workspace_api' or who is null
   or smartcampus_private.workspace_access_status() is distinct from 'active' or p_accept is null
   or p_key is null or p_key='00000000-0000-0000-0000-000000000000'
   or p_expected is null or p_expected not between 0 and 9007199254740990
   or (not p_accept and (p_version is not null or p_digest is not null))
 then return 'forbidden'; end if;
 perform 1 from public.auth_profiles p where p.owner_key=who for update;
 if not found then return 'forbidden'; end if;
 select c.revision into r from smartcampus_private.groq_consent_cursor c where c.actor=who for update;
 r:=coalesce(r,0);
 select * into prior from smartcampus_private.groq_consent_operation t where t.actor=who and t.operation_key=p_key;
 if found then
   if (prior.accepted,prior.version,prior.digest,prior.expected_revision) is distinct from
      (p_accept,p_version,p_digest,p_expected) then return 'operation_conflict'; end if;
   -- Original operation already applied. Never replay a stale acceptance.
   return 'replayed';
 end if;
 if r>=9007199254740991 or p_expected>r or (p_accept and p_expected<>r) then return 'operation_conflict'; end if;
 result:=smartcampus_private.ordinary_groq_write_consent_internal(p_accept,p_version,p_digest);
 if result is distinct from (case when p_accept then 'accepted' else 'revoked' end) then return result; end if;
 insert into smartcampus_private.groq_consent_cursor(actor,revision) values(who,r+1)
  on conflict(actor) do update set revision=excluded.revision;
 insert into smartcampus_private.groq_consent_operation(actor,operation_key,accepted,version,digest,expected_revision,applied_revision)
 values(who,p_key,p_accept,p_version,p_digest,p_expected,r+1);
 return result;
end $$;
create or replace function smartcampus_private.ordinary_groq_write_consent(p_accept boolean,p_version text,p_digest text)
returns text language plpgsql security definer set search_path='' as $$
declare who uuid:=auth.uid(); result text; r bigint;
begin
 if p_accept is distinct from false or current_setting('role',true) is distinct from 'smartcampus_workspace_api'
    or who is null or smartcampus_private.workspace_access_status() is distinct from 'active' then return 'unavailable'; end if;
 perform 1 from public.auth_profiles p where p.owner_key=who for update;
 if not found then return 'forbidden'; end if;
 select c.revision into r from smartcampus_private.groq_consent_cursor c where c.actor=who for update;
 r:=coalesce(r,0);
 if r>=9007199254740991 then return 'operation_conflict'; end if;
 result:=smartcampus_private.ordinary_groq_write_consent_internal(false,null,null);
 if result='revoked' then
  insert into smartcampus_private.groq_consent_cursor(actor,revision) values(who,r+1)
   on conflict(actor) do update set revision=excluded.revision;
 end if;
 return result;
end $$;
revoke all on function smartcampus_private.ordinary_groq_consent_revision(),
 smartcampus_private.ordinary_groq_write_consent_revision(boolean,text,text,bigint,uuid)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function smartcampus_private.ordinary_groq_consent_revision(),
 smartcampus_private.ordinary_groq_write_consent_revision(boolean,text,text,bigint,uuid)
 to smartcampus_workspace_api;

commit;
