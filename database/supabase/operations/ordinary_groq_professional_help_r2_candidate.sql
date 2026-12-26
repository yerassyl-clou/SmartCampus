-- GROQ R2: guarded dormant source-only forward operation.
-- Requires exact R1 entitlement + exact dormant catalog installer first.
-- No enrolled actors, new notice, legal witness, provider policy, releases,
-- catalog assets, consent or approvals are created. No provider is enabled.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='15s';

DO $preflight$
DECLARE item record; exact boolean;
BEGIN
 IF current_setting('smartcampus.groq_professional_r2_install_ref',true) IS DISTINCT FROM 'xfixvobhhzdvxajjwjlj'
    OR to_regclass('smartcampus_private.production_admission') IS NULL
    OR to_regclass('smartcampus_private.preview_route_receipts') IS NOT NULL
    OR NOT EXISTS (SELECT FROM smartcampus_private.production_admission WHERE singleton
        AND issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
    OR to_regclass('smartcampus_private.groq_professional_adult_entitlement') IS NULL
    OR to_regclass('smartcampus_private.ordinary_groq_public_help_catalog') IS NULL
    OR to_regclass('smartcampus_personal.activation') IS NULL
    OR EXISTS (SELECT FROM smartcampus_personal.activation WHERE singleton AND allow_groq)
    OR EXISTS (SELECT FROM public.ai_usage_ledger WHERE state='sending')
 THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='groq_professional_r2_install_target_not_drained'; END IF;
 FOR item IN SELECT * FROM (VALUES
('smartcampus_private.ordinary_groq_public_help_grant(text)','c052382b3ca9636916e990b78a16801282f7a5f008d25c85be89b54b0eeed412',true,true,'v'),
('smartcampus_private.ordinary_groq_public_help_source(uuid,uuid,uuid,uuid,text)','ad2191ff862fdf95a4e7645731bfac9f6d5be93e4e686abf3a81c72ef016e897',false,false,'v'),
('smartcampus_private.ordinary_groq_attach_public_help(uuid)','2ec21f1d710369156fe211ded3074377da2023d7f2e039e0f55442f705fed020',true,true,'v'),
('smartcampus_private.ordinary_groq_payload_eligible(uuid,uuid,text,text,text)','e35657a728bab112695bb204166668bbe25c29bb85be8c07142c23e6546f6f4c',true,true,'v'),
('smartcampus_private.ordinary_groq_consent_available()','80240c6c72beadcb85103b9e7d068167230edb9ca95a97a85aca8ef82681cb6f',true,true,'v'),
('smartcampus_private.ordinary_groq_notice_status()','2fbb6043ffe20a8a550a83893ea30b0ff75a680a311bce90fda7a3478c659602',true,true,'s'),
('smartcampus_private.ordinary_groq_write_consent(boolean,text,text)','117bae43af2c9b23e8f44830e577a1af89db7cd296acd98f2617c2f8e4b5c892',true,true,'v'),
('smartcampus_private.ordinary_groq_recipient_epoch()','bc10dd8a10fbf3d9e36ede9243181dc8601ec32a7593d6b1d4350d9056547193',false,false,'v'),
('smartcampus_private.ordinary_groq_permit_evidence(uuid,uuid,text,text,text)','f103369b23add302ccb2518c7b37aa2012ee2f0cffeb7ca592ed63fa3e087fdd',false,false,'v'),
('smartcampus_private.ordinary_groq_bind_recipient(uuid,uuid,uuid,uuid,text,text,text)','ed67360ee633f4da044e1c1ef0b1bef1974622f6c5ad2f6e207b630ed682318b',true,true,'v'),
('smartcampus_private.ordinary_groq_recipient_live(uuid)','2bfd3dc35e4d5e9677f205638ffc0dafbcaffe3b2230d8cbf75cebc1fa0950b8',true,true,'v'),
('smartcampus_private.require_ordinary_groq_recipient_scope()','b80c067ae31df97f01d464db48a0fd56c1d8b34e80a38d83e59966b344a34df5',true,false,'v'),
('smartcampus_private.ordinary_groq_professional_adult_epoch(text)','9bcd09d35fa927af3de787df233a3fca988cc53a3c0e38f215a603544ad15cd2',true,true,'v')
 ) AS checked(signature,body_sha,definer,api,volatility) LOOP
   SELECT p.prosecdef=item.definer AND p.provolatile::text=item.volatility
      AND p.proconfig=ARRAY['search_path=""']
      AND p.proowner=(SELECT oid FROM pg_catalog.pg_roles WHERE rolname=current_user)
      AND encode(sha256(convert_to(p.prosrc,'UTF8')),'hex')=item.body_sha
      AND NOT has_function_privilege('anon',p.oid,'EXECUTE')
      AND NOT has_function_privilege('authenticated',p.oid,'EXECUTE')
      AND NOT has_function_privilege('service_role',p.oid,'EXECUTE')
      AND has_function_privilege('smartcampus_workspace_api',p.oid,'EXECUTE')=item.api
   INTO exact FROM pg_catalog.pg_proc p WHERE p.oid=to_regprocedure(item.signature);
   IF exact IS NOT TRUE THEN
      RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='groq_professional_r2_native_preimage_mismatch';
   END IF;
 END LOOP;
END
$preflight$;

-- No legitimate legacy row is altered, reinterpreted, expanded or deleted.
-- The new fields are nullable solely to preserve historical receipts. R2
-- positive authorizations require both fields non-null and exactly live.


ALTER TABLE smartcampus_private.ordinary_groq_payload_permits
 ADD COLUMN professional_epoch uuid,
 ADD COLUMN professional_use_class text,
 ADD CHECK ((professional_epoch IS NULL)=(professional_use_class IS NULL)
        AND (professional_use_class IS NULL OR professional_use_class IN ('institutional_education','professional_qa'))),
 ADD FOREIGN KEY (actor,professional_epoch)
     REFERENCES smartcampus_private.groq_professional_adult_entitlement(actor,epoch) ON DELETE CASCADE;


ALTER TABLE smartcampus_private.ordinary_groq_consent
 ADD COLUMN professional_epoch uuid,
 ADD COLUMN professional_use_class text,
 ADD CHECK ((professional_epoch IS NULL)=(professional_use_class IS NULL)
        AND (professional_use_class IS NULL OR professional_use_class IN ('institutional_education','professional_qa'))),
 ADD FOREIGN KEY (actor,professional_epoch)
     REFERENCES smartcampus_private.groq_professional_adult_entitlement(actor,epoch) ON DELETE CASCADE;


ALTER TABLE smartcampus_private.ordinary_groq_dispatch_scope
 ADD COLUMN professional_epoch uuid,
 ADD COLUMN professional_use_class text,
 ADD CHECK ((professional_epoch IS NULL)=(professional_use_class IS NULL)
        AND (professional_use_class IS NULL OR professional_use_class IN ('institutional_education','professional_qa'))),
 ADD FOREIGN KEY (actor,professional_epoch)
     REFERENCES smartcampus_private.groq_professional_adult_entitlement(actor,epoch) ON DELETE CASCADE;


CREATE FUNCTION smartcampus_private.ordinary_groq_professional_help_epoch(p_catalog text,p_purpose text) RETURNS uuid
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
 IF epoch IS NULL OR smartcampus_personal.require_release('groq',
     current_setting('smartcampus.groq_deployment_id',true),
     current_setting('smartcampus.groq_git_sha',true),
     current_setting('smartcampus.groq_production_ref',true),
     case when current_setting('smartcampus.personal_issue_seq',true) ~ '^[0-9]{1,18}$'
          then current_setting('smartcampus.personal_issue_seq',true)::bigint end,
     case when current_setting('smartcampus.personal_revoke_seq',true) ~ '^[0-9]{1,18}$'
          then current_setting('smartcampus.personal_revoke_seq',true)::bigint end,
     case when current_setting('smartcampus.personal_expires_epoch',true) ~ '^[0-9]{1,10}$'
          then current_setting('smartcampus.personal_expires_epoch',true)::bigint end) IS NOT TRUE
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

REVOKE ALL ON FUNCTION smartcampus_private.ordinary_groq_professional_help_epoch(text,text)
 FROM PUBLIC,anon,authenticated,service_role,smartcampus_workspace_api;
GRANT EXECUTE ON FUNCTION smartcampus_private.ordinary_groq_professional_help_epoch(text,text) TO smartcampus_workspace_api;

-- Historical public grant API becomes a strict wrapper; old clients cannot
-- use version 1 manually approved catalogs or supply a different purpose.
CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_groq_public_help_grant(p_catalog text) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $$
BEGIN
 RETURN smartcampus_private.ordinary_groq_professional_help_epoch(
    p_catalog,current_setting('smartcampus.groq_professional_use_class',true)) IS NOT NULL;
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
 IF smartcampus_personal.require_release('groq',
     current_setting('smartcampus.groq_deployment_id',true),
     current_setting('smartcampus.groq_git_sha',true),
     current_setting('smartcampus.groq_production_ref',true),
     case when current_setting('smartcampus.personal_issue_seq',true) ~ '^[0-9]{1,18}$'
          then current_setting('smartcampus.personal_issue_seq',true)::bigint end,
     case when current_setting('smartcampus.personal_revoke_seq',true) ~ '^[0-9]{1,18}$'
          then current_setting('smartcampus.personal_revoke_seq',true)::bigint end,
     case when current_setting('smartcampus.personal_expires_epoch',true) ~ '^[0-9]{1,10}$'
          then current_setting('smartcampus.personal_expires_epoch',true)::bigint end) IS NOT TRUE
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

CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_groq_payload_eligible(
  p_document uuid,p_chunk uuid,p_locale text,p_question_sha256 text,p_quote_sha256 text
)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare
  v_actor uuid:=auth.uid();
  professional uuid;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
    and current_setting('transaction_isolation',true)='read committed'
    and v_actor is not null and public.current_user_has_active_consent()
    and p_document is not null and p_chunk is not null and p_locale in ('en','ru','kk')
    and p_question_sha256 ~ '^[a-f0-9]{64}$' and p_quote_sha256 ~ '^[a-f0-9]{64}$',false)
    then return false; end if;
  professional:=smartcampus_private.ordinary_groq_professional_help_epoch(nullif(current_setting('smartcampus.groq_public_catalog_sha256',true),''),current_setting('smartcampus.groq_professional_use_class',true));
  IF professional IS NULL THEN RETURN false; END IF;
  -- Same actor-owned active source. Bind both provider snippets and the
  -- complete saved chunk hash. The independent evidence review must have
  -- classified the exact prompt as public/nonpersonal or synthetic, not
  -- merely checked it for email-shaped tokens. Lock immediately until mark.
  perform 1
    from smartcampus_private.ordinary_groq_payload_permits e
    join public.documents d on (d.id,d.owner_key)=(e.document_id,e.actor)
    join public.courses c on (c.id,c.owner_key)=(d.course_id,d.owner_key)
    join public.document_chunks x on (x.id,x.owner_key,x.document_id)=(e.chunk_id,e.actor,e.document_id)
    where (e.actor,e.document_id,e.chunk_id,e.locale,e.question_sha256,e.quote_sha256)=
          (v_actor,p_document,p_chunk,p_locale,p_question_sha256,p_quote_sha256)
      and e.deployment_id=current_setting('smartcampus.groq_deployment_id',true)
      and e.git_sha=current_setting('smartcampus.groq_git_sha',true)
      and e.production_ref=current_setting('smartcampus.groq_production_ref',true)
      and e.public_catalog_sha256 IS NOT DISTINCT FROM nullif(current_setting('smartcampus.groq_public_catalog_sha256',true),'')
      and e.professional_epoch=professional AND e.professional_use_class=current_setting('smartcampus.groq_professional_use_class',true)
      and (
           (e.proof_class='approved_public_nonpersonal' AND e.locale='en'
            AND smartcampus_private.ordinary_groq_public_help_grant(e.public_catalog_sha256)
            AND e.question_sha256='908a5a83ac714001212f96151d2691f147f50f18b1f3de313001e49d401e7d69'
            AND e.quote_sha256='f1f5a300f765a3d62a9dde37dfd6e6c97139a305f1a01822267e51e926b97248'
            AND smartcampus_private.ordinary_groq_public_help_source(v_actor,d.id,x.id,c.id,e.public_catalog_sha256)))
      and e.revoked_at is null and e.approved_at<=clock_timestamp()
      and e.expires_at>clock_timestamp()
      and d.deleted_at is null and d.ingestion_status='ready' and c.deleted_at is null
      and x.deleted_at is null
      and e.chunk_sha256=encode(sha256(convert_to(x.excerpt,'UTF8')),'hex')
    for share of e,c,d,x;
  return found;
