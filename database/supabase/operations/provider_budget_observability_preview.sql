-- Opt-in operations artifact: deploy ONLY on the verified isolated SmartCampus Preview.
-- A reader is provisioned through the operator's existing credential workflow.
-- This is not a migration, not an admission gate, and never updates product metrics.
BEGIN;
SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '4s';
DO $release$
DECLARE reader pg_catalog.pg_roles%ROWTYPE;
BEGIN
  IF current_setting('smartcampus.ops_analytics_target', true) IS DISTINCT FROM 'isolated_preview'
     OR pg_catalog.to_regrole('sc_assistant_preview_login') IS NULL THEN
    RAISE EXCEPTION 'Expected the independently verified SmartCampus Preview database';
  END IF;
  SELECT * INTO STRICT reader FROM pg_catalog.pg_roles
  WHERE rolname = 'smartcampus_provider_budget_preview_reader';
  IF NOT reader.rolcanlogin OR reader.rolinherit OR reader.rolsuper OR
     reader.rolcreaterole OR reader.rolcreatedb OR reader.rolreplication OR reader.rolbypassrls OR
     EXISTS (SELECT 1 FROM pg_catalog.pg_auth_members WHERE member = reader.oid) THEN
    RAISE EXCEPTION 'Expected the dedicated unprivileged, non-member login';
  END IF;
END
$release$;

CREATE SCHEMA sc_provider_budget_preview;
REVOKE ALL ON SCHEMA sc_provider_budget_preview FROM PUBLIC, anon, authenticated, service_role;

-- The sole reporting receipt per provider/scope/dimension follows the one-account
-- per-provider release policy. Writer is a trusted operator/collector, never
-- the Grafana login, generating request, or production browser. No account IDs.
CREATE TABLE sc_provider_budget_preview.observed_limits (
  provider text NOT NULL CHECK (provider IN ('groq','cloudflare','openrouter','gemini','zai','axforge')),
  scope text NOT NULL CHECK (scope IN ('provider_account','ordinary_app','assistant_app')),
  dimension text NOT NULL CHECK (dimension IN
    ('rpd','rpm','tpm','tpd','neurons_per_day','grant_tokens','concurrency')),
  observed_at timestamptz NOT NULL,
  usable_until timestamptz NOT NULL CHECK (usable_until > observed_at AND
    usable_until <= observed_at + interval '15 minutes'),
  window_start timestamptz,
  window_end timestamptz,
  hard_zero_cost boolean NOT NULL,
  consumption_known boolean NOT NULL,
  limit_units bigint NOT NULL CHECK (limit_units > 0 AND limit_units <= 1000000000000),
  remaining_units bigint CHECK (remaining_units >= 0 AND remaining_units <= limit_units),
  CHECK (window_end IS NULL OR window_end > observed_at),
  CHECK (window_start IS NULL OR window_start <= observed_at),
  CHECK (dimension <> 'grant_tokens' OR
     (window_start IS NOT NULL AND window_end IS NOT NULL)),
  CHECK (consumption_known = (remaining_units IS NOT NULL)),
  PRIMARY KEY (provider, scope, dimension)
);
ALTER TABLE sc_provider_budget_preview.observed_limits ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON sc_provider_budget_preview.observed_limits FROM
  PUBLIC, anon, authenticated, service_role, smartcampus_provider_budget_preview_reader;

-- For exact status coverage after the normalized producer is implemented.
-- Hourly rows must be replacement totals, not repeated additive log pulls.
-- Neither absence nor one event is proof of an entire hour's coverage.
CREATE TABLE sc_provider_budget_preview.http_429_hourly (
  provider text NOT NULL CHECK (provider IN ('groq','cloudflare','openrouter','gemini','zai','axforge')),
  lane text NOT NULL CHECK (lane IN ('ordinary_chat','full_syllabus')),
  hour_start timestamptz NOT NULL CHECK (hour_start = date_trunc('hour',hour_start,'UTC')),
  http_429_count bigint NOT NULL CHECK (http_429_count BETWEEN 0 AND 1000000),
  complete boolean NOT NULL,
  PRIMARY KEY (provider, lane, hour_start)
);
ALTER TABLE sc_provider_budget_preview.http_429_hourly ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON sc_provider_budget_preview.http_429_hourly FROM
  PUBLIC, anon, authenticated, service_role, smartcampus_provider_budget_preview_reader;

