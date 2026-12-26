"""Socketless real PG + ASGI + actual TLS framing, all inputs synthetic."""
from contextlib import contextmanager
from datetime import date,datetime,timedelta,timezone
from hashlib import sha256
from pathlib import Path
from threading import RLock
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID
import json,os,re,select,socket,subprocess,sys,tempfile,time

import httpcore,jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from backend.app.auth_v2 import require_actor
from backend.app.routes.v2.assistant_public_axforge import install_public_axforge_router
from backend.app.services.assistant import axforge_public_bootstrap as boot, axforge_public_delivery as d, axforge_public_policy as p
from backend.app.services.assistant.context import assemble_context
from backend.app.services.assistant.release_capsule import (AUDIENCES,HEADER_TYPES,ISSUER,PinnedPublicKey,DeploymentIdentity)
from backend.app.data.assistant_release_pg import ReleaseSequencePin
from backend.app.services.assistant.production_bootstrap import FunctionIdentityBoundary, _TOKENS
from backend.app.services.assistant.vercel_identity import verify_vercel_identity

assert len(sys.argv) in (2,3) and (len(sys.argv)==2 or sys.argv[2] in ("--bounded","--one-shot-under-overlay","--local-invalid")),(
    "usage: check_axforge_public_joint_single.py <PG16 bin directory> [--bounded|--one-shot-under-overlay|--local-invalid]")
OVERLAY_RUN=len(sys.argv)==3 and sys.argv[2] in ("--bounded","--one-shot-under-overlay")
BOUNDED_RUN=OVERLAY_RUN and sys.argv[2]=="--bounded"
LOCAL_INVALID=len(sys.argv)==3 and sys.argv[2]=="--local-invalid"
PG=Path(sys.argv[1]).resolve(strict=True)
assert (PG/"postgres").is_file() and (PG/"initdb").is_file()
SOURCE=ROOT/"tools/full_syllabus/check_axforge_public_publication_single.py"
ACCOUNT="orx_"+"live_"+"fake_for_offline_application_only_012345"
QUOTE="Understand academic design."
AUTHOR="b4f00ec9-00c7-46e2-9101-e07bf540851d"
THREAD="1242d338-b9d1-446b-aafb-fe295729cc71"
DOC="c3bf9790-8619-41f6-a02a-7dae38effec3"
CHUNK="1b5994f1-c10a-4665-8dab-93fdc027de25"
SOURCE_SHA="88bdd75322b6763c76aeb3f6bbadab0ce19075ea071f790e5a3490cbf8a1c187"
PROJECT_REF="xfixvobhhzdvxajjwjlj"
DEPLOYMENT="dpl_SyntheticAxPublic53426"
SHA="4b764501d18c7bb7c50924f252d8d6cca7941f1b"
HASH=lambda value:sha256(value.encode("utf-8")).hexdigest()
BUILD_CLOCK=int(time.time())
DOC_SOURCE=assemble_context(DOC,[dict(chunk_id=CHUNK,chunk_index=0,locator="page:1",excerpt=QUOTE)],
                            source_sha256=SOURCE_SHA,expected_chunk_count=1,expected_text_sha256=HASH(QUOTE))


def deny_tcp(*_a,**_k):
    raise AssertionError("Network sockets forbidden")


socket.socket.connect=deny_tcp
socket.socket.connect_ex=deny_tcp


def literal(value):
    """Fixture adapter uses PostgreSQL literals; only application-owned local data."""
    if type(value) is Jsonb:
        return literal(json.dumps(value.obj))+"::jsonb"
    if type(value) is UUID:
        return literal(str(value))+"::uuid"
    if type(value) is str:
        return "'"+value.replace("'","''")+"'"
    if type(value) is int:
        return str(value)
    if type(value) is bool:
        return "true" if value else "false"
    if value is None:
        return "null"
    if type(value) is list:
        return "ARRAY["+','.join(literal(v) for v in value)+"]"
    raise AssertionError(type(value).__name__)


class Result:
    def __init__(self,rows):
        self.rows=rows
        self.rowcount=len(rows)
    def fetchone(self):
        return self.rows[0] if self.rows else None
    def fetchall(self):
        return self.rows
    def __iter__(self):
        return iter(self.rows)


