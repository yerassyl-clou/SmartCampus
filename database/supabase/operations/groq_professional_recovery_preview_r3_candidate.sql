-- Explicit isolated synthetic Preview drill only. No real provider policy,
-- vendor or production ledger, credentials, historical canary row or send.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='15s';

DO $target$
BEGIN
 IF current_setting('smartcampus.groq_r3_preview_install_ref',true) IS DISTINCT FROM 'tuzspnktaesibhpecrzo'
    OR to_regclass('smartcampus_private.preview_route_receipts') IS NULL
    OR to_regclass('smartcampus_private.production_admission') IS NOT NULL
    OR to_regclass('smartcampus_personal.activation') IS NULL
    OR NOT EXISTS(SELECT FROM smartcampus_personal.activation WHERE singleton AND phase='dormant' AND NOT allow_groq)
 THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='exact_synthetic_r3_preview_required'; END IF;
END $target$;

CREATE TABLE smartcampus_private.groq_r3_preview_recovery_lease (
 manifest_sha text PRIMARY KEY CHECK(manifest_sha~'^[a-f0-9]{64}$'),
 manifest text NOT NULL CHECK(octet_length(manifest) BETWEEN 250 AND 3000 AND manifest IS JSON OBJECT WITH UNIQUE KEYS),
 actor uuid NOT NULL REFERENCES public.auth_profiles(owner_key) ON DELETE CASCADE,
 course uuid NOT NULL, thread uuid NOT NULL, document uuid NOT NULL, chunk uuid NOT NULL,
 operation uuid NOT NULL UNIQUE, deployment text NOT NULL CHECK(deployment~'^dpl_[A-Za-z0-9]{8,64}$'),
 host text NOT NULL CHECK(host~'^smartcampus-backend-[a-z0-9]{9}-yerassyl-clous-projects[.]vercel[.]app$'),
 team text NOT NULL CHECK(team~'^team_[A-Za-z0-9]{8,64}$'), project text NOT NULL CHECK(project~'^prj_[A-Za-z0-9]{8,64}$'),
 repo text NOT NULL CHECK(repo~'^[1-9][0-9]{0,29}$'), git_sha text NOT NULL CHECK(git_sha~'^[a-f0-9]{40}$'),
 fault text NOT NULL CHECK(fault IN ('invalid_known','rate_limit','timeout_uncertain','ambiguous_commit')),
 reviewed_at timestamptz NOT NULL CHECK(isfinite(reviewed_at)), expires_at timestamptz NOT NULL CHECK(isfinite(expires_at) AND expires_at>reviewed_at AND expires_at<=reviewed_at+interval '30 min'),
 fixture_evidence_sha text NOT NULL CHECK(fixture_evidence_sha~'^[a-f0-9]{64}$' AND fixture_evidence_sha<>repeat('0',64)),
 synthetic_only boolean NOT NULL CHECK(synthetic_only),
 revoked_at timestamptz CHECK(revoked_at IS NULL OR (isfinite(revoked_at) AND revoked_at>=reviewed_at)),
 CHECK(manifest_sha=encode(sha256(convert_to(manifest,'UTF8')),'hex')
  AND manifest::jsonb=jsonb_build_object('schema','groq-professional-local-recovery-preview-v1',
    'tenant','tuzspnktaesibhpecrzo','branch','integration/smartcampus-groq-professional-r3',
    'actor',actor::text,'course',course::text,'thread',thread::text,'document',document::text,'chunk',chunk::text,
    'operation',operation::text,'deployment',deployment,'host',host,'team',team,'project',project,'repo',repo,'git_sha',git_sha,
    'fault',fault,'issued_at',extract(epoch from reviewed_at)::bigint,'expires_at',extract(epoch from expires_at)::bigint,
    'notice_sha256','6ba67b77619127fab9cdbac7c9ee193eead88f5534d403a796bb819225607bfd','synthetic_only',true))
);
CREATE TABLE smartcampus_private.groq_r3_preview_recovery_receipt (
 operation uuid PRIMARY KEY REFERENCES smartcampus_private.groq_r3_preview_recovery_lease(operation) ON DELETE CASCADE,
 manifest_sha text NOT NULL REFERENCES smartcampus_private.groq_r3_preview_recovery_lease(manifest_sha) ON DELETE CASCADE,
 claimed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 CHECK(isfinite(claimed_at))
);
ALTER TABLE smartcampus_private.groq_r3_preview_recovery_lease ENABLE ROW LEVEL SECURITY;
ALTER TABLE smartcampus_private.groq_r3_preview_recovery_receipt ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON smartcampus_private.groq_r3_preview_recovery_lease,smartcampus_private.groq_r3_preview_recovery_receipt
 FROM PUBLIC,anon,authenticated,service_role,smartcampus_workspace_api;

