-- Operator-reviewed Phase 2 protected Preview only. Not a production or trial schema.
-- Installation creates no account row, actor grant, key, capsule or active canary.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='15s';
DO $install$
BEGIN
 IF current_setting('smartcampus.phase2_preview_install_ref',true) IS DISTINCT FROM 'tuzspnktaesibhpecrzo'
    OR to_regclass('smartcampus_private.preview_route_receipts') IS NULL
    OR to_regclass('smartcampus_private.production_admission') IS NOT NULL
    OR to_regprocedure('smartcampus_personal.mark(uuid,text,uuid,integer,uuid,text,text,boolean)') IS NULL
    OR to_regclass('smartcampus_personal.activation') IS NULL
    OR to_regclass('smartcampus_private.ordinary_groq_policy') IS NULL
    OR to_regclass('smartcampus_private.groq_preview_one_shot') IS NULL
    OR NOT EXISTS(SELECT FROM pg_catalog.pg_trigger t
         WHERE t.tgrelid=to_regclass('public.ai_usage_ledger') AND t.tgname='groq_preview_exclusive_mark'
           AND t.tgfoid=to_regprocedure('smartcampus_private.groq_preview_require_one_shot()')
           AND t.tgenabled IN('O','A') AND t.tgdeferrable AND t.tginitdeferred)
 THEN RAISE EXCEPTION 'exact_phase2_preview_required'; END IF;
 IF NOT EXISTS(SELECT FROM smartcampus_personal.activation a WHERE a.singleton AND a.phase='dormant' FOR SHARE)
    OR NOT EXISTS(SELECT FROM smartcampus_private.ordinary_groq_policy g
        WHERE g.singleton AND g.enforced AND NOT g.free_no_paid_verified AND g.valid_until IS NULL FOR SHARE)
 THEN RAISE EXCEPTION 'phase2_preview_canonical_and_groq_writer_must_be_dormant'; END IF;
END
$install$;

CREATE TABLE smartcampus_private.phase2_preview_axforge_account (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
 account_tag text UNIQUE NOT NULL CHECK(account_tag~'^[a-f0-9]{64}$'),
 first_period_start timestamptz CHECK(isfinite(first_period_start)),
 funding_mode text NOT NULL DEFAULT 'exact_utc_30d' CHECK(funding_mode IN('exact_utc_30d','single_use_no_rollover')),
 CHECK((funding_mode='exact_utc_30d')=(first_period_start IS NOT NULL)),
 paused boolean NOT NULL DEFAULT true,
 revision bigint NOT NULL DEFAULT 0
);
-- Exactly one independently approved registered QA actor for this test DB.
-- It confers no workspace/admin permissions and is initially empty.
CREATE TABLE smartcampus_private.phase2_preview_axforge_qa_acl (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
 owner_key uuid NOT NULL,
 deployment text NOT NULL CHECK(deployment~'^dpl_[A-Za-z0-9]{8,64}$'),
 build_sha text NOT NULL CHECK(build_sha~'^[a-f0-9]{40}$'),
 tenant text NOT NULL CHECK(tenant='tuzspnktaesibhpecrzo'),
 document_id uuid NOT NULL,
 source_original_sha text NOT NULL CHECK(source_original_sha~'^[a-f0-9]{64}$'),
 source_text_sha text NOT NULL CHECK(source_text_sha~'^[a-f0-9]{64}$'),
 valid_until timestamptz NOT NULL CHECK(isfinite(valid_until)),
 disabled boolean NOT NULL DEFAULT true,
 FOREIGN KEY(owner_key,document_id) REFERENCES public.documents(owner_key,id) ON DELETE CASCADE
);
CREATE FUNCTION smartcampus_private.phase2_axforge_qa_acl_scope() RETURNS trigger
LANGUAGE plpgsql SET search_path='' AS $$
BEGIN
 IF (new.singleton,new.owner_key,new.deployment,new.build_sha,new.tenant,new.document_id,new.source_original_sha,new.source_text_sha,new.valid_until)
   IS DISTINCT FROM
    (old.singleton,old.owner_key,old.deployment,old.build_sha,old.tenant,old.document_id,old.source_original_sha,old.source_text_sha,old.valid_until)
   OR new.disabled IS NOT TRUE
 THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='phase2_axforge_qa_scope_immutable'; END IF;
 RETURN NEW;
END
$$;
CREATE TRIGGER phase2_axforge_qa_acl_revocation_only BEFORE UPDATE ON smartcampus_private.phase2_preview_axforge_qa_acl
 FOR EACH ROW EXECUTE FUNCTION smartcampus_private.phase2_axforge_qa_acl_scope();