-- Freeze the vocabulary. No labels derived from a caller, account, model
-- response, URL, policy note, exception, source text, or credential.
CREATE VIEW sc_provider_budget_preview.limit_status WITH (security_barrier = true) AS
WITH cut AS (SELECT statement_timestamp() AS sampled_at), expected(provider, scope, dimensions) AS (VALUES
  ('groq','provider_account',ARRAY['rpd','rpm','tpm','tpd']),
  ('groq','ordinary_app',ARRAY['rpd','rpm','tpm','tpd']),
  ('cloudflare','provider_account',ARRAY['rpm','neurons_per_day']),
  ('cloudflare','assistant_app',ARRAY['rpd','rpm','neurons_per_day']),
  ('openrouter','provider_account',ARRAY['rpd','rpm','tpm']),
  ('openrouter','assistant_app',ARRAY['rpd','rpm','tpd']),
  ('gemini','provider_account',ARRAY['rpd','rpm','tpm','tpd']),
  ('gemini','assistant_app',ARRAY['rpd','rpm','tpm','tpd']),
  ('zai','provider_account',ARRAY['rpd','rpm','tpm','tpd','concurrency']),
  ('zai','assistant_app',ARRAY['rpd','rpm','tpm','tpd','concurrency']),
  ('axforge','provider_account',ARRAY['rpm','grant_tokens','concurrency']),
  ('axforge','assistant_app',ARRAY['rpm','grant_tokens','concurrency'])
), state AS (
  SELECT e.provider,e.scope,d.dimension,cut.sampled_at,x.observed_at,x.window_start,x.window_end,
         x.limit_units,x.remaining_units,
         CASE WHEN x.provider IS NULL THEN 'unverified'
              WHEN x.observed_at > cut.sampled_at OR x.usable_until <= cut.sampled_at OR
                   x.window_end <= cut.sampled_at THEN 'stale'
              WHEN NOT x.hard_zero_cost THEN 'no_free_hard_stop'
              WHEN NOT x.consumption_known THEN 'remaining_unknown'
              ELSE 'observed' END AS evidence
  FROM expected e CROSS JOIN LATERAL unnest(e.dimensions) d(dimension)
  CROSS JOIN cut LEFT JOIN sc_provider_budget_preview.observed_limits x
    ON (e.provider,e.scope,d.dimension) = (x.provider,x.scope,x.dimension)
)
SELECT 'preview'::text AS environment, provider, scope, dimension, sampled_at,
       observed_at, window_start, window_end,
       CASE WHEN evidence IN ('observed','remaining_unknown') THEN limit_units END AS limit_units,
       CASE WHEN evidence = 'observed' THEN limit_units - remaining_units END AS reported_window_debit,
       CASE WHEN evidence = 'observed' THEN remaining_units END AS remaining_units,
       evidence
FROM state;

-- Operative Assistant allowance uses the current application policies and
-- includes unsettled reservations. It is NOT provider/organization headroom.
-- Attestations for newer providers are separate until they have real policy
-- and account-window enforcement; don't manufacture quota on a dormant route.
CREATE VIEW sc_provider_budget_preview.assistant_local_brakes WITH (security_barrier = true) AS
WITH cut AS (SELECT statement_timestamp() AS sampled_at), active AS (
  SELECT p.provider,p.approved AND p.verified_free AND p.privacy_verified AND p.account_verified
                AND p.valid_until > cut.sampled_at AND c.rollout <> 'off'
                AND (NOT p.synthetic_only OR c.rollout = 'allowlist') AS enabled,
         cut.sampled_at,date_trunc('minute',cut.sampled_at,'UTC') AS minute_floor,
         p.requests_minute,p.requests_day,p.input_tokens_minute,p.units_day,
         CASE p.provider WHEN 'openrouter' THEN date_trunc('hour',cut.sampled_at-interval '24 hours','UTC')
           WHEN 'gemini' THEN date_trunc('day',cut.sampled_at,'America/Los_Angeles')
           WHEN 'cloudflare' THEN date_trunc('day',cut.sampled_at,'UTC') END AS daily_from,
         CASE WHEN p.provider='cloudflare' THEN 'neurons' ELSE 'combined_tokens' END AS metric
  FROM smartcampus_private.assistant_provider_policy p CROSS JOIN cut
  CROSS JOIN smartcampus_private.assistant_config c
  WHERE p.provider IN ('cloudflare','openrouter','gemini') AND c.config_key=1
), caps AS (
  SELECT a.provider,a.sampled_at,a.enabled,dim.dimension,dim.resource,dim.first_bucket,dim.capacity
  FROM active a CROSS JOIN LATERAL (VALUES
    ('rpm','requests_minute',a.minute_floor-interval '1 minute',
      CASE WHEN a.provider='openrouter' AND a.requests_minute IS NOT NULL
        THEN least(20,a.requests_minute) ELSE a.requests_minute END::bigint),
    ('rpd','requests',a.daily_from,
      CASE WHEN a.provider='openrouter' AND a.requests_day IS NOT NULL
        THEN least(50,a.requests_day) ELSE a.requests_day END::bigint),
    ('input_tpm','input_tokens_minute',a.minute_floor-interval '1 minute',a.input_tokens_minute::bigint),
    (CASE WHEN a.metric='neurons' THEN 'neurons_per_day' ELSE 'tpd' END,a.metric,a.daily_from,
      CASE WHEN a.provider='cloudflare' AND a.units_day IS NOT NULL
        THEN least(9000,a.units_day) ELSE a.units_day END)
  ) dim(dimension,resource,first_bucket,capacity)
  WHERE dim.capacity IS NOT NULL
)
SELECT 'preview'::text AS environment, c.provider, 'assistant_app'::text AS scope,
       c.dimension,c.sampled_at,c.first_bucket,c.capacity AS local_cap,
       coalesce(usage.held,0) AS held_units,
       CASE WHEN c.enabled THEN greatest(c.capacity-coalesce(usage.held,0),0) END AS local_headroom,
       CASE WHEN c.enabled THEN 'application_only' ELSE 'route_off' END AS evidence