CREATE FUNCTION smartcampus_private.groq_r3_preview_recovery_immutable() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path='' AS $$
BEGIN
 IF TG_OP='DELETE' AND pg_trigger_depth()>1 THEN RETURN OLD; END IF;
 IF TG_TABLE_NAME='groq_r3_preview_recovery_lease' AND TG_OP='UPDATE'
    AND OLD.revoked_at IS NULL AND NEW.revoked_at IS NOT NULL
    AND (to_jsonb(OLD)-'revoked_at')=(to_jsonb(NEW)-'revoked_at') THEN RETURN NEW; END IF;
 RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='groq_r3_preview_recovery_immutable';
END $$;
CREATE TRIGGER groq_r3_preview_lease_no_edit BEFORE UPDATE OR DELETE ON smartcampus_private.groq_r3_preview_recovery_lease
 FOR EACH ROW EXECUTE FUNCTION smartcampus_private.groq_r3_preview_recovery_immutable();
CREATE TRIGGER groq_r3_preview_receipt_no_edit BEFORE UPDATE OR DELETE ON smartcampus_private.groq_r3_preview_recovery_receipt
 FOR EACH ROW EXECUTE FUNCTION smartcampus_private.groq_r3_preview_recovery_immutable();
CREATE TRIGGER groq_r3_preview_lease_no_truncate BEFORE TRUNCATE ON smartcampus_private.groq_r3_preview_recovery_lease
 FOR EACH STATEMENT EXECUTE FUNCTION smartcampus_private.groq_r3_preview_recovery_immutable();
CREATE TRIGGER groq_r3_preview_receipt_no_truncate BEFORE TRUNCATE ON smartcampus_private.groq_r3_preview_recovery_receipt
 FOR EACH STATEMENT EXECUTE FUNCTION smartcampus_private.groq_r3_preview_recovery_immutable();
REVOKE ALL ON FUNCTION smartcampus_private.groq_r3_preview_recovery_immutable()
 FROM PUBLIC,anon,authenticated,service_role,smartcampus_workspace_api;

