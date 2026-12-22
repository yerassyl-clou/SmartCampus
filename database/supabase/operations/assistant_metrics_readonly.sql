-- Run only in an authorized read-only SQL session after verifying environment.
-- Independent of existing product views, CSV, DAU/MAU, and Groq usage ledger.
-- Replace the cutoff and lookback with fixed agreed timestamps for comparison.
BEGIN READ ONLY;
SET LOCAL statement_timeout = '4s';
WITH bounds AS (
  SELECT statement_timestamp() - interval '24 hours' AS from_at,
         statement_timestamp() AS until_at
),
per_route AS (
  -- Technical usage includes synthetic smoke and unresolved attempts.
  SELECT a.provider, a.model, count(*) AS attempts,
         count(*) FILTER (WHERE a.status='succeeded') AS successful_attempts,
         count(*) FILTER (WHERE a.status='uncertain') AS uncertain_attempts,
         count(*) FILTER (WHERE EXISTS (
             SELECT 1 FROM smartcampus_private.assistant_attempts previous
             WHERE previous.operation_id=a.operation_id
               AND previous.attempt_no<a.attempt_no
               AND previous.dispatch_marked_at IS NOT NULL
         )) AS fallback_attempts,
         count(*) FILTER (WHERE a.input_tokens IS NULL OR a.output_tokens IS NULL) AS missing_token_usage,
         sum(a.input_tokens) AS known_input_tokens, sum(a.output_tokens) AS known_output_tokens,
         sum(a.reserved_units) FILTER (WHERE a.provider='cloudflare') AS reserved_neurons,
         sum(a.actual_units) FILTER (WHERE a.provider='cloudflare') AS estimated_neurons_from_reported_tokens,
         percentile_cont(0.5) WITHIN GROUP (ORDER BY a.latency_ms)
           FILTER (WHERE a.latency_ms IS NOT NULL) AS p50_ms,
         percentile_cont(0.95) WITHIN GROUP (ORDER BY a.latency_ms)
           FILTER (WHERE a.latency_ms IS NOT NULL) AS p95_ms
  FROM smartcampus_private.assistant_attempts a, bounds b
  WHERE a.dispatch_marked_at >= b.from_at AND a.dispatch_marked_at < b.until_at
  GROUP BY a.provider,a.model
),
student_ops AS (
  -- These counters are scoped to ordinary verified members and mean new
  -- feature operation state, not the legacy count of active students.
  SELECT count(*) AS operations, count(*) FILTER (WHERE o.state='succeeded') AS completed,
         count(*) FILTER (WHERE o.state='uncertain') AS uncertain
  FROM smartcampus_private.assistant_operations o
  JOIN sc_analytics.members m ON m.owner_key = o.owner_key
  CROSS JOIN bounds b
  WHERE o.created_at >= b.from_at AND o.created_at < b.until_at
)
SELECT b.from_at, b.until_at,
       (SELECT to_jsonb(s) FROM student_ops s) AS product_operations,
       COALESCE((SELECT jsonb_agg(to_jsonb(p) ORDER BY p.provider,p.model) FROM per_route p),'[]'::jsonb)
         AS technical_provider_attempts,
       (SELECT count(*) FROM smartcampus_private.assistant_attempts a
        WHERE a.dispatch_marked_at IS NULL AND a.sent_at >= b.from_at AND a.sent_at < b.until_at)
         AS unmarked_holds_not_dispatched
FROM bounds b;
ROLLBACK;