FROM caps c CROSS JOIN LATERAL (
  SELECT sum(u.reserved_units)::bigint AS held
  FROM smartcampus_private.assistant_usage_daily u
  WHERE u.provider=c.provider AND u.resource=c.resource
    AND u.window_start>=c.first_bucket AND u.window_start<=c.sampled_at
) usage;

-- 24h Preview technical rollup, not DAU/MAU, not billing, not deployment agnostic.
-- Date conventions and the ordinary legacy counted predicate mirror PR #117
-- 1807187 (20261222111546 and 20261220151735); recheck on quota changes.
-- A dispatch marker proves the app entered the send path, not receipt by an
-- external server; unknown settlements preserve the reserve in the real ledger.
CREATE VIEW sc_provider_budget_preview.dispatch_24h WITH (security_barrier = true) AS
WITH cut AS (SELECT statement_timestamp() AS sampled_at), aa AS (
  SELECT a.provider,count(*) AS marked_dispatches,
    count(*) FILTER (WHERE a.status='succeeded') AS recorded_success,
    count(*) FILTER (WHERE a.input_tokens IS NULL OR a.output_tokens IS NULL) AS unknown_usage,
    (sum(a.input_tokens) FILTER (WHERE a.input_tokens IS NOT NULL AND a.output_tokens IS NOT NULL))::bigint AS known_input,
    (sum(a.output_tokens) FILTER (WHERE a.input_tokens IS NOT NULL AND a.output_tokens IS NOT NULL))::bigint AS known_output,
    count(*) FILTER (WHERE a.status='rejected' AND a.error_class='rate_limit') AS known_429_minimum,
    count(*) FILTER (WHERE a.status='rejected' AND a.error_class='skipped_billing') AS provider_billing_guard_rejects
  FROM smartcampus_private.assistant_attempts a CROSS JOIN cut
  WHERE a.provider IN ('groq','cloudflare','openrouter','gemini','zai','axforge')
      AND a.dispatch_marked_at >= cut.sampled_at - interval '24 hours'
      AND a.dispatch_marked_at < cut.sampled_at
  GROUP BY a.provider
), ordinary AS (
  SELECT count(*) AS marked_dispatches,
    count(*) FILTER (WHERE l.outcome_code='groq' AND l.state='settled' AND l.charged_tokens>0) AS recorded_success,
    count(*) FILTER (WHERE NOT(coalesce(l.outcome_code,'')='groq' AND l.state='settled' AND l.charged_tokens>0)) AS unknown_usage,
    (sum(l.charged_tokens) FILTER (WHERE l.outcome_code='groq' AND l.state='settled' AND l.charged_tokens>0))::bigint AS known_total,
    nullif(count(*) FILTER (WHERE l.outcome_code='provider_rate_limit'),0) AS known_429_minimum
  FROM public.ai_usage_ledger l CROSS JOIN cut
  WHERE l.send_started_at >= cut.sampled_at - interval '24 hours' AND l.send_started_at < cut.sampled_at
    AND l.state<>'rejected' AND NOT (l.actor_class='registered' AND l.state='settled'
      AND l.charged_tokens=0 AND coalesce(l.outcome_code,'') IN ('local_extractive','groq'))
    AND NOT EXISTS (SELECT 1 FROM smartcampus_private.assistant_attempts a WHERE a.groq_operation_id=l.operation_id)
)
SELECT 'preview'::text AS environment,'full_syllabus'::text AS lane, cut.sampled_at,provider,
       marked_dispatches,recorded_success,unknown_usage,known_input,known_output,
       known_input+known_output AS known_total,known_429_minimum,provider_billing_guard_rejects