CREATE FUNCTION smartcampus_private.groq_r3_preview_recovery_scope(
 p_manifest text,p_deployment text,p_host text,p_operation text,p_claim boolean
) RETURNS TABLE(document_id text,chunk_id text,page_or_section text,quote text,fault text,delivery_state text,claimed boolean,new_claim boolean)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $$
DECLARE selected record; inserted boolean:=false; used boolean;
BEGIN
 IF current_setting('role',true) IS DISTINCT FROM 'smartcampus_workspace_api'
    OR current_setting('transaction_isolation',true) IS DISTINCT FROM 'read committed'
    OR auth.uid() IS NULL OR (auth.jwt()->>'iss') IS DISTINCT FROM 'https://tuzspnktaesibhpecrzo.supabase.co/auth/v1'
    OR smartcampus_private.workspace_access_status() IS DISTINCT FROM 'active'
    OR public.current_user_has_active_consent() IS NOT TRUE OR p_claim IS NULL
    OR to_regclass('smartcampus_private.preview_route_receipts') IS NULL
    OR to_regclass('smartcampus_private.production_admission') IS NOT NULL
    OR NOT EXISTS(SELECT FROM smartcampus_personal.activation WHERE singleton AND phase='dormant' AND NOT allow_groq)
 THEN RETURN; END IF;
 SELECT l.operation,l.manifest_sha,d.id AS doc,x.id AS source_chunk,x.locator,x.excerpt,l.fault INTO selected
 FROM smartcampus_private.groq_r3_preview_recovery_lease l
 JOIN public.auth_profiles p ON p.owner_key=l.actor AND p.account_class='registered' AND p.account_status='active' AND NOT p.is_admin
 JOIN smartcampus_private.assistant_allowlist al ON al.owner_key=l.actor AND al.synthetic AND al.expires_at>clock_timestamp()
 JOIN public.threads t ON (t.owner_key,t.id,t.course_id)=(l.actor,l.thread,l.course) AND t.deleted_at IS NULL
 JOIN public.courses c ON (c.owner_key,c.id)=(t.owner_key,t.course_id) AND c.deleted_at IS NULL
 JOIN public.documents d ON (d.owner_key,d.course_id,d.id)=(c.owner_key,c.id,l.document)
 JOIN public.document_chunks x ON (x.owner_key,x.document_id,x.id)=(d.owner_key,d.id,l.chunk)
 JOIN smartcampus_private.document_text_manifests m ON (m.owner_key,m.document_id)=(d.owner_key,d.id)
 WHERE l.actor=auth.uid() AND l.manifest_sha=p_manifest AND l.deployment=p_deployment AND l.host=p_host
   AND l.operation::text=p_operation AND l.synthetic_only AND l.revoked_at IS NULL
   AND l.reviewed_at<=clock_timestamp() AND l.expires_at>clock_timestamp()
   AND d.deleted_at IS NULL AND d.ingestion_status='ready' AND d.is_syllabus IS FALSE
   AND d.source_format='docx' AND d.source_bytes=1265
   AND d.source_sha256='d23eedc442639e07af3a7cb0c7d481cb3ed976208b5128b9de6ac624af78f8c5'
   AND m.chunk_count=1 AND m.text_sha256='f1f5a300f765a3d62a9dde37dfd6e6c97139a305f1a01822267e51e926b97248'
   AND x.deleted_at IS NULL AND x.chunk_index=0 AND x.locator='paragraph:1'
   AND encode(sha256(convert_to(x.excerpt,'UTF8')),'hex')=m.text_sha256
   AND NOT EXISTS(SELECT FROM public.document_chunks other
       WHERE (other.owner_key,other.document_id)=(d.owner_key,d.id) AND other.id<>x.id AND other.deleted_at IS NULL)
 FOR SHARE OF l,p,al,t,c,d,x,m;
 IF NOT FOUND THEN RETURN; END IF;
 IF p_claim THEN
    INSERT INTO smartcampus_private.groq_r3_preview_recovery_receipt(operation,manifest_sha)
      VALUES(selected.operation,selected.manifest_sha) ON CONFLICT DO NOTHING;
    inserted:=FOUND;
 END IF;
 used:=EXISTS(SELECT FROM smartcampus_private.groq_r3_preview_recovery_receipt r
       WHERE r.operation=selected.operation AND r.manifest_sha=selected.manifest_sha);
 RETURN QUERY SELECT selected.doc::text,selected.source_chunk::text,selected.locator::text,selected.excerpt::text,
       selected.fault::text,(CASE WHEN selected.fault='invalid_known' THEN 'settled' ELSE 'uncertain' END)::text,
       used,inserted;
END $$;
REVOKE ALL ON FUNCTION smartcampus_private.groq_r3_preview_recovery_scope(text,text,text,text,boolean)
 FROM PUBLIC,anon,authenticated,service_role,smartcampus_workspace_api;
GRANT EXECUTE ON FUNCTION smartcampus_private.groq_r3_preview_recovery_scope(text,text,text,text,boolean)
 TO smartcampus_workspace_api;
COMMIT;
