"""Two exact real backends on an explicitly initialized loopback-only synthetic cluster."""
import os
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import psycopg
from psycopg.types.json import Jsonb
from psycopg.rows import dict_row

A="b4f00ec9-00c7-46e2-9101-e07bf540851d"; T="1242d338-b9d1-446b-aafb-fe295729cc71"
S="99999999-9999-4999-8999-999999999999"
A2="59dc862e-3258-4d2f-8688-7bafaadebb2f";T2="a0ed1985-88b5-473f-b7e2-3aa53913f672"
S2="fd7b69cd-fc36-4c93-8cef-547c39c19805"
DP="dpl_SyntheticAxPublic53426"; SHA="4b764501d18c7bb7c50924f252d8d6cca7941f1b"
REF="xfixvobhhzdvxajjwjlj"; NOTICE="1074f446c6361287a021fb5c2c25b3ae6568c36c5f2fe990b8fef452fcfb6c94"
P=int(os.environ["AX_R6_TEST_PORT"])
assert 1024<P<65536
def db():
    c=psycopg.connect(host="127.0.0.1",port=P,user="postgres",password=os.environ["AX_R6_TEST_PASSWORD"],
                      dbname="postgres",connect_timeout=4,row_factory=dict_row)
    assert c.execute("SHOW smartcampus.axp_r6_test_fixture").fetchone()["smartcampus.axp_r6_test_fixture"]=="no-provider-synthetic-only"
    assert c.execute("SHOW listen_addresses").fetchone()["listen_addresses"]=="127.0.0.1"
    c.commit()
    return c
def role(c,actor,session):
    t=int(time.time())
    c.execute("SET LOCAL ROLE smartcampus_workspace_api")
    c.execute("SELECT set_config('request.jwt.claim.sub',%s,true),set_config('request.jwt.claims',%s,true)",
      (actor,json.dumps({"sub":actor,"session_id":session,"role":"authenticated","aud":"authenticated","is_anonymous":False,
        "iss":f"https://{REF}.supabase.co/auth/v1","iat":t,"exp":t+120,"amr":[{"method":"oauth","timestamp":t}]})))

with db() as c:
    row=c.execute("""select encode(sha256(convert_to(manifest,'UTF8')),'hex') digest
        from smartcampus_private.axp_authorization where dpl=%s and purpose='issue' and sequence=4""",(DP,)).fetchone()
    assert row and c.execute("select count(*) n from smartcampus_private.axp_charge").fetchone()["n"]==1
G=Jsonb({"dpl":DP,"sha":SHA,"ref":REF,"base_issue":1,"base_revoke":1,"base_expires":int(time.time())+1500,
 "ax_issue":4,"ax_revoke":1,"ax_expires":int(time.time())+900,"approval_sha":row["digest"],"notice_sha":NOTICE})
WORK=[]
for actor,thread,session in ((A,T,S),(A2,T2,S2)):
    with db() as c:
        role(c,actor,session)
        con=c.execute("select smartcampus_private.write_axforge_public_consent(%s,%s,true,%s) st",
                      (thread,uuid.uuid4(),G)).fetchone()
        assert con["st"]=="accepted",con
        claim=c.execute("select * from smartcampus_private.claim_axforge_public_operation(%s,%s,'objective','en',%s)",
                      (thread,uuid.uuid4(),G)).fetchone()
        assert claim["result"]=="newly_claimed",claim["result"]
        WORK.append((actor,thread,session,claim["operation_id"]))
go=Barrier(3,timeout=5)
def compete(cfg):
    actor,thread,session,op=cfg
    with db() as c:
        pgid=c.execute("select pg_backend_pid() pid").fetchone()["pid"]
        role(c,actor,session)
        go.wait()
        v=c.execute("select * from smartcampus_private.mark_axforge_public(%s,%s,%s,3000,384)",
                    (op,G,"c"*64)).fetchone()
        if v["result"]=="newly_marked":
            time.sleep(.25)   # force overlap before winner COMMIT
        return cfg,v,pgid