end
$$;

CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_groq_consent_available()
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare candidate record;
begin
 if current_setting('role',true) is distinct from 'smartcampus_workspace_api'
    or current_setting('transaction_isolation',true) is distinct from 'read committed'
    or auth.uid() is null or smartcampus_private.workspace_access_status() is distinct from 'active'
    or public.current_user_has_active_consent() is not true then return false; end if;
 if smartcampus_private.ordinary_groq_professional_help_epoch(nullif(current_setting('smartcampus.groq_public_catalog_sha256',true),''),current_setting('smartcampus.groq_professional_use_class',true)) IS NULL then return false; end if;
 if smartcampus_personal.require_release('groq',
     current_setting('smartcampus.groq_deployment_id',true),
     current_setting('smartcampus.groq_git_sha',true),
     current_setting('smartcampus.groq_production_ref',true),
     case when current_setting('smartcampus.personal_issue_seq',true) ~ '^[0-9]{1,18}$'
          then current_setting('smartcampus.personal_issue_seq',true)::bigint end,
     case when current_setting('smartcampus.personal_revoke_seq',true) ~ '^[0-9]{1,18}$'
          then current_setting('smartcampus.personal_revoke_seq',true)::bigint end,
     case when current_setting('smartcampus.personal_expires_epoch',true) ~ '^[0-9]{1,10}$'
          then current_setting('smartcampus.personal_expires_epoch',true)::bigint end) is not true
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

CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_groq_notice_status()
returns table(version text,notice_sha256 text,accepted boolean,withdrawable boolean)
language sql stable security definer set search_path='' as $$
 select n.version,n.notice_sha256,
  (public.current_user_has_active_consent() and exists(
    select from smartcampus_private.ordinary_groq_consent q join public.auth_profiles p on p.owner_key=q.actor
    join smartcampus_private.groq_professional_adult_entitlement e
      on (e.actor,e.epoch,e.use_class)=(q.actor,q.professional_epoch,q.professional_use_class)
    where q.actor=auth.uid() and n.version='ordinary-groq-professional-public-help-v2' and n.notice_sha256='3716afb2800d6b38e539031e0eb7864cd691de26b3a593f4714e0677c4d13301'
      and e.adult_verified and e.nonconsumer_relationship_verified
      and e.revoked_at IS NULL and e.reviewed_at<=clock_timestamp() and e.expires_at>clock_timestamp()
      and (q.version,q.notice_sha256,q.workspace_epoch)=
          (n.version,n.notice_sha256,p.consent_accepted_at))),
  exists(select from smartcampus_private.ordinary_groq_consent q where q.actor=auth.uid())
 from smartcampus_private.ordinary_groq_notice n
 where n.singleton and current_setting('role',true)='smartcampus_workspace_api'
   and auth.uid() is not null and smartcampus_private.workspace_access_status()='active'
