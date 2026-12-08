-- Run as the first command in the restore transaction on a new isolated project.
DO $restore_target$
BEGIN
    IF current_database() <> 'postgres' OR current_user <> 'postgres' THEN
        RAISE EXCEPTION 'Expected the staged restore database and postgres operator';
    END IF;
    IF EXISTS (
        SELECT FROM pg_catalog.pg_class AS relation
        JOIN pg_catalog.pg_namespace AS namespace ON namespace.oid = relation.relnamespace
        WHERE namespace.nspname = 'public' AND relation.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
    ) OR pg_catalog.to_regclass('supabase_migrations.schema_migrations') IS NOT NULL THEN
        RAISE EXCEPTION 'Restore target has public objects or an application migration ledger';
    END IF;
    IF EXISTS (SELECT FROM auth.users) OR EXISTS (SELECT FROM auth.identities)
        OR EXISTS (SELECT FROM auth.sessions) OR EXISTS (SELECT FROM storage.buckets)
        OR EXISTS (SELECT FROM storage.objects) THEN
        RAISE EXCEPTION 'Restore target has Auth or Storage records';
    END IF;
END
$restore_target$;
