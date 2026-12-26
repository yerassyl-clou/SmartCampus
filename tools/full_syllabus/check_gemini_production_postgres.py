"""Exact #121 schema plus held Gemini role/mark integration, no network."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root=Path(__file__).resolve().parents[2]
db=root/"database/supabase"
here=Path(__file__).resolve().parent
pg=Path(sys.argv[1] if len(sys.argv)>1 else "/opt/homebrew/opt/postgresql@16/bin").resolve(strict=True)
with tempfile.TemporaryDirectory(prefix="sc-gem-production-",dir="/tmp") as mk:
    data=Path(mk)/"pg"
    env={"PATH":"/usr/bin:/bin","LC_ALL":"C","HOME":mk}
    subprocess.run([pg/"initdb","-D",data,"-U","postgres","-E","UTF8","--auth-local=trust","--auth-host=reject"],
                   check=True,env=env,stdout=subprocess.DEVNULL)
    migration=sorted((db/"migrations").glob("*.sql"))
    cutoff="20261222111002_full_syllabus_assistant.sql"
    closed=root/"tools/closed_stage"
    for p in (closed/"bootstrap.sql",*(f for f in migration if f.name<cutoff),
              closed/"release.sql",db/"operations/preview_api.sql",db/"operations/profile_api.sql",
              *(f for f in migration if f.name>=cutoff),db/"operations/assistant_api_grants.sql",closed/"accounts.sql",
              here/"barrier_fixture.sql",here/"gemini_synthetic_quota.sql",here/"gemini_synthetic_runtime.sql",
              db/"operations/assistant_gemini_synthetic_held.sql",here/"gemini_production_fixture.sql"):
        raw=re.sub(r"(?im)^(?:begin|commit);[ \t]*$","",p.read_text())
        statement="DO $node$ BEGIN EXECUTE convert_from(decode('"+raw.encode().hex()+"','hex'),'UTF8'); END $node$;\n"
        out=subprocess.run([pg/"postgres","--single","-j","-D",data,"postgres"],env=env,
                           input=statement,text=True,capture_output=True)
        if out.returncode or "ERROR:" in out.stderr or "FATAL:" in out.stderr:
            raise RuntimeError(f"{p.name}: {out.stderr[:2300]}")
    print("Native #121: exact role, workspace and vendor mark, replay, unknown settlement/freeze PASS")