$$;

CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_groq_write_consent(p_accept boolean,p_version text,p_digest text)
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

CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_groq_recipient_epoch()
returns uuid language plpgsql volatile security invoker set search_path='' as $$
declare result uuid; professional uuid;
begin
 if current_setting('role',true) is distinct from 'smartcampus_workspace_api'
   or current_setting('transaction_isolation',true) is distinct from 'read committed'
   or auth.uid() is null or smartcampus_private.workspace_access_status() is distinct from 'active'
   or public.current_user_has_active_consent() is not true then return null; end if;
 professional:=smartcampus_private.ordinary_groq_professional_help_epoch(nullif(current_setting('smartcampus.groq_public_catalog_sha256',true),''),current_setting('smartcampus.groq_professional_use_class',true));
 if professional IS NULL then return null; end if;
 select c.epoch into result
 from smartcampus_private.ordinary_groq_recipient_heads h
 join smartcampus_private.ordinary_groq_recipient_approvals a using(deployment,sequence)
 join smartcampus_private.ordinary_groq_notice n on n.singleton
 join smartcampus_private.ordinary_groq_consent c on (c.version,c.notice_sha256)=(n.version,n.notice_sha256)
 join public.auth_profiles p on (p.owner_key,p.consent_accepted_at)=(c.actor,c.workspace_epoch)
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
     else false end and c.actor=auth.uid()
   AND c.professional_epoch=professional AND c.professional_use_class=current_setting('smartcampus.groq_professional_use_class',true)
 for share of h,a,n,c,p,q;
 return result;
end $$;

CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_groq_permit_evidence(
 p_doc uuid,p_chunk uuid,p_locale text,p_question text,p_quote text
)
returns text language plpgsql volatile security invoker set search_path='' as $$
declare evidence text;
begin
 if not smartcampus_private.ordinary_groq_payload_eligible(p_doc,p_chunk,p_locale,p_question,p_quote)
   then return null; end if;
 select encode(sha256(convert_to(e.permit_epoch::text||':'||e.evidence_sha256||':'||e.professional_epoch::text||':'||e.professional_use_class,'UTF8')),'hex')
   into evidence from smartcampus_private.ordinary_groq_payload_permits e
 where (e.actor,e.document_id,e.chunk_id,e.locale,e.question_sha256,e.quote_sha256,e.deployment_id)=
   (auth.uid(),p_doc,p_chunk,p_locale,p_question,p_quote,current_setting('smartcampus.groq_deployment_id',true))
 and e.proof_class=current_setting('smartcampus.groq_proof_class',true)
 and e.professional_epoch=smartcampus_private.ordinary_groq_professional_help_epoch(nullif(current_setting('smartcampus.groq_public_catalog_sha256',true),''),current_setting('smartcampus.groq_professional_use_class',true))
 and e.professional_use_class=current_setting('smartcampus.groq_professional_use_class',true)
 and e.revoked_at is null and e.expires_at>clock_timestamp()
 for share;
 return evidence;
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
   locale,question_sha256,quote_sha256,professional_epoch,professional_use_class) values(
   p_operation,who,stamp,current_setting('smartcampus.groq_recipient_seq',true)::bigint,
   current_setting('smartcampus.groq_capsule_sha256',true),current_setting('smartcampus.groq_manifest_sha256',true),
   to_timestamp(current_setting('smartcampus.groq_recipient_expires',true)::bigint),p_epoch,
   current_setting('smartcampus.groq_notice_version',true),current_setting('smartcampus.groq_notice_sha256',true),
   current_setting('smartcampus.groq_proof_class',true),evidence,p_doc,p_chunk,p_locale,p_question,p_quote,professional,current_setting('smartcampus.groq_professional_use_class',true))
 on conflict do nothing;
 return found;
end $$;

CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_groq_recipient_live(p_operation uuid)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare s smartcampus_private.ordinary_groq_dispatch_scope%rowtype; ep uuid; professional uuid;
begin
 professional:=smartcampus_private.ordinary_groq_professional_help_epoch(nullif(current_setting('smartcampus.groq_public_catalog_sha256',true),''),current_setting('smartcampus.groq_professional_use_class',true));
 IF professional IS NULL THEN RETURN false; END IF;
 ep:=smartcampus_private.ordinary_groq_recipient_epoch();
 if ep is null or not smartcampus_personal.require_release('groq',
     current_setting('smartcampus.groq_deployment_id',true),
     current_setting('smartcampus.groq_git_sha',true),current_setting('smartcampus.groq_production_ref',true),
     case when current_setting('smartcampus.personal_issue_seq',true) ~ '^[0-9]{1,18}$'
          then current_setting('smartcampus.personal_issue_seq',true)::bigint end,
     case when current_setting('smartcampus.personal_revoke_seq',true) ~ '^[0-9]{1,18}$'
          then current_setting('smartcampus.personal_revoke_seq',true)::bigint end,
     case when current_setting('smartcampus.personal_expires_epoch',true) ~ '^[0-9]{1,10}$'
          then current_setting('smartcampus.personal_expires_epoch',true)::bigint end)
 then return false; end if;
 select x.* into s from smartcampus_private.ordinary_groq_dispatch_scope x
 join public.ai_usage_ledger l on (l.operation_id,l.subject_key,l.send_started_at)=(x.operation_id,x.actor,x.vendor_mark)
 where x.operation_id=p_operation and x.actor=auth.uid() and l.state in ('sending','settled')
 for share of x;
 if not found or s.professional_epoch IS DISTINCT FROM professional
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

CREATE OR REPLACE FUNCTION smartcampus_private.require_ordinary_groq_recipient_scope() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 if new.send_started_at is null or (tg_op='UPDATE' and new.send_started_at is not distinct from old.send_started_at)
    or not exists(select from smartcampus_personal.activation where singleton and phase='active' and allow_groq)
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

-- All replaced functions retain their existing owner/access ACLs; only
-- the newly added exact R2 helper has an explicit restricted EXECUTE.
COMMIT;
