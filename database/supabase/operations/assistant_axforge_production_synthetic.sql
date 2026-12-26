-- Additive staged synthetic production AxForge only. Never apply to Preview,
-- never seed a grant automatically, and never change the global rollout.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='4s';
DO $install$
BEGIN
  IF pg_catalog.current_setting('smartcampus.axforge_install_target',true)
        IS DISTINCT FROM 'reviewed-dedicated-production-synthetic'
     OR pg_catalog.to_regclass('smartcampus_private.production_admission') IS NULL
     OR pg_catalog.to_regclass('smartcampus_private.preview_route_receipts') IS NOT NULL
     OR pg_catalog.to_regprocedure('smartcampus_private.assistant_lock_release_approvals(text,bigint,bigint)') IS NULL
  THEN RAISE EXCEPTION 'dedicated_production_required'; END IF;
END
$install$;

-- No approval or actual account balance is inferred by invoking this script.
-- The signed manifest bytes are verified in Python against the existing
-- release authority, and the same digest is locked by the database below.
CREATE TABLE smartcampus_private.axforge_prod_synthetic_review (
  digest text PRIMARY KEY CHECK(digest ~ '^[a-f0-9]{64}$' AND digest<>repeat('0',64)),
  manifest text NOT NULL CHECK(octet_length(manifest) BETWEEN 200 AND 6000
     AND digest=encode(sha256(convert_to(manifest,'UTF8')),'hex')),
  deployment text NOT NULL CHECK(deployment ~ '^dpl_[a-zA-Z0-9]{8,64}$'),
  build_sha text NOT NULL CHECK(build_sha ~ '^[a-f0-9]{40}$'),
  tenant text NOT NULL CHECK(tenant ~ '^[a-z0-9]{20}$'),
  owner_key uuid NOT NULL REFERENCES public.auth_profiles(owner_key) ON DELETE CASCADE,
  document_id uuid NOT NULL,
  disabled boolean NOT NULL DEFAULT true,
  signed_capsule text CHECK(length(signed_capsule) BETWEEN 24 AND 12000 AND signed_capsule ~
           '^[A-Za-z0-9_-]+[.][A-Za-z0-9_-]+[.][A-Za-z0-9_-]+$'),
  authority_sequence bigint CHECK(authority_sequence>0),
  CHECK(disabled OR (signed_capsule IS NOT NULL AND authority_sequence IS NOT NULL)),
  FOREIGN KEY(owner_key,document_id) REFERENCES public.documents(owner_key,id) ON DELETE CASCADE,
  UNIQUE(deployment,owner_key)
);

-- Omit raw request data, keys, hashes of source text, or person identifiers.
-- No FK cascade to the charging ledger from the review or workspace entity:
-- deleting a course/actor or revoking consent cannot restore vendor capacity.
CREATE TABLE smartcampus_private.axforge_prod_period_charge (
  operation uuid PRIMARY KEY,
  account_tag text NOT NULL CHECK(account_tag ~ '^[a-f0-9]{64}$'),
  period_start timestamptz NOT NULL,
  period_end timestamptz NOT NULL,
  proof text NOT NULL CHECK(proof ~ '^[a-f0-9]{64}$'),
  wire_sha text NOT NULL CHECK(wire_sha ~ '^[a-f0-9]{64}$'),
  input_hold integer NOT NULL CHECK(input_hold BETWEEN 1 AND 80000),
  output_hold integer NOT NULL CHECK(output_hold BETWEEN 1 AND 2000),
  accounted integer NOT NULL CHECK(accounted BETWEEN 1 AND 82000),
  actual_input integer,
  actual_output integer,
  marked_at timestamptz,
  status text NOT NULL DEFAULT 'held' CHECK(status IN('held','marked','uncertain','succeeded','invalid')),
  CHECK(period_end=period_start+interval '720 hours'),
  CHECK(accounted<=input_hold+output_hold)
);
CREATE INDEX axforge_prod_by_account_period ON smartcampus_private.axforge_prod_period_charge(account_tag,period_start);

