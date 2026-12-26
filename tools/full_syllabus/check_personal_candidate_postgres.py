"""Replay exact c42 SQL with native no-HTTP fixture and production-candidate gates."""
from pathlib import Path
import stat
import sys

import psycopg


ROOT = Path(__file__).resolve().parents[2]
SQL = Path(__file__).resolve().parent
DB = ROOT / "database/supabase"
ORIG = "20261222111002_full_syllabus_assistant.sql"
SOCKET = Path(sys.argv[1]).resolve()
if (not SOCKET.is_relative_to("/private/tmp") or SOCKET.name != "socket"
        or not stat.S_ISSOCK((SOCKET / ".s.PGSQL.5432").stat().st_mode)):
    raise RuntimeError("disposable private Unix-only cluster required")
DDL = DB / "migrations"

with psycopg.connect(host=str(SOCKET), port=5432, dbname="postgres", autocommit=True, connect_timeout=5) as con:
    assert con.execute("show listen_addresses").fetchone()[0] == ""
    assert con.execute("show smartcampus.personal_meter_trial").fetchone()[0] == "disposable_local_only"
    assert Path(con.execute("show data_directory").fetchone()[0]).resolve() == SOCKET.parent / "data"

    def run(sql, label):
        try:
            con.execute(sql, prepare=False)
        except psycopg.Error as e:
            raise RuntimeError(label) from e

    old = sorted(p for p in DDL.glob("*.sql") if p.name < ORIG)
    current = sorted(p for p in DDL.glob("*.sql") if p.name >= ORIG)
    for path in (ROOT / "tools/closed_stage/bootstrap.sql", *old,
                 ROOT / "tools/closed_stage/release.sql", DB / "operations/preview_api.sql",
                 DB / "operations/profile_api.sql", *current,
                 ROOT / "tools/closed_stage/accounts.sql",
                 DB / "operations/personal_external_meter_candidate.sql"):
        run(path.read_text(), path.name)

    with con.transaction():
        run((SQL / "barrier_fixture.sql").read_text(), "dormant exact legacy dispatch")
    with psycopg.connect(host=str(SOCKET), port=5432, dbname="postgres", autocommit=False, connect_timeout=5) as stale:
        stale.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        assert stale.execute("select phase from smartcampus_personal.activation").fetchone()[0] == "dormant"
        with con.transaction():
            run((SQL / "personal_candidate_setup.sql").read_text(), "quiescence and cutover")
        try:
            stale.execute("""
              insert into public.ai_usage_ledger(
                operation_id,actor_class,subject_key,almaty_day,reserved_tokens,state,send_started_at)
              values(gen_random_uuid(),'registered','22222222-2222-4222-8222-222222222222',
                (now() at time zone 'Asia/Almaty')::date,15,'sending',clock_timestamp())
            """)
            stale.commit()
        except psycopg.errors.SerializationFailure:
            stale.rollback()
        else:
            raise AssertionError("old transaction saw dormant policy after exact cutover")
    for name in ("personal_candidate_positive", "personal_candidate_bypass"):
        with con.transaction():
            run((SQL / (name + ".sql")).read_text(), name)
    print("PASS c42 production candidate native: dormant baseline, quiescence/import, deployed release pins, "
          "Cloudflare/Groq canonical mark and settlement, bypass denial, paused local-only")