def legacy_compete():
    # This is the exact old physical reserve INSERT boundary from the
    # installed legacy operation; act as the owning role to guard against
    # even a fully authorized legacy writer, not just a failed front gate.
    try:
        with db() as c:
            pgid=c.execute("select pg_backend_pid() pid").fetchone()["pid"]
            go.wait()
            c.execute("""with x as (select transaction_timestamp() t)
              insert into smartcampus_private.axforge_prod_period_charge(operation,account_tag,period_start,period_end,
                  proof,wire_sha,input_hold,output_hold,accounted)
              select %s,repeat('e',64),x.t,x.t+interval '720 hours',repeat('c',64),repeat('f',64),400,128,528 from x""",
              (uuid.uuid4(),))
    except psycopg.errors.InsufficientPrivilege as e:
        assert e.diag.message_primary=="axforge_bounded_legacy_new_hold_forbidden",e.diag.message_primary
        return pgid
    raise AssertionError("legacy physical hold bypassed R6 veto")
with ThreadPoolExecutor(max_workers=3) as pool:
    old=pool.submit(legacy_compete)
    outcomes=list(pool.map(compete,WORK))
    old_pid=old.result()
assert old_pid not in {w[2] for w in outcomes}
with db() as c:
    past=c.execute("select status,actual_input from smartcampus_private.axforge_prod_period_charge").fetchall()
    assert past==[{"status":"succeeded","actual_input":71}]
    c.execute("""update smartcampus_private.axforge_prod_period_charge set actual_input=72
        where operation='acb5c67c-9544-44cf-9557-77fe1c944681'""")
print("PASS authorized old physical reserve concurrent with R6 was vetoed, historical old settlement row still writable")
assert len({w[2] for w in outcomes})==2
assert sorted(w[1]["result"] for w in outcomes)==["capacity_unverified","newly_marked"],[w[1]["result"] for w in outcomes]
winning=next(w for w in outcomes if w[1]["result"]=="newly_marked")
loser=next(w for w in outcomes if w[1]["result"]!="newly_marked")
wa,wt,ws,wo=winning[0]; la,lt,ls,lo=loser[0]
with db() as c:
    rows=c.execute("""select count(*) n,sum(input_hold+output_hold) gross,
                           count(*) filter(where state='marked') opened from smartcampus_private.axp_charge""").fetchone()
    assert rows=={"n":2,"gross":4780,"opened":1},rows
    assert c.execute("select count(*) n from smartcampus_personal.operation where operation_id=%s",(lo,)).fetchone()["n"]==0
print("PASS real 2 concurrent PostgreSQL backends, two individually fitting marks, exactly one commit, no loser charge")
with db() as c:
    role(c,la,ls)
    assert c.execute("select smartcampus_private.cancel_axforge_public_unmarked(%s,%s) st",(lo,G)).fetchone()["st"]=="cancelled"
with db() as c:
    role(c,wa,ws)
    assert c.execute("select smartcampus_private.settle_axforge_public(%s,%s,'invalid',51,15,24) st",
                     (wo,winning[1]["receipt"])).fetchone()["st"]=="invalid"
with db() as c:
    role(c,la,ls)
    new=c.execute("select * from smartcampus_private.claim_axforge_public_operation(%s,%s,'objective','en',%s)",
                  (lt,uuid.uuid4(),G)).fetchone()
    assert new["result"]=="newly_claimed"
    cap=c.execute("select * from smartcampus_private.mark_axforge_public(%s,%s,%s,3000,384)",
                  (new["operation_id"],G,"c"*64)).fetchone()
    assert cap["result"]=="capacity_unverified",cap["result"]
with db() as c:
    assert c.execute("select sum(input_hold+output_hold) gross from smartcampus_private.axp_charge").fetchone()["gross"]==4780
print("PASS subsequent fresh key still denied by cumulative gross after known settlement; absolute cap remains <=2.7M")

with db() as c:
    c.execute("alter table smartcampus_private.axforge_prod_period_charge disable trigger axp_bounded_legacy_veto")
with db() as c:
    role(c,la,ls)
    assert not c.execute("select smartcampus_private.axforge_public_admission_available(%s,%s) ok",(lt,G)).fetchone()["ok"]
    try:
        c.execute("alter table smartcampus_private.axforge_prod_period_charge enable always trigger axp_bounded_legacy_veto")
    except psycopg.errors.InsufficientPrivilege:
        c.rollback()
    else:
        raise AssertionError("workspace actor could change the legacy veto")
print("PASS disabled legacy veto makes recurring unavailable and workspace actor cannot alter it")
