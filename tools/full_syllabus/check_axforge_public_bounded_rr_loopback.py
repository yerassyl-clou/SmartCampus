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

from pathlib import Path
adopt=Path(os.environ["AX_R6_RR_ADOPT_SQL"]).resolve()
assert adopt.is_relative_to(Path("/tmp").resolve())
with db() as stale:
    stale.execute("set transaction isolation level repeatable read")
    stale_pid=stale.execute("select pg_backend_pid() p").fetchone()["p"]
    assert stale.execute("select count(*) n from smartcampus_private.axp_bounded_account").fetchone()["n"]==0
    with db() as owner:
        owner_pid=owner.execute("select pg_backend_pid() p").fetchone()["p"]
        assert stale_pid!=owner_pid
        owner.execute(adopt.read_text(),prepare=False)
        assert owner.execute("select count(*) n from smartcampus_private.axp_bounded_account").fetchone()["n"]==1
    # The stale backend genuinely cannot see the newly committed seal.
    assert stale.execute("select count(*) n from smartcampus_private.axp_bounded_account").fetchone()["n"]==0
    try:
        stale.execute("""with x as (select transaction_timestamp() t)
          insert into smartcampus_private.axforge_prod_period_charge(operation,account_tag,period_start,period_end,
                proof,wire_sha,input_hold,output_hold,accounted)
          select %s,repeat('e',64),x.t,x.t+interval '720 hours',repeat('c',64),repeat('f',64),400,128,528 from x""",
          (uuid.uuid4(),))
    except psycopg.errors.InsufficientPrivilege as e:
        assert e.diag.message_primary=="axforge_bounded_legacy_requires_read_committed",e.diag.message_primary
        stale.rollback()
    else:
        raise AssertionError("stale old snapshot bypassed R6 anchor veto")
with db() as owner:
    assert owner.execute("select count(*) n from smartcampus_private.axforge_prod_period_charge").fetchone()["n"]==1
print("PASS real pre-adoption REPEATABLE READ backend cannot see new seal but is denied before creating any legacy hold")
