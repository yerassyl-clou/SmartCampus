# F05-STAGE-01 local migration and recovery evidence

On 14 December 2026, the script from reviewed PR #52 commit `e49480ef4025c999e7ef6c28e681e1fe66b4ccfe` produced a five-file migration plan for the synthetic candidate. Its PostgreSQL recovery still reported the historical four-file revision. The corrected runner verified the candidate manifest against Git, applied all five files in the reported order, recorded the migration plan and SHA-256 for each dump, and checked both before restoring. [Independent review](https://github.com/yerassyl-clou/SmartCampus/pull/52#pullrequestreview-6329070317)

## Exact migration inputs

The baseline revision was `90d412440b31710298aa1e2bb22361007c4825cb`. The disposable fixture commit was `f9be5d4c44e62cc140ac85ad974a400d095b987a`. Its first four SQL files are byte-identical to the baseline. Migration 005 belongs to the local test fixture.

| Order | Migration file | SHA-256 |
| --- | --- | --- |
| 1 | `001_workspace.sql` | `88224e75a34304b2f20eaed373073fb37b6c1e65d23d23cca2a605178ac9d5de` |
| 2 | `002_grants.sql` | `b44cdcc71b1443a56d08eedbe9948ba216c939a7711db042a1b64fe97238e695` |
| 3 | `003_uploads.sql` | `78fc6f80d31d16cb7ab31d7260518f12b453c645b6b5bbd26ac9056fbf98e33a` |
| 4 | `004_usage_search_cleanup.sql` | `12151950132ff73ead90ad0248a69fae2ac875d58b114ed993bfaab5d55df694` |
| 5 | `005_recovery_fixture.sql` | `68b200fd9f1e3a8c9352f17f1f3d054143c3aadfdfe63a8dcb8324fe335359ed` |

## PostgreSQL readback

Both runs used Homebrew PostgreSQL 16.13 and two private Unix sockets with TCP disabled. Each pair of restores matched its source schema and catalog metadata. Every database had 12 public tables with RLS enabled. The schema-only restores contained zero profiles, courses and reservations. Both synthetic-data restores contained two profiles, two courses and one reservation.

| Revision | Matched schema SHA-256 | Source and restored fixture fingerprint | Public policies |
| --- | --- | --- | --- |
| Four migrations | `a29cd4a2c358f1981da75197e34d7e03ae2d6df18678a75340c7ed9d3acb0602` | `8d42be555c46ff71a9ba9e04250c6b4d` | 11 |
| Five migrations | `2dec9cfd123dc9f4c3c1bf845915662ebfd9176f4a4457276831e432c3b32dfe` | `5fda225668e32ec4722c35f638a4bea7` | 12 |

| Archive | Bytes | Verified SHA-256 | Restore time |
| --- | --- | --- | --- |
| Baseline schema | 31,670 | `34c8309eae9f4787ffec2b7246281774832fba30d875dc0a8e26398b66e8e715` | 0.062 s |
| Baseline synthetic | 35,269 | `12268f64cd7de8c091e8d9985f749730f22f84f4e7ac5fa0267c33c4e681c7e2` | 0.047 s |
| Candidate schema | 32,076 | `be02f98545bf49c3e595bba37a1b0ae94fe728e1a1c1d826a94b61eb62341258` | 0.049 s |
| Candidate synthetic | 35,708 | `644f018237b02e5ac00e61fd1ddba9e71eaa83fd04703f79c471f7bb87bef40c` | 0.046 s |

A separate candidate readback found the non-null `courses.recovery_probe` column and `recovery_probe_service_role` policy in the source and both restored databases. The source and synthetic restore returned `fifth-migration` for both `Synthetic Course A` and `Synthetic Course B`. The schema-only restore had no course rows. Archive hashes and timings record these particular dumps.

The offline suite passed all 10 tests. It covers the historical plan, the five-migration candidate, changed digests, incorrect order, missing and unexpected files, a mismatched recovery manifest, changed archive bytes, duplicate manifest keys and ambiguous migration discovery. The disposable RLS-trigger ACL rehearsal also passed the tighten, verify, rollback and failure-preservation checks.

## Reproduction commands

Run from the corrected PR #52 worktree. The following creates a temporary repository for the fifth migration and leaves the application migration directory untouched.

