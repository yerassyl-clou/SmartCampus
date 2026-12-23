
"""Disposable native PostgreSQL Preview fixture check.

Run from the SmartCampus checkout:
  python3 tools/full_syllabus/check_optional_synthetic_preview_postgres.py [POSTGRES_BIN]
The repository operation and its fixture are immutable inputs. No hosted
network/credentials are used. All database connections use a private socket.
"""
from pathlib import Path
import subprocess, sys, tempfile

here = Path(__file__).resolve().parent
repo = Path.cwd()
pg = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/homebrew/opt/postgresql@16/bin").resolve(strict=True)
candidate = repo / "database/supabase/operations/assistant_optional_synthetic_preview.sql"
fixture = here / "optional_synthetic_preview_fixture.sql"
db = repo / "database/supabase"
if not (db / "migrations").is_dir():
    raise SystemExit("Run from the SmartCampus checkout")
env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
cut = "20261222111002_full_syllabus_assistant.sql"
with tempfile.TemporaryDirectory(dir="/tmp", prefix="sc-opt3-") as tmp:
    isolated = Path(tmp)
    data = isolated / "data"
    sock = isolated / "s"
    sock.mkdir(mode=0o700)
    subprocess.run([pg/"initdb","-D",data,"-U","postgres","-E","UTF8","--auth-local=trust","--auth-host=reject"],
        env=env, check=True, stdout=subprocess.DEVNULL)
    subprocess.run([pg/"pg_ctl","-D",data,"-l",isolated/"postgres.log","-o",f"-h '' -k {sock} -p 55988","-w","start"],
        env=env, check=True, stdout=subprocess.DEVNULL)
    def apply(path, *, transaction=False):
        cmd = [pg/"psql","-h",sock,"-p","55988","-d","postgres","-U","postgres","-X","-q","-v","ON_ERROR_STOP=1"]
        if transaction:
            cmd.append("-1")
        out = subprocess.run(cmd+["-f",path], env=env, text=True, capture_output=True)
        if out.returncode:
            raise RuntimeError(f"{path.name}: {out.stderr[:2400]}")
    try:
        apply(repo / "tools/closed_stage/bootstrap.sql")
        for f in sorted((db/"migrations").glob("*.sql")):
            if f.name < cut:
                apply(f)
        for f in (repo/"tools/closed_stage/release.sql",db/"operations/preview_api.sql",db/"operations/profile_api.sql"):
            apply(f)
        for f in sorted((db/"migrations").glob("*.sql")):
            if f.name >= cut:
                apply(f)
        apply(repo / "tools/closed_stage/accounts.sql")
        apply(db/"operations/preview_cloudflare_receipt.sql")
        apply(candidate)
        print("native PostgreSQL Preview-only operation applied in disposable fixture", flush=True)
        for name in ("barrier_fixture.sql","quota_reason_fixture.sql","routing_v2_fixture.sql"):
            apply(repo/"tools/full_syllabus"/name, transaction=True)
            print(name, "PASS", flush=True)
        apply(fixture, transaction=True)
        print("true RLS optional lifecycle, history/citations/policy/refusal/deletion PASS", flush=True)
    finally:
        subprocess.run([pg/"pg_ctl","-D",data,"-m","fast","-w","stop"],env=env,check=True,stdout=subprocess.DEVNULL)
