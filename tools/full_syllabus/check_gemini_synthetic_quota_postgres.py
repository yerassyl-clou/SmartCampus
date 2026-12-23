"""Native PostgreSQL acceptance for the held Gemini trial; no hosted I/O.

Usage: python tools/full_syllabus/check_gemini_synthetic_quota_postgres.py [PG_BIN]
All connections use a disposable private Unix socket and TCP is disabled.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Barrier
from uuid import UUID

import psycopg


HERE = Path(__file__).resolve().parent
PG = Path(sys.argv[1] if len(sys.argv) == 2 else "/opt/homebrew/opt/postgresql@16/bin").resolve(strict=True)
FIRST, SECOND, THIRD = "gemini-3.1-flash-lite", "gemini-3.8-flash", "gemini-helium"
OWNER = UUID(int=1)
POLICY, NOTICE, FIXTURE = (x * 64 for x in "abc")
BASE = "select * from sc_gemini_trial.commit_mark(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"


def check_everything(connect):
    with connect() as db:
        def one(sql, params=()):
            return db.execute(sql, params).fetchone()[0]

        db.execute("create role untrusted_gemini_trial noinherit")
        assert one("select not has_schema_privilege('untrusted_gemini_trial','sc_gemini_trial','USAGE')")
        assert one("select not has_table_privilege('untrusted_gemini_trial','sc_gemini_trial.egress_mark','SELECT')")
        assert one("select not has_function_privilege('untrusted_gemini_trial',"
                   "'sc_gemini_trial.commit_mark(text,text,text,uuid,uuid,text,text,text,integer,integer)','EXECUTE')")
        assert one("select bool_and(relrowsecurity) from pg_class c join pg_namespace n on c.relnamespace=n.oid"
                   " where n.nspname='sc_gemini_trial' and c.relkind='r'")
        print("no public function/table/schema access; RLS present", flush=True)

        def setup(n, project_caps=(12, 250000, 75), model_caps=(4, 225000, 18), independent=True,
                  free=True, project_outside=(0, 0, 0), model_outside=(0, 0, 0)):
            pin = f"{n:064x}"
            outside = "e"*64
            db.execute(
                "insert into sc_gemini_trial.project_policy(project_pin,owner_id,policy_digest,notice_digest,"
                "verified_at,valid_until,free_only,rpm,input_tpm,rpd,outside_mode,outside_rpm,outside_input_tpm,"
                "outside_rpd,outside_digest,outside_verified_at,outside_valid_until) values "
                "(%s,%s,%s,%s,now()-interval '1 min',now()+interval '1 hour',%s,%s,%s,%s,"
                "%s,%s,%s,%s,%s,now()-interval '1 min',now()+interval '15 min')",
                (pin, OWNER, POLICY, NOTICE, free, *project_caps,
                 "bounded" if any(project_outside) else "exclusive", *project_outside, outside))
            for model in (FIRST, SECOND, THIRD):
                db.execute(
                    "insert into sc_gemini_trial.model_policy(project_pin,model,surface,policy_digest,verified_at,"
                    "valid_until,free_entitlement,independent_quota_verified,rpm,input_tpm,rpd,context_bound,"
                    "completion_cap,outside_mode,outside_rpm,outside_input_tpm,outside_rpd,outside_digest,"
                    "outside_verified_at,outside_valid_until) values "
                    "(%s,%s,'generate_content',%s,now()-interval '1 min',now()+interval '30 min',"
                    "true,%s,%s,%s,%s,1000000,2000,%s,%s,%s,%s,%s,now()-interval '1 min',now()+interval '10 min')",
                    (pin, model, POLICY, independent, *model_caps,
                     "bounded" if any(model_outside) else "exclusive", *model_outside, outside))
                db.execute("insert into sc_gemini_trial.fixture_consent values "
                           "(%s,%s,%s,%s,%s,now()+interval '20 min')", (pin, model, FIXTURE, POLICY, NOTICE))
            return pin

        def seed(pin, model, i, delay):
            db.execute("with ts as (select clock_timestamp()-%s as m) "
                       "insert into sc_gemini_trial.egress_mark values "
                       "(%s,%s,%s,'generate_content',(select m from ts),(select m from ts)+interval '5 seconds',"
                       "1000,800,%s,%s,%s)", (delay, UUID(int=i), pin, model, POLICY, NOTICE, FIXTURE))

        def mark(pin, model, i, *, actor=OWNER, surface="generate_content", policy=POLICY, notice=NOTICE,
                 fixture=FIXTURE, inp=1_000, out=800):
            return one(BASE, (pin, model, surface, actor, UUID(int=i), policy, notice, fixture, inp, out))

        p = setup(1)
        for kwargs in ({"actor": UUID(int=2)}, {"policy": "d"*64}, {"notice": "e"*64},
                       {"fixture": "f"*64}, {"surface":"interactions"}, {"inp":0}, {"out":2_001}):
            assert mark(p, FIRST, 10, **kwargs) == "unverified"
        assert mark(p, "gemini-decision-2", 10) == "unverified"
        assert mark(setup(2, independent=False), FIRST, 10) == "unverified"
        assert mark(setup(3, free=False), FIRST, 10) == "unverified"
        expired = setup(4)
        db.execute("update sc_gemini_trial.fixture_consent set valid_until=now()-interval '1 s' where project_pin=%s",
                   (expired,))
        assert mark(expired, FIRST, 10) == "unverified"
        assert one("select count(*) from sc_gemini_trial.egress_mark") == 0
        receipt = db.execute(BASE,
            (p, FIRST, "generate_content", OWNER, UUID(int=10), POLICY, NOTICE, FIXTURE, 1000,800)).fetchone()
        assert receipt[:10] == ("marked", UUID(int=10), p, FIRST, "generate_content", POLICY, NOTICE, FIXTURE, 1000,800)
        assert timedelta(0) < receipt[11] - receipt[10] <= timedelta(seconds=5)
        replay = db.execute(BASE,
            (p, SECOND, "generate_content", OWNER, UUID(int=10), POLICY, NOTICE, FIXTURE, 1000,800)).fetchone()
        assert replay == ("already_marked",) + (None,)*11
        assert mark(setup(5), SECOND, 10) == "already_marked"
        assert one("select count(*) from sc_gemini_trial.egress_mark where operation_id=%s", (UUID(int=10),)) == 1
        print("synthetic/owner/notice/free/evidence gates; replay across models and projects denied", flush=True)

        rpm = setup(6, model_caps=(1, 30_000, 18))
        assert [mark(rpm, m, i) for i, m in enumerate((FIRST, FIRST, SECOND), 20)] == [
            "marked", "model_limit", "marked"]
        tpm = setup(7, project_caps=(12, 2_000, 50), model_caps=(4, 1_500, 18))
        assert mark(tpm, FIRST, 30, inp=1_000) == "marked"
        assert mark(tpm, FIRST, 31, inp=501) == "model_limit"
        assert mark(tpm, FIRST, 32, inp=500) == "marked"
        assert mark(tpm, SECOND, 33, inp=501) == "project_limit"
        assert mark(tpm, SECOND, 34, inp=500) == "marked"
        rpd = setup(8, project_caps=(12, 100_000, 2), model_caps=(4, 99_000, 1))
        assert [mark(rpd, m, i) for i, m in enumerate((FIRST, FIRST, SECOND, THIRD), 40)] == [
            "marked", "model_limit", "marked", "project_limit"]
        try:
            db.execute("update sc_gemini_trial.model_policy set rpd=19 where project_pin=%s and model=%s",
                       (p, SECOND))
            raise AssertionError("hard ceiling bypassed")
        except psycopg.errors.CheckViolation:
            pass

        day = setup(9, project_caps=(1, 10_000, 1), model_caps=(1, 10_000, 1))
        seed(day, FIRST, 435, timedelta(hours=26))
        assert mark(day, FIRST, 436) == "marked"
        minute = setup(19, project_caps=(1, 10_000, 6), model_caps=(1, 10_000, 5))
        seed(minute, FIRST, 437, timedelta(seconds=62))
        assert mark(minute, FIRST, 438) == "project_limit"
        old = setup(20, project_caps=(1, 10_000, 6), model_caps=(1, 10_000, 5))
        seed(old, FIRST, 439, timedelta(seconds=66))
        assert mark(old, FIRST, 440) == "marked"
        print("true RPM/TPM/RPD, conservative mark-to-wire rolling window and prior-day marks", flush=True)

        for table in ("project_policy", "model_policy"):
            not_proved = setup(21 if table == "project_policy" else 22)
            try:
                db.execute(f"update sc_gemini_trial.{table} set outside_mode=null where project_pin=%s", (not_proved,))
                raise AssertionError("outside proof was optional")
            except psycopg.errors.NotNullViolation:
                pass
            db.execute(f"update sc_gemini_trial.{table} "
                       "set outside_verified_at=now()-interval '2 min', outside_valid_until=now()-interval '1 min'"
                       " where project_pin=%s", (not_proved,))
            assert mark(not_proved, FIRST, 441) == "unverified"
        for dim, bound, arg in (
            ("rpm", (1, 0, 0), 1000),
            ("tpm", (0, 1_501, 0), 500),
            ("rpd", (0, 0, 1), 1000),
        ):
            # Verified shared use applies even with zero local rows.
            limits = (1, 2_000, 1)
            n = {"rpm":30, "tpm":40, "rpd":50}[dim]
            outside_project = setup(n, project_caps=limits, project_outside=bound)
            outside_model = setup(n + 1, model_caps=limits, model_outside=bound)
            assert mark(outside_project, FIRST, n + 700, inp=arg) == "project_limit"
            assert mark(outside_model, FIRST, n + 701, inp=arg) == "model_limit"
            assert one("select count(*) from sc_gemini_trial.egress_mark where project_pin in (%s,%s)",
                       (outside_project, outside_model)) == 0
        before = datetime.fromisoformat("2026-12-24T07:58:53+00:00")
        black = before + timedelta(seconds=3)
        assert one("select sc_gemini_trial.dispatch_deadline(%s)", (before,)) == before + timedelta(seconds=2)
        assert one("select sc_gemini_trial.dispatch_deadline(%s)", (black,)) <= black
        print("outside-quota proof, each bound at project+model, expiry and Pacific write deadline", flush=True)

        pending = [
            (setup(10, project_caps=(1, 50_000, 3)), (FIRST, SECOND), (601, 602),
             ["marked", "project_limit"]),
            (setup(11, model_caps=(1, 50_000, 3)), (FIRST, FIRST), (621, 622),
             ["marked", "model_limit"]),
            (setup(12), (FIRST, SECOND), (641, 641), ["marked", "already_marked"]),
        ]

        for stamp, hours in (("2026-12-23T08:00:00+00:00", 24), ("2027-03-14T08:00:00+00:00", 23),
                             ("2027-11-07T07:00:00+00:00", 25)):
            instant = datetime.fromisoformat(stamp)
            a,b = db.execute("select * from sc_gemini_trial.pacific_window(%s)", (instant,)).fetchone()
            assert a == instant and b - a == timedelta(hours=hours)
            assert one("select starts_at from sc_gemini_trial.pacific_window(%s)", (b,)) == b
        print("real SQL Pacific midnight and 23h/25h DST", flush=True)

    def race(pin, models, ids, level=None):
        with ThreadPoolExecutor(max_workers=2) as pool:
            gate = Barrier(2, timeout=5)
            def call(model, i):
                with connect() as worker:
                    if level:
                        worker.execute("begin isolation level repeatable read")
                        # Establish a genuine stale view in both before either marks.
                        worker.execute("select count(*) from sc_gemini_trial.egress_mark").fetchone()
                    gate.wait()
                    try:
                        status = worker.execute(BASE,
                           (pin,model,"generate_content",OWNER,UUID(int=i),POLICY,NOTICE,FIXTURE,1000,800)).fetchone()[0]
                        if level:
                            worker.execute("commit")
                        return status
                    except psycopg.errors.SerializationFailure:
                        worker.execute("rollback")
                        return "serialization_failure"
            tasks = [pool.submit(call,m,i) for m,i in zip(models,ids)]
            return [t.result(timeout=12) for t in tasks]

    for pin, models, ids, expected in pending:
        assert sorted(race(pin, models, ids)) == sorted(expected)
        with connect() as db:
            assert db.execute("select count(*) from sc_gemini_trial.egress_mark where project_pin=%s",
                              (pin,)).fetchone()[0] == 1
    pin = pending[0][0]
    assert sorted(race(pin, (FIRST, THIRD), (661,662), "repeatable_read")) == [
        "project_limit", "serialization_failure"]
    print("real concurrent independent-model project, same-model and duplicate-operation races; "
          "stale REPEATABLE READ transaction cannot mark", flush=True)


def main():
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="sc-gtrial-") as t:
        root = Path(t)
        env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": t}
        data, sock, log = root/"data", root/"sock", root/"postgres.log"
        sock.mkdir(mode=0o700)
        def run(*parts, visible=False):
            return subprocess.run([str(p) for p in parts], env=env, check=True,
                                  stdout=None if visible else subprocess.DEVNULL)
        run(PG/"initdb", "-D", data, "-U", "postgres", "-E", "UTF8",
            "--auth-local=trust", "--auth-host=reject")
        port = 55982
        run(PG/"pg_ctl", "-D", data, "-l", log, "-o", f"-h '' -k {sock} -p {port}", "-w", "start")
        try:
            run(PG/"psql", "-h", sock, "-p", port, "-U", "postgres", "-d", "postgres", "-X", "-q",
                "-v", "ON_ERROR_STOP=1", "-f", HERE/"gemini_synthetic_quota.sql")
            def connect():
                return psycopg.connect(host=str(sock),port=port,user="postgres",dbname="postgres",
                                       connect_timeout=3,autocommit=True,options="-c lock_timeout=4000 -c timezone=UTC")
            check_everything(connect)
        finally:
            run(PG/"pg_ctl", "-D", data, "-m", "fast", "-w", "stop")


if __name__ == "__main__":
    main()