```sh
set -eu
baseline=90d412440b31710298aa1e2bb22361007c4825cb
pg_bin=/opt/homebrew/opt/postgresql@16/bin
evidence=$(mktemp -d /tmp/sc-f05-evidence.XXXXXX)
fixture="$evidence/candidate"

python3 -m unittest discover -s infra/staging -v
python3 infra/staging/rehearse-postgres.py --migration-plan "$baseline" > "$evidence/baseline-plan.json"
python3 infra/staging/rehearse-postgres.py --pg-bin "$pg_bin" --rehearse "$evidence/baseline-plan.json" > "$evidence/baseline-restores.json"
python3 infra/staging/rehearse-postgres.py --pg-bin "$pg_bin" --rehearse-rls-acl > "$evidence/acl.json"

mkdir -p "$fixture/infra/staging"
git archive "$baseline" database/supabase/migrations | tar -x -C "$fixture"
cp infra/staging/rehearse-postgres.py "$fixture/infra/staging/"
cat > "$fixture/database/supabase/migrations/005_recovery_fixture.sql" <<'SQL'
ALTER TABLE public.courses
  ADD COLUMN recovery_probe text NOT NULL DEFAULT 'fifth-migration';
CREATE POLICY recovery_probe_service_role ON public.courses
  FOR SELECT TO service_role USING (false);
SQL
git -C "$fixture" init -q --object-format=sha1 --initial-branch=main
git -C "$fixture" add database/supabase/migrations
GIT_AUTHOR_NAME='SmartCampus Fixture' GIT_AUTHOR_EMAIL='fixture@example.invalid' \
GIT_AUTHOR_DATE='2026-12-14T00:00:00Z' GIT_COMMITTER_NAME='SmartCampus Fixture' \
GIT_COMMITTER_EMAIL='fixture@example.invalid' GIT_COMMITTER_DATE='2026-12-14T00:00:00Z' \
git -C "$fixture" -c commit.gpgsign=false commit -qm 'Synthetic fifth migration recovery fixture'
candidate=$(git -C "$fixture" rev-parse HEAD)
python3 "$fixture/infra/staging/rehearse-postgres.py" --migration-plan "$candidate" > "$evidence/candidate-plan.json"
python3 "$fixture/infra/staging/rehearse-postgres.py" --pg-bin "$pg_bin" --rehearse "$evidence/candidate-plan.json" > "$evidence/candidate-restores.json"
```

The review reproduction used the former runner in the same fixture checkout. Fetching from `$PWD` copies the baseline commit from the local worktree.

```sh
git -C "$fixture" fetch -q --no-tags "$PWD" "$baseline"
git show e49480ef4025c999e7ef6c28e681e1fe66b4ccfe:infra/staging/rehearse-postgres.py > "$fixture/infra/staging/reviewed-rehearse-postgres.py"
python3 "$fixture/infra/staging/reviewed-rehearse-postgres.py" --migration-plan "$candidate" > "$evidence/reviewed-runner-candidate-plan.json"
python3 "$fixture/infra/staging/reviewed-rehearse-postgres.py" --pg-bin "$pg_bin" > "$evidence/reviewed-runner-restore.json"
```

This readback makes the candidate-specific schema and row assertions before the runner removes its clusters.

```sh
python3 - "$fixture/infra/staging/rehearse-postgres.py" "$evidence/candidate-plan.json" "$pg_bin" <<'PY'
import importlib.util
from pathlib import Path
import sys

runner, manifest, pg_bin = map(Path, sys.argv[1:])
spec = importlib.util.spec_from_file_location("rehearsal", runner)
rehearsal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rehearsal)


class ProbedCluster(rehearsal.LocalCluster):
    def schema_hash(self, database):
        observed = self.sql(database, """
            SELECT EXISTS (SELECT FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'courses'
                    AND column_name = 'recovery_probe' AND is_nullable = 'NO'),
                EXISTS (SELECT FROM pg_policies WHERE schemaname = 'public'
                    AND tablename = 'courses' AND policyname = 'recovery_probe_service_role'),
                coalesce(array_agg(title || ': ' || recovery_probe ORDER BY title), ARRAY[]::text[])
            FROM public.courses;
        """).decode().strip()
        expected_rows = ('{}' if database == 'sc_schema_restored' else
                         '{"Synthetic Course A: fifth-migration","Synthetic Course B: fifth-migration"}')
        assert observed == f't|t|{expected_rows}', (database, observed)
        print(database, observed)
        return super().schema_hash(database)


rehearsal.LocalCluster = ProbedCluster
rehearsal.rehearse(rehearsal.postgres_tools(pg_bin), rehearsal.read_manifest(manifest))
PY
```

## Hosted acceptance

Hosted acceptance remains open for the reviewed producer schema, private Storage, durable session adapters, authorized Google sign-in, owner-only object access, and isolated hosted database and object recovery. The historical reservation constraint remained 10,485,760 bytes in both local runs. Existing protected routing evidence still applies to its pinned Preview pair. [Protected routing evidence](protected-routing-2026-12-11.md) · [Hosted prerequisites](../../../../infra/staging/PRIVATE_STORAGE_AND_SESSION.md)
