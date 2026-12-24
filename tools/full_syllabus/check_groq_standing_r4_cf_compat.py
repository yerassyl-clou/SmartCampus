"""Replay existing actual CF standing native fixture with dormant Groq R4.
Only local disposable UNIX socket PG16; exact source overlay and actual
deferred canonical CF constraint force before rollback. No provider calls.
"""
from pathlib import Path
import sys
from hashlib import sha256

original=Path(__file__).with_name("check_standing_cf_runtime_v2_postgres.py")
source=original.read_text()
assert sha256(source.encode()).hexdigest()=='ece23e47bc0a71b00204c4b37b8dcffcf1dbcabc0d9da39fe6dbbf9cbc78a7c1'
anchor='            put(db,(ops/"assistant_standing_cf_runtime_v2.sql").read_text())'
assert source.count(anchor)==1
overlay="""
            put(db,(ops/"workspace_adult_audience_v1.sql").read_text())
            for name in ("ordinary_groq_public_eligibility.sql","ordinary_groq_recipient_scope.sql"):
                put(db,(ops/name).read_text())
            put(db,"set smartcampus.groq_public_help_install_target='xfixvobhhzdvxajjwjlj'")
            put(db,(ops/"ordinary_groq_public_help_candidate.sql").read_text())
            put(db,"set smartcampus.groq_professional_install_ref='xfixvobhhzdvxajjwjlj'")
            put(db,(ops/"ordinary_groq_professional_scope_candidate.sql").read_text())
            put(db,"set smartcampus.groq_professional_r2_install_ref='xfixvobhhzdvxajjwjlj'")
            put(db,(ops/"ordinary_groq_professional_help_r2_candidate.sql").read_text())
            put(db,"set smartcampus.groq_professional_recovery_r3_install_ref='xfixvobhhzdvxajjwjlj'")
            put(db,(ops/"ordinary_groq_professional_local_recovery_r3_candidate.sql").read_text())
            put(db,"set smartcampus.groq_standing_install_ref='xfixvobhhzdvxajjwjlj'")
            put(db,(ops/"ordinary_groq_standing_v2_candidate.sql").read_text())
            assert val(db,"select not exists(select from smartcampus_private.groq_consent_cursor)")
"""
source=source.replace(anchor,anchor+overlay,1)
needle='                    assert mark=="newly_marked",mark'
assert source.count(needle)==1
source=source.replace(needle,needle+'\n                    put(db,"SET CONSTRAINTS ALL IMMEDIATE")\n                    print("PASS modified deferred canonical trigger preserves actual CF mark")',1)
assert source.count("PORT=55539")==1
source=source.replace("PORT=55539","PORT=55571",1)
if "--with-fairshare" not in sys.argv:sys.argv.append("--with-fairshare")
exec(compile(source,str(original),"exec"),{"__file__":str(original),"__name__":"__main__"})
