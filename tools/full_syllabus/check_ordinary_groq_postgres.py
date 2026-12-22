"""Single-user, socket-free fixtures for ordinary Groq quota migration."""
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[2]
DB=ROOT/"database/supabase"
MIGRATIONS=DB/"migrations"
NEW=MIGRATIONS/"20261222151230_ordinary_groq_free_budget.sql"
BINARY=Path(os.environ["SMARTCAMPUS_LOCAL_POSTGRES_BIN"]).resolve(strict=True)
ENV={"PATH":"/usr/bin:/bin","LC_ALL":"C"}

def verify(phase):
    with tempfile.TemporaryDirectory(prefix="sc-groq-budget-") as temp:
        data=Path(temp)/"data"
        subprocess.run([BINARY/"initdb","-D",data,"-U","postgres","-E","UTF8",
                        "--auth-local=trust","--auth-host=reject"],env=ENV,check=True,
                       stdout=subprocess.DEVNULL)

        def apply(path):
            sql=path.read_text()
            sql=re.sub(r"(?im)^begin;[ \t]*$", "", sql, count=1)
            sql=re.sub(r"(?im)^commit;[ \t]*\s*$", "", sql, count=1)
            block="DO $harness$ BEGIN EXECUTE convert_from(decode('"+sql.encode().hex()+"','hex'),'UTF8'); END $harness$;\n"
            result=subprocess.run([BINARY/"postgres","--single","-j","-D",data,"postgres"],
                                  env=ENV,text=True,input=block,capture_output=True)
            if result.returncode or "ERROR:" in result.stderr or "FATAL:" in result.stderr:
                raise RuntimeError(f"{path.name}: {result.stderr[:2200]}")

        for path in (ROOT/"tools/closed_stage/bootstrap.sql",
                     *sorted(p for p in MIGRATIONS.glob("*.sql") if p.name <= "20261221174000_syllabus_window.sql"),
                     ROOT/"tools/closed_stage/release.sql"):
            apply(path)
        if phase=="fresh":
            apply(NEW)
        for path in (DB/"operations/preview_api.sql",DB/"operations/profile_api.sql"):
            apply(path)
        if phase=="upgrade":
            apply(NEW)
        apply(Path(__file__).with_name("ordinary_groq_budget_fixture.sql"))

if __name__=="__main__":
    for phase in ("fresh","upgrade"):
        verify(phase)
        print(f"{phase}: ordinary Groq staged budget PASS",flush=True)
