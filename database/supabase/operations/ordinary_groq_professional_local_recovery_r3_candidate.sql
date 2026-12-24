-- R3 additive local-only recovery. Requires exact production R2 install.
-- No provider permission, positive entitlement, new fee, or user data seeded.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='15s';

DO $preflight$
BEGIN
 IF current_setting('smartcampus.groq_professional_recovery_r3_install_ref',true) IS DISTINCT FROM 'xfixvobhhzdvxajjwjlj'
    OR to_regclass('smartcampus_private.production_admission') IS NULL
    OR to_regclass('smartcampus_private.preview_route_receipts') IS NOT NULL
    OR NOT EXISTS(SELECT FROM smartcampus_private.production_admission WHERE singleton
         AND issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
    OR to_regprocedure('smartcampus_private.ordinary_groq_professional_help_epoch(text,text)') IS NULL
    OR NOT EXISTS (SELECT FROM pg_attribute
         WHERE attrelid=to_regclass('smartcampus_private.ordinary_groq_dispatch_scope')
           AND attname='professional_epoch' AND NOT attisdropped AND atttypid='uuid'::regtype)
    OR EXISTS(SELECT FROM smartcampus_personal.activation WHERE singleton AND allow_groq)
    OR EXISTS(SELECT FROM public.ai_usage_ledger WHERE state='sending')
 THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='groq_professional_r3_exact_disabled_target_required'; END IF;
 IF NOT EXISTS(SELECT FROM pg_proc p
   WHERE p.oid=to_regprocedure('smartcampus_private.ordinary_groq_find_consent(uuid,uuid,text,text,text)')
     AND p.prosecdef AND p.provolatile='v' AND p.proconfig=ARRAY['search_path=""']
     AND p.proowner=(SELECT oid FROM pg_roles WHERE rolname=current_user)
     AND encode(sha256(convert_to(p.prosrc,'UTF8')),'hex')='66076505803c1ce72994f05bce76b309bbfc5d7cc2f1c243b2a6887e4ad3f434'
     AND NOT has_function_privilege('anon',p.oid,'EXECUTE')
     AND NOT has_function_privilege('authenticated',p.oid,'EXECUTE')
     AND NOT has_function_privilege('service_role',p.oid,'EXECUTE')
     AND has_function_privilege('smartcampus_workspace_api',p.oid,'EXECUTE'))
 THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='groq_professional_r3_native_preimage_mismatch'; END IF;
END $preflight$;

-- No second wire for an already unresolved professional public-help pair,
-- even if a client generates a new key. This is a pre-mark exclusion only;
-- it cannot block live validation of the original marked receipt.
CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_groq_find_consent(
 p_doc uuid,p_chunk uuid,p_locale text,p_question text,p_quote text
) RETURNS uuid LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $$
DECLARE epoch uuid;
BEGIN
 epoch:=smartcampus_private.ordinary_groq_recipient_epoch();
 IF epoch IS NULL OR smartcampus_private.ordinary_groq_permit_evidence(p_doc,p_chunk,p_locale,p_question,p_quote) IS NULL
 THEN RETURN NULL; END IF;
 IF EXISTS(SELECT FROM smartcampus_private.ordinary_groq_dispatch_scope s
    JOIN public.ai_usage_ledger l ON (l.operation_id,l.subject_key,l.send_started_at)=(s.operation_id,s.actor,s.vendor_mark)
    WHERE s.actor=auth.uid() AND s.professional_epoch IS NOT NULL
      AND (s.locale,s.question_sha256,s.quote_sha256)=(p_locale,p_question,p_quote)
      AND l.state IN ('sending','uncertain'))
 THEN RETURN NULL; END IF;
 RETURN epoch;
END $$;

-- Owned exact public-source recovery, not authority to publish AI data.
-- No provider grant or key is used. The previous canonical mark and gross
-- hold must be visible, and the original exact pending request must match.
-- A current workspace user may locally read its unchanged public help file
-- even if external provider consent/lease was withdrawn. No stale source,
-- new selected source, arbitrary document or cross-actor operation qualifies.
CREATE FUNCTION smartcampus_private.ordinary_groq_local_recovery_source(
 p_operation uuid,p_thread uuid,p_key uuid,p_fingerprint text
) RETURNS TABLE(document_id text,chunk_id text,page_or_section text,quote text,delivery_state text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $$
BEGIN
 IF current_setting('role',true) IS DISTINCT FROM 'smartcampus_workspace_api'
    OR current_setting('transaction_isolation',true) IS DISTINCT FROM 'read committed'
    OR auth.uid() IS NULL OR (auth.jwt()->>'iss') IS DISTINCT FROM 'https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1'
    OR smartcampus_private.workspace_access_status() IS DISTINCT FROM 'active'
    OR public.current_user_has_active_consent() IS NOT TRUE
    OR p_operation IS NULL OR p_thread IS NULL OR p_key IS NULL OR p_fingerprint IS NULL
    OR p_fingerprint !~ '^[a-f0-9]{64}$'
    OR to_regclass('smartcampus_private.preview_route_receipts') IS NOT NULL
 THEN RETURN; END IF;
 RETURN QUERY
 SELECT d.id::text,x.id::text,x.locator,x.excerpt,l.state::text
 FROM smartcampus_private.ordinary_groq_dispatch_scope s
 JOIN public.ai_usage_ledger l ON (l.operation_id,l.subject_key,l.send_started_at)=(s.operation_id,s.actor,s.vendor_mark)
 JOIN smartcampus_personal.mark_binding b ON (b.actor,b.operation_id,b.vendor_mark)=(s.actor,s.operation_id,s.vendor_mark)
 JOIN smartcampus_personal.attempt a ON (a.actor,a.origin,a.operation_id,a.ordinal)=(b.actor,b.origin,b.operation_id,b.ordinal)
 JOIN smartcampus_private.workspace_requests w ON (w.owner_key,w.operation_id)=(s.actor,p_key)
 JOIN public.threads t ON t.owner_key=s.actor AND t.id=p_thread AND t.deleted_at IS NULL
 JOIN public.courses c ON (c.owner_key,c.id)=(t.owner_key,t.course_id) AND c.deleted_at IS NULL
 JOIN public.documents d ON (d.owner_key,d.course_id,d.id)=(c.owner_key,c.id,s.document_id)
 JOIN public.document_chunks x ON (x.owner_key,x.document_id,x.id)=(d.owner_key,d.id,s.chunk_id)
 JOIN smartcampus_private.document_text_manifests m ON (m.owner_key,m.document_id)=(d.owner_key,d.id)
 WHERE s.actor=auth.uid() AND s.operation_id=p_operation AND s.professional_epoch IS NOT NULL
   AND s.professional_use_class IN ('institutional_education','professional_qa')
   AND s.proof_class='approved_public_nonpersonal' AND s.locale='en'
   AND s.notice_version='ordinary-groq-professional-public-help-v2'
   AND s.notice_sha256='3716afb2800d6b38e539031e0eb7864cd691de26b3a593f4714e0677c4d13301'
   AND s.question_sha256='908a5a83ac714001212f96151d2691f147f50f18b1f3de313001e49d401e7d69'
   AND s.quote_sha256='f1f5a300f765a3d62a9dde37dfd6e6c97139a305f1a01822267e51e926b97248'
   AND b.origin='ordinary' AND b.native_no=1 AND b.ordinal=1 AND a.receipt=p_operation
   AND a.provider='groq' AND a.model='openai/gpt-oss-20b'
   AND ((l.state='sending' AND a.state='marked') OR
        (l.state='settled' AND a.state='terminal') OR
        (l.state='uncertain' AND a.state='uncertain'))
   AND w.fingerprint=p_fingerprint AND w.result='{"pending":true}'::jsonb
   AND d.deleted_at IS NULL AND d.ingestion_status='ready' AND d.is_syllabus IS FALSE
   AND d.source_format='docx' AND d.source_bytes=1265
   AND d.source_sha256='d23eedc442639e07af3a7cb0c7d481cb3ed976208b5128b9de6ac624af78f8c5'
   AND m.chunk_count=1 AND m.text_sha256=s.quote_sha256
   AND x.deleted_at IS NULL AND x.chunk_index=0 AND x.locator='paragraph:1'
   AND encode(sha256(convert_to(x.excerpt,'UTF8')),'hex')=s.quote_sha256
   AND NOT EXISTS(SELECT FROM public.document_chunks other
        WHERE (other.owner_key,other.document_id)=(d.owner_key,d.id) AND other.id<>x.id AND other.deleted_at IS NULL)
 FOR SHARE OF s,l,b,a,w,t,c,d,x,m;
END $$;

REVOKE ALL ON FUNCTION smartcampus_private.ordinary_groq_local_recovery_source(uuid,uuid,uuid,text)
 FROM PUBLIC,anon,authenticated,service_role,smartcampus_workspace_api;
GRANT EXECUTE ON FUNCTION smartcampus_private.ordinary_groq_local_recovery_source(uuid,uuid,uuid,text)
 TO smartcampus_workspace_api;
COMMIT;
