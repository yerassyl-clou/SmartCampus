"""Native fresh/upgrade fixture for v2 routing; runs wholly in single-user PostgreSQL."""
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "database/supabase"
MIGRATIONS = DB / "migrations"
SQL = Path(__file__).resolve().parent
BIN = Path(os.environ["SMARTCAMPUS_LOCAL_POSTGRES_BIN"]).resolve(strict=True)
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
ORIGINAL = "20261222111002_full_syllabus_assistant.sql"
LAST = "20261222145700_assistant_versioned_synthetic_dispatch.sql"


def verify(phase):
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="sc-routing-v2-") as tmp:
        data = Path(tmp) / "data"
        subprocess.run([BIN / "initdb", "-D", data, "-U", "postgres", "-E", "UTF8",
                        "--auth-local=trust", "--auth-host=reject"], env=ENV, check=True,
                       stdout=subprocess.DEVNULL)

        def apply(path):
            sql = path.read_text()
            sql = re.sub(r"(?im)^begin;[ \t]*$", "", sql, count=1)
            sql = re.sub(r"(?im)^commit;[ \t]*\s*$", "", sql, count=1)
            block = "DO $proof$ BEGIN EXECUTE convert_from(decode('" + sql.encode().hex() + "','hex'),'UTF8'); END $proof$;\n"
            result = subprocess.run([BIN / "postgres", "--single", "-j", "-D", data, "postgres"],
                                    env=ENV, text=True, input=block, capture_output=True)
            if result.returncode or "ERROR:" in result.stderr or "FATAL:" in result.stderr:
                raise RuntimeError(f"{path.name}: {result.stderr[:1600]}")

        for path in (ROOT / "tools/closed_stage/bootstrap.sql",
                     *sorted(p for p in MIGRATIONS.glob("*.sql") if p.name < ORIGINAL),
                     ROOT / "tools/closed_stage/release.sql", DB / "operations/preview_api.sql",
                     DB / "operations/profile_api.sql",
                     *sorted(p for p in MIGRATIONS.glob("*.sql") if ORIGINAL <= p.name < LAST)):
            apply(path)
        if phase == "fresh":
            apply(MIGRATIONS / LAST)
        apply(ROOT / "tools/closed_stage/accounts.sql")
        apply(SQL / "barrier_fixture.sql")
        apply(SQL / "quota_reason_fixture.sql")
        if phase == "upgrade":
            apply(MIGRATIONS / LAST)
        apply(SQL / "routing_v2_fixture.sql")


if __name__ == "__main__":
    for mode in ("fresh", "upgrade"):
        verify(mode)
        print(f"{mode}: v1 historical and v2 synthetic dispatch PASS", flush=True)
