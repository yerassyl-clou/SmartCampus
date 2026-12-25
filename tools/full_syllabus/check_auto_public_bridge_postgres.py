"""Disposable native PostgreSQL, exact prior Ax V3 fixture, no external calls.

Actual claim/mark/settlement/publication receipts and concurrent same-parent
bridge attempts. Synthetic fixture only; never point at a hosted DSN.
"""
from pathlib import Path
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4, UUID
from hashlib import sha256
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import psycopg

from tools.full_syllabus.check_axforge_standing_v2_postgres import DB,ROOT,PG,postgres as socket_postgres,val,install
from backend.app.services.assistant.auto_public_axforge import _BRIDGE_READY_SQL

# Reuse exact deterministic existing V3 authority fixture before first dispatch.
raw=(ROOT/"tools/full_syllabus/check_axforge_public_standing_v3_single.py").read_text()
scope={"__name__":"__fixture__"}
exec(compile(raw[:raw.index('parts.append(role+f"""do $c$ declare r record; begin')],"fixture","exec"),scope)
parts,role,t,g,rg=(scope[k] for k in ("parts","role","t","g","rg"))
A=UUID("b4f00ec9-00c7-46e2-9101-e07bf540851d")
D=UUID("c3bf9790-8619-41f6-a02a-7dae38effec3")
T=UUID(t)
SRC="f"*64
PF="a"*64
CH="b"*64
WIRE="c"*64
Q="Give me a brief overview of this course"
QUOTE="Understand academic design."
CHUNK=UUID("1b5994f1-c10a-4665-8dab-93fdc027de25")

@contextmanager
def loopback_postgres():
    """Only an initialized disposable loopback cluster; no existing DSN.

    Some cloud environments permit localhost TCP but not Unix sockets.
    Use random SCRAM credentials, no Unix socket, and verify the cluster
    directory and address before installing synthetic native fixtures.
    """
    with tempfile.TemporaryDirectory(dir="/tmp",prefix="sc-ax-auto-loopback-") as scratch:
        home=Path(scratch)
        data=home/"data"
        password=secrets.token_hex(32)
        pw=home/"pw"
        pw.write_text(password+"\n")
        pw.chmod(0o600)
        env={"PATH":"/usr/bin:/bin","LC_ALL":"C","HOME":str(home)}
        subprocess.run([PG/"initdb","-D",data,"-U","postgres","-E","UTF8",
                        "--auth-local=reject","--auth-host=scram-sha-256",
                        "--pwfile",pw],check=True,env=env,stdout=subprocess.DEVNULL)
        pw.unlink()
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        start=subprocess.run([PG/"pg_ctl","-D",data,"-l",home/"postgres.log","-o",
            f"-k '' -h 127.0.0.1 -p {port}","-w","start"],env=env,
            stdout=subprocess.DEVNULL)
        if start.returncode:
            raise RuntimeError((home/"postgres.log").read_text())
        try:
            def conn():
                return psycopg.connect(host="127.0.0.1",hostaddr="127.0.0.1",port=port,dbname="postgres",user="postgres",
                    password=password,autocommit=True,connect_timeout=5,sslmode="disable")
            with conn() as db:
                assert val(db,"select host(inet_server_addr())")=="127.0.0.1"
                assert val(db,"show listen_addresses")=="127.0.0.1"
                assert Path(val(db,"show data_directory")).resolve()==data.resolve()
                install(db)
                yield db,conn
        finally:
            subprocess.run([PG/"pg_ctl","-D",data,"-m","immediate","-w","stop"],
                env=env,check=True,stdout=subprocess.DEVNULL)


def postgres():
    return loopback_postgres() if "--tcp-loopback" in sys.argv[2:] else socket_postgres()


def actor(db): db.execute(role)
def parent(db,*,question=Q):
    turn,child,parent_key=uuid4(),uuid4(),uuid4()
    db.execute("""insert into smartcampus_private.auto_chat_turns
      (id,owner_key,thread_id,request_key,fingerprint,child_key,child_fingerprint,document_id,source_fingerprint,
       question,locale,state,route,budget,next_action)
      values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'en','generating','external','unknown','check_status')""",
      (turn,A,T,parent_key,PF,child,CH,D,SRC,question))
    return turn,child,parent_key

