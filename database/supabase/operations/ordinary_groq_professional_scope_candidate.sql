-- Inert future entitlement for a newly reviewed Groq recipient; no route hooks,
-- data population, permission to send, scope/capsule or consent is installed.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='12s';
DO $target$
BEGIN
 IF current_setting('smartcampus.groq_professional_install_ref',true) IS DISTINCT FROM 'xfixvobhhzdvxajjwjlj'
    OR to_regclass('smartcampus_private.production_admission') IS NULL
    OR to_regclass('smartcampus_private.preview_route_receipts') IS NOT NULL
    OR NOT EXISTS(SELECT FROM smartcampus_private.production_admission WHERE singleton
       AND issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
    OR to_regrole('smartcampus_workspace_api') IS NULL
    OR to_regprocedure('smartcampus_private.workspace_access_status()') IS NULL
 THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='groq_professional_exact_production_required'; END IF;
END
$target$;

-- Owner/institution verifies first-party evidence outside student self-report.
-- No birthday, email, ID document, roster data, or evidence payload is stored here.
CREATE TABLE smartcampus_private.groq_professional_adult_entitlement (
 actor uuid NOT NULL REFERENCES public.auth_profiles(owner_key) ON DELETE CASCADE,
 epoch uuid NOT NULL DEFAULT gen_random_uuid(),
 verification_source text NOT NULL CHECK(verification_source IN ('verified_institution_adult','verified_owner_adult_qa')),
 use_class text NOT NULL CHECK(use_class IN ('institutional_education','professional_qa')),
 adult_verified boolean NOT NULL CHECK(adult_verified),
 nonconsumer_relationship_verified boolean NOT NULL CHECK(nonconsumer_relationship_verified),
 evidence_sha text NOT NULL CHECK(evidence_sha~'^[a-f0-9]{64}$' AND evidence_sha<>repeat('0',64)),
 reviewed_at timestamptz NOT NULL CHECK(isfinite(reviewed_at)),
 expires_at timestamptz NOT NULL CHECK(isfinite(expires_at) AND expires_at>reviewed_at
                                    AND expires_at<=reviewed_at+interval '30 days'),
 revoked_at timestamptz CHECK(isfinite(revoked_at) AND revoked_at>=reviewed_at),
 PRIMARY KEY(actor,epoch),
 CHECK((verification_source='verified_institution_adult')=(use_class='institutional_education'))
);
CREATE UNIQUE INDEX groq_professional_single_epoch ON smartcampus_private.groq_professional_adult_entitlement(actor)
 WHERE revoked_at IS NULL;
ALTER TABLE smartcampus_private.groq_professional_adult_entitlement ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON smartcampus_private.groq_professional_adult_entitlement
 FROM PUBLIC,anon,authenticated,service_role,smartcampus_workspace_api;

CREATE FUNCTION smartcampus_private.groq_professional_entitlement_immutable() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path='' AS $guard$
BEGIN
 -- Preserve normal actor erasure. Never reuse a deleted actor/epoch.
 IF TG_OP='DELETE' AND pg_trigger_depth()>1 AND NOT EXISTS(
    SELECT FROM public.auth_profiles p WHERE p.owner_key=OLD.actor) THEN RETURN OLD; END IF;
 IF TG_OP='UPDATE' AND OLD.revoked_at IS NULL AND NEW.revoked_at IS NOT NULL
    AND (to_jsonb(OLD)-'revoked_at')=(to_jsonb(NEW)-'revoked_at') THEN RETURN NEW; END IF;
 RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='groq_professional_entitlement_immutable';
END
$guard$;
CREATE TRIGGER groq_professional_entitlement_immutable BEFORE UPDATE OR DELETE ON smartcampus_private.groq_professional_adult_entitlement
 FOR EACH ROW EXECUTE FUNCTION smartcampus_private.groq_professional_entitlement_immutable();
CREATE TRIGGER groq_professional_entitlement_no_truncate BEFORE TRUNCATE ON smartcampus_private.groq_professional_adult_entitlement
 FOR EACH STATEMENT EXECUTE FUNCTION smartcampus_private.groq_professional_entitlement_immutable();
ALTER TABLE smartcampus_private.groq_professional_adult_entitlement ENABLE ALWAYS TRIGGER groq_professional_entitlement_immutable;
ALTER TABLE smartcampus_private.groq_professional_adult_entitlement ENABLE ALWAYS TRIGGER groq_professional_entitlement_no_truncate;
REVOKE ALL ON FUNCTION smartcampus_private.groq_professional_entitlement_immutable() FROM PUBLIC,anon,authenticated,service_role,smartcampus_workspace_api;

-- An opaque local fact, never an admission or credential. Intended future
-- callers must also verify exact signed current legal-account policy,
-- freshly accepted named notice, approved data class, canonical reservation
-- and provider writer. Bind this exact epoch to the physical receipt and
-- recheck it under lock at mark, actual TLS write and publication; a later
-- grant must not authorize an older receipt. No existing route calls this.
CREATE FUNCTION smartcampus_private.ordinary_groq_professional_adult_epoch(p_use_class text)
RETURNS uuid LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $scope$
DECLARE who uuid:=auth.uid(); selected uuid;
BEGIN
 IF current_setting('role',true) IS DISTINCT FROM 'smartcampus_workspace_api'
    OR current_setting('transaction_isolation',true) IS DISTINCT FROM 'read committed'
    OR who IS NULL OR p_use_class IS NULL OR p_use_class NOT IN ('institutional_education','professional_qa')
    OR to_regclass('smartcampus_private.preview_route_receipts') IS NOT NULL
    OR NOT EXISTS(SELECT FROM smartcampus_private.production_admission WHERE singleton
          AND issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
    OR (auth.jwt()->>'iss') IS DISTINCT FROM 'https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1'
    OR smartcampus_private.workspace_access_status() IS DISTINCT FROM 'active'
    OR public.current_user_has_active_consent() IS NOT TRUE
 THEN RETURN NULL; END IF;
 SELECT e.epoch INTO selected
 FROM smartcampus_private.groq_professional_adult_entitlement e
 JOIN public.auth_profiles p ON p.owner_key=e.actor
 WHERE e.actor=who AND e.use_class=p_use_class AND p.account_status='active'
   AND p.account_class='registered' AND NOT p.is_admin
   AND e.adult_verified AND e.nonconsumer_relationship_verified AND e.revoked_at IS NULL
   AND e.reviewed_at<=clock_timestamp() AND e.expires_at>clock_timestamp()
 FOR SHARE OF e,p;
 RETURN selected;
END
$scope$;
REVOKE ALL ON FUNCTION smartcampus_private.ordinary_groq_professional_adult_epoch(text) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION smartcampus_private.ordinary_groq_professional_adult_epoch(text) TO smartcampus_workspace_api;
COMMIT;
