-- Single aggregate for an authorized read-only operations session, after
-- 20261223112000. Run separately per environment. No identifiers or user data.
-- This measures database ceilings, not the live organization balance or proof
-- that the backend key matches. Keep provider headers separate. See
-- smartcampus_private.ordinary_groq_gate for the locked admission decision.
WITH cut AS (
  SELECT statement_timestamp() AS ts,
         (statement_timestamp() AT TIME ZONE 'Asia/Almaty')::date AS day
), policy AS (
  SELECT cut.*,
         CASE WHEN p.enforced IS NOT TRUE THEN 'off'
              WHEN NOT p.free_no_paid_verified OR NOT p.ordinary_privacy_verified OR p.account_tag IS NULL
                OR p.production_deployment_id IS NULL OR p.production_git_sha IS NULL
                OR p.production_ref IS NULL OR p.production_key_sha256 IS NULL
                OR p.evidence_sha256 IS NULL OR p.verified_at IS NULL OR p.verified_at > ts
                OR p.valid_until IS NULL OR p.valid_until <= ts + interval '12 seconds'
                OR p.verified_rpd IS NULL OR p.verified_rpm IS NULL
                OR p.verified_tpd IS NULL OR p.verified_tpm IS NULL
                OR p.external_rpd_bound IS NULL OR p.external_rpm_bound IS NULL
                OR p.external_tpd_bound IS NULL OR p.external_tpm_bound IS NULL
                THEN 'unverified'
              ELSE 'current' END AS proof,
         greatest(0,least(90,p.verified_rpd)-p.external_rpd_bound) AS rpd,
         greatest(0,least(4,p.verified_rpm)-p.external_rpm_bound) AS rpm,
         greatest(0,least(165000,p.verified_tpd)-p.external_tpd_bound) AS tpd,
         greatest(0,least(6000,p.verified_tpm)-p.external_tpm_bound) AS tpm
  FROM cut LEFT JOIN smartcampus_private.ordinary_groq_policy p ON p.singleton
), counted AS (
  SELECT coalesce(l.dispatch_almaty_day,(l.send_started_at AT TIME ZONE 'Asia/Almaty')::date,
                  l.almaty_day) = cut.day AS today,
         l.actor_class='registered' AS registered,
         l.state='reserved' OR l.send_started_at >= cut.ts - interval '80 seconds' AS in_minute,
         greatest(l.reserved_tokens,l.charged_tokens) AS held_tokens,
         l.state, l.outcome_code, l.charged_tokens,
         l.send_started_at >= cut.ts - interval '24 hours' AS actual_mark_24h
  FROM public.ai_usage_ledger l CROSS JOIN cut
  WHERE smartcampus_private.ai_counted(l)
    AND ((l.state='reserved' AND l.reservation_expires_at>cut.ts)
         OR l.send_started_at >= cut.ts - interval '24 hours 20 seconds')
), breaker AS (
  SELECT CASE WHEN EXISTS (
     SELECT 1 FROM public.ai_usage_ledger l CROSS JOIN cut
     WHERE l.send_started_at >= cut.ts - interval '24 hours 2 minutes 20 seconds'
       AND greatest(l.send_started_at,coalesce(l.settled_at,l.send_started_at)) >= cut.ts - interval '24 hours 20 seconds'
       AND (l.state='uncertain' OR l.outcome_code IN ('provider_rate_limit','provider_protocol_rejected'))
  ) THEN 'frozen' WHEN EXISTS (
     SELECT 1 FROM public.ai_usage_ledger l CROSS JOIN cut
     WHERE l.send_started_at >= cut.ts - interval '24 hours 2 minutes 20 seconds'
       AND greatest(l.send_started_at,coalesce(l.settled_at,l.send_started_at)) >= cut.ts - interval '24 hours 20 seconds'
       AND l.state='sending'
  ) THEN 'in_flight' ELSE 'clear' END AS circuit
), totals AS (
  SELECT count(*) FILTER (WHERE today) AS global_today,
         count(*) FILTER (WHERE today AND registered) AS registered_today,
         count(*) AS held_24h, count(*) FILTER (WHERE in_minute) AS held_60s,
         coalesce(sum(held_tokens),0) AS held_tokens_24h,
         coalesce(sum(held_tokens) FILTER (WHERE in_minute),0) AS held_tokens_60s,
         count(*) FILTER (WHERE state='reserved') AS pending_holds,
         count(*) FILTER (WHERE state<>'reserved' AND actual_mark_24h) AS marked_sends_24h,
         count(*) FILTER (WHERE state='settled' AND outcome_code='groq' AND charged_tokens>0 AND actual_mark_24h)
           AS settled_success_24h,
         sum(charged_tokens) FILTER (WHERE state='settled' AND charged_tokens>0 AND actual_mark_24h)
           AS known_tokens_24h,
         count(*) FILTER (WHERE state IN ('uncertain','sending') AND actual_mark_24h) AS unknown_usage_24h,
         count(*) FILTER (WHERE outcome_code='provider_rate_limit' AND actual_mark_24h) AS recorded_upstream_429_24h,
         count(*) FILTER (WHERE outcome_code='provider_protocol_rejected' AND actual_mark_24h)
           AS recorded_protocol_rejections_24h
  FROM counted
)
SELECT ts AS sampled_at, day AS almaty_day, proof, circuit, totals.*,
       CASE WHEN proof='current' THEN rpd END AS global_cap,
       CASE WHEN proof='current' THEN rpd END AS registered_cap,
       CASE WHEN proof='current' AND circuit='clear' THEN greatest(0,rpd-held_24h) END AS rolling_requests_left_24h,
       CASE WHEN proof='current' AND circuit='clear' THEN greatest(0,rpm-held_60s) END AS rolling_requests_left_60s,
       CASE WHEN proof='current' AND circuit='clear' THEN greatest(0,tpd-held_tokens_24h) END AS rolling_tokens_left_24h,
       CASE WHEN proof='current' AND circuit='clear' THEN greatest(0,tpm-held_tokens_60s) END AS rolling_tokens_left_60s
FROM policy CROSS JOIN totals CROSS JOIN breaker;