def claim(db,p,guard,error="assistant_provider_daily_limit",intent="summary",question=Q):
    turn,child,parent_key=p
    return db.execute("""select * from smartcampus_private.claim_auto_axforge_public(
      %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'en',%s,%s::jsonb)""",
      (turn,T,child,D,SRC,CH,parent_key,PF,sha256(question.encode()).hexdigest(),intent,error,guard)).fetchone()

def mark(db,op,guard,wire=WIRE):
    return db.execute("select * from smartcampus_private.auto_axforge_mark_public(%s,%s::jsonb,%s,1012,384)",
                      (op,guard,wire)).fetchone()

def cf_receipt(db,p,*,state="failed"):
    _,child,_=p; op=uuid4()
    error="provider_daily_limit"
    r=json.dumps({"assistant":True,"pending":False,"state":state,"error":error})
    db.execute("insert into smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result) values(%s,%s,%s,%s::jsonb)",(A,child,CH,r))
    db.execute("""insert into smartcampus_private.assistant_operations(id,owner_key,operation_key,thread_id,document_id,
      state,error_class,request_fingerprint,source_fingerprint,notice_version,consent_epoch)
      values(%s,%s,%s,%s,%s,%s,%s,%s,%s,'fixture',clock_timestamp())""",
      (op,A,child,T,D,state,error,CH,SRC))
    return op

def retire_parent(db,p):
    db.execute("update smartcampus_private.auto_chat_turns set state='rejected',budget='none',error_code='auto_no_evidence',next_action='new_question' where id=%s",(p[0],))

def local_pair(db,p,budget):
    user=val(db,"insert into public.messages(owner_key,thread_id,role,content,locale) values(%s,%s,'user',%s,'en') returning id",(A,T,Q))
    m=val(db,"""insert into public.messages(owner_key,thread_id,role,content,locale,answer_kind,citation_count)
      values(%s,%s,'assistant',%s,'en','grounded',1) returning id""",(A,T,QUOTE))
    loc=val(db,"select locator from public.document_chunks where id=%s",(CHUNK,))
    db.execute("""insert into public.message_citations(owner_key,message_id,document_id,chunk_id,ordinal,quote_start,quote_end,quote_hash)
      values(%s,%s,%s,%s,1,0,%s,%s)""",(A,m,D,CHUNK,len(QUOTE),sha256((loc+"\0"+QUOTE).encode()).hexdigest()))
    db.execute("""update smartcampus_private.auto_chat_turns set state='completed',route='local',budget=%s,
      question=null,next_action=null,user_message_id=%s,assistant_message_id=%s where id=%s""",(budget,user,m,p[0]))
    return m

def publish(db,p,op,receipt,guard,question):
    user=val(db,"insert into public.messages(owner_key,thread_id,role,content,locale) values(%s,%s,'user',%s,'en') returning id",(A,T,question))
    message=val(db,"""insert into public.messages(owner_key,thread_id,role,content,locale,answer_kind,citation_count)
      values(%s,%s,'assistant',%s,'en','grounded',1) returning id""",
      (A,T,"Verified excerpts from the public syllabus:\n\n"+QUOTE+"\n\nOnly part of the requested information is confirmed."))
    # Exact deployed native witness computes quote digest from source locator.
    loc=val(db,"select locator from public.document_chunks where id=%s",(CHUNK,))
    db.execute("""insert into public.message_citations(owner_key,message_id,document_id,chunk_id,ordinal,quote_start,quote_end,quote_hash)
      values(%s,%s,%s,%s,1,0,%s,%s)""",(A,message,D,CHUNK,len(QUOTE),sha256((loc+"\0"+QUOTE).encode()).hexdigest()))
    db.execute("""update smartcampus_private.auto_chat_turns set state='completed',budget='external_metered',question=null,
      next_action=null,user_message_id=%s,assistant_message_id=%s where id=%s""",(user,message,p[0]))
    assert val(db,"select smartcampus_private.complete_axforge_public(%s,%s,%s,%s::jsonb,%s,'partial',51,15,94)",
               (op,receipt,message,guard,WIRE))=="partial"
    return message