-- One persistent non-identifying account anchor prevents resetting the meter
-- with a replacement credential/attestation or overlapping billing dates.
CREATE TABLE smartcampus_private.axforge_prod_account_baseline (
  singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
  account_tag text NOT NULL UNIQUE CHECK(account_tag ~ '^[a-f0-9]{64}$'),
  first_period_start timestamptz NOT NULL CHECK(isfinite(first_period_start))
);
ALTER TABLE smartcampus_private.axforge_prod_synthetic_review ENABLE ROW LEVEL SECURITY;
ALTER TABLE smartcampus_private.axforge_prod_period_charge ENABLE ROW LEVEL SECURITY;
ALTER TABLE smartcampus_private.axforge_prod_account_baseline ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON smartcampus_private.axforge_prod_synthetic_review,smartcampus_private.axforge_prod_period_charge,
  smartcampus_private.axforge_prod_account_baseline FROM PUBLIC,anon,authenticated,service_role,smartcampus_workspace_api;

-- Exact AxForge additions only. Existing routes, reservations and ordinary
-- history checks cannot run AxForge; their original functions stay untouched.
ALTER TABLE smartcampus_private.assistant_attempts DROP CONSTRAINT assistant_attempts_provider_check,
  ADD CONSTRAINT assistant_attempts_provider_check CHECK(provider IN('openrouter','gemini','cloudflare','groq','axforge')),
  ADD CONSTRAINT assistant_axforge_exact_attempt CHECK(provider<>'axforge' OR
    (model='qwen3.8-27b' AND quota_scope='axforge-prod-synthetic-v1' AND attempt_no=1 AND groq_operation_id IS NULL));

ALTER TABLE smartcampus_private.assistant_provider_policy
  DROP CONSTRAINT assistant_provider_policy_provider_check,DROP CONSTRAINT assistant_provider_policy_check2,
  ADD CONSTRAINT assistant_provider_policy_provider_check CHECK(provider IN('openrouter','gemini','cloudflare','groq','axforge')),
  ADD CONSTRAINT assistant_provider_policy_exact_prod_axforge CHECK(
    (provider='openrouter' AND model IN('z-ai/glm-5.3:free','nvidia/nemotron-3.5-super-vl:free'))
    OR (provider='gemini' AND model='gemini-3.1-flash-lite' AND synthetic_only)
    OR (provider='cloudflare' AND model='@cf/zai-org/glm-4.7-flash')
    OR (provider='groq' AND model='openai/gpt-oss-120b')
    OR (provider='axforge' AND model='qwen3.8-27b' AND operator='AxForge' AND synthetic_only
        AND recipient_id='axforge.qwen38.prod.synthetic.v1' AND quota_scope='axforge-prod-synthetic-v1'));
ALTER TABLE smartcampus_private.assistant_message_metadata DROP CONSTRAINT assistant_message_metadata_check,
  ADD CONSTRAINT assistant_message_metadata_prod_axforge_model CHECK(
    (provider='openrouter' AND model IN('z-ai/glm-5.3:free','nvidia/nemotron-3.5-super-vl:free'))
    OR (provider='gemini' AND model='gemini-3.1-flash-lite') OR (provider='cloudflare' AND model='@cf/zai-org/glm-4.7-flash')
    OR (provider='groq' AND model='openai/gpt-oss-120b') OR (provider='axforge' AND model='qwen3.8-27b'));
CREATE POLICY assistant_axforge_history_witness_required ON smartcampus_private.assistant_message_metadata
 AS RESTRICTIVE FOR INSERT TO smartcampus_workspace_api WITH CHECK(provider<>'axforge');

