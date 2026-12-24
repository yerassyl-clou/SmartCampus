"""Disposable native PG: exact S8-only Preview gate, no hosted data/network."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from uuid import UUID, uuid4

import psycopg

from adult_audience import DB, CLOSED, PG, NOTICE, account, bad, login, run, val

PORT = 55484
REF = "tuzspnktaesibhpecrzo"
ISSUER = f"https://{REF}.supabase.co/auth/v1"
S8 = "b4f00ec9-00c7-46e2-9101-e07bf540851d"
RUN = "synthetic-native-preview-run"
RUN_SHA = hashlib.sha256(RUN.encode()).hexdigest()
OP = DB / "operations/workspace_adult_audience_preview_acceptance_v1.sql"
BUILD = "2" * 40
DPL = "dpl_fixturePreview01"
REVIEW = "1" * 64
EMPTY = hashlib.sha256(b"").hexdigest()
CANONICAL = "8fede0897fa8766ea7982f2504ccf179d59d5e840b2b067583376f4252378b07"


def s8_account(db):
    # Exact pinned UUID used only inside this fake, disposable Unix-socket DB.
    actor, session, email = UUID(S8), uuid4(), "synthetic-s8@example.test"
    run(db, "insert into auth.users(id,email,email_confirmed_at) values(%s,%s,clock_timestamp())", (actor, email))
    run(db, "insert into auth.sessions(id,user_id) values(%s,%s)", (session, actor))
    run(db, "insert into auth.identities values(%s,'google',%s)", (actor, json.dumps({"email": email, "email_verified": True, "sub": str(uuid4())})))
    return {"sub": S8, "session_id": str(session), "iss": ISSUER, "role": "authenticated", "aud": "authenticated",
            "is_anonymous": False, "exp": val(db, "select extract(epoch from now())::bigint+1800"), "amr": [{"method": "oauth"}]}


def install(db):
    cutoff = "20261222111002_full_syllabus_assistant.sql"
    migrations = sorted((DB / "migrations").glob("*.sql"))
    for path in (CLOSED / "bootstrap.sql", *(p for p in migrations if p.name < cutoff),
                 DB / "operations/preview_api.sql", DB / "operations/profile_api.sql",
                 *(p for p in migrations if p.name >= cutoff), DB / "operations/assistant_api_grants.sql",
                 DB / "operations/preview_cloudflare_receipt.sql"):
        run(db, path.read_text())
    owner, qa, other, outsider = account(db, "disposable-preview-owner"), s8_account(db), account(db, "other-preview-student"), account(db, "unadmitted-outsider")
    for a in (owner, qa, other, outsider):
        a["iss"] = ISSUER
    run(db, "insert into smartcampus_private.workspace_owner(owner_key,google_email,issuer) "
            "select id,lower(email),%s from auth.users where id=%s", (ISSUER, owner["sub"]))
    for a in (qa, other):
        run(db, "insert into smartcampus_private.launch_participants(owner_key,run_id,role,active,google_email,issuer) "
                "select id,%s,'student',true,lower(email),%s from auth.users where id=%s", (RUN, ISSUER, a["sub"]))
    ver = val(db, "select current_version from public.consent_policy")
    for a in (owner, qa, other):
        login(db, a, "smartcampus_workspace_api")
        run(db, "update public.auth_profiles set verified_consent=true,consent_version=%s,consent_accepted_at=now() where owner_key=%s", (ver, a["sub"]))
        run(db, "insert into public.courses(owner_key,title) values(%s,'Disposable Preview Course')", (a["sub"],))
    run(db, "reset role")
    run(db, (DB / "operations/workspace_adult_audience_v1.sql").read_text())
    return owner, qa, other, outsider


def marker(db, **change):
    fields = dict(ref=REF, action="activate", actor=S8, run_sha256=RUN_SHA, deployment=DPL, build=BUILD, review_sha256=REVIEW)
    fields.update(change)
    for k, v in fields.items():
        run(db, "select set_config(%s,%s,false)", ("smartcampus.adult_preview_" + k, v))


def reject(db, expected):
    try:
        run(db, OP.read_text())
    except psycopg.Error as exc:
        run(db, "rollback")
        assert exc.diag.message_primary == expected, exc.diag.message_primary
        return
    raise AssertionError("unexpected operation success")


def snapshot(db, except_qa=False):
    filt = "where owner_key<>%s" if except_qa else ""
    args = (S8,) if except_qa else ()
    return (run(db, "select to_jsonb(x) from public.auth_profiles x " + filt + " order by owner_key", args).fetchall(),
            run(db, "select to_jsonb(c) from public.courses c order by id").fetchall(),
            run(db, "select to_jsonb(w) from smartcampus_private.workspace_owner w").fetchall(),
            run(db, "select to_jsonb(l) from smartcampus_private.launch_participants l order by owner_key").fetchall(),
            val(db, "select count(*) from smartcampus_private.assistant_operations"))


def body_hash(db):
    return val(db, "select encode(sha256(convert_to(prosrc,'UTF8')),'hex') from pg_proc where oid='smartcampus_private.workspace_access_status()'::regprocedure")


def check_status(db, claims, expected, consent):
    login(db, claims)
    assert val(db, "select public.workspace_session_access()") == expected
    assert val(db, "select public.current_user_has_active_consent()") == consent
    run(db, "reset role")


def scenario(db):
    owner, qa, other, outsider = install(db)
    before, others_before = snapshot(db), snapshot(db, except_qa=True)
    oid = val(db, "select 'smartcampus_private.workspace_access_status()'::regprocedure::oid")
    assert body_hash(db) == CANONICAL
    for a in (owner, qa, other):
        check_status(db, a, "active", True)
    check_status(db, outsider, "denied", False)
    reject(db, "adult_preview_exact_target_required")
    marker(db, ref="xfixvobhhzdvxajjwjlj")
    reject(db, "adult_preview_exact_target_required")
    marker(db, actor=other["sub"])
    reject(db, "adult_preview_exact_target_required")
    marker(db, run_sha256="3"*64)
    reject(db, "adult_preview_reviewed_s8_required")
    marker(db, build="wrong")
    reject(db, "adult_preview_exact_target_required")
    marker(db, review_sha256="0"*64)
    reject(db, "adult_preview_exact_target_required")
    marker(db)
    run(db, "create table smartcampus_private.production_admission (x boolean)")
    reject(db, "adult_preview_exact_target_required")
    run(db, "drop table smartcampus_private.production_admission")
    run(db, "update smartcampus_private.launch_participants set active=false where owner_key=%s", (S8,))
    reject(db, "adult_preview_reviewed_s8_required")
    run(db, "update smartcampus_private.launch_participants set active=true,issuer='https://otherfixture.supabase.co/auth/v1' where owner_key=%s", (S8,))
    reject(db, "adult_preview_reviewed_s8_required")
    run(db, "update smartcampus_private.launch_participants set issuer=%s where owner_key=%s", (ISSUER, S8))
    run(db, "update smartcampus_private.assistant_config set rollout='allowlist'")
    reject(db, "adult_preview_external_routes_must_be_off")
    run(db, "update smartcampus_private.assistant_config set rollout='off'")
    operation = uuid4()
    run(db, "insert into smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result) values(%s,%s,%s,'{}'::jsonb)", (S8, operation,"1"*64))
    run(db, "insert into smartcampus_private.assistant_operations(owner_key,operation_key,request_fingerprint,source_fingerprint) values(%s,%s,%s,%s)", (S8,operation,"1"*64,"2"*64))
    reject(db, "adult_preview_inflight")
    run(db, "delete from smartcampus_private.workspace_requests where owner_key=%s and operation_id=%s", (S8,operation))
    login(db,qa)
    reject(db,"adult_preview_exact_target_required")
    run(db,"reset role")
    run(db, "alter function public.accept_workspace_adult_attestation(text,boolean,boolean) security invoker")
    reject(db, "adult_preview_exact_native_preimage_required")
    run(db, "alter function public.accept_workspace_adult_attestation(text,boolean,boolean) security definer")
    assert snapshot(db) == before and body_hash(db) == CANONICAL
    print("PASS wrong target/S8/run/issuer/review/candidate/role/native preimages, enabled/inflight denied; all accounts unchanged")
    run(db, OP.read_text())
    digest = hashlib.sha256("\n".join(("workspace-adult-preview-s8-v2", REF, S8, RUN_SHA, DPL, BUILD, REVIEW)).encode()).hexdigest()
    assert run(db, "select enabled,cohort_count,cohort_sha,authority_sha from smartcampus_private.workspace_adult_audience").fetchone() == (True, 0, EMPTY, digest)
    assert val(db, "select count(*) from smartcampus_private.workspace_adult_attestation") == 0
    assert val(db, "select 'smartcampus_private.workspace_access_status()'::regprocedure::oid") == oid
    assert snapshot(db) == before
    reject(db, "adult_preview_already_initialized")
    for a in (owner, other):
        check_status(db, a, "active", True)
        login(db, a)
        bad(db, "select public.accept_workspace_adult_attestation(%s,true,true)", (NOTICE,))
        bad(db, "select public.workspace_adult_privacy_action('withdraw')")
        run(db, "reset role")
    check_status(db, outsider,"denied",False)
    check_status(db, qa,"adult_required",False)
    login(db, qa)
    bad(db, "select public.accept_workspace_adult_attestation(%s,false,true)", (NOTICE,))
    bad(db, "select public.accept_workspace_adult_attestation(%s,true,false)", (NOTICE,))
    bad(db, "select public.accept_workspace_adult_attestation('wrong',true,true)")
    run(db,"reset role")
    check_status(db, dict(qa,user_metadata={"adult":True}),"adult_required",False)
    check_status(db, dict(qa,session_id=owner["session_id"]),"invalid",False)
    run(db,"update smartcampus_private.launch_participants set run_id='drift' where owner_key=%s",(S8,))
    check_status(db,qa,"denied",False)
    login(db,qa)
    bad(db,"select public.accept_workspace_adult_attestation(%s,true,true)",(NOTICE,))
    run(db,"reset role")
    assert val(db,"select count(*) from smartcampus_private.workspace_adult_attestation")==0
    bad(db,"update smartcampus_private.workspace_adult_preview_s8_scope set disabled_at=clock_timestamp()")
    bad(db,"delete from smartcampus_private.workspace_adult_preview_s8_scope")
    for a in (owner,other): check_status(db,a,"active",True)
    run(db,"update smartcampus_private.launch_participants set run_id=%s where owner_key=%s",(RUN,S8))
    login(db,qa)
    assert val(db,"select public.accept_workspace_adult_attestation(%s,true,true)",(NOTICE,))=="accepted"
    assert val(db,"select public.workspace_session_access()") == "active"
    assert val(db,"select public.current_user_has_active_consent()")
    run(db,"reset role")
    assert run(db,"select actor::text,basis,terms_accepted_at=affirmed_at from smartcampus_private.workspace_adult_attestation").fetchone()==(S8,"self_declared_18plus",True)
    assert snapshot(db)==before
    for role in ("anon","authenticated","service_role","smartcampus_workspace_api"):
        assert not val(db,"select has_table_privilege(%s,'smartcampus_private.workspace_adult_preview_s8_scope','SELECT,UPDATE,INSERT,DELETE')",(role,))
        assert not val(db,"select has_function_privilege(%s,'smartcampus_private.workspace_adult_preview_exact_status()','EXECUTE')",(role,))
    print("PASS exact S8 scoped age gate, zero seed, same OID/private clone, outsider/false/stale/forged/foreign direct call denied; distinct singleton and other active student remain active")
    run(db,"insert into smartcampus_private.assistant_consents(owner_key,notice_version,recipients) values(%s,'fixture-ai',array['fixture-provider'])",(S8,))
    run(db,"update smartcampus_private.workspace_adult_attestation set revoked_at=clock_timestamp() where actor=%s",(S8,))
    login(db,qa)
    assert val(db,"select public.workspace_session_access()") == "adult_required"
    bad(db,"select public.accept_workspace_adult_attestation(%s,true,true)",(NOTICE,))
    assert val(db,"select public.workspace_adult_privacy_action('withdraw')")=={"status":"withdrawn"}
    assert val(db,"select public.workspace_adult_privacy_action('request_delete')")["status"]=="pending"
    assert val(db,"select public.workspace_adult_privacy_action('request_data')")["status"]=="pending"
    assert val(db,"select public.workspace_session_access()") == "adult_required"
    run(db,"reset role")
    assert snapshot(db,except_qa=True)==others_before
    assert val(db,"select count(*) from smartcampus_private.assistant_consents where owner_key=%s and revoked_at is not null",(S8,))==1
    for a in (owner,other): check_status(db,a,"active",True)
    print("PASS S8 own revocation cannot rearm; identical native privacy withdrawal and pending requests; no foreign profile/course/ACL/usage changes")
    marker(db,action="disable",review_sha256="3"*64)
    reject(db,"adult_preview_cleanup_receipt_mismatch")
    marker(db,action="disable")
    run(db,"update smartcampus_private.assistant_config set rollout='allowlist'")
    reject(db,"adult_preview_external_routes_must_be_off")
    run(db,"update smartcampus_private.assistant_config set rollout='off'")
    run(db,OP.read_text())
    assert body_hash(db)==CANONICAL and val(db,"select 'smartcampus_private.workspace_access_status()'::regprocedure::oid")==oid
    assert not val(db,"select enabled from smartcampus_private.workspace_adult_audience")
    assert val(db,"select disabled_at is not null from smartcampus_private.workspace_adult_preview_s8_scope")
    assert val(db,"select count(*) from smartcampus_private.workspace_adult_attestation")==1
    assert val(db,"select count(*) from smartcampus_private.workspace_adult_privacy_request")==2
    assert snapshot(db,except_qa=True)==others_before
    check_status(db,qa,"active",False)  # prior base access, withdrawn consent stays withdrawn
    for a in (owner,other): check_status(db,a,"active",True)
    check_status(db,outsider,"denied",False)
    marker(db)
    reject(db,"adult_preview_already_initialized")
    print("PASS exactly bound cleanup restores original canonical body/OID and base policy, preserves S8 withdrawal and other access, no rearm")


def main():
    assert __debug__
    for key in list(os.environ):
        if key.startswith("PG"): del os.environ[key]
    with tempfile.TemporaryDirectory(prefix="sc-adult-preview-pg-",dir="/tmp") as scratch:
        home=Path(scratch); data,sock=home/"data",home/"socket";sock.mkdir(mode=0o700)
        env={"PATH":"/usr/bin:/bin","LC_ALL":"C","HOME":str(home)}
        def cmd(tool,*args): subprocess.run([str(PG/tool),*map(str,args)],env=env,check=True,stdout=subprocess.DEVNULL)
        cmd("initdb","-D",data,"-U","postgres","-E","UTF8","--locale=C","--auth-local=trust","--auth-host=reject")
        cmd("pg_ctl","-D",data,"-l",home/"pg.log","-o",f"-c listen_addresses='' -k {sock} -p {PORT}","-w","start")
        try:
            with psycopg.connect(host=str(sock),port=PORT,user="postgres",dbname="postgres",autocommit=True) as db:
                assert val(db,"select inet_server_addr() is null")
                assert Path(val(db,"show data_directory")).resolve()==data.resolve()
                scenario(db)
        finally: cmd("pg_ctl","-D",data,"-m","fast","-w","stop")
        print("PASS disposable Unix-only cleanup")

if __name__=="__main__": main()