FROM cut CROSS JOIN aa
UNION ALL
SELECT 'preview','ordinary_chat',cut.sampled_at,'groq',marked_dispatches,recorded_success,unknown_usage,
       NULL::bigint,NULL::bigint,known_total,known_429_minimum,NULL::bigint
FROM cut CROSS JOIN ordinary;

-- Never attribute local throttles to an upstream provider when no actual
-- attempt exists. Scope only to Assistant operations with an explicit code.
-- Ordinary local HTTP throttles are not fully retained by this ledger.
CREATE VIEW sc_provider_budget_preview.assistant_local_throttles_24h WITH (security_barrier = true) AS
WITH cut AS (SELECT statement_timestamp() AS sampled_at), classes(reason) AS (VALUES
  ('assistant_daily_limit'),('assistant_rate_limit'),('provider_daily_limit'),('provider_minute_limit'))
SELECT 'preview'::text AS environment, 'full_syllabus'::text AS lane, cut.sampled_at, c.reason,
       count(o.id) AS recorded_local_throttles
FROM cut CROSS JOIN classes c LEFT JOIN smartcampus_private.assistant_operations o
  ON o.created_at >= cut.sampled_at-interval '24 hours' AND o.created_at < cut.sampled_at
    AND o.state='failed' AND o.error_class=c.reason
    AND o.first_sent_at IS NULL
GROUP BY cut.sampled_at,c.reason;

-- Exact observed upstream HTTP 429 only: 24 complete UTC hours, with NULL if
-- calibration is incomplete and with lower-bound normalization kept separate.
CREATE VIEW sc_provider_budget_preview.upstream_429 WITH (security_barrier = true) AS
WITH cut AS (SELECT date_trunc('hour',statement_timestamp(),'UTC') AS into_hour),
expected(provider,lane) AS (VALUES
  ('groq','ordinary_chat'),('cloudflare','ordinary_chat'),('openrouter','ordinary_chat'),
  ('gemini','ordinary_chat'),('zai','ordinary_chat'),('axforge','ordinary_chat'),
  ('groq','full_syllabus'),('cloudflare','full_syllabus'),('openrouter','full_syllabus'),
  ('gemini','full_syllabus'),('zai','full_syllabus'),('axforge','full_syllabus'))
SELECT 'preview'::text AS environment,e.provider,e.lane,cut.into_hour-interval '24 hours' AS window_start,
       cut.into_hour AS window_end,count(*) FILTER (WHERE b.complete) AS covered_hours,
       CASE WHEN count(*) FILTER (WHERE b.complete)=24 THEN sum(b.http_429_count)::bigint END AS exact_http_429
FROM expected e CROSS JOIN cut LEFT JOIN sc_provider_budget_preview.http_429_hourly b
 ON (b.provider,b.lane)=(e.provider,e.lane)
    AND b.hour_start >= cut.into_hour-interval '24 hours' AND b.hour_start < cut.into_hour
GROUP BY e.provider,e.lane,cut.into_hour;

REVOKE ALL ON ALL TABLES IN SCHEMA sc_provider_budget_preview FROM PUBLIC, anon, authenticated, service_role;
GRANT USAGE ON SCHEMA sc_provider_budget_preview TO smartcampus_provider_budget_preview_reader;
GRANT SELECT ON sc_provider_budget_preview.limit_status,sc_provider_budget_preview.assistant_local_brakes,
  sc_provider_budget_preview.dispatch_24h,sc_provider_budget_preview.assistant_local_throttles_24h,
  sc_provider_budget_preview.upstream_429 TO smartcampus_provider_budget_preview_reader;
COMMIT;