def setup(db):
    for part in parts: db.execute(part)
    guard=val(db,"select "+g+"::text") # actual existing V3 standing guard
    # Add exact already-specified dormant Gemini schema and bridge in
    # the fixture; no fake provider activation, no live auth or API.
    db.execute((DB/"operations/workspace_adult_audience_v1.sql").read_text())
    db.execute((DB/"operations/gemini_main_auto_held.sql").read_text())
    db.execute("set smartcampus.gemini_main_standing_v2_install_ref='xfixvobhhzdvxajjwjlj'")
    db.execute((DB/"operations/gemini_main_standing_v2_held.sql").read_text())
    db.execute("set smartcampus.gemini_owner_static_install_ref='xfixvobhhzdvxajjwjlj'")
    db.execute((DB/"operations/gemini_main_owner_static_held.sql").read_text())
    for name in ("ordinary_groq_public_eligibility.sql","ordinary_groq_recipient_scope.sql"):
        db.execute((DB/"operations"/name).read_text())
    for setting,name in (
        ("groq_public_help_install_target","ordinary_groq_public_help_candidate.sql"),
        ("groq_professional_install_ref","ordinary_groq_professional_scope_candidate.sql"),
        ("groq_professional_r2_install_ref","ordinary_groq_professional_help_r2_candidate.sql"),
        ("groq_professional_recovery_r3_install_ref","ordinary_groq_professional_local_recovery_r3_candidate.sql"),
        ("groq_standing_install_ref","ordinary_groq_standing_v2_candidate.sql"),
        ("groq_standing_usage_install_ref","ordinary_groq_standing_usage_r5.sql"),
        ("cf_static_v3_install_ref","assistant_cf_owner_static_v3_held.sql"),
    ):
        db.execute(f"set smartcampus.{setting}='xfixvobhhzdvxajjwjlj'")
        db.execute((DB/"operations"/name).read_text())
    print("PASS combined CF R3, Gemini V4 and dormant Groq R4/R5 native preimages")
    with db.transaction():
        actor(db)
        assert val(db,_BRIDGE_READY_SQL) is False
    db.execute("set smartcampus.auto_public_bridge_install_ref='xfixvobhhzdvxajjwjlj'")
    db.execute((DB/"operations/assistant_auto_public_bridge_held.sql").read_text())
    assert val(db,"select count(*) from sc_auto_public_bridge.turn")==0
    assert not val(db,"select has_schema_privilege('smartcampus_workspace_api','sc_auto_public_bridge','USAGE')")
    with db.transaction():
        actor(db)
        assert val(db,_BRIDGE_READY_SQL) is True
    db.execute("alter table smartcampus_private.auto_chat_turns disable trigger auto_public_bridge_local_guard")
    with db.transaction():
        actor(db)
        assert val(db,_BRIDGE_READY_SQL) is False
    db.execute("alter table smartcampus_private.auto_chat_turns enable trigger auto_public_bridge_local_guard")
    print("PASS exact bridge availability check: missing false, installed true, disabled trigger false")
    print("PASS dormant schema and no direct application table access")
    import ast
    src=ast.parse((ROOT/"backend/app/services/assistant/gemini_main_auto.py").read_text())
    literals={n.targets[0].id:ast.literal_eval(n.value) for n in src.body if isinstance(n,ast.Assign)
      and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)
      and n.targets[0].id in ("_QUESTIONS","_ALIASES","_PUBLIC_NATURAL_ALIASES")}
    mapping={"overview":"summary","outline":"summary","objective":"objective","grading":"assessment",
             "deadlines":"submission","deliverable":"deliverable"}
    for lang,qs in literals["_QUESTIONS"].items():
        for topic,question in qs.items():
            assert val(db,"select sc_auto_public_bridge.intent_for(%s,%s)",(question,lang))==mapping[topic]
    for name in ("_ALIASES","_PUBLIC_NATURAL_ALIASES"):
        for lang,entries in literals[name].items():
            for question,topic in entries.items():
                assert val(db,"select sc_auto_public_bridge.intent_for(%s,%s)",(question.upper()+"?",lang))==mapping[topic]
                assert val(db,"select sc_auto_public_bridge.intent_for(%s,%s)",(question+" private account",lang)) is None
    print("PASS native catalogue exactly matches all canonical/local aliases in EN/RU/KK; append injection denied")
    return guard