CREATE FUNCTION smartcampus_private.assistant_axforge_prod_gate(
  p_operation uuid,p_digest text,p_deployment text,p_sha text,p_tenant text,p_issue bigint,p_revoke bigint,p_source text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE
  who uuid:=auth.uid();
  cand smartcampus_private.axforge_prod_synthetic_review%ROWTYPE;
  o smartcampus_private.assistant_operations%ROWTYPE;
  flags jsonb;
  proof record;
  anchor record;
  ts timestamptz;
BEGIN
  IF current_setting('role',true) IS DISTINCT FROM 'smartcampus_workspace_api' OR who IS NULL
     OR NOT coalesce(public.current_user_has_active_consent(),false) THEN RETURN NULL; END IF;
  PERFORM pg_advisory_xact_lock(11706031,1);
  IF smartcampus_private.assistant_lock_release_approvals(p_deployment,p_issue,p_revoke) IS NOT TRUE
  THEN RETURN NULL; END IF;
  SELECT * INTO cand FROM smartcampus_private.axforge_prod_synthetic_review
  WHERE digest=p_digest AND deployment=p_deployment AND build_sha=p_sha AND tenant=p_tenant
    AND owner_key=who AND NOT disabled FOR SHARE;
  IF NOT FOUND THEN RETURN NULL; END IF;
  SELECT * INTO o FROM smartcampus_private.assistant_operations WHERE id=p_operation AND owner_key=who
    AND document_id=cand.document_id AND source_fingerprint=p_source FOR UPDATE;
  IF NOT FOUND THEN RETURN NULL; END IF;
  flags:=cand.manifest::jsonb;
  IF (flags->>'schema') IS DISTINCT FROM 'axforge-production-synthetic-v1'
      OR flags->>'actor' IS DISTINCT FROM who::text OR flags->>'document' IS DISTINCT FROM o.document_id::text
      OR flags->>'notice' IS DISTINCT FROM o.notice_version
      OR NOT flags @> '{"synthetic_only":true,"free_grant_verified":true,"paid_and_bonus_balance_zero":true,
                         "automatic_top_up_off":true,"exclusive_or_fenced_account":true,"ephemeral_ram_disclosed":true,
                         "provider_grant_tokens":3000000,"safe_cap":2700000}'::jsonb
      OR NOT EXISTS(SELECT FROM smartcampus_private.assistant_config WHERE config_key=1 AND rollout='allowlist' FOR SHARE)
      OR NOT EXISTS(SELECT FROM smartcampus_private.assistant_allowlist a WHERE a.owner_key=who
                    AND a.synthetic AND a.expires_at>clock_timestamp() FOR SHARE)
      OR NOT EXISTS(SELECT FROM smartcampus_private.assistant_consents c WHERE c.owner_key=who
                    AND c.notice_version=o.notice_version AND c.accepted_at=o.consent_epoch AND c.revoked_at IS NULL
                    AND NOT c.include_recent_context AND NOT c.include_tasks
                    AND c.recipients=ARRAY['axforge.qwen38.prod.synthetic.v1']::text[] FOR SHARE)
      OR NOT EXISTS(SELECT FROM smartcampus_private.assistant_provider_policy p
                    WHERE p.provider='axforge' AND p.model='qwen3.8-27b' AND p.operator='AxForge'
                      AND p.recipient_id='axforge.qwen38.prod.synthetic.v1'
                      AND p.quota_scope='axforge-prod-synthetic-v1' AND p.synthetic_only AND p.approved
                      AND p.verified_free AND p.privacy_verified AND p.account_verified
                      AND p.valid_until>clock_timestamp() FOR SHARE)
      OR NOT EXISTS(SELECT FROM public.documents d WHERE d.id=o.document_id AND d.owner_key=who
                    AND d.deleted_at IS NULL AND d.ingestion_status='ready' AND d.is_syllabus
                    AND d.source_format='pdf' AND d.source_sha256=flags->>'original_sha' FOR SHARE)
  THEN RETURN NULL; END IF;
  SELECT * INTO proof FROM smartcampus_private.assistant_lock_document_source_proof(o.document_id);
  IF NOT FOUND OR proof.source_proof IS NULL OR proof.text_sha256 IS DISTINCT FROM flags->>'text_sha'
     OR proof.chunk_count IS DISTINCT FROM (flags->>'chunk_count')::integer THEN RETURN NULL; END IF;
  SELECT account_tag,first_period_start INTO anchor FROM smartcampus_private.axforge_prod_account_baseline
  WHERE singleton AND account_tag=flags->>'account_tag' FOR SHARE;
  IF NOT FOUND THEN RETURN NULL; END IF;
  ts:=clock_timestamp(); -- reevaluate time only after all authoritative locks
  IF o.lease_until<=ts OR (flags->>'period_start')::bigint<extract(epoch from anchor.first_period_start)
     OR (flags->>'period_end')::bigint-(flags->>'period_start')::bigint<>2592000
     OR mod((flags->>'period_start')::bigint-extract(epoch from anchor.first_period_start)::bigint,2592000)<>0
     OR ts < to_timestamp((flags->>'reviewed_at')::bigint) OR ts >= to_timestamp((flags->>'expires_at')::bigint)
     OR (flags->>'expires_at')::bigint > (flags->>'reviewed_at')::bigint+900
     OR (flags->>'expires_at')::bigint > (flags->>'period_end')::bigint-30
     OR (flags->>'reviewed_at')::bigint < (flags->>'period_start')::bigint
     OR (flags->>'external_used_bound')::integer NOT BETWEEN 0 AND 2699999
     OR (flags->>'max_input')::integer NOT BETWEEN 1 AND 80000
     OR (flags->>'max_output')::integer NOT BETWEEN 1 AND 2000
  THEN RETURN NULL; END IF;
  RETURN flags;