CREATE TABLE smartcampus_private.phase2_preview_axforge_policy (
 approval text PRIMARY KEY CHECK(approval~'^[a-f0-9]{64}$'),
 manifest text NOT NULL CHECK(length(manifest) BETWEEN 300 AND 6000
    AND approval=encode(sha256(convert_to(manifest,'UTF8')),'hex')),
 capsule text NOT NULL CHECK(octet_length(capsule) BETWEEN 64 AND 12000 AND capsule~'^[A-Za-z0-9_-]+[.][A-Za-z0-9_-]+[.][A-Za-z0-9_-]+$'),
 deployment text NOT NULL CHECK(deployment~'^dpl_[A-Za-z0-9]{8,64}$'),
 build_sha text NOT NULL CHECK(build_sha~'^[a-f0-9]{40}$'),
 tenant text NOT NULL CHECK(tenant='tuzspnktaesibhpecrzo'),
 owner_key uuid NOT NULL,
 document_id uuid NOT NULL,
 sequence bigint NOT NULL CHECK(sequence>0),
 period_start timestamptz CHECK(isfinite(period_start)),
 period_end timestamptz CHECK(isfinite(period_end)),
 funding_mode text NOT NULL DEFAULT 'exact_utc_30d' CHECK(funding_mode IN('exact_utc_30d','single_use_no_rollover')),
 wire_model text NOT NULL DEFAULT 'qwen3.8-27b-nvfp4' CHECK(wire_model IN('qwen3.8-27b','qwen3.8-27b-nvfp4')),
 cycle_reset_date_only date CHECK(isfinite(cycle_reset_date_only)),
 nonrenewing_cutoff timestamptz CHECK(isfinite(nonrenewing_cutoff)),
 reviewed_at timestamptz NOT NULL CHECK(isfinite(reviewed_at)),
 expires_at timestamptz NOT NULL CHECK(isfinite(expires_at) AND expires_at>reviewed_at AND expires_at<=reviewed_at+interval '15 minutes'),
 revoked boolean NOT NULL DEFAULT true,
 CHECK(
    (funding_mode='exact_utc_30d' AND period_start IS NOT NULL AND period_end IS NOT NULL
     AND period_end=period_start+interval '720 hours' AND reviewed_at>=period_start AND expires_at<period_end-interval '30 seconds'
     AND cycle_reset_date_only IS NULL AND nonrenewing_cutoff IS NULL)
    OR (funding_mode='single_use_no_rollover' AND period_start IS NULL AND period_end IS NULL
      AND cycle_reset_date_only IS NOT NULL AND nonrenewing_cutoff IS NOT NULL AND expires_at<nonrenewing_cutoff
      AND nonrenewing_cutoff<=((cycle_reset_date_only-1)::timestamp AT TIME ZONE 'UTC'))
 ),
 CHECK(revoked OR coalesce((jsonb_typeof(manifest::jsonb)='object' AND manifest::jsonb @> jsonb_build_object(
  'schema','phase2-preview-axforge-canary-v1','tenant',tenant,'deployment',deployment,'sha',build_sha,
  'actor',owner_key::text,'document',document_id::text,'sequence',sequence,'wire_model',wire_model,
  'billing_model','qwen3.8-27b-nvfp4','region','eu-se-1','operator','AxForge',
  'period_start',extract(epoch FROM period_start)::bigint,'period_end',extract(epoch FROM period_end)::bigint,
  'reviewed_at',extract(epoch FROM reviewed_at)::bigint,'expires_at',extract(epoch FROM expires_at)::bigint,
  'synthetic_only',true,'protected_preview_verified',true,'one_writer_verified',true,'ram_disclosed',true,
  'free_grant',3000000,'safe_cap',2700000,'wallet_zero',true,'bonus_zero',true,'no_paid_plan_or_topup',true,
  'exact_authenticated_catalog',true,'exact_response_identity',true,'actor_opt_in',true)
   AND ((wire_model='qwen3.8-27b-nvfp4' AND NOT (manifest::jsonb ?| ARRAY[
      'wire_billing_map','vendor_usage_evidence_sha','official_wire_docs_sha']))
    OR (wire_model='qwen3.8-27b' AND funding_mode='single_use_no_rollover'
      AND (manifest::jsonb->>'wire_billing_map')='axforge-qwen38-openai-wire-to-serverless-billing-v1'
      AND (manifest::jsonb->>'vendor_usage_evidence_sha')~'^[a-f0-9]{64}$'
      AND (manifest::jsonb->>'official_wire_docs_sha')~'^[a-f0-9]{64}$'))
   AND ((funding_mode='exact_utc_30d' AND NOT (manifest::jsonb ?| ARRAY[
        'funding_mode','no_rollover','cycle_reset_date_only','nonrenewing_cutoff','actual_vendor_used']))
      OR (funding_mode='single_use_no_rollover' AND manifest::jsonb @> jsonb_build_object(
      'funding_mode',funding_mode,'no_rollover',true,'cycle_reset_date_only',to_char(cycle_reset_date_only,'YYYY-MM-DD'),
      'nonrenewing_cutoff',extract(epoch FROM nonrenewing_cutoff)::bigint)
      AND jsonb_typeof(manifest::jsonb->'actual_vendor_used')='number'
      AND jsonb_typeof(manifest::jsonb->'external_used_upper')='number'
      AND (manifest::jsonb->>'actual_vendor_used') ~ '^[0-9]{1,7}$'
      AND (manifest::jsonb->>'external_used_upper') ~ '^[0-9]{1,7}$'
      AND (manifest::jsonb->>'actual_vendor_used')::int <= (manifest::jsonb->>'external_used_upper')::int))
  ),false)),
 UNIQUE(deployment,sequence)
);
CREATE TABLE smartcampus_private.phase2_preview_axforge_head(
 deployment text PRIMARY KEY,
 sequence bigint NOT NULL,
 approval text NOT NULL UNIQUE REFERENCES smartcampus_private.phase2_preview_axforge_policy(approval) DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE smartcampus_private.phase2_preview_axforge_attempt (
 operation uuid PRIMARY KEY,
 owner_key uuid NOT NULL,
 receipt uuid UNIQUE NOT NULL,
 approval text NOT NULL UNIQUE REFERENCES smartcampus_private.phase2_preview_axforge_policy(approval),
 account_tag text NOT NULL REFERENCES smartcampus_private.phase2_preview_axforge_account(account_tag),
 period_start timestamptz,
 funding_mode text NOT NULL DEFAULT 'exact_utc_30d' CHECK(funding_mode IN('exact_utc_30d','single_use_no_rollover')),
 CHECK((funding_mode='exact_utc_30d')=(period_start IS NOT NULL)),
 wire_sha text NOT NULL CHECK(wire_sha~'^[a-f0-9]{64}$' AND wire_sha<>repeat('0',64)),
 provider text NOT NULL DEFAULT 'axforge' CHECK(provider='axforge'),
 model text NOT NULL DEFAULT 'qwen3.8-27b-nvfp4' CHECK(model='qwen3.8-27b-nvfp4'),
 wire_model text NOT NULL DEFAULT 'qwen3.8-27b-nvfp4' CHECK(wire_model='qwen3.8-27b-nvfp4' OR
    (wire_model='qwen3.8-27b' AND funding_mode='single_use_no_rollover')),
 marked_at timestamptz NOT NULL,
 launch_not_after timestamptz NOT NULL CHECK(launch_not_after>marked_at AND launch_not_after<=marked_at+interval '5 seconds'),
 state text NOT NULL DEFAULT 'marked' CHECK(state IN('marked','accepted','invalid','uncertain','discarded')),
 billed_input int CHECK(billed_input BETWEEN 1 AND 1200),
 billed_output int CHECK(billed_output BETWEEN 1 AND 128),
 latency_ms int CHECK(latency_ms BETWEEN 0 AND 30000),
 accounted int NOT NULL DEFAULT 1328,
 CHECK((state IN('marked','uncertain') AND billed_input IS NULL AND billed_output IS NULL AND accounted=1328)
  OR (state IN('accepted','invalid','discarded') AND billed_input IS NOT NULL AND billed_output IS NOT NULL
      AND accounted=billed_input+billed_output))
);
-- No new approval, deployment, date, key rotation or known settlement can
-- grant this account another nonrenewing physical mark.
CREATE UNIQUE INDEX phase2_axforge_no_rollover_slot ON smartcampus_private.phase2_preview_axforge_attempt(account_tag)
 WHERE funding_mode='single_use_no_rollover';
CREATE INDEX phase2_axforge_attempt_account ON smartcampus_private.phase2_preview_axforge_attempt(account_tag,period_start);
DO $acl$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['phase2_preview_axforge_qa_acl','phase2_preview_axforge_account','phase2_preview_axforge_policy','phase2_preview_axforge_head',
  'phase2_preview_axforge_attempt'] LOOP
   EXECUTE format('ALTER TABLE smartcampus_private.%I ENABLE ROW LEVEL SECURITY',t);
   EXECUTE format('REVOKE ALL ON smartcampus_private.%I FROM PUBLIC,anon,authenticated,service_role,smartcampus_workspace_api',t);
 END LOOP;
END $acl$;

CREATE FUNCTION smartcampus_private.phase2_axforge_advance() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'phase2_axforge_append_only'; END IF;
 PERFORM pg_advisory_xact_lock(11706102,1);
 INSERT INTO smartcampus_private.phase2_preview_axforge_head VALUES(new.deployment,new.sequence,new.approval)
 ON CONFLICT(deployment) DO UPDATE SET sequence=excluded.sequence,approval=excluded.approval
 WHERE phase2_preview_axforge_head.sequence<excluded.sequence;
 IF NOT FOUND THEN RAISE EXCEPTION 'phase2_axforge_epoch_rollback'; END IF;
 RETURN NEW;
END
$$;
CREATE TRIGGER phase2_axforge_policy_epoch BEFORE INSERT OR UPDATE OR DELETE ON smartcampus_private.phase2_preview_axforge_policy
 FOR EACH ROW EXECUTE FUNCTION smartcampus_private.phase2_axforge_advance();
CREATE TRIGGER phase2_axforge_policy_notruncate BEFORE TRUNCATE ON smartcampus_private.phase2_preview_axforge_policy
 FOR EACH STATEMENT EXECUTE FUNCTION smartcampus_private.phase2_axforge_advance();

CREATE FUNCTION smartcampus_private.phase2_axforge_account_immutable() RETURNS trigger
LANGUAGE plpgsql SET search_path='' AS $$
BEGIN
 IF TG_OP<>'UPDATE' OR (new.singleton,new.account_tag,new.first_period_start,new.funding_mode) IS DISTINCT FROM
    (old.singleton,old.account_tag,old.first_period_start,old.funding_mode)
 THEN RAISE EXCEPTION 'phase2_axforge_account_rebase'; END IF;
 RETURN NEW;
END
$$;
CREATE TRIGGER phase2_axforge_account_epoch BEFORE UPDATE OR DELETE ON smartcampus_private.phase2_preview_axforge_account
 FOR EACH ROW EXECUTE FUNCTION smartcampus_private.phase2_axforge_account_immutable();
CREATE TRIGGER phase2_axforge_account_notruncate BEFORE TRUNCATE ON smartcampus_private.phase2_preview_axforge_account
 FOR EACH STATEMENT EXECUTE FUNCTION smartcampus_private.phase2_axforge_account_immutable();

CREATE FUNCTION smartcampus_private.phase2_axforge_subject() RETURNS uuid
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $$
DECLARE who uuid:=auth.uid();
BEGIN
 IF current_setting('role',true) IS DISTINCT FROM 'smartcampus_workspace_api' OR who IS NULL
    OR (nullif(current_setting('request.jwt.claims',true),'')::jsonb->>'iss')
       IS DISTINCT FROM 'https://tuzspnktaesibhpecrzo.supabase.co/auth/v1'
    OR public.current_user_has_active_consent() IS NOT TRUE
    OR smartcampus_private.workspace_access_status() IS DISTINCT FROM 'active'
    OR NOT EXISTS(SELECT FROM public.auth_profiles p WHERE p.owner_key=who AND p.account_class='registered' FOR SHARE)
 THEN RETURN NULL; END IF;
 RETURN who;
END
$$;

CREATE FUNCTION smartcampus_private.phase2_axforge_actor() RETURNS uuid
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $$
DECLARE who uuid:=smartcampus_private.phase2_axforge_subject();
BEGIN
 IF who IS NULL OR NOT EXISTS(SELECT FROM smartcampus_private.phase2_preview_axforge_qa_acl a
   WHERE a.singleton AND a.owner_key=who AND NOT a.disabled AND a.valid_until>clock_timestamp() FOR SHARE)
 THEN RETURN NULL; END IF;
 RETURN who;
END
$$;

CREATE FUNCTION smartcampus_private.phase2_axforge_locked(
 p_deployment text,p_sha text,p_tenant text
) RETURNS TABLE(approval text,manifest text,capsule text,quote text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $$
DECLARE
 who uuid:=smartcampus_private.phase2_axforge_actor();
 f smartcampus_private.phase2_preview_axforge_policy%ROWTYPE;
 k jsonb;
 d record;
 s record;
 tail text;
 ts timestamptz;
BEGIN
 IF who IS NULL OR p_tenant IS DISTINCT FROM 'tuzspnktaesibhpecrzo'
    OR to_regclass('smartcampus_private.production_admission') IS NOT NULL
    OR to_regclass('smartcampus_private.preview_route_receipts') IS NULL
    OR NOT EXISTS(SELECT FROM smartcampus_personal.activation a WHERE a.singleton AND a.phase='dormant' FOR SHARE)
    OR NOT EXISTS(SELECT FROM smartcampus_private.ordinary_groq_policy g
       WHERE g.singleton AND g.enforced AND NOT g.free_no_paid_verified AND g.valid_until IS NULL FOR SHARE)
    OR NOT EXISTS(SELECT FROM pg_catalog.pg_trigger t
         WHERE t.tgrelid=to_regclass('public.ai_usage_ledger') AND t.tgname='groq_preview_exclusive_mark'
           AND t.tgfoid=to_regprocedure('smartcampus_private.groq_preview_require_one_shot()')
           AND t.tgenabled IN('O','A') AND t.tgdeferrable AND t.tginitdeferred)
 THEN RETURN; END IF;
 PERFORM pg_advisory_xact_lock(11706102,1);
 SELECT q.* INTO f FROM smartcampus_private.phase2_preview_axforge_head h
 JOIN smartcampus_private.phase2_preview_axforge_policy q ON (q.approval,q.sequence)=(h.approval,h.sequence)
 JOIN smartcampus_private.phase2_preview_axforge_qa_acl qa ON qa.singleton AND
  (qa.owner_key,qa.deployment,qa.build_sha,qa.tenant,qa.document_id)=(q.owner_key,q.deployment,q.build_sha,q.tenant,q.document_id)
 JOIN smartcampus_private.phase2_preview_axforge_account ac ON ac.singleton AND NOT ac.paused
  AND ac.account_tag=q.manifest::jsonb->>'account_tag' AND ac.funding_mode=q.funding_mode
 WHERE h.deployment=p_deployment AND q.build_sha=p_sha AND q.tenant=p_tenant AND NOT q.revoked AND q.owner_key=who
  AND q.funding_mode='single_use_no_rollover' AND (q.manifest::jsonb->>'qa_actor_scope')='dedicated-synthetic-preview-single-use-v1'
  AND qa.source_original_sha=q.manifest::jsonb->>'source_original_sha' AND qa.source_text_sha=q.manifest::jsonb->>'source_text_sha'
  AND NOT qa.disabled AND qa.valid_until>=q.expires_at AND qa.valid_until>clock_timestamp()
 FOR SHARE OF h,q,qa,ac;
 IF NOT FOUND THEN RETURN; END IF;
 k:=f.manifest::jsonb;
 SELECT m.chunk_count,m.text_sha256,m.source_proof,d0.source_sha256 INTO d FROM public.documents d0
  JOIN public.courses c ON (c.owner_key,c.id)=(d0.owner_key,d0.course_id)
  JOIN smartcampus_private.document_text_manifests m ON (m.owner_key,m.document_id)=(d0.owner_key,d0.id)
  JOIN smartcampus_private.assistant_synthetic_documents sy ON (sy.owner_key,sy.document_id,sy.source_sha256)=(d0.owner_key,d0.id,d0.source_sha256)
  JOIN smartcampus_private.assistant_allowlist a ON a.owner_key=d0.owner_key
  WHERE (d0.owner_key,d0.id)=(who,f.document_id) AND c.deleted_at IS NULL AND d0.deleted_at IS NULL
   AND d0.is_syllabus AND d0.ingestion_status='ready' AND d0.source_format='pdf'
   AND d0.source_sha256=k->>'source_original_sha' AND m.text_sha256=k->>'source_text_sha'
   AND m.chunk_count=CASE WHEN k->>'chunk_count'~'^[0-9]{1,3}$' THEN (k->>'chunk_count')::int END
   AND m.source_proof->>'source_sha256'=d0.source_sha256 AND m.source_proof->>'format'='pdf'
   AND jsonb_typeof(m.source_proof->'pages')='array'
   AND a.synthetic AND a.expires_at>clock_timestamp() AND sy.expires_at>clock_timestamp()
  FOR SHARE OF d0,c,m,sy,a;
 IF NOT FOUND THEN RETURN; END IF;
 SELECT count(*) AS n,min(chunk_index) AS first,max(chunk_index) AS last,
        string_agg(excerpt,E'\n' ORDER BY chunk_index) AS content INTO s FROM (
  SELECT dc.chunk_index,dc.excerpt FROM public.document_chunks dc WHERE (dc.owner_key,dc.document_id)=(who,f.document_id)
    AND dc.deleted_at IS NULL ORDER BY dc.chunk_index LIMIT 501 FOR SHARE
 ) pin;
 IF s.n IS DISTINCT FROM d.chunk_count OR s.first IS DISTINCT FROM 0 OR s.last IS DISTINCT FROM d.chunk_count-1
    OR encode(sha256(convert_to(s.content,'UTF8')),'hex') IS DISTINCT FROM d.text_sha256 THEN RETURN; END IF;
 -- Exact one source line, never a whole document or original upload.
 tail:=regexp_replace(rtrim(s.content,E' \t\r\n'),'^.*\n','');
 IF tail IS NULL OR tail~E'[\r\n]' OR octet_length(tail) NOT BETWEEN 8 AND 160
    OR encode(sha256(convert_to(tail,'UTF8')),'hex') IS DISTINCT FROM k->>'quote_sha'
    OR tail !~ '^(Final line:|Closing deliverable:)[ A-Za-z0-9.,;:''()-]+[.]$' THEN RETURN; END IF;
 ts:=clock_timestamp();
 IF ts<f.reviewed_at OR ts>=f.expires_at OR
    (f.funding_mode='exact_utc_30d' AND (ts<f.period_start OR ts>=f.period_end)) OR
    (f.funding_mode='single_use_no_rollover' AND ts>=f.nonrenewing_cutoff) THEN RETURN; END IF;
 RETURN QUERY SELECT f.approval,f.manifest,f.capsule,tail;
END
$$;

CREATE FUNCTION smartcampus_personal.attach_phase2_preview_axforge(
 p_operation uuid,p_receipt uuid,p_deployment text,p_sha text,p_ref text,p_approval text
) RETURNS TABLE(result text,launch_not_after timestamptz)
LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path='' AS $$
DECLARE
 who uuid:=smartcampus_private.phase2_axforge_actor();
 q smartcampus_private.phase2_preview_axforge_attempt%ROWTYPE;
 m record;
BEGIN
 IF who IS NULL OR NOT EXISTS(SELECT FROM smartcampus_private.phase2_axforge_locked(p_deployment,p_sha,p_ref) x
    WHERE x.approval=p_approval) THEN RETURN QUERY SELECT 'route_unverified'::text,NULL::timestamptz; RETURN; END IF;
 SELECT * INTO q FROM smartcampus_private.phase2_preview_axforge_attempt a
 WHERE (a.operation,a.owner_key,a.receipt,a.approval,a.state)=(p_operation,who,p_receipt,p_approval,'marked') FOR SHARE;
 IF NOT FOUND OR q.launch_not_after<=clock_timestamp()
 THEN RETURN QUERY SELECT 'route_unverified'::text,NULL::timestamptz; RETURN; END IF;
 SELECT * INTO m FROM smartcampus_personal.mark(who,'assistant',q.operation,1,q.receipt,q.provider,q.model,false);
 IF m.result IS DISTINCT FROM 'newly_marked' THEN RETURN QUERY SELECT m.result,NULL::timestamptz; RETURN; END IF;
 RETURN QUERY SELECT 'newly_marked'::text,least(q.launch_not_after,m.launch_not_after);
END
$$;

CREATE FUNCTION smartcampus_private.phase2_axforge_match_meter() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
BEGIN
 IF TG_OP='DELETE' OR TG_OP='TRUNCATE' THEN
   RAISE EXCEPTION 'phase2_axforge_receipt_immutable';
 END IF;
 IF TG_OP='UPDATE' AND old.state<>'marked' AND new IS DISTINCT FROM old THEN
   RAISE EXCEPTION 'phase2_axforge_settlement_immutable';
 END IF;
 IF TG_OP='UPDATE' AND (new.operation,new.owner_key,new.receipt,new.approval,new.account_tag,new.period_start,new.funding_mode,
   new.wire_sha,new.provider,new.model,new.wire_model,new.marked_at,new.launch_not_after) IS DISTINCT FROM
  (old.operation,old.owner_key,old.receipt,old.approval,old.account_tag,old.period_start,old.funding_mode,
   old.wire_sha,old.provider,old.model,old.wire_model,old.marked_at,old.launch_not_after)
 THEN RAISE EXCEPTION 'phase2_axforge_receipt_immutable'; END IF;
 IF NOT EXISTS(SELECT FROM smartcampus_personal.attempt m WHERE
   (m.actor,m.origin,m.operation_id,m.ordinal,m.receipt,m.provider,m.model)=
    (new.owner_key,'assistant',new.operation,1,new.receipt,new.provider,new.model)
    AND m.state=CASE new.state WHEN 'marked' THEN 'marked' WHEN 'uncertain' THEN 'uncertain' ELSE 'terminal' END)
 THEN RAISE EXCEPTION 'phase2_axforge_meter_required'; END IF;
 RETURN new;
END
$$;
CREATE CONSTRAINT TRIGGER phase2_axforge_same_meter AFTER INSERT OR UPDATE ON smartcampus_private.phase2_preview_axforge_attempt
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION smartcampus_private.phase2_axforge_match_meter();
CREATE TRIGGER phase2_axforge_attempt_no_delete BEFORE DELETE ON smartcampus_private.phase2_preview_axforge_attempt
 FOR EACH ROW EXECUTE FUNCTION smartcampus_private.phase2_axforge_match_meter();
CREATE TRIGGER phase2_axforge_attempt_no_truncate BEFORE TRUNCATE ON smartcampus_private.phase2_preview_axforge_attempt
 FOR EACH STATEMENT EXECUTE FUNCTION smartcampus_private.phase2_axforge_match_meter();

CREATE FUNCTION smartcampus_private.phase2_axforge_mark(
 p_operation uuid,p_deployment text,p_sha text,p_ref text,p_approval text,p_wire text,p_key_digest text
) RETURNS TABLE(result text,receipt uuid,launch_not_after timestamptz)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $$
DECLARE
 who uuid:=smartcampus_private.phase2_axforge_actor();
 f smartcampus_private.phase2_preview_axforge_policy%ROWTYPE;
 ac smartcampus_private.phase2_preview_axforge_account%ROWTYPE;
 p jsonb;
 m record;
 total bigint;
 old_total bigint:=0;
 old_hold boolean:=false;
 rid uuid;
 ts timestamptz;
 lease timestamptz;
BEGIN
 IF who IS NULL OR p_operation IS NULL OR p_wire IS NULL OR p_wire!~'^[a-f0-9]{64}$'
   OR p_key_digest IS NULL OR p_key_digest!~'^[a-f0-9]{64}$'
 THEN RETURN QUERY SELECT 'route_unverified'::text,NULL::uuid,NULL::timestamptz; RETURN; END IF;
 BEGIN
  PERFORM pg_advisory_xact_lock(11706031,1); -- also the legacy Ax account namespace
  PERFORM pg_advisory_xact_lock(11706102,1);
  SELECT q.* INTO f FROM smartcampus_private.phase2_preview_axforge_policy q
  JOIN smartcampus_private.phase2_axforge_locked(p_deployment,p_sha,p_ref) x ON q.approval=x.approval
  WHERE q.approval=p_approval;
  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='PZ001',MESSAGE='route_unverified'; END IF;
  p:=f.manifest::jsonb;
  IF p->>'credential_sha' IS DISTINCT FROM p_key_digest OR p->>'wire_sha' IS DISTINCT FROM p_wire
     OR p->>'external_used_upper'!~'^[0-9]{1,7}$' OR p->>'external_holds_upper'!~'^[0-9]{1,7}$'
  THEN RAISE EXCEPTION USING ERRCODE='PZ001',MESSAGE='route_unverified'; END IF;
  IF EXISTS(SELECT FROM smartcampus_private.phase2_preview_axforge_attempt a WHERE a.operation=p_operation OR a.approval=p_approval)
  THEN RAISE EXCEPTION USING ERRCODE='PZ001',MESSAGE='already_marked'; END IF;
  UPDATE smartcampus_private.phase2_preview_axforge_account a SET revision=a.revision+1
  WHERE a.singleton AND NOT a.paused AND a.account_tag=p->>'account_tag' AND a.funding_mode=f.funding_mode RETURNING * INTO ac;
  IF NOT FOUND OR (f.funding_mode='exact_utc_30d' AND (f.period_start<ac.first_period_start
       OR mod(extract(epoch FROM f.period_start-ac.first_period_start)::numeric,2592000)<>0))
  THEN RAISE EXCEPTION USING ERRCODE='PZ001',MESSAGE='capacity_unverified'; END IF;
  IF f.funding_mode='single_use_no_rollover' AND EXISTS(
    SELECT FROM smartcampus_private.phase2_preview_axforge_attempt a WHERE a.account_tag=ac.account_tag
  ) THEN RAISE EXCEPTION USING ERRCODE='PZ001',MESSAGE='already_marked'; END IF;
  SELECT coalesce(sum(a.accounted),0) INTO total FROM smartcampus_private.phase2_preview_axforge_attempt a
   WHERE a.account_tag=ac.account_tag AND (f.funding_mode='single_use_no_rollover' OR a.period_start=f.period_start);
  IF to_regclass('smartcampus_private.axforge_prod_period_charge') IS NOT NULL THEN
   EXECUTE 'SELECT coalesce(sum(CASE WHEN period_start=$2 OR $3 THEN accounted ELSE 0 END),0),coalesce(bool_or(status IN (''held'',''marked'',''uncertain'')),false) FROM smartcampus_private.axforge_prod_period_charge WHERE account_tag=$1'
    INTO old_total,old_hold USING ac.account_tag,f.period_start,f.funding_mode='single_use_no_rollover';
  END IF;
  IF old_hold OR EXISTS(SELECT FROM smartcampus_private.phase2_preview_axforge_attempt a
        WHERE a.account_tag=ac.account_tag AND a.state IN('marked','uncertain'))
     OR coalesce(total+old_total+(p->>'external_used_upper')::int+(p->>'external_holds_upper')::int+1328>2700000,true)
  THEN RAISE EXCEPTION USING ERRCODE='PZ001',MESSAGE='capacity_unverified'; END IF;
  ts:=clock_timestamp();
  lease:=least(ts+interval '5 seconds',f.expires_at,coalesce(f.period_end,f.nonrenewing_cutoff));
  IF lease<=ts+interval '1 second' THEN RAISE EXCEPTION USING ERRCODE='PZ001',MESSAGE='route_unverified'; END IF;
  rid:=gen_random_uuid();
  INSERT INTO smartcampus_private.phase2_preview_axforge_attempt(operation,owner_key,receipt,approval,account_tag,
   period_start,funding_mode,wire_model,wire_sha,marked_at,launch_not_after)
   VALUES(p_operation,who,rid,p_approval,ac.account_tag,f.period_start,f.funding_mode,f.wire_model,p_wire,ts,lease);
  SELECT * INTO m FROM smartcampus_personal.attach_phase2_preview_axforge(p_operation,rid,p_deployment,p_sha,p_ref,p_approval);
  IF m.result IS DISTINCT FROM 'newly_marked' OR m.launch_not_after IS NULL OR m.launch_not_after<=clock_timestamp()
   THEN RAISE EXCEPTION USING ERRCODE='PZ001',MESSAGE=coalesce(m.result,'route_unverified'); END IF;
  RETURN QUERY SELECT 'newly_marked'::text,rid,least(m.launch_not_after,lease);
 EXCEPTION WHEN SQLSTATE 'PZ001' THEN
  RETURN QUERY SELECT CASE WHEN SQLERRM IN('already_marked','capacity_unverified','assistant_daily_limit','assistant_rate_limit',
    'personal_window_refresh') THEN SQLERRM ELSE 'route_unverified' END,NULL::uuid,NULL::timestamptz;
 END;
END
$$;

CREATE FUNCTION smartcampus_private.phase2_axforge_live(
 p_operation uuid,p_receipt uuid,p_deployment text,p_sha text,p_ref text,p_approval text,p_wire text
) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $$
DECLARE who uuid:=smartcampus_private.phase2_axforge_actor();
BEGIN
 IF who IS NULL OR NOT EXISTS(SELECT FROM smartcampus_private.phase2_axforge_locked(p_deployment,p_sha,p_ref) x WHERE x.approval=p_approval)
 THEN RETURN false; END IF;
 RETURN EXISTS(SELECT FROM smartcampus_private.phase2_preview_axforge_attempt a
  JOIN smartcampus_private.phase2_preview_axforge_account ac ON ac.account_tag=a.account_tag AND NOT ac.paused
  JOIN smartcampus_personal.attempt m ON (m.actor,m.origin,m.operation_id,m.ordinal,m.receipt,m.provider,m.model)=
                                      (a.owner_key,'assistant',a.operation,1,a.receipt,a.provider,a.model)
  WHERE (a.operation,a.owner_key,a.receipt,a.approval,a.wire_sha,a.state,m.state)=
      (p_operation,who,p_receipt,p_approval,p_wire,'marked','marked') AND a.launch_not_after>clock_timestamp()
  FOR SHARE OF a,ac,m);
END
$$;

CREATE FUNCTION smartcampus_private.phase2_axforge_settle(
 p_operation uuid,p_receipt uuid,p_deployment text,p_sha text,p_ref text,p_approval text,p_wire text,
 p_validated boolean,p_input int,p_output int,p_latency int
) RETURNS text LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path='' AS $$
-- Exact old receipt accounting is not a new authorization. If the QA
-- ACL was revoked or the account paused after the wire, known usage
-- can still settle as discarded without revealing a result.
DECLARE who uuid:=smartcampus_private.phase2_axforge_subject(); q smartcampus_private.phase2_preview_axforge_attempt%ROWTYPE;
 target text;
 matched boolean;
BEGIN
 IF who IS NULL OR p_latency IS NULL OR p_latency NOT BETWEEN 0 AND 30000 THEN RETURN 'operation_conflict'; END IF;
 PERFORM pg_advisory_xact_lock(11706102,1);
 SELECT a.* INTO q FROM smartcampus_private.phase2_preview_axforge_attempt a
 JOIN smartcampus_private.phase2_preview_axforge_policy f ON f.approval=a.approval
 WHERE (a.operation,a.owner_key,a.receipt,a.approval,a.wire_sha,f.deployment,f.build_sha,f.tenant)=
       (p_operation,who,p_receipt,p_approval,p_wire,p_deployment,p_sha,p_ref)
 FOR UPDATE OF a;
 IF NOT FOUND THEN RETURN 'operation_conflict'; END IF;
 IF q.state<>'marked' THEN RETURN q.state; END IF;
 matched:=coalesce(p_input BETWEEN 1 AND 1200 AND p_output BETWEEN 1 AND 128,false);
 target:=CASE WHEN NOT matched THEN 'uncertain'
    WHEN NOT EXISTS(SELECT FROM smartcampus_private.phase2_axforge_locked(p_deployment,p_sha,p_ref) x WHERE x.approval=p_approval) THEN 'discarded'
    WHEN p_validated IS TRUE THEN 'accepted' ELSE 'invalid' END;
 IF smartcampus_personal.settle(who,'assistant',p_operation,1,p_receipt,
    CASE WHEN target='uncertain' THEN 'uncertain' ELSE 'terminal' END) IS DISTINCT FROM 'settled'
 THEN RETURN 'operation_conflict'; END IF;
 UPDATE smartcampus_private.phase2_preview_axforge_attempt
 SET state=target,billed_input=CASE WHEN matched THEN p_input END,billed_output=CASE WHEN matched THEN p_output END,
     accounted=CASE WHEN matched THEN p_input+p_output ELSE accounted END,latency_ms=p_latency WHERE operation=p_operation;
 RETURN target;
END
$$;

CREATE FUNCTION smartcampus_private.phase2_axforge_result(p_operation uuid,p_approval text)
RETURNS TABLE(state text,billed_input integer,billed_output integer,latency_ms integer,wire_model text)
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path='' AS $$
 SELECT a.state,a.billed_input,a.billed_output,a.latency_ms,a.wire_model FROM smartcampus_private.phase2_preview_axforge_attempt a
 JOIN smartcampus_private.phase2_preview_axforge_policy f ON f.approval=a.approval
 WHERE (a.operation,a.approval,a.owner_key)=(p_operation,p_approval,smartcampus_private.phase2_axforge_actor())
 AND EXISTS(SELECT FROM smartcampus_private.phase2_axforge_locked(f.deployment,f.build_sha,f.tenant) live
            WHERE live.approval=a.approval)
$$;

REVOKE ALL ON FUNCTION smartcampus_private.phase2_axforge_advance(),smartcampus_private.phase2_axforge_account_immutable(),
 smartcampus_private.phase2_axforge_actor(),smartcampus_private.phase2_axforge_subject(),
 smartcampus_private.phase2_axforge_qa_acl_scope(),smartcampus_private.phase2_axforge_match_meter(),
 smartcampus_personal.attach_phase2_preview_axforge(uuid,uuid,text,text,text,text)
 FROM PUBLIC,anon,authenticated,service_role,smartcampus_workspace_api;
REVOKE ALL ON FUNCTION smartcampus_private.phase2_axforge_locked(text,text,text),
 smartcampus_private.phase2_axforge_mark(uuid,text,text,text,text,text,text),
 smartcampus_private.phase2_axforge_live(uuid,uuid,text,text,text,text,text),
 smartcampus_private.phase2_axforge_settle(uuid,uuid,text,text,text,text,text,boolean,int,int,int),
 smartcampus_private.phase2_axforge_result(uuid,text) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION smartcampus_private.phase2_axforge_locked(text,text,text),
 smartcampus_private.phase2_axforge_mark(uuid,text,text,text,text,text,text),
 smartcampus_private.phase2_axforge_live(uuid,uuid,text,text,text,text,text),
 smartcampus_private.phase2_axforge_settle(uuid,uuid,text,text,text,text,text,boolean,int,int,int),
 smartcampus_private.phase2_axforge_result(uuid,text) TO smartcampus_workspace_api;
COMMIT;
