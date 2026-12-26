"""Opt-in concurrency fixture on a newly initialized loopback PostgreSQL only."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import psycopg

REPO = Path(__file__).resolve().parents[2]
BIN = Path(os.environ['SMARTCAMPUS_LOCAL_POSTGRES_BIN']).resolve(strict=True)
DB = REPO / 'database/supabase'
PORT = int(os.getenv('SMARTCAMPUS_LOCAL_TEST_PORT', '55487'))
ENV = {'PATH':'/usr/bin:/bin','LC_ALL':'C'}
ISS = 'https://staging.supabase.co/auth/v1'
WORKSPACE = 'smartcampus_workspace_api'
FP = hashlib.sha256(b'SC synthetic owner request').hexdigest()
SF = hashlib.sha256(b'SC synthetic selected document').hexdigest()
NOTICE = 'role18-synthetic-notice'
OR='z-ai/glm-5.3:free'
CF='@cf/zai-org/glm-4.7-flash'
M = DB/'migrations/20261222111002_full_syllabus_assistant.sql'
Q = DB/'migrations/20261222111546_assistant_external_quota.sql'

def connect(name='setup'):
    return psycopg.connect(
        host='127.0.0.1', port=PORT, dbname='postgres', user='postgres',
        connect_timeout=3, application_name='role18_'+name, sslmode='disable'
    )

def scalar(conn, query, vals=None):
    return conn.execute(query, vals).fetchone()[0]

def run_as(conn, fixture):
    owner, session, _, _=fixture
    claims = {'sub':str(owner),'session_id':str(session),'role':'authenticated','aud':'authenticated',
              'iss':ISS,'is_anonymous':False,'exp':int(time.time())+600,'amr':[{'method':'oauth'}]}
    conn.execute('SET LOCAL ROLE smartcampus_workspace_api')
    conn.execute("SET LOCAL lock_timeout='3s'")
    conn.execute("SET LOCAL statement_timeout='5s'")
    conn.execute("SELECT set_config('request.jwt.claim.sub',%s,true),set_config('request.jwt.claims',%s,true)",
                 (str(owner),json.dumps(claims)))
    assert conn.execute("SELECT * FROM smartcampus_private.api_profile()").fetchone()[0] == 'privacy-v2'

def insert_operation(conn, fixture, op):
    owner, _, thread, document=fixture
    conn.execute("INSERT INTO smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result) VALUES (%s,%s,%s,'{}')",
                 (owner,op,FP))
    conn.execute("INSERT INTO smartcampus_private.assistant_operations(id,owner_key,operation_key,thread_id,document_id,request_fingerprint,source_fingerprint,notice_version)"
                 "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",(op,owner,op,thread,document,FP,SF,NOTICE))

def seed():
    fixtures=[]
    with connect('seed') as c:
        c.autocommit=True
        files=[REPO/'tools/closed_stage/bootstrap.sql', *sorted(p for p in (DB/'migrations').glob('*.sql') if p.name<M.name),
               REPO/'tools/closed_stage/release.sql', DB/'operations/preview_api.sql', DB/'operations/profile_api.sql',
               M,Q]
        for path in files:
            c.execute(path.read_text(),prepare=False)
        assert scalar(c,"SELECT rollout FROM smartcampus_private.assistant_config") == 'off'
        assert scalar(c,"SELECT count(*) FROM smartcampus_private.assistant_provider_policy") == 0
        for n in range(3):
            owner, session, thread, document, course = [uuid4() for _ in range(5)]
            email=f'role18-student-{n}@example.test'
            c.execute("INSERT INTO auth.users(id,email,email_confirmed_at,raw_user_meta_data) VALUES (%s,%s,now(),'{}')",(owner,email))
            c.execute("INSERT INTO auth.identities SELECT id,'google',jsonb_build_object('email',email,'email_verified',true,'sub',id::text) FROM auth.users WHERE id=%s",(owner,))
            c.execute("INSERT INTO auth.sessions(id,user_id) VALUES (%s,%s)",(session,owner))
            c.execute("INSERT INTO smartcampus_private.launch_participants(owner_key,google_email,issuer,role,active,run_id)"
                      " VALUES (%s,%s,%s,'student',true,'role18-synthetic')",(owner,email,ISS))
            c.execute("UPDATE public.auth_profiles SET verified_consent=true,consent_version='privacy-v2',consent_accepted_at=now() WHERE owner_key=%s",(owner,))
            c.execute("INSERT INTO public.courses(id,owner_key,title) VALUES (%s,%s,'Synthetic course')",(course,owner))
            c.execute("INSERT INTO public.documents(id,owner_key,course_id,title,ingestion_status) VALUES (%s,%s,%s,'Synthetic syllabus','ready')",(document,owner,course))
            c.execute("INSERT INTO public.threads(id,owner_key,course_id,title) VALUES (%s,%s,%s,'Synthetic chat')",(thread,owner,course))
            c.execute("INSERT INTO smartcampus_private.assistant_consents(owner_key,notice_version,recipients) VALUES (%s,%s,ARRAY['role18-or','role18-cf'])",(owner,NOTICE))
            fixtures.append((owner,session,thread,document))
        c.execute("UPDATE smartcampus_private.assistant_config SET rollout='all'")
        c.execute("""INSERT INTO smartcampus_private.assistant_provider_policy
          (provider,model,operator,recipient_id,approved,synthetic_only,verified_free,privacy_verified,account_verified,
           valid_until,quota_scope,max_input_tokens,context_tokens,max_output_tokens,requests_minute,requests_day,input_tokens_minute,units_day)
          VALUES
          ('openrouter',%s,'Synthetic','role18-or',true,false,true,true,true,now()+interval '1 hour','role18',24000,28000,2000,1,1,80000,150000),
          ('cloudflare',%s,'Synthetic','role18-cf',true,false,true,true,true,now()+interval '1 hour','role18',24000,28000,2000,null,null,null,9000)""",(OR,CF))
    return fixtures

def race(cases, work):
    gate = Barrier(len(cases))
    def do(case):
        with connect('worker') as conn:
            gate.wait(timeout=10)
            run_as(conn,case[0])
            return work(conn,*case)
    with ThreadPoolExecutor(max_workers=len(cases)) as pool:
        return [f.result(timeout=15) for f in [pool.submit(do,case) for case in cases]]

def claim(conn, fixture, op):
    result = scalar(conn,"SELECT smartcampus_private.assistant_claim_slot()")
    if result=='ok':
        # Exact SQL guard holds the xact lock through receipt and lease INSERTs.
        # The real API does not yet contain this caller; this is the isolated harness.
        insert_operation(conn,fixture,op)
    return fixture,op,result

def reserve(conn, fixture, op, provider, model):
    rd=scalar(conn,"SELECT smartcampus_private.assistant_reserve_external(%s,%s,%s,%s,%s,21000,2000)",
              (op,provider,model,NOTICE,SF))
    return fixture,op,rd

def settle(conn, fixture, op, provider, state, i, o, error):
    return scalar(conn,"SELECT smartcampus_private.assistant_settle_external(%s,%s,%s,%s,%s,%s,13)",
                  (op,provider,state,i,o,error))

def suite():
    fixtures=seed()
    admitted=race([(fixture,uuid4()) for fixture in fixtures for _ in range(2)],claim)
    adm=Counter(x[2] for x in admitted)
    assert adm=={'ok':2,'send_pending':2,'assistant_busy':2}, adm
    winners=[a for a in admitted if a[2]=='ok']
    loser=next(f for f in fixtures if all(a[0]!=f for a in winners))
    with connect() as c:
        counts=c.execute("SELECT count(*) FROM smartcampus_private.assistant_operations WHERE state='pending' GROUP BY owner_key").fetchall()
        assert counts==[(1,),(1,)],counts
    print("CLAIM simultaneous 6 calls/3 distinct synthetic students: 2 admitted, 2 owner-pending, 2 environment-busy; exactly 2 leases, 1 per owner", flush=True)

    rb=race([(fixture,op,'openrouter',OR) for fixture,op,_ in winners],reserve)
    rc=Counter(x[2] for x in rb)
    assert rc=={'ok':1,'skipped_limit':1}, rc
    or_w=next(k for k in rb if k[2]=='ok')
    or_l=next(k for k in rb if k[2]=='skipped_limit')
    with connect() as c:
        assert scalar(c,"SELECT count(*) FROM smartcampus_private.assistant_attempts") == 1
        assert scalar(c,"SELECT sum(reserved_units) FROM smartcampus_private.assistant_usage_daily WHERE provider='openrouter' AND resource='requests'") == 1
    print("PROVIDER simultaneous OpenRouter reserve on both leases under synthetic 1-request limit: 1 reserved, 1 capacity-skip; exactly 1 attempt and request hold",flush=True)

    with connect() as c:
        run_as(c,or_w[0])
        assert settle(c,*or_w[:2],'openrouter','rejected',None,None,'rate_limit') == 'rejected'
    cf=race([(*or_w[:2],'cloudflare',CF)]*2,reserve)
    assert Counter(x[2] for x in cf)=={'ok':1,'operation_conflict':1},cf
    st=race([(*or_w[:2],'cloudflare','succeeded',20500,80,None)]*2,settle)
    assert st==['succeeded','succeeded'],st
    with connect() as c:
        hold=c.execute("SELECT reserved_units,actual_units FROM smartcampus_private.assistant_usage_daily WHERE provider='cloudflare' AND resource='neurons'").fetchone()
        assert hold==(189,116),hold
        assert scalar(c,"SELECT count(*) FROM smartcampus_private.assistant_operations WHERE first_sent_at IS NOT NULL")==1
    print("REPLAY simultaneous reserve same operation: one Cloudflare attempt; simultaneous settlement twice returns same success and accounts actual neurons 116 exactly once (189 reserved); 1 personal send across fallback",flush=True)

    # Harness has no finalizer; leave or_w expired with settled attempts as a control.
    # Queue a fallback on the other allowed lease; mark the stored lease expired
    # to model process interruption without sleeping for production's 3-minute lease.
    with connect() as c:
        run_as(c,or_l[0])
        assert reserve(c,*or_l[:2],'cloudflare',CF)[2]=='ok'
    with connect() as c:
        c.execute("UPDATE smartcampus_private.assistant_operations SET lease_until=clock_timestamp()-interval '1 second'")
    def sweep(conn, fixture):
        return scalar(conn,"SELECT smartcampus_private.assistant_sweep()")
    sw=race([(fixtures[0],),(fixtures[1],)],sweep)
    assert sorted(sw)==[0,2],sw
    with connect() as c:
        assert c.execute("SELECT state,error_class FROM smartcampus_private.assistant_operations WHERE id=%s",(or_l[1],)).fetchone()==('uncertain','dispatch_interrupted')
        assert c.execute("SELECT status,error_class FROM smartcampus_private.assistant_attempts WHERE operation_id=%s",(or_l[1],)).fetchone()==('uncertain','dispatch_interrupted')
        assert c.execute("SELECT reserved_units,actual_units FROM smartcampus_private.assistant_usage_daily WHERE provider='cloudflare' AND resource='neurons'").fetchone()==(378,116)
        assert scalar(c,"SELECT count(*) FROM public.ai_usage_ledger")==0
    fresh=race([(or_l[0],uuid4()),(loser,uuid4())],claim)
    assert [a[2] for a in fresh]==['ok','ok'],fresh
    print("RECOVERY parallel sweeps close 2 stale leases exactly once (2 + 0); uncertain send persists, held quota retained (378 reserved/116 actual), both slots available again, legacy ledger untouched",flush=True)

    with connect() as c:
        # Fresh mock leases are completed controls only; not production result publication.
        c.execute("UPDATE smartcampus_private.assistant_operations SET state='cancelled', created_at=clock_timestamp()-interval '2 minutes'")
        for _ in range(5):
            op=uuid4()
            insert_operation(c,loser,op)
            c.execute("UPDATE smartcampus_private.assistant_operations SET state='cancelled' WHERE id=%s",(op,))
    b=race([(loser,uuid4())],claim)[0]
    assert b[2]=='assistant_rate_limit',b
    with connect() as c:
        prior=scalar(c,"SELECT count(*) FROM smartcampus_private.assistant_operations WHERE owner_key=%s",(loser[0],))
        for _ in range(prior,15):
            insert_operation(c,loser,uuid4())
        # Seed a full Almaty usage day (actual sends were not generated).
        c.execute("UPDATE smartcampus_private.assistant_operations SET state='succeeded',first_sent_at=clock_timestamp(),created_at=clock_timestamp()-interval '2 minutes' WHERE owner_key=%s",(loser[0],))
    d=race([(loser,uuid4())],claim)[0]
    assert d[2]=='assistant_daily_limit',d
    print("BOUNDARIES serial seeded controls: fifth new operation in previous 60s blocks the next, and 15 Almaty-day first sends block the next; no provider calls",flush=True)

with tempfile.TemporaryDirectory(prefix='sc-role18-tcp-',dir='/tmp') as directory:
    d=Path(directory)
    subprocess.run([BIN/'initdb','-D',d/'db','-U','postgres','-E','UTF8','--auth-local=reject','--auth-host=trust'],
                   env=ENV,check=True,stdout=subprocess.DEVNULL)
    try:
        subprocess.run([BIN/'pg_ctl','-w','-D',d/'db','-l',d/'postgres.log','-o',
                        f"-c unix_socket_directories='' -c listen_addresses=127.0.0.1 -p {PORT}",'start'],
                       env=ENV,check=True,stdout=subprocess.DEVNULL)
        suite()
    except Exception:
        print((d/'postgres.log').read_text()[-2400:] if (d/'postgres.log').exists() else 'no server log',flush=True)
        raise
    finally:
        subprocess.run([BIN/'pg_ctl','-D',d/'db','-m','immediate','-w','stop'],env=ENV,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
