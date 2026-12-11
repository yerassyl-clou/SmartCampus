-- Run with psql -X --set=action=tighten|verify|rollback. See README.md.
\set ON_ERROR_STOP on
\if :{?action}
\else
\set action invalid
\endif

BEGIN;
SET LOCAL search_path = pg_catalog;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';
SELECT pg_advisory_xact_lock(hashtextextended('smartcampus.public.rls_auto_enable()', 0)) AS acl_lock \gset
SELECT set_config('smartcampus.rls_acl_action', :'action', true) AS acl_action \gset

DO $acl$
DECLARE
    action text := current_setting('smartcampus.rls_acl_action');
    function_oid oid := to_regprocedure('public.rls_auto_enable()');
    original_acl constant text[] := ARRAY['=X/postgres', 'postgres=X/postgres'];
    narrowed_acl constant text[] := ARRAY['postgres=X/postgres'];
    before_acl text[];
    after_acl text[];
    expect_public boolean;
BEGIN
    IF action NOT IN ('tighten', 'verify', 'rollback') THEN
        RAISE EXCEPTION 'Set action to tighten, verify or rollback';
    END IF;
    IF current_user <> 'postgres' OR session_user <> 'postgres' THEN
        RAISE EXCEPTION 'Connect as the postgres function owner';
    END IF;
    IF NOT EXISTS (
        SELECT FROM pg_proc AS fn
        JOIN pg_event_trigger AS trigger ON trigger.evtfoid = fn.oid
        WHERE fn.oid = function_oid AND fn.proowner = 'postgres'::regrole
            AND fn.prorettype = 'event_trigger'::regtype AND fn.prokind = 'f'
            AND trigger.evtname = 'ensure_rls' AND trigger.evtevent = 'ddl_command_end'
            AND trigger.evtenabled IN ('O', 'A')
    ) THEN
        RAISE EXCEPTION 'Expected postgres-owned public.rls_auto_enable() bound to enabled ensure_rls';
    END IF;
    IF to_regclass('public.__smartcampus_final05_rls_probe') IS NOT NULL THEN
        RAISE EXCEPTION 'Probe name is already in use';
    END IF;

    SELECT ARRAY(SELECT entry::text FROM unnest(coalesce(proacl, acldefault('f', proowner))) AS entry
                 ORDER BY entry::text COLLATE "C")
    INTO before_acl FROM pg_proc WHERE oid = function_oid;

    IF action = 'tighten' AND before_acl = original_acl THEN
        REVOKE EXECUTE ON FUNCTION public.rls_auto_enable() FROM PUBLIC, anon, authenticated;
    ELSIF action = 'rollback' AND before_acl = narrowed_acl THEN
        GRANT EXECUTE ON FUNCTION public.rls_auto_enable() TO PUBLIC;
    ELSIF action <> 'verify' OR before_acl <> narrowed_acl THEN
        RAISE EXCEPTION 'Unexpected starting ACL for %: %', action, before_acl;
    END IF;

    SELECT ARRAY(SELECT entry::text FROM unnest(proacl) AS entry ORDER BY entry::text COLLATE "C")
    INTO after_acl FROM pg_proc WHERE oid = function_oid;

    expect_public := action = 'rollback';
    IF after_acl <> (CASE WHEN expect_public THEN original_acl ELSE narrowed_acl END)
        OR has_function_privilege('anon', function_oid, 'EXECUTE') IS DISTINCT FROM expect_public
        OR has_function_privilege('authenticated', function_oid, 'EXECUTE') IS DISTINCT FROM expect_public
        OR has_function_privilege('service_role', function_oid, 'EXECUTE') IS DISTINCT FROM expect_public
        OR NOT has_function_privilege('postgres', function_oid, 'EXECUTE') THEN
        RAISE EXCEPTION 'Unexpected resulting ACL or inherited EXECUTE for %: %', action, after_acl;
    END IF;
    RAISE NOTICE 'Function ACL % -> %', before_acl, after_acl;
END
$acl$;

SAVEPOINT rls_probe;
CREATE TABLE public.__smartcampus_final05_rls_probe (id integer);
DO $probe$
BEGIN
    IF NOT EXISTS (
        SELECT FROM pg_class
        WHERE oid = 'public.__smartcampus_final05_rls_probe'::regclass AND relrowsecurity
    ) THEN
        RAISE EXCEPTION 'The probe table did not acquire RLS automatically';
    END IF;
END
$probe$;
ROLLBACK TO SAVEPOINT rls_probe;
DO $cleanup$
BEGIN
    IF to_regclass('public.__smartcampus_final05_rls_probe') IS NOT NULL THEN
        RAISE EXCEPTION 'The probe table still exists';
    END IF;
END
$cleanup$;
COMMIT;
\echo RLS probe passed and its table was rolled back.
