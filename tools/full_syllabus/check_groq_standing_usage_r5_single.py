"""R5 exact existing R4 fixture + read-only usage fallback, local PG16 only."""
from pathlib import Path
from runpy import run_path
from hashlib import sha256

z=run_path(str(Path(__file__).with_name("check_groq_standing_r4_single.py")))
OPS=z["OPS"]; parts=list(z["parts"]); check=z["check"]; role=z["role"]
A,B,DP,SHA,REF=(z[x] for x in ("A","B","DP","SHA","REF"))
r4=(OPS/"ordinary_groq_standing_v2_candidate.sql").read_text()
r5=(OPS/"ordinary_groq_standing_usage_r5.sql").read_text()
at=parts.index(r4)+1
strip=z["Z"]["strip"]
parts[at:at]=[
 "DO $n$ BEGIN BEGIN EXECUTE convert_from(decode('"+strip(r5).encode().hex()+"','hex'),'UTF8'); RAISE EXCEPTION 'FAIL wrong target'; EXCEPTION WHEN insufficient_privilege THEN RAISE WARNING 'PASS usage wrong target denied'; END; END $n$;",
 "SET smartcampus.groq_standing_usage_install_ref='xfixvobhhzdvxajjwjlj';",r5,
 check("not has_function_privilege('authenticated','smartcampus_private.ordinary_standing_personal_usage(text,text,text)','EXECUTE') and not has_function_privilege('anon','smartcampus_private.ordinary_standing_personal_usage(text,text,text)','EXECUTE') and not has_function_privilege('service_role','smartcampus_private.ordinary_standing_personal_usage(text,text,text)','EXECUTE') and has_function_privilege('smartcampus_workspace_api','smartcampus_private.ordinary_standing_personal_usage(text,text,text)','EXECUTE')","exact read-only workspace RPC ACL"),
 check("encode(sha256(convert_to((select prosrc from pg_proc where oid='smartcampus_private.personal_usage()'::regprocedure),'UTF8')),'hex')='8d723c0db4d7cca27eb8ee76e6994feb57d68b6e85257546915c94a96b22d588'","legacy V1 usage body unchanged")
]
f=lambda d=DP,s=SHA,r=REF:f"smartcampus_private.ordinary_standing_personal_usage('{d}','{s}','{r}')"
parts.extend([
 role(B)+check("not exists(select from smartcampus_private.personal_usage()) and (select used=0 from smartcampus_private.chat_usage())","expired CF day legacy usage would be zero/absent"),
 role(B)+check(f"(select daily_used=15 and daily_limit=15 and rolling_limit=5 and resets_at>statement_timestamp() from {f()})","standing actor with fifteen other-provider marks and zero ordinary sends reads fifteen"),
 role(A)+check(f"(select daily_used=1 and daily_limit=15 from {f()})","different actor sees only own unknown retained canonical unit"),
 role(B)+check(f"not exists(select from {f('dpl_OtherReviewedHost')}) and not exists(select from {f(s='0'*40)}) and not exists(select from {f(r='z'*20)})","wrong/stale deployment source or tenant yields no count"),
 "select smartcampus_personal.pause()",
 role(B)+check(f"(select daily_used=15 and daily_limit=15 from {f()})","global paused canonical meter still reports historical owned usage"),
 role(A)+check(f"(select daily_used=1 and daily_limit=15 from {f()})","pause does not refund unknown debit"),
 f"update smartcampus_private.workspace_adult_attestation set revoked_at=clock_timestamp() where actor='{B}'",
 role(B)+check(f"not exists(select from {f()})","revoked adult workspace eligibility denies own usage route"),
 check("not exists(select from smartcampus_private.standing_cf_v2_days)","readback creates no CF daily receipt"),
])
if __name__=="__main__":
    z["Z"]["run"](parts,prefix="sc-groq-standing-r5.",minimum=59,label="Groq R4 + R5 exact native synthetic assertions:")
