#!/usr/bin/env bash
set -euo pipefail
umask 077

pg_bin="$(pg_config --bindir)"
python="$PWD/.venv/bin/python"
test -x "$pg_bin/initdb"
test -x "$python"

"$python" -B tools/full_syllabus/check_phase2_axforge_preview_postgres.py "$pg_bin" --single
"$python" -B tools/full_syllabus/check_phase2_axforge_preview_postgres.py "$pg_bin" --single-unknown
"$python" -B tools/full_syllabus/check_phase2_axforge_preview_postgres.py "$pg_bin" --single-revoke
"$python" -B tools/full_syllabus/check_phase2_axforge_preview_postgres.py "$pg_bin" --single-pause
"$python" -B tools/full_syllabus/check_phase2_axforge_preview_postgres.py "$pg_bin" --exact

for mode in ok late null; do
  (
    local_pg="$(mktemp -d /tmp/sc-groq-preview-ci.XXXXXXXX)"
    cleanup() {
      "$pg_bin/pg_ctl" -D "$local_pg/data" -m fast stop >/dev/null 2>&1 || true
      rm -rf -- "$local_pg"
    }
    trap cleanup EXIT
    mkdir -m 700 "$local_pg/socket"
    "$pg_bin/initdb" -D "$local_pg/data" -U postgres --auth-local=trust --auth-host=reject \
      --locale=C --encoding=UTF8 --no-sync > "$local_pg/init.log"
    "$pg_bin/pg_ctl" -D "$local_pg/data" -l "$local_pg/postgres.log" \
      -o "-h '' -p 5432 -k $local_pg/socket -c unix_socket_permissions=0700 -c smartcampus.personal_meter_trial=disposable_local_only" \
      -w start >/dev/null
    PGUSER=postgres LOCAL_GROQ_JOIN_MODE="$mode" "$python" -I -B \
      tools/full_syllabus/check_groq_protected_preview_joined_local.py "$local_pg/socket"
  )
done