def run():
    with postgres() as (db,conn):
        guard=setup(db)
        # Synthetic mutations roll back. DOCX and non-native/unverified
        # page proof must never acquire the existing public PDF edition.
        for source_kind in ("docx","non_native_pdf","changed_source"):
            with db.transaction(force_rollback=True):
                if source_kind=="docx":
                    db.execute("update public.documents set source_format='docx',page_count=null where id=%s",(D,))
                elif source_kind=="non_native_pdf":
                    db.execute("""update smartcampus_private.document_text_manifests
                        set source_proof=null where document_id=%s""",(D,))
                else:
                    db.execute("update public.documents set is_syllabus=false where id=%s",(D,))
                bad=parent(db)
                actor(db)
                assert claim(db,bad,guard)[0]=="bridge_unavailable",source_kind
            assert val(db,"select count(*) from smartcampus_private.axp_charge")==0
        print("PASS native DOCX, absent native-text PDF proof and changed source denied; zero charge")
        p=parent(db)
        with db.transaction():
            actor(db)
            assert claim(db,p,guard,intent="objective")[0]=="bridge_held"
            assert claim(db,p,guard,question=Q+" extra")[0]=="bridge_held"
        try:
            with db.transaction():
                actor(db)
                db.execute("update smartcampus_private.auto_chat_turns set question='other' where id=%s",(p[0],))
            raise AssertionError("mutable raw question")
        except psycopg.errors.InsufficientPrivilege:
            pass
        print("PASS native finite intent, raw-question digest and immutable original question")
        barrier=Barrier(2)
        def compete():
            with conn() as c,c.transaction():
                actor(c);barrier.wait(timeout=5);return claim(c,p,guard)
        with ThreadPoolExecutor(max_workers=2) as ex:
            rows=[f.result(timeout=20) for f in (ex.submit(compete),ex.submit(compete))]
        assert sorted(r[0] for r in rows)==["bridge_held","newly_claimed"],rows
        op,key=next(r[1:3] for r in rows if r[0]=="newly_claimed")
        assert key==p[1]
        with db.transaction():
            actor(db)
            assert val(db,"select smartcampus_private.auto_axforge_parent_current(%s)",(op,)) is True
            assert val(db,"select smartcampus_private.cancel_axforge_public_unmarked(%s,%s::jsonb)",(op,guard))=="cancelled"
            assert val(db,"select smartcampus_private.close_auto_axforge_local(%s)",(op,))=="local_zero"
            assert local_pair(db,p,"local_zero").int
        assert val(db,"select count(*) from public.messages")==2
        assert val(db,"select count(*) from smartcampus_private.axp_charge")==0
        print("PASS two concurrent claims share one Auto child; cancelled before mark without a debit")

        p=parent(db); cf=cf_receipt(db,p,state="uncertain")
        with db.transaction():
            actor(db);assert claim(db,p,guard)[0]=="bridge_held"
        retire_parent(db,p)
        print("PASS ambiguous CF receipt blocks bridge before claim")
        # A previously marked or uncertain Gemini egress is terminal for
        # this exact parent, even with no CF op. Seed one synthetic prior
        # egress row into the real native ledger (no external invocation).
        p=parent(db)
        db.execute("""insert into sc_gemini_main.project(project_pin,credential_pin,approval_pin,deployment,source_sha,db_ref,
          issue_seq,revoke_seq,enabled,whole_client_adult_professional_verified,free_unbilled_verified,single_project_writer_verified,
          prior_usage_reconciled,terms_version,checked_at,valid_until,opened_at,opening_day,opening_used_upper,opening_65s_quiet_verified)
          select repeat('e',64),repeat('c',64),repeat('d',64),'dpl_SyntheticAxStanding42',repeat('a',40),'xfixvobhhzdvxajjwjlj',1,1,
            false,true,true,true,true,'google-gemini-api-2026-03-23',n,n+interval '1 hour',n-interval '1 second',
            ((n-interval '1 second') at time zone 'America/Los_Angeles')::date,0,true from (select clock_timestamp() n) t""")
        db.execute("""insert into sc_gemini_main.egress(turn,project_pin,receipt,capability_pin,wire_pin,scope_pin,reserved_input,
           reserved_output,marked_at,launch_not_after,phase,settled_at,settlement_pin)
           select %s,repeat('e',64),gen_random_uuid(),repeat('1',64),repeat('2',64),repeat('3',64),100,20,
            n-interval '1 second',n+interval '3 seconds','unknown',n,repeat('4',64) from (select clock_timestamp() n)t""",(p[0],))
        with db.transaction():
            actor(db);assert claim(db,p,guard)[0]=="bridge_held"
        retire_parent(db,p)
        print("PASS exact prior Gemini unknown/marked ledger prevents Ax fallback")
        p=parent(db); cf=cf_receipt(db,p)
        # Real native failed CF receipt with settled not_dispatched hold.
        db.execute("""insert into smartcampus_private.assistant_attempts(operation_id,attempt_no,provider,model,quota_scope,status,
          reserved_units,estimated_input_tokens,max_output_tokens,settled_at,error_class)
          values(%s,1,'cloudflare','@cf/zai-org/glm-4.7-flash','cloudflare-free','rejected',100,80,20,
            clock_timestamp(),'not_dispatched')""",(cf,))
        with db.transaction():
            actor(db);row=claim(db,p,guard)
        assert row[0]=="newly_claimed" and row[2]!=p[1],row
        op=row[1]
        assert val(db,"select state from smartcampus_private.assistant_operations where id=%s",(cf,))=="failed"
        try:
            with db.transaction():
                db.execute("update smartcampus_private.assistant_operations set state='pending' where id=%s",(cf,))
            raise AssertionError("retired CF reopened")
        except psycopg.errors.InsufficientPrivilege:
            pass
        with db.transaction():
            actor(db);r=mark(db,op,guard)
            assert r[0]=="newly_marked",r
            receipt=r[1]
            assert val(db,"select smartcampus_private.live_axforge_public(%s,%s,%s::jsonb,%s)",(op,receipt,guard,WIRE))
        # No mark replay or misplaced original raw question, even with
        # correctly attested Ax citation/usage.
        try:
            with db.transaction():
                actor(db)
                assert mark(db,op,guard)[0]!="newly_marked"
                publish(db,p,op,receipt,guard,"Wrong visible question")
            raise AssertionError("wrong parent bubble committed")
        except psycopg.errors.InsufficientPrivilege as exc:
            assert exc.diag.message_primary in ("auto_public_bridge_exact_pair_required","auto_public_bridge_external_held"),exc
        assert val(db,"select count(*) from public.messages")==2
        # Generic parent completion without settling the actual Ax op must
        # also roll back even if the visible raw question itself is correct.
        try:
            with db.transaction():
                actor(db)
                u=val(db,"insert into public.messages(owner_key,thread_id,role,content,locale) values(%s,%s,'user',%s,'en') returning id",(A,T,Q))
                m=val(db,"insert into public.messages(owner_key,thread_id,role,content,locale) values(%s,%s,'assistant','fake','en') returning id",(A,T))
                db.execute("""update smartcampus_private.auto_chat_turns set state='completed',route='external',
                 budget='external_metered',question=null,user_message_id=%s,assistant_message_id=%s where id=%s""",(u,m,p[0]))
            raise AssertionError("unwitnessed parent pair committed")
        except psycopg.errors.InsufficientPrivilege as exc:
            assert exc.diag.message_primary in ("auto_public_bridge_exact_pair_required","auto_public_bridge_external_held"),exc
        assert val(db,"select count(*) from public.messages")==2
        with db.transaction():
            actor(db);mid=publish(db,p,op,receipt,guard,Q)
        assert val(db,"select count(*) from public.messages")==4
        assert val(db,"select assistant_message_id from smartcampus_private.auto_chat_turns where id=%s",(p[0],))==mid
        assert val(db,"select count(*) from smartcampus_personal.attempt")==1
        print("PASS retired CF immutable; actual Ax native mark/debit; wrong raw bubble rolls back; one exact cited pair")

        # A known invalid provider reply is terminal and accounted; native
        # local recovery can save one cited pair, not a second provider call.
        p=parent(db)
        with db.transaction():
            actor(db);row=claim(db,p,guard);assert row[0]=="newly_claimed",row
            op=row[1];r=mark(db,op,guard,"7"*64);assert r[0]=="newly_marked",r
        with db.transaction():
            actor(db)
            assert val(db,"select smartcampus_private.settle_axforge_public(%s,%s,'invalid',80,12,650)",(op,r[1]))=="invalid"
            assert claim(db,p,guard)[0]=="bridge_held"
        with db.transaction():
            actor(db)
            assert val(db,"select smartcampus_private.close_auto_axforge_local(%s)",(op,))=="external_metered"
            local_pair(db,p,"external_metered")
        assert val(db,"select count(*) from smartcampus_personal.attempt")==2
        assert val(db,"select count(*) from public.messages")==6
        print("PASS accounted invalid output closes same parent locally with one debit; no new sender")

        # Existing native initial-operation minute cap is not relaxed by
        # fallback. This fixture used five real/synthetic receipt claims.
        p=parent(db)
        with db.transaction():
            actor(db);assert claim(db,p,guard)[0]=="bridge_unavailable"
        retire_parent(db,p)
        assert val(db,"select count(*) from smartcampus_personal.attempt")==2
        print("PASS native five-claim minute cap preserved; no additional debit")

    # Independent disposable fixture, not a quota reset or production change.
    with postgres() as (db,conn):
        guard=setup(db)
        # Withdraw the actual separate Ax consent after claim but before
        # mark, not generic consent. Native mark must independently refuse.
        p=parent(db)
        with db.transaction():
            actor(db);row=claim(db,p,guard);assert row[0]=="newly_claimed",row
            op=row[1]
            rev=val(db,"select smartcampus_private.axforge_public_consent_revision(%s)",(T,))
            revoke_guard=val(db,"select "+rg+"::text")
            assert val(db,"select smartcampus_private.write_axforge_public_consent_revision(%s,%s,false,%s::jsonb,%s)",(T,uuid4(),revoke_guard,rev))=="revoked"
        with db.transaction():
            actor(db)
            assert mark(db,op,guard,"8"*64)[0]!="newly_marked"
            assert val(db,"select smartcampus_private.cancel_axforge_public_unmarked(%s,%s::jsonb)",(op,guard))=="cancelled"
            assert val(db,"select smartcampus_private.close_auto_axforge_local(%s)",(op,))=="local_zero"
            # Same native transaction, no trusted material to display.
            db.execute("update smartcampus_private.auto_chat_turns set state='rejected',budget='none',error_code='auto_no_evidence',next_action='new_question' where id=%s",(p[0],))
            assert val(db,"select smartcampus_private.write_axforge_public_consent_revision(%s,%s,true,%s::jsonb,%s)",(T,uuid4(),guard,rev+1))=="accepted"
        assert val(db,"select count(*) from smartcampus_personal.attempt")==0
        print("PASS recipient withdrawal between claim and mark blocks wire/debit; native cancellation retains receipt")

        p=parent(db)
        with db.transaction():
            actor(db);row=claim(db,p,guard)
            assert row[0]=="newly_claimed",row
        op=row[1]
        with db.transaction():
            actor(db);r=mark(db,op,guard,"d"*64)
            assert r[0]=="newly_marked",r
        # Mere mark/timeout label cannot create a terminal unknown parent.
        try:
            with db.transaction():
                actor(db)
                db.execute("""update smartcampus_private.auto_chat_turns set state='uncertain',
                  error_code='assistant_delivery_uncertain',next_action='check_status',budget='unknown'
                  where id=%s""",(p[0],))
            raise AssertionError("unknown parent before Ax settlement")
        except psycopg.errors.InsufficientPrivilege:
            pass
        # Parent expiry after the physical mark closes *the existing native
        # live wrapper*, not just an earlier independent Python check.
        db.execute("update smartcampus_private.auto_chat_turns set check_until=clock_timestamp()-interval '1 second' where id=%s",(p[0],))
        with db.transaction():
            actor(db)
            assert not val(db,"select smartcampus_private.live_axforge_public(%s,%s,%s::jsonb,%s)",(op,r[1],guard,"d"*64))
        # Physical mark must have a positive durable commit BEFORE settling.
        with db.transaction():
            actor(db)
            assert val(db,"select smartcampus_private.settle_axforge_public(%s,%s,'uncertain',null,null,900)",(op,r[1]))=="uncertain"
        with db.transaction():
            actor(db)
            assert val(db,"select smartcampus_private.close_auto_axforge_local(%s)",(op,)) is None
            assert claim(db,p,guard)[0]=="bridge_held"
            assert mark(db,op,guard,"d"*64)[0]!="newly_marked"
            # No new writer or native meter: status only after linked receipt.
            db.execute("""update smartcampus_private.auto_chat_turns set state='uncertain',
              error_code='assistant_delivery_uncertain',next_action='check_status',budget='unknown'
              where id=%s""",(p[0],))
        assert val(db,"select state from smartcampus_private.auto_chat_turns where id=%s",(p[0],))=="uncertain"
        assert val(db,"select count(*) from smartcampus_personal.attempt")==1
        assert val(db,"select count(*) from public.messages")==0
        print("PASS unknown Ax delivery retains usage, no local pair, no repeat")

    # Different parent keys contend for one same-account claim/mark.
    # Both are fixture claims for the one admitted actor/edition; broad
    # multi-user admission is not implied by this account-level invariant.
    with postgres() as (db,conn):
        guard=setup(db)
        parents=[parent(db),parent(db)]
        barrier=Barrier(2)
        def compete_parent(p):
            with conn() as c,c.transaction():
                actor(c)
                pid=val(c,"select pg_backend_pid()")
                barrier.wait(timeout=5)
                r=claim(c,p,guard)
                return pid,p,r
        with ThreadPoolExecutor(max_workers=2) as ex:
            rows=list(ex.map(compete_parent,parents))
        assert len({r[0] for r in rows})==2
        assert sum(row[2][0]=="newly_claimed" for row in rows)==1,rows
        winner=next(row for row in rows if row[2][0]=="newly_claimed")
        loser=next(row for row in rows if row[2][0]!="newly_claimed")
        assert loser[2][0] in ("bridge_held","bridge_unavailable")
        op=winner[2][1]
        with db.transaction():
            actor(db)
            assert mark(db,op,guard)[0]=="newly_marked"
            assert claim(db,loser[1],guard)[0] in ("bridge_held","bridge_unavailable")
        assert val(db,"select count(*) from smartcampus_private.axp_charge")==1
        assert val(db,"select count(*) from smartcampus_personal.mark_binding")==1
        assert val(db,"select sum(input_hold+output_hold) from smartcampus_private.axp_charge")==1396
        print("PASS distinct parents, two native sessions, one admitted claim/mark and shared gross debit; loser no charge")


if __name__=="__main__":
    # Test fixture never honors a pre-existing libpq service/host.
    for name in tuple(os.environ):
        if name.startswith("PG"):
            del os.environ[name]
    run()