END
$$;

CREATE FUNCTION smartcampus_private.assistant_axforge_prod_reserve(
  p_operation uuid,p_digest text,p_deployment text,p_sha text,p_tenant text,p_issue bigint,p_revoke bigint,p_source text,
  p_wire text,p_input int,p_output int)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE
  f jsonb;
  total bigint;
  lo timestamptz;
  hi timestamptz;
BEGIN
  f:=smartcampus_private.assistant_axforge_prod_gate(p_operation,p_digest,p_deployment,p_sha,p_tenant,p_issue,p_revoke,p_source);
  IF f IS NULL OR p_wire IS NULL OR p_wire !~ '^[a-f0-9]{64}$'
     OR p_input IS NULL OR p_output IS NULL OR p_input NOT BETWEEN 1 AND (f->>'max_input')::int
     OR p_output NOT BETWEEN 1 AND (f->>'max_output')::int THEN RETURN 'route_unverified'; END IF;
  IF EXISTS(SELECT FROM smartcampus_private.assistant_attempts WHERE operation_id=p_operation)
     OR EXISTS(SELECT FROM smartcampus_private.axforge_prod_period_charge WHERE operation=p_operation)
     OR NOT EXISTS(SELECT FROM smartcampus_private.assistant_operations WHERE id=p_operation AND state='pending')
  THEN RETURN 'operation_conflict'; END IF;
  lo:=to_timestamp((f->>'period_start')::bigint);
  hi:=to_timestamp((f->>'period_end')::bigint);
  SELECT coalesce(sum(accounted),0) INTO total FROM smartcampus_private.axforge_prod_period_charge
  WHERE account_tag=f->>'account_tag' AND period_start=lo;
  IF EXISTS(SELECT FROM smartcampus_private.axforge_prod_period_charge
            WHERE account_tag=f->>'account_tag' AND status IN('held','marked','uncertain'))
     OR total+(f->>'external_used_bound')::bigint+p_input+p_output>2700000
    THEN RETURN 'capacity_unverified'; END IF;
  INSERT INTO smartcampus_private.axforge_prod_period_charge(operation,account_tag,period_start,period_end,proof,wire_sha,
     input_hold,output_hold,accounted) VALUES(p_operation,f->>'account_tag',lo,hi,p_digest,p_wire,p_input,p_output,p_input+p_output);
  INSERT INTO smartcampus_private.assistant_attempts(operation_id,attempt_no,provider,model,quota_scope,status,
    reserved_units,estimated_input_tokens,max_output_tokens)
    VALUES(p_operation,1,'axforge','qwen3.8-27b','axforge-prod-synthetic-v1','sending',p_input+p_output,p_input,p_output);
  UPDATE smartcampus_private.assistant_operations SET state='sending' WHERE id=p_operation;
  RETURN 'ok';