class Standalone:
    def __init__(self,dbfile):
        self.process=subprocess.Popen([str(PG/"postgres"),"--single","-j","-D",str(dbfile),"postgres"],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,bufsize=1,
            env={"PATH":"/usr/bin:/bin","TZ":"UTC"})
        self.n=0
        self.pending=b""
    def stop_on_fixture_error(self, message):
        # A failed SQL statement can abort BEGIN, so its next SELECT marker
        # cannot execute. Stop this disposable child rather than await forever.
        print(message,flush=True)
        self.process.terminate()
        try: self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill(); self.process.wait(timeout=10)
        raise AssertionError(message)
    def command(self,stmt):
        self.n+=1
        marker=f"AXLAB_END_{self.n:08}"
        stmt=stmt.strip().rstrip(";")
        self.process.stdin.write(f"{stmt};\n\nSELECT '{marker}' AS axlab_mark;\n\n")
        self.process.stdin.flush()
        lines=[]
        # 30 s is above the native install's 20 s statement limit. This
        # caps only a broken test-process pipe; never reports an unchecked pass.
        deadline=time.monotonic()+30
        while True:
            while b"\n" in self.pending:
                raw,self.pending=self.pending.split(b"\n",1)
                line=raw.decode("utf-8",errors="replace")+"\n"
                if any(x in line for x in ("ERROR:","FATAL:","PANIC:")):
                    self.stop_on_fixture_error(line+"SCOPE_SQL "+stmt[:350])
                if f'axlab_mark = "{marker}"' in line:
                    return lines
                lines.append(line)
            remaining=deadline-time.monotonic()
            if remaining<=0 or not select.select([self.process.stdout],[],[],remaining)[0]:
                self.stop_on_fixture_error("PostgreSQL fixture marker timeout; SCOPE_SQL "+stmt[:350])
            block=os.read(self.process.stdout.fileno(),65536)
            if not block:
                self.stop_on_fixture_error("PostgreSQL fixture stopped before marker; SCOPE_SQL "+stmt[:350])
            self.pending+=block
    def execute(self,query,args=()):
        it=iter(args)
        sql=re.sub(r"%s",lambda _:literal(next(it)),query.strip()).rstrip(";")
        assert list(it)==[]
        lower=sql.lower()
        if lower.startswith(("select","with","insert","update","delete")):
            if lower.startswith(("insert","update","delete")) and not re.search(r"\breturning\b",lower):
                sql+=" RETURNING 1"
            statement=("WITH axlab_rows AS ("+sql+") SELECT encode(convert_to("
              "COALESCE(json_agg(row_to_json(axlab_rows)),'[]'::json)::text,'UTF8'),'hex') AS axlab_reply FROM axlab_rows")
            out=self.command(statement)
            packet=next(re.search(r'axlab_reply = "([a-f0-9]+)"',line).group(1) for line in out
                        if re.search(r'axlab_reply = "([a-f0-9]+)"',line))
            arr=json.loads(bytes.fromhex(packet))
            if "axforge_public" in lower:
                for row in arr:
                    for k in ("document_id","edition_id","operation_id","receipt","message_id"):
                        if row.get(k): row[k]=UUID(row[k])
                    if row.get("launch_not_after"): row["launch_not_after"]=datetime.fromisoformat(row["launch_not_after"])
            return Result(arr)
        return Result([]) if self.command(sql) is not None else None
    def close(self):
        if self.process.poll() is None: self.process.stdin.close()
        self.process.wait(timeout=10)


