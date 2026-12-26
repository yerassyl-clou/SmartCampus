"""Two actual PG clients race about-to-send Groq budgets in a disposable DB.

Use --repo to point at the exact isolated candidate checkout. Connections are
only through the new mode-0700 Unix socket directory; no external HTTP, root
credentials, existing databases, product records, or pre-existing sockets.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import tempfile
from threading import Event
import time
from uuid import uuid4

import psycopg


MIGRATION="20261222151230_ordinary_groq_free_budget.sql"
LAST_BASE="20261221174000_syllabus_window.sql"
TAG="synthetic-ordinary-race"
ISSUER="https://staging.supabase.co/auth/v1"
BASE_ENV={"PATH":"/usr/bin:/bin","LC_ALL":"C"}


def scalar(conn,sql,args=None):
    return conn.execute(sql,args).fetchone()[0]


def seed(repo,connect):
    db=repo/"database/supabase"
    files=[repo/"tools/closed_stage/bootstrap.sql",
           *sorted(p for p in (db/"migrations").glob("*.sql") if p.name<=LAST_BASE),
           repo/"tools/closed_stage/release.sql",
           db/"operations/preview_api.sql",db/"operations/profile_api.sql",
           db/"migrations"/MIGRATION,repo/"tools/closed_stage/accounts.sql"]
    fixtures=[]
    with connect("setup",autocommit=True) as conn:
        for file in files:
            conn.execute(file.read_text(),prepare=False)
        conn.execute("""UPDATE smartcampus_private.ordinary_groq_policy SET
          enforced=true,free_no_paid_verified=true,account_tag=%s,
          verified_at=clock_timestamp()-interval '5 seconds',
          valid_until=clock_timestamp()+interval '30 minutes',
          verified_rpd=100,verified_rpm=10,verified_tpm=8000,verified_tpd=200000,
          external_rpd_bound=0,external_rpm_bound=0,external_tpm_bound=0,external_tpd_bound=0,
          evidence_sha256=repeat('a',64)
        """,(TAG,))
        for email in ("student@example.test","studentb@example.test"):
            owner=scalar(conn,"SELECT id FROM auth.users WHERE email=%s",(email,))
            session=uuid4()
            conn.execute("INSERT INTO auth.sessions VALUES(%s,%s,now()+interval '10 minutes')",(session,owner))
            conn.execute("""UPDATE public.auth_profiles SET verified_consent=true,consent_accepted_at=now(),
                 consent_version=(SELECT current_version FROM public.consent_policy) WHERE owner_key=%s""",(owner,))
            fixtures.append((owner,session))
    return fixtures


def actor(conn,fixture,*,tag=TAG):
    owner,session=fixture
    now=int(time.time())
    claims={"sub":str(owner),"session_id":str(session),"role":"authenticated","aud":"authenticated",
            "iss":ISSUER,"is_anonymous":False,"exp":now+600,"iat":now,
            "amr":[{"method":"oauth","timestamp":now}]}
    conn.execute("SET LOCAL ROLE smartcampus_workspace_api")
    conn.execute("SET LOCAL lock_timeout='8s'")
    conn.execute("SET LOCAL statement_timeout='10s'")
    conn.execute("""SELECT set_config('request.jwt.claim.sub',%s,true),
             set_config('request.jwt.claims',%s,true),set_config('smartcampus.groq_account_tag',%s,true)""",
             (str(owner),json.dumps(claims),tag))
    assert scalar(conn,"SELECT public.current_user_has_active_consent()") is True


def reserve(conn,fixture,op):
    return scalar(conn,"SELECT created FROM smartcampus_private.reserve_ai(%s,'registered',%s,1500)",
                  (op,fixture[0]))


def begin(conn,op):
    return scalar(conn,"SELECT smartcampus_private.begin_ai_send(%s)",(op,))


def race(connect,winner,loser,*,same_operation=False):
    ready=Event()
    release=Event()
    attempting=Event()
    pids={}
    first=uuid4()
    second=first if same_operation else uuid4()

    def worker(name,fixture,op):
        try:
            with connect("sc_groq_race_"+name) as conn:
                actor(conn,fixture)
                pids[name]=scalar(conn,"SELECT pg_backend_pid()")
                if name=="loser":
                    if not ready.wait(5):
                        raise AssertionError("winner did not acquire the budget")
                    attempting.set()
                if not reserve(conn,fixture,op):
                    return "replay"
                assert begin(conn,op) is True
                if name=="winner":
                    ready.set()
                    if not release.wait(8):
                        raise AssertionError("coordinator did not release ready winner")
                return "marked"
        except psycopg.errors.RaiseException as error:
            if error.diag.message_primary=="ai_quota_reached":
                return "quota"
            raise

    with ThreadPoolExecutor(max_workers=2) as pool:
        f=pool.submit(worker,"winner",winner,first)
        g=pool.submit(worker,"loser",loser,second)
        observed=False
        try:
            with connect("observer",autocommit=True) as c:
                if not attempting.wait(5):
                    raise AssertionError("contender did not start an actual reservation")
                cutoff=time.monotonic()+5
                while time.monotonic()<cutoff:
                    if scalar(c,"SELECT %s = ANY(pg_blocking_pids(%s))",
                              (pids["winner"],pids["loser"])):
                        observed=True
                        break
                    if g.done():
                        break
                    time.sleep(.05)
        finally:
            release.set()
        answers=(f.result(timeout=11),g.result(timeout=11))
    assert observed,("second client never demonstrably waited for admission lock",answers)
    assert answers==("marked","replay" if same_operation else "quota"),answers
    with connect("verify") as c:
        markers=c.execute("""SELECT operation_id,state,reserved_tokens FROM public.ai_usage_ledger
                               WHERE operation_id=ANY(%s::uuid[])""",
                          ([first] if same_operation else [first,second],)).fetchall()
    assert markers==[(first,"sending",1500)],markers


def suite(repo,connect):
    fixtures=seed(repo,connect)
    with connect("setup-rpd") as c:
        # 89 actual earlier-day sends inside rolling 24h, outside RPM/TPM.
        c.execute("""INSERT INTO public.ai_usage_ledger(operation_id,actor_class,subject_key,almaty_day,
          reserved_tokens,state,send_started_at,dispatch_almaty_day,charged_tokens,outcome_code)
          SELECT gen_random_uuid(),'registered',gen_random_uuid(),
            (now() at time zone 'Asia/Almaty')::date-1,100,'settled',least(now()-interval '5 minutes',
              date_trunc('day',now(),'Asia/Almaty')-interval '1 microsecond'),
            (now() at time zone 'Asia/Almaty')::date-1,100,'groq'
          FROM generate_series(1,89)""")
    race(connect,*fixtures)
    print("Two real PG clients: one latest rolling RPD dispatch, contender blocks then denied; one marker.",flush=True)

    with connect("setup-tpm") as c:
        c.execute("DELETE FROM public.ai_usage_ledger")
        c.execute("UPDATE smartcampus_private.ordinary_groq_policy SET external_tpm_bound=3001")
    race(connect,*fixtures)
    print("Two real PG clients: 2,999-token TPM remainder permits first 1,500 hold only; one marker.",flush=True)

    with connect("setup-replay") as c:
        c.execute("DELETE FROM public.ai_usage_ledger")
        c.execute("UPDATE smartcampus_private.ordinary_groq_policy SET external_tpm_bound=0")
    race(connect,fixtures[0],fixtures[0],same_operation=True)
    print("Two real PG clients, same operation key: one actual marker; the waiter observes replay.",flush=True)

    op=uuid4()
    with connect("setup-switch") as c:
        c.execute("DELETE FROM public.ai_usage_ledger")
    with connect("reserve-for-switch") as c:
        actor(c,fixtures[0]); assert reserve(c,fixtures[0],op)
    with connect("bound-mark-denied") as c:
        actor(c,fixtures[0],tag="wrong-credential-scope")
        try:
            begin(c,op)
        except psycopg.errors.RaiseException as exc:
            assert exc.diag.message_primary=="groq_capacity_unverified"
            c.rollback()
        else:
            raise AssertionError("mismatched account proof admitted an external dispatch")
    with connect("confirm-mark-denied") as c:
        assert c.execute("""SELECT state,send_started_at FROM public.ai_usage_ledger
                            WHERE operation_id=%s""",(op,)).fetchone()==("reserved",None)
    print("Changing the account tag between reserve and mark blocks before any send; pending hold retained.",flush=True)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--repo",type=Path,required=True)
    p.add_argument("--bin",type=Path,required=True,dest="pgbin")
    a=p.parse_args()
    repo=a.repo.resolve(strict=True)
    binaries=a.pgbin.resolve(strict=True)
    bininit,ctl=(binaries/"initdb"),(binaries/"pg_ctl")
    with tempfile.TemporaryDirectory(dir="/tmp",prefix="sc-groq-race-") as d:
        scratch=Path(d)
        socket=scratch/"sock"
        socket.mkdir(mode=0o700)
        cluster=scratch/"db"
        log=scratch/"postgres.log"
        port=55489  # Only names a Unix socket inside this process's fresh private dir.
        subprocess.run([bininit,"-D",cluster,"-U","postgres","-E","UTF8",
            "--auth-local=trust","--auth-host=reject","--no-sync"],
            env=BASE_ENV,check=True,stdout=subprocess.DEVNULL)
        def attach(name,*,autocommit=False):
            return psycopg.connect(host=str(socket),port=port,user="postgres",dbname="postgres",
                sslmode="disable",connect_timeout=3,application_name=name,autocommit=autocommit)

        try:
            subprocess.run([ctl,"-w","-D",cluster,"-l",log,"-o",
               f"-c listen_addresses='' -c unix_socket_directories={socket} "
               f"-c unix_socket_permissions=0700 -p {port}","start"],
               env=BASE_ENV,check=True,stdout=subprocess.DEVNULL)
            suite(repo,attach)
        except Exception:
            if log.is_file():
                print(log.read_text()[-3000:],flush=True)
            raise
        finally:
            if (cluster/"postmaster.pid").is_file():
                subprocess.run([ctl,"-w","-D",cluster,"-m","fast","stop"],env=BASE_ENV,
                    stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
if __name__=="__main__":
    main()