END
$$;

CREATE FUNCTION smartcampus_private.assistant_axforge_prod_mark(
  p_operation uuid,p_digest text,p_deployment text,p_sha text,p_tenant text,p_issue bigint,p_revoke bigint,p_source text,p_wire text)
RETURNS timestamptz LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE
  f jsonb;
  ts timestamptz;
  owner uuid:=auth.uid();
  used integer;
  c smartcampus_private.axforge_prod_period_charge%ROWTYPE;
BEGIN
  f:=smartcampus_private.assistant_axforge_prod_gate(p_operation,p_digest,p_deployment,p_sha,p_tenant,p_issue,p_revoke,p_source);
  IF f IS NULL THEN RETURN NULL; END IF;
  ts:=clock_timestamp();
  SELECT * INTO c FROM smartcampus_private.axforge_prod_period_charge
  WHERE operation=p_operation AND proof=p_digest AND wire_sha=p_wire AND account_tag=f->>'account_tag' FOR UPDATE;
  IF NOT FOUND OR c.status<>'held' OR c.marked_at IS NOT NULL OR ts>=c.period_end THEN RETURN NULL; END IF;
  SELECT count(*) INTO used FROM smartcampus_private.assistant_operations
  WHERE owner_key=owner AND first_sent_at IS NOT NULL AND day_almaty=(ts AT TIME ZONE 'Asia/Almaty')::date;
  IF used>=15 THEN RETURN NULL; END IF;
  -- This is the current exact #121 legacy personal barrier, not a second
  -- debit. The pending common personal meter must be wired atomically before
  -- any candidate combines with a cross-assistant/ordinary quota policy.
  IF NOT EXISTS(SELECT FROM smartcampus_private.assistant_operations WHERE id=p_operation AND state='sending'
                AND owner_key=owner AND first_sent_at IS NULL AND lease_until>ts FOR UPDATE)
  THEN RETURN NULL; END IF;
  UPDATE smartcampus_private.assistant_attempts SET dispatch_marked_at=ts WHERE operation_id=p_operation
    AND provider='axforge' AND model='qwen3.8-27b' AND attempt_no=1 AND status='sending' AND dispatch_marked_at IS NULL
    AND sent_at<=ts AND ts-sent_at<interval '10 seconds';
  IF NOT FOUND THEN RETURN NULL; END IF;
  UPDATE smartcampus_private.axforge_prod_period_charge SET status='marked',marked_at=ts WHERE operation=p_operation;
  UPDATE smartcampus_private.assistant_operations SET first_sent_at=ts WHERE id=p_operation;
  RETURN ts+interval '5 seconds';
END
$$;

CREATE FUNCTION smartcampus_private.assistant_axforge_prod_settle(
  p_operation uuid,p_state text,p_input int,p_output int,p_latency int)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE c smartcampus_private.axforge_prod_period_charge%ROWTYPE; why text;
