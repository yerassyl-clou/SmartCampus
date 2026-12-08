# Supabase Free backup and isolated restore

Supabase Free uses a manual logical backup. A recovery point exists once the database export, applicable configuration and private object bytes have been secured and restored successfully in isolation. Keep the source deployment and production endpoints out of the restore path. [Supabase Free backup guidance](https://supabase.com/kb/faqs/platform/free-plan-backups) · [Supabase CLI backup and restore](https://supabase.com/docs/guides/platform/migrating-within-supabase/backup-restore)

## Capture the source

1. Confirm the approved source project ref, versioned application revision, PostgreSQL major and extensions, existing application migration ledger and expected scope. Record counts for the application tables, Auth users/identities/sessions, Storage buckets/objects and the source catalog state for relevant RLS policies, ACLs and triggers. Record any managed-schema customizations, such as application Storage policies, from their reviewed migrations. Confirm the target project and who can access the encrypted backup location. For separate CLI dumps and Storage copies to represent one recovery point, hold application writes, Auth enrollment, uploads, and cleanup throughout capture. Record the UTC capture start and end.
2. Use a private operator shell, an authorized CLI login for the source project, Supabase CLI 3.5.0, a running Docker daemon, and `psql` compatible with the source and restore target. Check `supabase --version` and `supabase db dump --help` before supplying credentials. The CLI selects the source using an explicit ref from an unlinked backup directory. Provide the source database password with the masked prompt below, keep shell tracing off, and use an approved encrypted directory outside the repository and shared logs. [Supabase CLI v3 target and password handling](https://supabase.com/docs/guides/local-development/cli/migrating-to-v3)

Run this in Bash with `source_ref` and `backup_root` set to the approved source ref and existing encrypted directory. The subshell prints the private backup directory only after completing the export and its SQL checksums. The optional migration history branch runs only when `capture_migration_history=yes` and the source ledger is present.

```bash
(
  set +x
  set -euo pipefail
  umask 077
  : "${source_ref:?Set the approved source ref}" "${backup_root:?Set the encrypted backup directory}"
  backup_dir=$(mktemp -d "$backup_root/smartcampus-supabase.XXXXXXXX")
  read -r -s -p 'Source database password: ' SUPABASE_DB_PASSWORD
  printf '\n'
  test -n "$SUPABASE_DB_PASSWORD"
  export SUPABASE_DB_PASSWORD

  cd "$backup_dir"
  supabase db dump --remote="$source_ref" --role-only --file=roles.sql
  supabase db dump --remote="$source_ref" --file=schema.sql
  supabase db dump --remote="$source_ref" --data-only --use-copy \
    --exclude=storage.buckets_vectors --exclude=storage.vector_indexes --file=data.sql
  sql_files=(roles.sql schema.sql data.sql)
  if [[ ${capture_migration_history:-no} == yes ]]; then
    supabase db dump --remote="$source_ref" --schema supabase_migrations --file=history-schema.sql
    supabase db dump --remote="$source_ref" --schema supabase_migrations --data-only \
      --use-copy --file=history-data.sql
    sql_files+=(history-schema.sql history-data.sql)
  fi
  unset SUPABASE_DB_PASSWORD
  for sql_file in "${sql_files[@]}"; do test -s "$sql_file"; done
  shasum -a 256 "${sql_files[@]}" > SHA256SUMS
  printf 'Database export captured in %s\n' "$backup_dir"
)
```

Confirm all CLI `Target:` readbacks name the approved source. Quarantine an incomplete capture and restart from a new directory. Record only aggregate counts, checksums and a private recovery reference outside the backup. Treat the SQL files as confidential because they can contain application and Auth data. Keep database passwords, role and Auth secrets, project keys, and private paths out of scripts, evidence, console captures and clipboard recordings. The example follows the provider's exclusions for Storage vector tables. If vectors, Vault, encrypted columns, or custom objects in managed schemas are in use, review the provider's separate recovery instructions before treating the export as complete. [Supabase managed-schema and encryption recovery](https://supabase.com/docs/guides/platform/migrating-within-supabase/backup-restore)

### Private Storage

While writes are held, list approved private buckets and all objects through the Storage API or an approved S3-compatible client using privately supplied credentials. Match the paginated inventory to the source counts. Download each object into a separate encrypted directory. Keep a private manifest mapping the bucket and key to its local file, byte count, SHA‑256, content type and ownership or reservation reference. For a confirmed empty source, record a dated zero-object result. Database metadata alone cannot recover the object bytes. [Supabase Storage downloads](https://supabase.com/docs/guides/storage/management/download-objects) · [Supabase Storage schema](https://supabase.com/docs/guides/storage/schema/design)

## Restore into an approved isolated project

1. Use a newly created disposable project with a different approved ref, a compatible PostgreSQL major, required extensions, and managed schemas compatible with the source. Confirm its project ref and connection details directly in its dashboard. Before restore, the SQL guard checks for an empty `public` application schema, no application migration ledger, and empty Auth and Storage tables. Keep destination Auth providers, signup and app routing closed during restore. [Supabase database connection methods](https://supabase.com/docs/guides/database/connecting-to-postgres)
2. From the verified private backup directory, review the trusted SQL and compare source schema and grant inventories to the target defaults. If the target would grant API roles extra access to new tables, sequences or functions, prepare a reviewed target-specific default ACL correction file before loading the schema. Review any separate Auth/Storage DDL in version control and arrange it before importing dependent data. Preserve the checksummed original artifacts. [Supabase CLI privilege migration notes](https://supabase.com/docs/reference/cli/global-flags#supabase-db-dump)
3. Run from the repository root with `source_ref`, `restore_ref`, the absolute path `restore_ca` to the new project's dashboard CA certificate, and the absolute path `backup_dir` to the private backup directory. The default connection is direct. For the Session pooler, set `restore_mode=session` and `restore_pooler_host` to the hostname shown for the new project in the dashboard. Enter the destination password at the `psql` prompt. If reviewed, add the target default ACL file after `roles.sql`, managed-schema customizations after `schema.sql`, and both optional history files after `data.sql` in the same transaction.

```bash
(
  set -euo pipefail
  : "${source_ref:?Set the source ref}" "${restore_ref:?Set the approved restore ref}"
  : "${restore_ca:?Set the destination CA path}" "${backup_dir:?Set the private backup directory}"
  if [[ ! $source_ref =~ ^[a-z0-9]{20}$ || ! $restore_ref =~ ^[a-z0-9]{20}$ || $source_ref == "$restore_ref" ]]; then
    printf 'Supply distinct source and destination project refs\n' >&2
    exit 1
  fi
  case ${restore_mode:-direct} in
    direct)
      restore_host="db.$restore_ref.supabase.co"
      restore_user=postgres
      ;;
    session)
      : "${restore_pooler_host:?Set the destination Session pooler hostname}"
      if [[ ! $restore_pooler_host =~ ^[a-z0-9-]+\.pooler\.supabase\.com$ ]]; then
        printf 'Supply the destination Session pooler hostname from its dashboard\n' >&2
        exit 1
      fi
      restore_host=$restore_pooler_host
      restore_user="postgres.$restore_ref"
      ;;
    *) printf 'Choose direct or session for restore_mode\n' >&2; exit 1 ;;
  esac
  test -r "$restore_ca"
  restore_guard="$PWD/infra/staging/assert-empty-restore-target.sql"
  test -r "$restore_guard"
  cd "$backup_dir"
  shasum -a 256 -c SHA256SUMS
  unset PGHOSTADDR PGSERVICE PGSERVICEFILE PGOPTIONS PGPASSWORD
  PGSSLMODE=verify-full PGSSLROOTCERT="$restore_ca" psql -X --password \
    --host "$restore_host" --port 5432 --username "$restore_user" --dbname postgres \
    --single-transaction --set=ON_ERROR_STOP=1 \
    --file="$restore_guard" --file=roles.sql --file=schema.sql \
    --command='SET LOCAL session_replication_role = replica' --file=data.sql
)
```

The `SET LOCAL` applies to the remaining transaction. If the target refuses the setting or any step fails, the transaction aborts. Review the first error privately and resolve compatibility, ownership or role differences before retrying into a clean destination. Verify constraints and invariants affected by load-time trigger suppression. [Supabase restore procedure](https://supabase.com/docs/guides/platform/migrating-within-supabase/backup-restore#restore-backup-using-cli)

4. Verify the database contains the expected ledger, counts and approved data fingerprints. Compare schema, constraints, explicit and effective grants, RLS and managed-policy readbacks to the source. Reconfirm `ensure_rls` and the function ACL with the [staging SQL](README.md#automatic-rls-trigger-acl) when that trigger is part of the baseline. Review the provider's separate Auth settings, OAuth, JWT keys, integrations, and Storage configuration. Use new destination credentials and reauthenticate approved test identities when testing is authorized.
5. Reconcile private bucket settings and upload the archived bytes into the approved isolated destination using Storage APIs. Account for any metadata already restored by the SQL import. Check object paths and size against the private manifest, download destination objects, and compare SHA‑256. Validate the exact ownership/authorization model and positive and negative access tests before acceptance. Uploads performed with provider credentials can result in an unset Storage `owner_id`, so test the app's ownership/reservation mapping and policies on the destination. [Storage transfer guide](https://supabase.com/docs/guides/platform/migrating-within-supabase/backup-restore#migrating-storage-objects) · [Storage ownership](https://supabase.com/docs/guides/storage/security/ownership)
6. Record the source snapshot interval, isolated restore start and end, backup and restore result, elapsed time to acceptance, and sanitized evidence identifiers. The capture interval dates the verified recovery point. If an operator cannot validate the destination or complete the Auth and Storage checks, keep the recovery gate open. Local PostgreSQL timing measures only the local exercise.

The ACL script and transaction mechanics were exercised with synthetic fixtures in private PostgreSQL 16.13 clusters. Supabase CLI 3.5.0 accepted the documented flags in its help output. A provider dump, managed-schema import, private file recovery and hosted recovery timing still require authorized access, a running CLI Docker engine, and a confirmed isolated destination.