def seed(pgfile):
    saved=sys.argv[:]
    sys.argv=[str(SOURCE),str(PG/"postgres"),str(pgfile)]
    g={"__file__":str(SOURCE)}
    exec(compile(SOURCE.read_text().split("\nG=",1)[0],str(SOURCE),"exec"),g)
    sys.argv=saved
    # The current application calls the native consent-revision API even in
    # V1. Install its exact reviewed production-compatible prerequisites in
    # this disposable database, with the standing selector still unmounted.
    # The six historical native single suites retain pre-overlay R5 coverage;
    # every joint application variant must test the current real schema.
    from tools.full_syllabus.check_axforge_standing_v2_postgres import installation
    seed_rows=g["parts"][-2].replace("'paragraph:1'","'page:1'")
    # Real production admission requires the launch participant before the
    # fixture profile's verified-consent update, not the former fake table.
    profile=re.search(r"update public.auth_profiles .*?;",seed_rows,re.S).group()
    seed_rows=seed_rows.replace(profile,"")
    position=seed_rows.index("insert into auth.sessions")
    seed_rows=seed_rows[:position]+profile+"\n"+seed_rows[position:]
    edition=g["parts"][-1].replace("repeat('a',64)",literal(HASH(QUOTE))).replace("repeat('f',64)",literal(DOC_SOURCE.fingerprint))
    edition=edition.replace("repeat('d',64)",literal(HASH(ACCOUNT)))
    parts=installation()+[
        f"set smartcampus.axforge_standing_install_ref='{PROJECT_REF}';",
        (ROOT/"database/supabase/operations/axforge_public_standing_base_v2_candidate.sql").read_text(),
        "update smartcampus_private.production_admission set mode='open';",
        seed_rows,edition,
    ]
    input_sql=[]
    for part in parts:
        p2=re.sub(r"^[ \t]*(?:begin|commit)[ \t]*;[ \t]*$","",part,flags=re.MULTILINE|re.IGNORECASE)
        input_sql.append("DO $exact_batch$ BEGIN EXECUTE convert_from(decode('"+p2.encode().hex()+"','hex'),'UTF8'); END $exact_batch$;")
    run=subprocess.run([str(PG/"postgres"),"--single","-j","-D",str(pgfile),"postgres"],text=True,input="\n\n".join(input_sql)+"\n\n",
        capture_output=True,check=True,timeout=60,env={"PATH":"/usr/bin:/bin","TZ":"UTC"})
    errs=[x for x in (run.stdout+run.stderr).splitlines() if "ERROR:" in x]
    assert not errs,errs


def authentic_review(db):
    expected=DeploymentIdentity("team_SyntheticAxPublic","prj_SyntheticAxPublic",DEPLOYMENT,
        "smartcampus-backend-123456789-yerassyl-clous-projects.vercel.app","123456789","main",SHA,PROJECT_REF,
        "tuzspnktaesibhpecrzo","12345678-1234-4123-8123-123456789012","test-ax-public")
    observed=db.execute("SELECT manifest::jsonb AS m FROM smartcampus_private.axp_authorization WHERE purpose='issue'").fetchone()
    now=int(time.time())
    obj=observed["m"]
    obj.update(reviewed_at=now-2,expires_at=now+300,delivery_mode=p.DIRECT,wire_binding_sha="1"*64,
                      catalog_sha="2"*64,actual_vendor_used=0,controller_approval_ref_sha="3"*64,
               vendor_terms_snapshot_sha="4"*64,account_evidence_sha="5"*64,token_bound_sha="6"*64)
    obj.update(region_reviewed_at=now-3,terms_reviewed_at=now-3)
    obj["region_binding_sha"]=p.region_binding_digest(obj)
    expected_fields=p._FIELDS|p._LIVE_FIELDS
    if BOUNDED_RUN:
        cutoff=int(time.time())+1800
        reviewed=int(time.time())-4
        anchor={"schema":"axforge-public-bounded-account-v1","mode":p.BOUNDED,
            "account_tag":"e"*64,"key_sha256":HASH(ACCOUNT),"initial_wallet_evidence_sha":"5"*64,
            "recurring_authority_sha":"9"*64,"vendor_terms_sha":"4"*64,"reviewed_epoch":reviewed,
            "cutoff_epoch":cutoff,"carried_native_gross":0,"outside_used_floor":0,"outside_holds_floor":0,
            "free_remaining_lower":20000,"max_cumulative_gross":2700000,"verified_free_wallet_only":True,
            "verified_billing_disabled":True,"recurring_authorized":True,"verified_no_auto_topup":True,
            "verified_no_paid_continuation":True,"verified_sole_writer":True,"prior_meter_reconciled":True,"no_rollover":True}
        canonical=p._canonical(anchor)
        db.execute("SELECT smartcampus_private.axp_pause()")
        db.execute("SELECT set_config('smartcampus.axforge_bounded_adopt_ref',%s,false)",(PROJECT_REF,))
        db.execute("""INSERT INTO smartcampus_private.axp_bounded_account
         VALUES(true,%s,%s,%s,%s,%s,%s,%s,to_timestamp(%s),to_timestamp(%s),0,0,0,20000,false)""",
         (anchor["account_tag"],anchor["key_sha256"],HASH(canonical),canonical,"5"*64,"9"*64,"4"*64,reviewed,cutoff))
        db.execute("UPDATE smartcampus_private.axp_account SET paused=false WHERE singleton")
        obj.update(funding_mode=p.BOUNDED,recurring_authorized=True,aggregate_policy_sha=HASH(canonical),nonrenewing_cutoff=cutoff)
        expected_fields|=p._BOUNDED_FIELDS
    raw=p._canonical(obj)
    assert set(obj)==expected_fields,(set(obj)-expected_fields,expected_fields-set(obj))
    keys={}
    for purpose in ("issue","revoke"):
        key=Ed25519PrivateKey.generate()
        kid=f"axforge-public-v1-{purpose}-offline"
        claims=dict(iss=ISSUER,aud=AUDIENCES[purpose],sub=expected.subject,iat=now-5,nbf=now-4,exp=now+600,
                    jti=str(UUID(int=5 if purpose=="issue" else 4)),schema=1,purpose=purpose,sequence=2,
                    target=expected.target_claim(),review_ref="offline-public-test")
        if purpose=="issue": claims["attestation_sha256"]=HASH(raw)
        capsule=jwt.encode(claims,key,algorithm="EdDSA",headers={"typ":HEADER_TYPES[purpose],"kid":kid})
        db.execute("INSERT INTO smartcampus_private.axp_authorization VALUES(%s,%s,2,false,%s,%s)",
                   (DEPLOYMENT,purpose,capsule,raw if purpose=="issue" else None))
        keys[kid]=PinnedPublicKey(purpose,key.public_key(),now-300,now+900)
    return expected,keys


