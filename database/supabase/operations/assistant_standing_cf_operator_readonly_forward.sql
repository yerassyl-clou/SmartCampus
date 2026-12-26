BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='10s';
SET LOCAL smartcampus.standing_cf_operator_readonly_install_ref='xfixvobhhzdvxajjwjlj';
SELECT pg_advisory_xact_lock(11706031,1);
DO $readonly_operator$
DECLARE
 target regprocedure := to_regprocedure('smartcampus_private.read_standing_cf_operator_v2()');
 old_expr text := 'and smartcampus_personal.lane_open(''cloudflare'')';
 new_expr text := 'and exists(select 1 from smartcampus_personal.lane_control lc where lc.provider=''cloudflare'' and not lc.paused)';
 old_hash text := '0df9bd36d63e88ae840971b218fb70ca8478abe42f0d946d773d81885a5ade82';
 new_hash text := 'ab3ce778c4beb06921df48758b36601e1b80d7425395a8b835989769aeea3f8a';
 acl_hash text := '8fd1acee8932768d8a7fd6e8288dd048cfed0e8c494f28db38622a45874259c8';
 before_def text;
 after_def text;
 before_meta jsonb;
 after_meta jsonb;
 mode text;
BEGIN
 IF current_setting('smartcampus.standing_cf_operator_readonly_install_ref',true) IS DISTINCT FROM 'xfixvobhhzdvxajjwjlj'
   OR to_regclass('smartcampus_private.production_admission') IS NULL
   OR to_regclass('smartcampus_private.preview_route_receipts') IS NOT NULL
   OR target IS NULL
   OR NOT EXISTS (SELECT 1 FROM smartcampus_private.production_admission WHERE singleton
        AND issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
   OR NOT EXISTS (SELECT 1 FROM smartcampus_private.standing_cf_v2_binding b WHERE singleton
        AND smartcampus_private.standing_cf_v2_mounted(b))
 THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='standing_v2_operator_readonly_exact_prod_required'; END IF;

 SELECT rollout INTO mode FROM smartcampus_private.assistant_config WHERE config_key=1 FOR SHARE;
 IF mode IS DISTINCT FROM 'off' AND NOT coalesce(mode='all' AND EXISTS (
      SELECT 1 FROM smartcampus_private.standing_cf_v2_binding b
      CROSS JOIN smartcampus_personal.activation x
      WHERE b.singleton AND x.singleton AND x.phase='active'
        AND x.allow_cloudflare AND NOT x.allow_groq
        AND x.deployment<>b.deployment_id
        AND NOT smartcampus_private.standing_cf_v2_selected(x.deployment,x.issue_seq,x.revoke_seq)
    ),false)
 THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='standing_v2_operator_readonly_cold_scope_required'; END IF;
 IF EXISTS (SELECT 1 FROM smartcampus_private.standing_cf_v2_days)
    OR EXISTS (SELECT 1 FROM smartcampus_private.standing_cf_v2_invalidations)
    OR EXISTS (SELECT 1 FROM smartcampus_private.assistant_operations WHERE state IN ('pending','sending'))
    OR EXISTS (SELECT 1 FROM smartcampus_private.assistant_attempts WHERE status IN ('reserved','sending'))
    OR EXISTS (SELECT 1 FROM public.ai_usage_ledger WHERE state IN ('reserved','sending'))
 THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='standing_v2_operator_readonly_cold_drained_required'; END IF;

 SELECT pg_get_functiondef(f.oid),
        to_jsonb(f)-'prosrc'-'probin'-'prosqlbody'
 INTO before_def,before_meta
 FROM pg_catalog.pg_proc f WHERE f.oid=target;
 IF encode(sha256(convert_to(before_def,'UTF8')),'hex') IS DISTINCT FROM old_hash
    OR (length(before_def)-length(replace(before_def,old_expr,''))) IS DISTINCT FROM length(old_expr)
    OR (SELECT encode(sha256(convert_to(proacl::text,'UTF8')),'hex') FROM pg_proc WHERE oid=target) IS DISTINCT FROM acl_hash
    OR NOT EXISTS (SELECT 1 FROM pg_proc WHERE oid=target AND proowner='postgres'::regrole
        AND provolatile='s' AND prosecdef AND proconfig=ARRAY['search_path=""'])
 THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='standing_v2_operator_readonly_preimage_mismatch'; END IF;

 after_def:=replace(before_def,old_expr,new_expr);
 IF encode(sha256(convert_to(after_def,'UTF8')),'hex') IS DISTINCT FROM new_hash
 THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='standing_v2_operator_readonly_postimage_mismatch'; END IF;
 EXECUTE after_def;
 SELECT pg_get_functiondef(f.oid),
        to_jsonb(f)-'prosrc'-'probin'-'prosqlbody'
 INTO after_def,after_meta FROM pg_catalog.pg_proc f WHERE f.oid=target;
 IF encode(sha256(convert_to(after_def,'UTF8')),'hex') IS DISTINCT FROM new_hash
    OR after_meta IS DISTINCT FROM before_meta
    OR NOT has_function_privilege('smartcampus_cf_day_v2_writer',target,'EXECUTE')
    OR has_function_privilege('anon',target,'EXECUTE')
    OR has_function_privilege('authenticated',target,'EXECUTE')
    OR has_function_privilege('service_role',target,'EXECUTE')
    OR has_function_privilege('smartcampus_workspace_api',target,'EXECUTE')
 THEN RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='standing_v2_operator_readonly_acl_or_postimage_changed'; END IF;
END $readonly_operator$;
SELECT encode(sha256(convert_to(pg_get_functiondef('smartcampus_private.read_standing_cf_operator_v2()'::regprocedure),'UTF8')),'hex') AS operator_sha,
       encode(sha256(convert_to(proacl::text,'UTF8')),'hex') AS acl_sha
FROM pg_proc WHERE oid='smartcampus_private.read_standing_cf_operator_v2()'::regprocedure;
COMMIT;