BEGIN
  IF current_setting('role',true) IS DISTINCT FROM 'smartcampus_workspace_api' OR auth.uid() IS NULL
     OR smartcampus_private.workspace_access_status() IS DISTINCT FROM 'active'
     OR p_state IS NULL OR p_state NOT IN('succeeded','invalid','uncertain')
     OR p_latency IS NOT NULL AND p_latency NOT BETWEEN 0 AND 60000
  THEN RETURN 'operation_conflict'; END IF;
  PERFORM pg_advisory_xact_lock(11706031,1);
  SELECT paid.* INTO c FROM smartcampus_private.axforge_prod_period_charge paid
  JOIN smartcampus_private.assistant_operations o ON o.id=paid.operation
  WHERE paid.operation=p_operation AND o.owner_key=auth.uid() FOR UPDATE OF paid,o;
  IF NOT FOUND OR c.marked_at IS NULL OR c.status='held' THEN RETURN 'operation_conflict'; END IF;
  IF c.status<>'marked' THEN
    RETURN CASE WHEN c.status=p_state AND c.actual_input IS NOT DISTINCT FROM p_input
                   AND c.actual_output IS NOT DISTINCT FROM p_output THEN c.status ELSE 'operation_conflict' END;
  END IF;
  IF p_state='uncertain' OR p_input IS NULL OR p_output IS NULL OR p_input NOT BETWEEN 1 AND c.input_hold
     OR p_output NOT BETWEEN 1 AND c.output_hold THEN
    p_state:='uncertain'; p_input:=NULL; p_output:=NULL; why:='uncertain';
  ELSIF p_state='invalid' THEN why:='invalid_output'; END IF;
  UPDATE smartcampus_private.assistant_attempts
  SET status=p_state,input_tokens=p_input,output_tokens=p_output,
      actual_units=p_input+p_output,settled_at=clock_timestamp(),latency_ms=p_latency,error_class=why
  WHERE operation_id=p_operation AND provider='axforge' AND status='sending' AND dispatch_marked_at=c.marked_at;
  IF NOT FOUND THEN RETURN 'operation_conflict'; END IF;
  UPDATE smartcampus_private.axforge_prod_period_charge SET status=p_state,actual_input=p_input,actual_output=p_output,
    accounted=CASE WHEN p_state='uncertain' THEN accounted ELSE p_input+p_output END WHERE operation=p_operation;
  IF p_state<>'succeeded' THEN
    UPDATE smartcampus_private.assistant_operations SET state=CASE WHEN p_state='uncertain' THEN 'uncertain' ELSE 'failed' END,
      error_class=why WHERE id=p_operation AND state='sending';
  END IF;
  RETURN p_state;
END
$$;
REVOKE ALL ON FUNCTION smartcampus_private.assistant_axforge_prod_gate(uuid,text,text,text,text,bigint,bigint,text),
  smartcampus_private.assistant_axforge_prod_reserve(uuid,text,text,text,text,bigint,bigint,text,text,int,int),
  smartcampus_private.assistant_axforge_prod_mark(uuid,text,text,text,text,bigint,bigint,text,text),
  smartcampus_private.assistant_axforge_prod_settle(uuid,text,int,int,int)
FROM PUBLIC,anon,authenticated,service_role,smartcampus_workspace_api;
GRANT EXECUTE ON FUNCTION smartcampus_private.assistant_axforge_prod_reserve(uuid,text,text,text,text,bigint,bigint,text,text,int,int),
  smartcampus_private.assistant_axforge_prod_mark(uuid,text,text,text,text,bigint,bigint,text,text),
  smartcampus_private.assistant_axforge_prod_settle(uuid,text,int,int,int) TO smartcampus_workspace_api;

CREATE FUNCTION smartcampus_private.assistant_axforge_prod_publication_check(
 p_operation uuid,p_digest text,p_deployment text,p_sha text,p_tenant text,p_issue bigint,p_revoke bigint,p_source text)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