def native_app(db,expected,keys,*,interrupt=False):
    state={"writes":[],"calls":0}
    lock=RLock()
    claims=dict(sub=AUTHOR,session_id="99999999-9999-4999-8999-999999999999",role="authenticated",aud="authenticated",
                iss=f"https://{PROJECT_REF}.supabase.co/auth/v1",iat=BUILD_CLOCK-2,exp=BUILD_CLOCK+180,is_anonymous=False,
                amr=[dict(method="oauth",timestamp=BUILD_CLOCK-2)])
    @contextmanager
    def tx(actor,consent=True):
        assert actor==AUTHOR
        with lock:
            db.execute("BEGIN")
            try:
                db.execute("SET LOCAL ROLE smartcampus_workspace_api")
                db.execute("SET LOCAL search_path=pg_catalog,public")
                db.execute("SELECT set_config('request.jwt.claim.sub',%s,true),set_config('request.jwt.claims',%s,true)",
                           (AUTHOR,json.dumps(claims)))
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            else:
                db.execute("COMMIT")
    resolver=lambda _e,_a,ordinary_only:SimpleNamespace(_verified_host=lambda:True,_expected=expected,
         _current=lambda a,purpose:SimpleNamespace(capsule=SimpleNamespace(sequence=1)),
         personal_marker_pin=lambda a:ReleaseSequencePin(DEPLOYMENT,1,1,BUILD_CLOCK+900))
    env={"VERCEL":"1","VERCEL_ENV":"production","VERCEL_TARGET_ENV":"production","VERCEL_URL":expected.backend_hostname,
         "VERCEL_GIT_COMMIT_SHA":SHA,"VERCEL_DEPLOYMENT_ID":DEPLOYMENT,"SMARTCAMPUS_PRODUCTION_SUPABASE_REF":PROJECT_REF,
         d.GATE:d.MODE,"SMARTCAMPUS_ASSISTANT_PERSONAL_METER_GATE":"personal-canonical-v1",d.TOKEN_ENV:ACCOUNT}
    if BOUNDED_RUN:
        env[p.BOUNDED_GATE]=p.BOUNDED_GATE_VALUE
    fake_platform_key=generate_private_key(public_exponent=65537,key_size=2048)
    plat_now=int(time.time())
    plat_owner="yerassyl-clous-projects"
    platform_claims=dict(iss="https://oidc.vercel.com/"+plat_owner,aud="https://vercel.com/"+plat_owner,
        sub="owner:"+plat_owner+":project:smartcampus-backend:environment:production",
        iat=plat_now-2,nbf=plat_now-1,exp=plat_now+180,owner=plat_owner,owner_id=expected.vercel_team_id,
        project="smartcampus-backend",project_id=expected.vercel_project_id,deployment_id=DEPLOYMENT,environment="production")
    platform=jwt.encode(platform_claims,fake_platform_key,algorithm="RS256",headers={"kid":"local-fixture"})
    def mock_platform(ident):
        tokens=_TOKENS.get()
        return len(tokens)==1 and verify_vercel_identity(tokens[0],expected=ident,
                     public_keys={"local-fixture":fake_platform_key.public_key()}) is ident
    svc=boot.ProductionPublicService(env,keys,tx=tx,resolver=resolver,platform=mock_platform)
    api=FastAPI()
    api.add_middleware(FunctionIdentityBoundary)
    api.dependency_overrides[require_actor]=lambda:AUTHOR
    assert install_public_axforge_router(api,env,svc)
    client=TestClient(api,headers={'x-vercel-oidc-token':platform})
    route=f"/threads/{THREAD}/assistant/public-material"
    first=client.get(route)
    assert first.status_code==200,first.json()
    assert first.json()["data"]["available"] and not first.json()["data"]["accepted"]
    assert first.json()["data"]["document_id"]==DOC
    revision=first.json()["data"]["consent_revision"]
    assert revision==0
    wrong=str(UUID(int=9901))
    wrong_consent=client.post(route+"/consent",headers={"idempotency-key":str(UUID(int=998))},
                      json={"accepted":True,"notice":p.NOTICE,"notice_sha":boot.DIGEST,"document_id":wrong,"expected_revision":revision})
    assert wrong_consent.status_code==404,wrong_consent.json()
    current=client.get(route).json()["data"]
    assert current["accepted"] is False and current["consent_revision"]==revision
    agree=client.post(route+"/consent",headers={"idempotency-key":str(UUID(int=100))},
                      json={"accepted":True,"notice":p.NOTICE,"notice_sha":boot.DIGEST,"document_id":DOC,"expected_revision":current["consent_revision"]})
    assert agree.status_code==200,agree.json()
    latest=client.get(route).json()["data"]
    assert latest["accepted"] is True and latest["consent_revision"]==revision+1
    stale=client.post(route+"/consent",headers={"idempotency-key":str(UUID(int=997))},
                     json={"accepted":True,"notice":p.NOTICE,"notice_sha":boot.DIGEST,"document_id":DOC,"expected_revision":revision})
    assert stale.status_code==409 and stale.json()["error"]["code"]=="operation_conflict"
    wrong_source=client.post(route,headers={"idempotency-key":str(UUID(int=999))},
                      json={"intent":"objective","language":"en","document_id":wrong})
    assert wrong_source.status_code==404,wrong_source.json()
    assert db.execute("SELECT count(*) AS n FROM smartcampus_private.assistant_operations").fetchone()=={"n":0}
    assert db.execute("SELECT count(*) AS n FROM smartcampus_private.axp_charge").fetchone()=={"n":0}
    # Exercise a confirmed capacity denial after a genuine native claim; only
    # the mock native mark return is substituted, never an ACK or paid wire.
    async def known_capacity(*_):
        return "capacity_unverified"
    cancelled_key=str(UUID(int=109))
    with patch.object(boot.PGPublicWriter,"mark_public",known_capacity):
        denial=client.post(route,headers={"idempotency-key":cancelled_key},json={"intent":"objective","language":"en","document_id":DOC})
    assert denial.status_code==200,denial.json()
    local=denial.json()["data"]
    assert local=={"kind":"local_public_excerpt","reason":"known_cancelled_before_mark","citations":[
        {"document_id":DOC,"chunk_id":CHUNK,"page_or_section":"page:1","quote":QUOTE}]},local
    assert db.execute("SELECT count(*) AS n FROM public.messages").fetchone()=={"n":0}
    assert db.execute("SELECT state FROM smartcampus_private.assistant_operations WHERE operation_key=%s",
        (UUID(cancelled_key),)).fetchone()=={"state":"cancelled"}
    assert db.execute("SELECT count(*) AS n FROM smartcampus_private.axp_charge").fetchone()=={"n":0}
    class Stream(httpcore.AsyncNetworkStream):
        async def start_tls(self,ssl_context,server_hostname=None,timeout=None):
            assert server_hostname=="api.axforge.ai" and ssl_context.check_hostname
            # Read from fresh owner transaction after genuine application mark commit.
            r=db.execute("SELECT count(*) AS n FROM smartcampus_private.axp_charge WHERE state='marked'").fetchone()
            assert r["n"]==1
            return self
        async def write(self,b,timeout=None):
            state["writes"].append(b)
        async def read(self,max_bytes,timeout=None):
            if getattr(self,"done",False): return b""
            self.done=True
            if BOUNDED_RUN and state["calls"]==3:
                return b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\n\r\n"
            v={"model":d.WIRE_ALIAS,"usage":{"prompt_tokens":140,"completion_tokens":41,"total_tokens":181},
                "choices":[{"finish_reason":"stop","message":{"role":"assistant","content":json.dumps(
                    {"quotes":[{"slot":"S1","quote":"Not in the approved syllabus." if LOCAL_INVALID else QUOTE}]})}}]}
            out=json.dumps(v).encode()
            return b"HTTP/1.1 200 OK\r\nContent-Length: "+str(len(out)).encode()+b"\r\n\r\n"+out
        async def aclose(self): pass
        def get_extra_info(self,x): return None
    class Backend:
        async def connect_tcp(self,host,port,**kw):
            assert (host,port)==("api.axforge.ai",443)
            state["calls"]+=1
            return Stream()
    ops={"idempotency-key":str(UUID(int=101))}
    if LOCAL_INVALID:
        with patch.object(httpcore,"AnyIOBackend",Backend):
            posted=client.post(route,headers=ops,json={"intent":"objective","language":"en","document_id":DOC})
            repeat=client.post(route,headers=ops,json={"intent":"objective","language":"en","document_id":DOC})
        assert posted.status_code==200,posted.json()
        data=posted.json()["data"]
        assert data["kind"]=="local_public_saved" and data["reason"]=="known_invalid",data
        assert data["receipt_key"]!=ops["idempotency-key"]
        local=data["message"]
        assert local["kind"]=="grounded" and local["role"]=="assistant" and "provider" not in local
        assert local["citations"]==[{"document_id":DOC,"chunk_id":CHUNK,"page_or_section":"page:1","quote":QUOTE}]
        assert "Local excerpts" in local["text"] and "AxForge did not return a verified answer" in local["text"]
        assert repeat.status_code==409 and repeat.json()["error"]["code"]=="send_pending",repeat.json()
        assert state["calls"]==1
        assert db.execute("SELECT state,error_class,message_id FROM smartcampus_private.assistant_operations WHERE operation_key=%s",
            (UUID(int=101),)).fetchone()=={"state":"failed","error_class":"axforge_public_invalid","message_id":None}
        assert db.execute("SELECT state,outcome,actual_input,actual_output FROM smartcampus_private.axp_charge").fetchone()=={
            "state":"accounted","outcome":"invalid","actual_input":140,"actual_output":41}
        assert db.execute("SELECT state FROM smartcampus_personal.attempt").fetchone()=={"state":"terminal"}
        assert db.execute("SELECT count(*) AS n FROM public.messages").fetchone()=={"n":2}
        assert db.execute("SELECT count(*) AS n FROM smartcampus_private.assistant_message_metadata").fetchone()=={"n":0}
        old=db.execute("SELECT result FROM smartcampus_private.workspace_requests WHERE operation_id=%s",(UUID(int=101),)).fetchone()["result"]
        assert old=={"assistant":True,"public_axforge":True,"state":"invalid","local_fallback":True,
                     "id":local["id"],"local_receipt_key":data["receipt_key"]},old
        receipt=db.execute("SELECT result FROM smartcampus_private.workspace_requests WHERE operation_id=%s",(UUID(data["receipt_key"]),)).fetchone()["result"]
        assert receipt["id"]==local["id"] and receipt["local_axforge_fallback"] is True
        from backend.app.routes.v2.pg_chat import messages
        with tx(AUTHOR):
            for receipt_key in (UUID(data["receipt_key"]),UUID(int=101)):
                cold=messages(db,AUTHOR,UUID(THREAD),limit=10,receipt_key=receipt_key)
                assert cold["acknowledged_id"]==local["id"] and cold["items"][-1]==local
            foreign=str(UUID(int=977))
            # Attached workspace role, foreign subject, only synthetic owner.
            db.execute("SELECT set_config('request.jwt.claim.sub',%s,true),set_config('request.jwt.claims',%s,true)",
                       (foreign,json.dumps(claims|{"sub":foreign})))
            for receipt_key in (UUID(data["receipt_key"]),UUID(int=101)):
                cold=messages(db,foreign,UUID(THREAD),limit=10,receipt_key=receipt_key)
                assert cold=={"items":[],"next_cursor":None}
            # Standalone postgres has row_security_active=false even with
            # the restricted role; this is an application owner-scope check,
            # not a direct RLS isolation test of the hosted database.
        removed=client.post(route+"/consent",headers={"idempotency-key":str(UUID(int=102))},
                       json={"accepted":False,"notice":p.NOTICE,"notice_sha":boot.DIGEST,
                             "expected_revision":client.get(route+"/privacy").json()["data"]["consent_revision"]})
        assert removed.status_code==200
        with tx(AUTHOR):
            historical=messages(db,AUTHOR,UUID(THREAD),limit=10,receipt_key=UUID(int=101))
            assert historical["acknowledged_id"]==local["id"] and historical["items"][-1]==local
        no=client.post(route,headers=ops,json={"intent":"objective","language":"en","document_id":DOC})
        assert no.status_code==404 and state["calls"]==1
        print("PASS local invalid/cancel: one native accounted physical mock; separate first-party history (no AI metadata), premark cancel temporary, original invalid retained, no second wire, revoked denies")
        return
    if BOUNDED_RUN:
        pending=None
        with patch.object(httpcore,"AnyIOBackend",Backend):
            for index in range(2):
                key={"idempotency-key":str(UUID(int=101+index))}
                turn=client.post(route,headers=key,json={"intent":"objective","language":"en","document_id":DOC})
                assert turn.status_code==200,turn.json()
                again=client.post(route,headers=key,json={"intent":"objective","language":"en","document_id":DOC})
                assert again.json()["data"]==turn.json()["data"],again.json()
                assert state["calls"]==1+index
                scope=client.get(route).json()["data"]
                assert scope["available"] and scope["capacity_mode"]=="bounded_nonrenewing"
            pending=client.post(route,headers={"idempotency-key":str(UUID(int=105))},json={"intent":"objective","language":"en","document_id":DOC})
            assert pending.status_code==409 and pending.json()["error"]["code"]=="uncertain",pending.json()
            assert client.get(route).json()["data"]["available"] is False
            denied=client.post(route,headers={"idempotency-key":str(UUID(int=106))},json={"intent":"objective","language":"en","document_id":DOC})
            assert denied.status_code==409 and denied.json()["error"]["code"]=="capacity_unverified",denied.json()
        charges=db.execute("SELECT state,count(*),sum(input_hold+output_hold) gross,sum(actual_input+actual_output) actual"
                           " FROM smartcampus_private.axp_charge GROUP BY state ORDER BY state").fetchall()
        assert len(charges)==2 and charges[0]["state"]=="accounted" and charges[0]["count"]==2 and charges[0]["actual"]==362
        assert charges[0]["gross"]>362 and charges[1]["state"]=="uncertain" and charges[1]["count"]==1 and charges[1]["actual"] is None
        assert db.execute("SELECT count(*) AS n FROM public.messages WHERE role='assistant'").fetchone()=={"n":2}
        assert state["calls"]==3
        assert db.execute("SELECT paused FROM smartcampus_personal.lane_control WHERE provider='cloudflare'").fetchone()=={"paused":False}
        print("PASS bounded joint: 2 separately clicked known turns + exact replays; gross carry; third mock unknown freezes fresh key, no fourth send or extra history")
        return
    if interrupt:
        async def no_settlement(*_):
            # Model response is received but this worker was lost before it
            # could account/publish. Never tell the app it was not sent.
            raise RuntimeError("synthetic stopped worker before settlement")
        with patch.object(httpcore,"AnyIOBackend",Backend),patch.object(boot.PGPublicWriter,"finish_public",no_settlement):
            paused=client.post(route,headers=ops,json={"intent":"objective","language":"en","document_id":DOC})
        assert paused.status_code==409 and paused.json()["error"]["code"]=="send_pending",paused.json()
        saved=db.execute("SELECT state,input_hold,output_hold FROM smartcampus_private.axp_charge").fetchone()
        assert saved["state"]=="marked" and state["calls"]==1
        db.execute("UPDATE smartcampus_private.assistant_operations SET lease_until=clock_timestamp()-interval '1 second' WHERE state='sending'")
        with tx(AUTHOR):
            assert db.execute("SELECT smartcampus_private.assistant_sweep() AS swept").fetchone()=={"swept":1}
        terminal=db.execute("SELECT state,outcome,input_hold,output_hold,actual_input,actual_output FROM smartcampus_private.axp_charge").fetchone()
        assert terminal=={"state":"uncertain","outcome":"uncertain","input_hold":saved["input_hold"],
                          "output_hold":saved["output_hold"],"actual_input":None,"actual_output":None}
        assert db.execute("SELECT state FROM smartcampus_personal.attempt").fetchone()=={"state":"uncertain"}
        assert db.execute("SELECT state,error_class FROM smartcampus_private.assistant_operations WHERE operation_key=%s",
            (UUID(int=101),)).fetchone()=={"state":"uncertain","error_class":"axforge_public_expired_uncertain"}
        assert db.execute("SELECT count(*) AS n FROM public.messages").fetchone()=={"n":0}
        with patch.object(httpcore,"AnyIOBackend",Backend):
            fresh=client.post(route,headers={"idempotency-key":str(UUID(int=106))},json={"intent":"objective","language":"en","document_id":DOC})
        assert fresh.status_code==409 and fresh.json()["error"]["code"]=="capacity_unverified" and state["calls"]==1
        print("PASS joint unknown ACK after physical mock: sweep reports native+canonical uncertain, exact gross retained, zero history, no second wire")
        return
    with patch.object(httpcore,"AnyIOBackend",Backend):
        posted=client.post(route,headers=ops,json={"intent":"objective","language":"en","document_id":DOC})
        repeat=client.post(route,headers=ops,json={"intent":"objective","language":"en","document_id":DOC})
        fresh_id=UUID(int=105)
        second=client.post(route,headers={"idempotency-key":str(fresh_id)},json={"intent":"objective","language":"en","document_id":DOC})
    assert second.status_code==409 and second.json()["error"]["code"]=="capacity_unverified",second.json()
    assert db.execute("SELECT count(*) AS n FROM smartcampus_private.assistant_operations WHERE operation_key=%s",
                      (fresh_id,)).fetchone()=={"n":0}
    consumed=client.get(route)
    assert consumed.status_code==200 and not consumed.json()["data"]["available"] and consumed.json()["data"]["withdrawable"]
    assert posted.status_code==repeat.status_code==200,(posted.json(),repeat.json(),state["calls"])
    msg=posted.json()["data"]
    assert msg==repeat.json()["data"] and msg["provider"]=="axforge" and msg["outcome"]=="grounded"
    assert msg["citations"][0]["quote"]==QUOTE and msg["citations"][0]["document_id"]==DOC
    assert state["calls"]==1 and QUOTE.encode() in b"".join(state["writes"])
    assert db.execute("SELECT provider,model FROM smartcampus_personal.attempt").fetchall()==[{"provider":"axforge","model":d.MODEL}]
    assert db.execute("SELECT actual_input+actual_output AS accounted,actual_input,actual_output FROM smartcampus_private.axp_charge").fetchone()=={
        "accounted":181,"actual_input":140,"actual_output":41}
    assert db.execute("SELECT paused FROM smartcampus_personal.lane_control WHERE provider='cloudflare'").fetchone()=={"paused":False}
    removed=client.post(route+"/consent",headers={"idempotency-key":str(UUID(int=102))},
        json={"accepted":False,"notice":p.NOTICE,"notice_sha":boot.DIGEST,
                             "expected_revision":client.get(route+"/privacy").json()["data"]["consent_revision"]})
    assert removed.status_code==200 and removed.json()["data"]["accepted"] is False
    denied=client.post(route,headers={"idempotency-key":str(UUID(int=103))},json={"intent":"objective","language":"en","document_id":DOC})
    assert denied.status_code==404 and state["calls"]==1
    print("PASS joint actual ASGI + fixture-signed OIDC > socketless native PG16 RLS > fixed TLS mock > exact cited canonical history/replay; one 181-token charge and CF unpaused; native unmarked cancel frees the shared slot; fresh key cannot reuse lifetime permit")


for interrupted in ((False,) if BOUNDED_RUN or LOCAL_INVALID else (False,True)):
    with tempfile.TemporaryDirectory(prefix="sc-ax-joint-",dir="/tmp") as tmp:
        data=Path(tmp)/"data"
        subprocess.run([str(PG/"initdb"),"-D",str(data),"-U","postgres","--locale=C","--encoding=UTF8",
                        "--auth-local=trust","--auth-host=reject","--no-sync"],check=True,stdout=subprocess.DEVNULL)
        seed(data)
        db=Standalone(data)
        try:
            target,pins=authentic_review(db)
            native_app(db,target,pins,interrupt=interrupted)
        finally:
            db.close()
