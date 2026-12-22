"""Run the synthetic release capsule ACL/rollback fixture with no sockets."""
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "database" / "supabase"
MIGRATION = "20261222124534_assistant_lock_release_approvals.sql"
BIN = Path(os.environ["SMARTCAMPUS_LOCAL_POSTGRES_BIN"]).resolve(strict=True)
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}


def invoke(cluster, source, name):
    # Single-user PostgreSQL, no server startup or network; preserve one
    # transaction for each file so fixture subtransactions can be inspected.
    raw = re.sub(r"(?im)^(?:begin|commit);[ \t]*$", "", source)
    script = ("DO $harness$ BEGIN EXECUTE convert_from(decode('"
              + raw.encode().hex() + "','hex'),'UTF8'); END $harness$;\n")
    result = subprocess.run(
        [str(BIN / "postgres"), "--single", "-j", "-D", str(cluster), "postgres"],
        env=ENV, text=True, input=script, capture_output=True,
    )
    if result.returncode or any(word in result.stderr for word in ("ERROR:", "FATAL:")):
        raise RuntimeError(f"{name}: {result.stderr[:2500]}")


def run(phase):
    with tempfile.TemporaryDirectory(prefix="sc-release-capsules-", dir="/tmp") as scratch:
        cluster = Path(scratch) / "db"
        subprocess.run(
            [str(BIN / "initdb"), "-D", str(cluster), "-U", "postgres", "-E", "UTF8",
             "--auth-local=trust", "--auth-host=reject"], env=ENV, check=True, stdout=subprocess.DEVNULL,
        )
        closed = ROOT / "tools" / "closed_stage"
        migrations = sorted(DB.joinpath("migrations").glob("*.sql"))
        base = [p for p in migrations if p.name < "20261222111002"]
        assistant = [p for p in migrations if "20261222111002" <= p.name <= MIGRATION]
        ops = [DB / "operations" / x for x in ("preview_api.sql", "profile_api.sql")]
        late = [DB / "operations" / "assistant_api_grants.sql"]
        files = [closed / "bootstrap.sql", *base, closed / "release.sql"]
        if phase == "fresh":
            files += [*assistant, *ops, *late]
        else:
            files += [*ops, *assistant]
        files += [closed / "accounts.sql", Path(__file__).with_name("release_approval_lock_fixture.sql"),
                  Path(__file__).with_name("release_approval_fixture.sql")]
        for file in files:
            invoke(cluster, file.read_text(encoding="utf-8"), file.name)
        print(f"{phase}: ACL, authorization, append-only history, exact release locks and rollback passed")


if __name__ == "__main__":
    for phase in ("fresh", "upgrade"):
        run(phase)