BEGIN
 IF smartcampus_private.assistant_axforge_prod_gate(p_operation,p_digest,p_deployment,p_sha,p_tenant,p_issue,p_revoke,p_source)
    IS NULL THEN RETURN false; END IF;
 RETURN EXISTS(SELECT FROM smartcampus_private.axforge_prod_period_charge c WHERE c.operation=p_operation
               AND c.proof=p_digest AND c.status='marked' AND c.marked_at IS NOT NULL FOR SHARE);
END
$$;

CREATE FUNCTION smartcampus_private.assistant_axforge_prod_history(p_operation uuid,p_message uuid,p_outcome text)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE op smartcampus_private.assistant_operations%ROWTYPE;
BEGIN
 IF current_setting('role',true) IS DISTINCT FROM 'smartcampus_workspace_api' OR auth.uid() IS NULL
    OR NOT coalesce(public.current_user_has_active_consent(),false)
    OR p_outcome IS NULL OR p_outcome NOT IN('grounded','partial','conflict','missing','clarify','social')
 THEN RETURN 'operation_conflict'; END IF;
 PERFORM pg_advisory_xact_lock(11706031,1);
 SELECT o.* INTO op FROM smartcampus_private.assistant_operations o
 JOIN smartcampus_private.assistant_attempts a ON a.operation_id=o.id
 WHERE o.id=p_operation AND o.owner_key=auth.uid() AND o.state='succeeded' AND o.message_id=p_message
   AND a.provider='axforge' AND a.model='qwen3.8-27b' AND a.status='succeeded' AND a.dispatch_marked_at IS NOT NULL
   AND EXISTS(SELECT FROM smartcampus_private.axforge_prod_period_charge c WHERE c.operation=o.id
              AND c.status='succeeded' AND c.marked_at=a.dispatch_marked_at
              AND c.actual_input=a.input_tokens AND c.actual_output=a.output_tokens)
 FOR UPDATE OF o;
 IF NOT FOUND OR NOT EXISTS(SELECT FROM smartcampus_private.workspace_requests r WHERE r.owner_key=op.owner_key
        AND r.operation_id=op.operation_key AND r.fingerprint=op.request_fingerprint
        AND r.result='{"assistant":true,"pending":true}'::jsonb)
   OR NOT smartcampus_private.assistant_synthetic_fixture_allowed(op.document_id)
   OR NOT EXISTS(SELECT FROM public.messages m WHERE m.id=p_message AND m.owner_key=op.owner_key
        AND m.thread_id=op.thread_id AND m.role='assistant' AND m.deleted_at IS NULL
        AND (CASE WHEN p_outcome IN('grounded','partial','conflict') THEN m.answer_kind='grounded'
           AND m.citation_count>0 AND (SELECT count(*) FROM public.message_citations ct
                         WHERE ct.message_id=m.id AND ct.owner_key=op.owner_key AND ct.document_id=op.document_id)=m.citation_count
         ELSE m.answer_kind='insufficient' AND m.citation_count=0 END))
 THEN RETURN 'operation_conflict'; END IF;
 INSERT INTO smartcampus_private.assistant_message_metadata(message_id,owner_key,thread_id,document_id,provider,model,outcome)
 VALUES(p_message,op.owner_key,op.thread_id,op.document_id,'axforge','qwen3.8-27b',p_outcome)
 ON CONFLICT(message_id) DO NOTHING;
 IF NOT FOUND THEN RETURN 'operation_conflict'; END IF;
 RETURN 'ok';
END
$$;
REVOKE ALL ON FUNCTION smartcampus_private.assistant_axforge_prod_publication_check(uuid,text,text,text,text,bigint,bigint,text),
 smartcampus_private.assistant_axforge_prod_history(uuid,uuid,text) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION smartcampus_private.assistant_axforge_prod_publication_check(uuid,text,text,text,text,bigint,bigint,text),
 smartcampus_private.assistant_axforge_prod_history(uuid,uuid,text) TO smartcampus_workspace_api;
