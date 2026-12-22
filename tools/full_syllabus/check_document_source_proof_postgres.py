"""Opt-in, socket-free PostgreSQL check for the private ingestion proof writer."""
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "database/supabase"
MIGRATIONS = DB / "migrations"
BIN = Path(os.environ["SMARTCAMPUS_LOCAL_POSTGRES_BIN"]).resolve(strict=True)
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
ASSISTANT_START = "20261222111002_full_syllabus_assistant.sql"
PROOF = "20261222151000_assistant_document_source_proof.sql"
LOCKED = "20261222152000_assistant_locked_source_proof.sql"
FIRST, SECOND = Path(__file__).with_name("document_source_proof_fixture.sql").read_text().split(
    "-- SOURCE_PROOF_MIGRATION_BOUNDARY", 1,
)


def verify(phase):
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="sc-native-proof-") as temp:
        data = Path(temp) / "data"
        subprocess.run([BIN / "initdb", "-D", data, "-U", "postgres", "-E", "UTF8",
                        "--auth-local=trust", "--auth-host=reject"], env=ENV, check=True,
                       stdout=subprocess.DEVNULL)

        def apply(sql, label):
            sql = re.sub(r"(?im)^begin;[ \t]*$", "", sql, count=1)
            sql = re.sub(r"(?im)^commit;[ \t]*\s*$", "", sql, count=1)
            block = "DO $proof$ BEGIN EXECUTE convert_from(decode('" + sql.encode().hex() + "','hex'),'UTF8'); END $proof$;\n"
            result = subprocess.run([BIN / "postgres", "--single", "-j", "-D", data, "postgres"],
                                    env=ENV, text=True, input=block, capture_output=True)
            if result.returncode or "ERROR:" in result.stderr or "FATAL:" in result.stderr:
                raise RuntimeError(f"{label}: {result.stderr[:2400]}")

        def files(paths):
            for path in paths:
                apply(path.read_text(), path.name)

        ops = [DB / "operations/preview_api.sql", DB / "operations/profile_api.sql"]
        files([ROOT / "tools/closed_stage/bootstrap.sql",
               *sorted(p for p in MIGRATIONS.glob("*.sql") if p.name < ASSISTANT_START),
               ROOT / "tools/closed_stage/release.sql"])
        if phase == "upgrade":
            files(ops)
        files(sorted(p for p in MIGRATIONS.glob("*.sql") if ASSISTANT_START <= p.name < PROOF))
        if phase == "fresh":
            files([MIGRATIONS / PROOF, MIGRATIONS / LOCKED, *ops])
            apply("""select smartcampus_private.configure_document_source_proof_grants();
                     select smartcampus_private.configure_document_text_manifest_grants();
                     select smartcampus_private.configure_assistant_synthetic_grants();
                     select smartcampus_private.configure_locked_source_proof_grants();""", "late private grants")
        # The workspace role is created after the legacy CPU migration in this
        # standalone harness. Reproduce its existing conditional deployment grant.
        apply("""grant execute on function smartcampus_private.settle_processing_cpu(uuid,uuid,integer)
                  to smartcampus_workspace_api;""", "existing CPU grant")
        files([ROOT / "tools/closed_stage/accounts.sql"])
        apply(FIRST, "old writer creates Ready without proof")
        if phase == "upgrade":
            files([MIGRATIONS / PROOF, MIGRATIONS / LOCKED])
        apply(SECOND, "native proof and locked reader/denial/replay/locator/other owner")


if __name__ == "__main__":
    for mode in ("fresh", "upgrade"):
        verify(mode)
        print(f"{mode}: native source proof, legacy Ready, fail-closed denials PASS", flush=True)
