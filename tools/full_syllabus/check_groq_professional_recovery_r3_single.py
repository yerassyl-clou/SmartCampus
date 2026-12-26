"""Disposable PG16 R3 production-equivalent fixture (all source, data and usage synthetic)."""
from check_groq_professional_help_r2_single import (
    parts as r2, run, check, role, OPS, A,B,CA,CA2,DA,DA2,XA,XA2,MARK,Q,H,QUOTE,scope,consent,fn
)

parts=list(r2)
overlay=(OPS/"ordinary_groq_professional_local_recovery_r3_candidate.sql").read_text()
# Install while original exact activation is still dormant.
seed=next(i for i,s in enumerate(parts) if "UPDATE smartcampus_private.ordinary_groq_notice SET version=" in s)
parts[seed:seed]=["SET smartcampus.groq_professional_recovery_r3_install_ref='xfixvobhhzdvxajjwjlj';",overlay]
THREAD="aaaaaa22-1111-4111-8111-111111111111"
KEY="aaaaaaaa-aaaa-4aaa-8aaa-999999999991"
KEY2="aaaaaaaa-aaaa-4aaa-8aaa-999999999992"
MARK2="99998888-9999-4999-8999-999999999993"
FP="a"*64
def access(mark=MARK,key=KEY,thread=THREAD,fp=FP,state=None):
    suffix=f" WHERE delivery_state='{state}' AND quote='{QUOTE}'" if state else ""
    return f"EXISTS(SELECT FROM smartcampus_private.ordinary_groq_local_recovery_source('{mark}','{thread}','{key}','{fp}'){suffix})"
idx=next(i for i,s in enumerate(parts) if "before TLS and publication guard live" in s)
parts[idx:idx]=[
 f"INSERT INTO public.threads(id,owner_key,course_id,title) VALUES('{THREAD}','{A}','{CA}','Synthetic recovery');"
 f"INSERT INTO smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result) "
 f"""VALUES('{A}','{KEY}','{FP}','{{"pending":true}}');""",
 role()+check(access(state="sending"),"exact own pending marked source recovers temporary excerpt"),
 role()+check(scope+" IS NULL AND "+fn,"unresolved old receipt blocks new premark but remains TLS-live"),
 role(B)+check("NOT "+access(),"other actor cannot read temporary excerpt"),
 role()+check("NOT "+access(fp="b"*64)+" AND NOT "+access(key=KEY2),"other key or altered fingerprint denied"),
]
idx=next(i for i,s in enumerate(parts) if "revocation does not erase existing usage" in s)+1
parts[idx:idx]=[
 role()+check(access(state="settled"),"confirmed settled exact source remains locally readable after provider entitlement revoked"),
 f"UPDATE public.document_chunks SET excerpt=excerpt||' Private modification.' WHERE id='{XA}';",
 role()+check("NOT "+access(),"changed source cannot produce a local recovery"),
 f"UPDATE public.document_chunks SET excerpt='{QUOTE}' WHERE id='{XA}';",
 f"""UPDATE smartcampus_private.workspace_requests SET result='{{"status":409}}' WHERE operation_id='{KEY}';""",
 role()+check("NOT "+access(),"closed receipt cannot create another recovery result"),
 f"""UPDATE smartcampus_private.workspace_requests SET result='{{"pending":true}}' WHERE operation_id='{KEY}';""",
]
parts.extend([
 role()+check(consent()+"='accepted'","fresh R2 consent before distinct second fixture"),
 f"""INSERT INTO smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result)
     VALUES('{A}','{KEY2}','{FP}','{{"pending":true}}');""",
 role()+check(f"(SELECT created FROM smartcampus_private.reserve_ai('{MARK2}','registered','{A}',1500))","second synthetic bounded reservation")+
   check(f"(SELECT result FROM smartcampus_private.ordinary_begin_with_personal('{MARK2}'))='newly_marked'","second canonical mark")+
   check(f"smartcampus_private.ordinary_groq_bind_recipient('{MARK2}',{scope},'{DA}','{XA}','en','{Q}','{H}')","second scope bound")+"SET CONSTRAINTS ALL IMMEDIATE;",
 role()+check(f"smartcampus_private.ordinary_groq_settle_owned('{MARK2}',null,'provider_error')='settled'","unknown usage keeps original canonical receipt"),
 role()+check(access(mark=MARK2,key=KEY2,state="uncertain"),"unknown delivery yields exact volatile receipt source"),
 role()+check(scope+" IS NULL","new key cannot redispatch unresolved professional pair"),
 role()+check(f"smartcampus_private.ordinary_groq_attach_public_help('{CA2}')='linked'","second exact public copy can be linked locally"),
 role()+check(f"smartcampus_private.ordinary_groq_find_consent('{DA2}','{XA2}','en','{Q}','{H}') IS NULL",
              "different owned copy of same reviewed public pair cannot bypass unresolved receipt"),
 check(f"(SELECT charged_tokens FROM public.ai_usage_ledger WHERE operation_id='{MARK2}')=1500 "
       "AND NOT EXISTS(SELECT FROM public.messages) AND "
       f"(SELECT count(*) FROM smartcampus_personal.attempt WHERE operation_id='{MARK2}')=1",
       "uncertain gross retained, no ordinary history or extra canonical mark in read-only recovery"),
])
if __name__=="__main__":
    run(parts,prefix="sc-groq-professional-r3.",minimum=46,label="Native R3 production-equivalent synthetic checks:")
