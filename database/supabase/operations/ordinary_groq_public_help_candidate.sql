-- Dormant code-only public-help scope. Apply only with independent review.
-- No content, approvals, user links, spend or authorization are seeded.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='15s';

-- Reviewed owner-forward installation; this is not a general migration.
DO $preflight$
DECLARE target text:=current_setting('smartcampus.groq_public_help_install_target',true);
        item record; owns_exact_proc boolean;
BEGIN
 IF target='xfixvobhhzdvxajjwjlj' THEN
   IF to_regclass('smartcampus_private.production_admission') IS NULL
      OR to_regclass('smartcampus_private.preview_route_receipts') IS NOT NULL
   THEN RAISE EXCEPTION USING errcode='42501',message='groq_catalog_exact_install_target_required'; END IF;
   IF NOT EXISTS(SELECT FROM smartcampus_private.production_admission
       WHERE singleton AND issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
   THEN RAISE EXCEPTION USING errcode='42501',message='groq_catalog_exact_install_target_required'; END IF;
 ELSIF target='tuzspnktaesibhpecrzo' THEN
   IF to_regclass('smartcampus_private.preview_route_receipts') IS NULL
      OR to_regclass('smartcampus_private.production_admission') IS NOT NULL
   THEN RAISE EXCEPTION USING errcode='42501',message='groq_catalog_exact_install_target_required'; END IF;
 ELSIF target='dedicated-socketless-pg16' THEN
   IF current_setting('server_version_num')::int NOT BETWEEN 160000 AND 169999
      OR current_setting('listen_addresses') IS DISTINCT FROM ''
      OR current_setting('data_directory') !~ '^(/private)?/tmp/sc-groq-[A-Za-z0-9.\-]+(/[A-Za-z0-9.\-]+)*/data$'
      OR pg_catalog.inet_server_addr() IS NOT NULL
      OR to_regclass('smartcampus_private.preview_route_receipts') IS NOT NULL
      OR to_regclass('smartcampus_private.production_admission') IS NOT NULL
   THEN RAISE EXCEPTION USING errcode='42501',message='groq_catalog_exact_install_target_required'; END IF;
 ELSE RAISE EXCEPTION USING errcode='42501',message='groq_catalog_exact_install_target_required'; END IF;
 FOR item IN SELECT * FROM (VALUES
 ('smartcampus_private.ordinary_groq_payload_eligible(uuid,uuid,text,text,text)',
  '564a5d936e9983894d55dde479ef65121372619fc405cd9aa099df1ef9b20879'),
 ('smartcampus_private.ordinary_groq_consent_available()',
  '8d2418593500be3d282050169d582c26e43a6a4e330d3fbbcdfda26e1bc90f6d')
 ) AS checked(signature,body_sha) LOOP
   SELECT p.prosecdef AND p.provolatile='v' AND p.prorettype='boolean'::regtype
     AND p.proconfig=ARRAY['search_path=""'] AND p.proowner=(SELECT oid FROM pg_catalog.pg_roles WHERE rolname=current_user)
     AND encode(sha256(convert_to(p.prosrc,'UTF8')),'hex')=item.body_sha
     AND NOT has_function_privilege('anon',p.oid,'EXECUTE')
     AND NOT has_function_privilege('authenticated',p.oid,'EXECUTE')
     AND NOT has_function_privilege('service_role',p.oid,'EXECUTE')
     AND has_function_privilege('smartcampus_workspace_api',p.oid,'EXECUTE')
   INTO owns_exact_proc FROM pg_catalog.pg_proc p WHERE p.oid=to_regprocedure(item.signature);
   IF owns_exact_proc IS NOT TRUE
   THEN RAISE EXCEPTION USING errcode='42501',message='groq_catalog_native_preimage_mismatch'; END IF;
 END LOOP;
END
$preflight$;


CREATE TABLE smartcampus_private.ordinary_groq_public_help_catalog (
  manifest_sha256 text PRIMARY KEY,
  manifest text NOT NULL,
  reviewed_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL,
  revoked_at timestamptz,
  CHECK (isfinite(reviewed_at) AND isfinite(expires_at)
    AND expires_at > reviewed_at AND expires_at <= reviewed_at+interval '30 days'),
  CHECK (revoked_at IS NULL OR (isfinite(revoked_at) AND revoked_at>=reviewed_at)),
  CHECK (octet_length(manifest) BETWEEN 250 AND 2048
    AND manifest_sha256=encode(sha256(convert_to(manifest,'UTF8')),'hex')
    AND manifest IS JSON OBJECT WITH UNIQUE KEYS
    AND manifest::jsonb = jsonb_build_object(
       'schema','smartcampus-groq-public-help-edition-v1',
       'edition','smartcampus-public-groq-help-v1',
       'original_sha256','d23eedc442639e07af3a7cb0c7d481cb3ed976208b5128b9de6ac624af78f8c5',
       'extracted_sha256','f1f5a300f765a3d62a9dde37dfd6e6c97139a305f1a01822267e51e926b97248',
       'quote_sha256','f1f5a300f765a3d62a9dde37dfd6e6c97139a305f1a01822267e51e926b97248',
       'question_sha256','908a5a83ac714001212f96151d2691f147f50f18b1f3de313001e49d401e7d69',
       'original_bytes',1265,'chunk_count',1,'locator','paragraph:1','locale','en',
       'public_and_nonpersonal',true,'public_processing_right',true,
       'reviewed_at',extract(epoch from reviewed_at)::bigint,'expires_at',extract(epoch from expires_at)::bigint,
       'rights_evidence_sha256',manifest::jsonb->>'rights_evidence_sha256')
    AND coalesce(manifest::jsonb->>'rights_evidence_sha256' ~ '^[a-f0-9]{64}$'
       AND manifest::jsonb->>'rights_evidence_sha256' <> repeat('0',64),false))
);
ALTER TABLE smartcampus_private.ordinary_groq_public_help_catalog ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON smartcampus_private.ordinary_groq_public_help_catalog
  FROM PUBLIC,anon,authenticated,service_role,smartcampus_workspace_api;
ALTER TABLE smartcampus_private.ordinary_groq_payload_permits ADD COLUMN public_catalog_sha256 text
  REFERENCES smartcampus_private.ordinary_groq_public_help_catalog(manifest_sha256);
CREATE INDEX ordinary_groq_public_help_permit_catalog
  ON smartcampus_private.ordinary_groq_payload_permits(public_catalog_sha256)
  WHERE public_catalog_sha256 IS NOT NULL;

CREATE FUNCTION smartcampus_private.ordinary_groq_public_catalog_revoke_only() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path='' AS $$
BEGIN
  IF TG_OP<>'UPDATE' OR OLD.revoked_at IS NOT NULL OR NEW.revoked_at IS NULL
    OR (NEW.manifest_sha256,NEW.manifest,NEW.reviewed_at,NEW.expires_at)
       IS DISTINCT FROM (OLD.manifest_sha256,OLD.manifest,OLD.reviewed_at,OLD.expires_at)
  THEN RAISE EXCEPTION USING errcode='42501',message='public_help_catalog_is_immutable'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER ordinary_groq_public_help_catalog_immutable
  BEFORE UPDATE OR DELETE ON smartcampus_private.ordinary_groq_public_help_catalog
  FOR EACH ROW EXECUTE FUNCTION smartcampus_private.ordinary_groq_public_catalog_revoke_only();
CREATE TRIGGER ordinary_groq_public_help_catalog_no_truncate
  BEFORE TRUNCATE ON smartcampus_private.ordinary_groq_public_help_catalog
  FOR EACH STATEMENT EXECUTE FUNCTION smartcampus_private.ordinary_groq_public_catalog_revoke_only();

-- Distinct capability witness. Older manual-permit native schemas have no
-- implementation and cannot be selected with a catalog-only signed scope.
CREATE FUNCTION smartcampus_private.ordinary_groq_public_help_grant(p_catalog text) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $$
BEGIN
 IF current_setting('role',true) IS DISTINCT FROM 'smartcampus_workspace_api'
    OR current_setting('transaction_isolation',true) IS DISTINCT FROM 'read committed'
    OR auth.uid() IS NULL OR smartcampus_private.workspace_access_status() IS DISTINCT FROM 'active'
    OR public.current_user_has_active_consent() IS NOT TRUE OR p_catalog IS NULL
    OR p_catalog IS DISTINCT FROM current_setting('smartcampus.groq_public_catalog_sha256',true)
    OR current_setting('smartcampus.groq_proof_class',true) IS DISTINCT FROM 'approved_public_nonpersonal'
 THEN RETURN false; END IF;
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
   AND a.manifest::jsonb->>'schema'='groq-ordinary-short-public-help-v1'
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
 RETURN FOUND;
END $$;

-- No attachment or egress based on a title, a quote substring, or a user-set
-- public flag. Real upload already completed normal byte/digest/ingest checks.
CREATE FUNCTION smartcampus_private.ordinary_groq_public_help_source(
 p_actor uuid,p_document uuid,p_chunk uuid,p_course uuid,p_catalog text
) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path='' AS $$
BEGIN
 IF p_catalog IS NULL OR p_catalog IS DISTINCT FROM nullif(current_setting('smartcampus.groq_public_catalog_sha256',true),'')
 THEN RETURN false; END IF;
 PERFORM 1 FROM smartcampus_private.ordinary_groq_public_help_catalog e
 JOIN public.documents d ON d.owner_key=p_actor AND d.id=p_document AND d.course_id=p_course
 JOIN public.courses c ON (c.owner_key,c.id)=(d.owner_key,d.course_id)
 JOIN public.document_chunks x ON (x.owner_key,x.document_id,x.id)=(d.owner_key,d.id,p_chunk)
 JOIN smartcampus_private.document_text_manifests m ON (m.owner_key,m.document_id)=(d.owner_key,d.id)
 WHERE e.manifest_sha256=p_catalog AND e.revoked_at IS NULL
   AND e.reviewed_at<=clock_timestamp() AND e.expires_at>clock_timestamp()
   AND c.deleted_at IS NULL AND d.deleted_at IS NULL AND d.ingestion_status='ready'
   AND d.is_syllabus IS FALSE AND d.source_format='docx' AND d.source_bytes=1265
   AND d.source_sha256=e.manifest::jsonb->>'original_sha256'
   AND m.chunk_count=1 AND m.text_sha256=e.manifest::jsonb->>'extracted_sha256'
   AND x.deleted_at IS NULL AND x.chunk_index=0 AND x.locator='paragraph:1'
   AND encode(sha256(convert_to(x.excerpt,'UTF8')),'hex')=e.manifest::jsonb->>'quote_sha256'
   AND NOT EXISTS(SELECT FROM public.document_chunks other
        WHERE (other.owner_key,other.document_id)=(d.owner_key,d.id) AND other.id<>x.id AND other.deleted_at IS NULL)
 FOR SHARE OF e,c,d,x,m;
 RETURN FOUND;
END $$;

CREATE FUNCTION smartcampus_private.ordinary_groq_attach_public_help(p_course uuid) RETURNS text
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $$
DECLARE who uuid:=auth.uid(); active_catalog text:=nullif(current_setting('smartcampus.groq_public_catalog_sha256',true),'');
        bind record; source record; ts timestamptz;
BEGIN
 IF current_setting('role',true) IS DISTINCT FROM 'smartcampus_workspace_api'
     OR current_setting('transaction_isolation',true) IS DISTINCT FROM 'read committed'
     OR who IS NULL OR active_catalog IS NULL OR p_course IS NULL
     OR smartcampus_private.workspace_access_status() IS DISTINCT FROM 'active'
     OR public.current_user_has_active_consent() IS NOT TRUE
     OR NOT EXISTS(SELECT FROM public.auth_profiles p WHERE p.owner_key=who AND p.account_class='registered'
        AND p.account_status='active' AND NOT p.is_admin FOR SHARE)
 THEN RETURN 'unavailable'; END IF;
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
   AND a.manifest::jsonb->>'schema'='groq-ordinary-short-public-help-v1'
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
       public_catalog_sha256)
 VALUES(who,source.document_id,source.chunk_id,'en',bind.manifest::jsonb->>'question_sha256',
        bind.manifest::jsonb->>'quote_sha256',bind.manifest::jsonb->>'quote_sha256',
        current_setting('smartcampus.groq_deployment_id',true),current_setting('smartcampus.groq_git_sha',true),
        current_setting('smartcampus.groq_production_ref',true),'approved_public_nonpersonal',active_catalog,
        ts,bind.expires_at,active_catalog)
 ON CONFLICT DO NOTHING;
 IF FOUND THEN RETURN 'linked'; END IF;
 -- Never overwrite, renew or reinterpret an existing manual grant.
 IF EXISTS(SELECT FROM smartcampus_private.ordinary_groq_payload_permits e
    WHERE (e.actor,e.document_id,e.chunk_id,e.deployment_id,e.public_catalog_sha256)=
        (who,source.document_id,source.chunk_id,current_setting('smartcampus.groq_deployment_id',true),active_catalog)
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
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
    and current_setting('transaction_isolation',true)='read committed'
    and v_actor is not null and public.current_user_has_active_consent()
    and p_document is not null and p_chunk is not null and p_locale in ('en','ru','kk')
    and p_question_sha256 ~ '^[a-f0-9]{64}$' and p_quote_sha256 ~ '^[a-f0-9]{64}$',false)
    then return false; end if;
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
      and (e.public_catalog_sha256 IS NULL OR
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
 if nullif(current_setting('smartcampus.groq_public_catalog_sha256',true),'') IS NOT NULL
   AND NOT smartcampus_private.ordinary_groq_public_help_grant(
     current_setting('smartcampus.groq_public_catalog_sha256',true)) then return false; end if;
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


REVOKE ALL ON FUNCTION smartcampus_private.ordinary_groq_public_catalog_revoke_only(),
 smartcampus_private.ordinary_groq_public_help_source(uuid,uuid,uuid,uuid,text),
 smartcampus_private.ordinary_groq_attach_public_help(uuid),
 smartcampus_private.ordinary_groq_public_help_grant(text)
 FROM PUBLIC,anon,authenticated,service_role,smartcampus_workspace_api;
GRANT EXECUTE ON FUNCTION smartcampus_private.ordinary_groq_attach_public_help(uuid),
 smartcampus_private.ordinary_groq_public_help_grant(text) TO smartcampus_workspace_api;
COMMIT;
