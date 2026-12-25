"""Offline, socketless PG16, real workspace and synthetic production admission."""
from pathlib import Path
import re
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[2]
PG, DATA = (Path(x).resolve(strict=True) for x in sys.argv[1:])
assert DATA.name == "data" and DATA.parent.name.startswith("sc-groq-professional-db.")
assert DATA.joinpath("PG_VERSION").read_text().strip() == "16"
assert not (DATA / "postmaster.pid").exists() and not (DATA / "postmaster.opts").exists()

D=ROOT/"database/supabase"
M=D/"migrations"; O=D/"operations"; S=ROOT/"tools/closed_stage"
A="22222222-2222-4222-8222-222222222222"
B="44444444-4444-4444-8444-444444444444"
SID="99999999-9999-4999-8999-999999999991"
SB="99999999-9999-4999-8999-999999999992"
E1="88888888-8888-4888-8888-888888888881"
E2="88888888-8888-4888-8888-888888888882"
REF="xfixvobhhzdvxajjwjlj"
TAB="smartcampus_private.groq_professional_adult_entitlement"
FN="smartcampus_private.ordinary_groq_professional_adult_epoch"
cut="20261222111002_full_syllabus_assistant.sql"; migrations=sorted(M.glob("*.sql"))
parts=[p.read_text() for p in [S/"bootstrap.sql",*[m for m in migrations if m.name<cut],O/"preview_api.sql",
       O/"profile_api.sql",*[m for m in migrations if m.name>=cut]]]
parts += [f"""SET smartcampus.production_issuer='https://{REF}.supabase.co/auth/v1';
 SET smartcampus.preview_issuer='https://tuzspnktaesibhpecrzo.supabase.co/auth/v1';""",
 (O/"production_admission.sql").read_text(),
 (S/"release.sql").read_text(),
 (S/"accounts.sql").read_text().replace("INSERT INTO smartcampus_private.launch_settings(text_only) VALUES (true);","")]
parts.append(f"""UPDATE smartcampus_private.production_admission SET mode='open' WHERE singleton;
 UPDATE smartcampus_private.launch_participants SET issuer='https://{REF}.supabase.co/auth/v1';
 INSERT INTO auth.sessions(id,user_id) VALUES('{SID}','{A}'),('{SB}','{B}');
 UPDATE public.auth_profiles SET verified_consent=true,consent_version='privacy-v2',consent_accepted_at=now()
   WHERE owner_key IN ('{A}','{B}');""")
def plain(s):
    return re.sub(r"^[ \t]*(?:begin|commit)[ \t]*;[ \t]*$","",s,flags=re.M|re.I)
def dyn(s):
    return "EXECUTE convert_from(decode('"+plain(s).encode().hex()+"','hex'),'UTF8')"
def allow(expr,label):
    return f"""DO $test$ BEGIN IF ({expr}) IS NOT TRUE THEN RAISE EXCEPTION 'FAIL {label}'; END IF;
 RAISE WARNING 'PASS {label}'; END $test$;"""
def deny(stmt,err,label):
    return f"""DO $test$ BEGIN BEGIN {stmt}; RAISE EXCEPTION 'FAIL {label}';
 EXCEPTION WHEN {err} THEN NULL; END; RAISE WARNING 'PASS {label}'; END $test$;"""
def role(actor=A,sid=SID,ref=REF):
    return f"""SET LOCAL ROLE smartcampus_workspace_api;
 SELECT set_config('request.jwt.claim.sub','{actor}',true),
 set_config('request.jwt.claims',jsonb_build_object('sub','{actor}','session_id','{sid}','role','authenticated',
 'aud','authenticated','iss','https://{ref}.supabase.co/auth/v1','is_anonymous',false,
 'exp',4000000000,'amr',jsonb_build_array(jsonb_build_object('method','oauth')))::text,true);"""
overlay=(O/"ordinary_groq_professional_scope_candidate.sql").read_text()
parts.append(deny(dyn(overlay),"insufficient_privilege","no unreviewed site target"))
parts.append(f"SET smartcampus.groq_professional_install_ref='{REF}';")
parts.append(deny("CREATE TABLE smartcampus_private.preview_route_receipts(stub boolean);"+dyn(overlay),
                  "insufficient_privilege","Preview marker rejects overlay"))
parts+= [overlay,allow(f"NOT EXISTS(SELECT FROM {TAB})","DDL dormant and no role permission seeded"),
 role()+allow(f"{FN}('professional_qa') IS NULL","verified registration and workspace consent alone do not prove adulthood")]