-- Guard the offer too: never invite acceptance of a revoked/missing proof.
CREATE FUNCTION smartcampus_private.assistant_axforge_prod_offer(p_digest text,p_deployment text,p_sha text,p_tenant text)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE item smartcampus_private.axforge_prod_synthetic_review%ROWTYPE;
BEGIN
 IF current_setting('role',true) IS DISTINCT FROM 'smartcampus_workspace_api' OR auth.uid() IS NULL
   OR NOT coalesce(public.current_user_has_active_consent(),false) THEN RETURN false; END IF;
 SELECT * INTO item FROM smartcampus_private.axforge_prod_synthetic_review
   WHERE digest=p_digest AND deployment=p_deployment AND build_sha=p_sha AND tenant=p_tenant
   AND owner_key=auth.uid() AND NOT disabled FOR SHARE;
 IF NOT FOUND THEN RETURN false; END IF;
 RETURN smartcampus_private.assistant_synthetic_fixture_allowed(item.document_id)
    AND clock_timestamp()<to_timestamp((item.manifest::jsonb->>'expires_at')::bigint)
    AND EXISTS(SELECT FROM smartcampus_private.axforge_prod_account_baseline
               WHERE singleton AND account_tag=item.manifest::jsonb->>'account_tag');
END
$$;
REVOKE ALL ON FUNCTION smartcampus_private.assistant_axforge_prod_offer(text,text,text,text)
 FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION smartcampus_private.assistant_axforge_prod_offer(text,text,text,text)
 TO smartcampus_workspace_api;
-- Discover only the active login's exact declared synthetic slot. Revocation
-- tombstones carry no proof bytes, and cannot become a second provider route.
CREATE FUNCTION smartcampus_private.assistant_axforge_prod_discover(p_deployment text)
RETURNS TABLE(disabled boolean,capsule text,sequence bigint,manifest text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path='' AS $$
 SELECT r.disabled,
   CASE WHEN NOT r.disabled THEN r.signed_capsule END,
   CASE WHEN NOT r.disabled THEN r.authority_sequence END,
   CASE WHEN NOT r.disabled THEN r.manifest END
 FROM smartcampus_private.axforge_prod_synthetic_review r
 WHERE current_setting('role',true)='smartcampus_workspace_api' AND auth.uid() IS NOT NULL
   AND smartcampus_private.workspace_access_status()='active' AND r.owner_key=auth.uid()
   AND r.deployment=p_deployment
   AND EXISTS(SELECT FROM smartcampus_private.assistant_config c WHERE c.config_key=1 AND c.rollout='allowlist')
$$;
REVOKE ALL ON FUNCTION smartcampus_private.assistant_axforge_prod_discover(text) FROM PUBLIC,anon,authenticated,service_role;
GRANT EXECUTE ON FUNCTION smartcampus_private.assistant_axforge_prod_discover(text) TO smartcampus_workspace_api;

CREATE FUNCTION smartcampus_private.assistant_axforge_prod_freeze_review() RETURNS trigger
LANGUAGE plpgsql SET search_path='' AS $$
BEGIN
  IF (to_jsonb(OLD)-'disabled') IS DISTINCT FROM (to_jsonb(NEW)-'disabled')
       OR OLD.disabled AND NOT NEW.disabled THEN RAISE EXCEPTION 'immutable_axforge_review'; END IF;
  RETURN NEW;
END
$$;
REVOKE ALL ON FUNCTION smartcampus_private.assistant_axforge_prod_freeze_review()
 FROM PUBLIC,anon,authenticated,service_role,smartcampus_workspace_api;
CREATE TRIGGER assistant_axforge_prod_review_freeze
 BEFORE UPDATE ON smartcampus_private.axforge_prod_synthetic_review FOR EACH ROW
 EXECUTE FUNCTION smartcampus_private.assistant_axforge_prod_freeze_review();
COMMIT;