def grant(epoch=E1,adult="true",purpose="professional_qa",kind="verified_owner_adult_qa",nonconsumer="true",
          expiry="clock_timestamp()+interval '1 hour'",reviewed="clock_timestamp()"):
    return f"""INSERT INTO {TAB}(actor,epoch,verification_source,use_class,adult_verified,nonconsumer_relationship_verified,
       evidence_sha,reviewed_at,expires_at)
 VALUES('{A}','{epoch}','{kind}','{purpose}',{adult},{nonconsumer},repeat('a',64),{reviewed},{expiry})"""
parts.append(deny(grant(adult="false"),"check_violation","no self-attested or unknown adult eligibility"))
parts.append(deny(grant(nonconsumer="false"),"check_violation","no consumer entitlement"))
parts.append(deny(grant(purpose="institutional_education"),"check_violation","dedicated operator QA evidence cannot imply institutional cohort"))
parts.append(deny("SET LOCAL ROLE authenticated;"+grant(),"insufficient_privilege","browser cannot write proof"))
parts.append(deny(f"SET LOCAL ROLE authenticated;PERFORM {FN}('professional_qa')","insufficient_privilege","browser cannot read private epoch"))
parts.append(grant()+";")
parts += [role()+allow(f"{FN}('professional_qa')='{E1}'::uuid","reviewed first-party adult QA epoch returns locally"),
 role()+allow(f"{FN}('institutional_education') IS NULL","QA cannot be used as institutional entitlement"),
 role(actor=B,sid=SB)+allow(f"{FN}('professional_qa') IS NULL","other registered student cannot borrow epoch"),
 role(ref="tuzspnktaesibhpecrzo")+allow(f"{FN}('professional_qa') IS NULL","wrong issuer ignored")]
parts.append(deny(f"UPDATE {TAB} SET expires_at=expires_at+interval '1 minute' WHERE actor='{A}'","insufficient_privilege","proof cannot be silently renewed"))
parts.append(deny(f"TRUNCATE {TAB}","insufficient_privilege","epoch history cannot be truncated"))
parts.append(f"""UPDATE public.auth_profiles SET verified_consent=false,consent_version=NULL,consent_accepted_at=NULL
   WHERE owner_key='{A}';""")
parts.append(role()+allow(f"{FN}('professional_qa') IS NULL","workspace consent revocation denies"))
parts.append(f"""UPDATE public.auth_profiles SET verified_consent=true,consent_version='privacy-v2',consent_accepted_at=now()
   WHERE owner_key='{A}'; UPDATE {TAB} SET revoked_at=clock_timestamp() WHERE actor='{A}';""")
parts.append(role()+allow(f"{FN}('professional_qa') IS NULL","entitlement revocation denies without deletion"))
parts.append(deny(f"UPDATE {TAB} SET revoked_at=NULL WHERE actor='{A}'","insufficient_privilege","old entitlement cannot be reactivated"))
parts.append(grant(epoch=E2,purpose="institutional_education",kind="verified_institution_adult")+";")
parts.append(role()+allow(f"{FN}('institutional_education')='{E2}'::uuid AND {FN}('professional_qa') IS NULL",
                          "new genuine institution fixture has a different epoch and purpose"))
parts.append(f"BEGIN ISOLATION LEVEL REPEATABLE READ;"+role()+allow(f"{FN}('institutional_education') IS NULL","stale isolation not a live proof")+"COMMIT;")
parts.append(f"DELETE FROM public.auth_profiles WHERE owner_key='{A}';")
parts.append(allow(f"NOT EXISTS(SELECT FROM {TAB} WHERE actor='{A}')","first-party erasure cascades local entitlement records"))
parts.append("SELECT 'GROQ_PROFESSIONAL_NATIVE_COMPLETE';")
def batch(s):
    if s.startswith(("BEGIN ISOLATION LEVEL REPEATABLE READ","SELECT 'GROQ_PROFESSIONAL_NATIVE_COMPLETE'")): return s
    return "DO $batch$ BEGIN "+dyn(s)+"; END $batch$;"
r=subprocess.run([str(PG),"--single","-j","-D",str(DATA),"postgres"],input="\n\n".join(batch(p) for p in parts)+"\n\n",
 capture_output=True,text=True,env={"PATH":"/usr/bin:/bin"},timeout=90)
combined=r.stdout+r.stderr
for line in r.stderr.splitlines():
    if any(w in line for w in ("WARNING:  PASS","ERROR:","FATAL:","PANIC:")): print(line)
assert r.returncode==0 and not re.search(r"\b(?:ERROR|FATAL|PANIC):",combined)
assert combined.count("WARNING:  PASS")>=17 and "GROQ_PROFESSIONAL_NATIVE_COMPLETE" in combined
print("GROQ_PROFESSIONAL_NATIVE_COMPLETE")
