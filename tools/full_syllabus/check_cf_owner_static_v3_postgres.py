"""Local-only exact native standing fixture plus static scope/late overrun cases.

Uses the existing fixture code and exact real native install SQL. No hosted
connections, no provider calls. The seed and negative evidence are synthetic
fixture-only; they never establish provider availability.
"""
from pathlib import Path
from hashlib import sha256
import sys

original=Path(__file__).with_name("check_standing_cf_runtime_v2_postgres.py")
source=original.read_text()
assert sha256(source.encode()).hexdigest()=="ece23e47bc0a71b00204c4b37b8dcffcf1dbcabc0d9da39fe6dbbf9cbc78a7c1"
if "--with-fairshare" not in sys.argv:
    sys.argv.append("--with-fairshare")
anchor='            print("PASS actual native reserve/mark/near-wire exact generation, stale generation denial, fixture rollback; two concurrent ACKs one append")'
assert source.count(anchor)==1
# The fixture's fake Preview cut includes a nonzero frozen allocation to
# verify the successor cannot erase it. No real provider or external ledger.
old_preview="prod_gross=585,preview_gross=0,prod_carry=1000,preview_carry=0,preview_total=0"
assert source.count(old_preview)==1
source=source.replace(old_preview,"prod_gross=585,preview_gross=500,prod_carry=1000,preview_carry=0,preview_total=500")
extra=r'''
            # Exact product SQL install, after real disposable legacy/V2
            # checks above and no pending work. No fair-share activation.
            put(db,"update smartcampus_private.assistant_config set rollout='off'")
            # Production already has the exact owner rotation function; install
            # it before the static forward patch checks/changes V2 function bodies.
            put(db,(ops/"assistant_standing_cf_rotate_v2.sql").read_text())
            # A previously marked old-day fixture attempt has just acquired
            # late actual usage since the V2 observation. Static carry must
            # freeze this higher native debt even if its owner is erased.
            put(db,"update smartcampus_private.assistant_attempts set status='invalid',actual_units=4000 where operation_id=%s",(prior,))
            put(db,"set smartcampus.cf_static_v3_install_ref='xfixvobhhzdvxajjwjlj'")
            put(db,(ops/"assistant_cf_owner_static_v3_held.sql").read_text())
            assert not val(db,"select enabled from smartcampus_private.cf_fair_share_v1_config")
            assert val(db,"select count(*) from smartcampus_private.standing_cf_static_v3_scope")==0
            # Owner's one-time fixture witness extension is not an inference or
            # recurrent external proof. Need enough time for simulated UTC day+1.
            # The original fixture just recorded witness #3. Keep the
            # database's strictly monotone real clock rule even in this
            # synthetic local rehearsal (no bypass of owner guard).
            latest_checked=int(val(db,"select extract(epoch from dashboard_checked_at)::bigint from smartcampus_private.standing_cf_v2_witness(%s,1,1)",(DEPLOY,)))
            deadline=time.monotonic()+5
            while epoch(db)<=latest_checked:
                assert time.monotonic()<deadline
                time.sleep(0.2)
            current=epoch(db)
            assured_until=min(current+172800,int(datetime(2026,12,28,19,tzinfo=timezone.utc).timestamp()))
            assert assured_until>current+3600,"fixture after authorized test cutoff"
            witness={k:registration[k] for k in ("deployment_id","account_id","credential_fingerprint","writer_fence_id",
                      "static_proof_sha256","issue_sequence","revoke_sequence")}
            witness.update(free_dashboard_sha256=digest("held fixture owner assurance"),
                           witness_generation=4,dashboard_checked_at=current,exclusive_until=assured_until)
            assert val(db,"select smartcampus_private.renew_standing_cf_owner_witness_v2(%s::jsonb)",(json.dumps(witness),))==4
            put(db,"set smartcampus.cf_static_v3_activate_ref='xfixvobhhzdvxajjwjlj'")
            val(db,"select smartcampus_private.activate_cf_owner_static_v3(%s,1,1,to_timestamp(%s),%s,%s)",
                (DEPLOY,assured_until,digest("fixture owner no-upgrade"),digest("fixture no Preview writer")))
            assert day_count(db)==1
            assert val(db,"select rollout from smartcampus_private.assistant_config")=="off"
            assert not val(db,"select enabled from smartcampus_private.cf_fair_share_v1_config")
            static=dict(p,expires_at=assured_until)
            assert not native_current(db,p)
            assert not native_current(db,static)
            put(db,"update smartcampus_private.assistant_config set rollout='all'")
            assert native_current(db,static) is True
            assert native_current(db,p) is False
            d=as_role(db,WORKSPACE_ROLE,"select smartcampus_private.read_standing_cf_day_v2(%s,1,1)",(DEPLOY,))
            assert d["admission_mode"]=="owner_static_free_v3" and d["generation"]==1
            assert datetime.fromisoformat(d["expires_at"]).timestamp()==assured_until
            fail(lambda:apply(db,receipt(db,2)),"static_cf_v3_no_v2_renewal")
            assert invalidate(db,1,"evidence_unavailable") is False
            assert native_current(db,static) is True
            print("PASS static exact native owner activation, no fairshare activation, no daily V2 renewal, independent receipt")
            val(db,"select set_config('smartcampus.standing_cf_v2_generation','1',false)")
            def reserve(op):
                return as_role(db,WORKSPACE_ROLE,"select smartcampus_private.assistant_reserve_external(%s,'cloudflare',%s,%s,%s,1000,100)",(op,MODEL,NOTICE,"e"*64))
            def mark(op):
                return as_role(db,WORKSPACE_ROLE,"select result from smartcampus_private.assistant_mark_with_personal(%s,'cloudflare',%s,%s,%s,%s,%s,1,1,%s)",
                               (op,NOTICE,"e"*64,DEPLOY,SHA,REF,assured_until))
            def launch(op):
                return as_role(db,WORKSPACE_ROLE,"select smartcampus_private.assistant_check_personal_launch(%s,'cloudflare',%s,%s,%s,%s,%s,%s,1,1,%s)",
                               (op,MODEL,NOTICE,"e"*64,DEPLOY,SHA,REF,assured_until))
            def settle(op,actual):
                return as_role(db,WORKSPACE_ROLE,"select smartcampus_private.assistant_settle_external(%s,'cloudflare','succeeded',%s,100,null,10)",(op,actual))
            def gross():
                return val(db,"select sum(reserved_units) from smartcampus_private.assistant_usage_daily where provider='cloudflare' and resource='neurons' and window_start=date_trunc('day',now(),'UTC')")
            for already_marked in (False,True):
                try:
                    with db.transaction():
                        a,b=new_operation(db,uid),new_operation(db,uid)
                        assert reserve(b)=="ok" and mark(b)=="newly_marked"
                        assert launch(b)
                        assert reserve(a)=="ok"
                        if already_marked:
                            assert mark(a)=="newly_marked" and launch(a)
                        # Known late usage exceeds conservative held gross.
                        # Native settlement remains possible and charges it.
                        assert settle(b,2_000_000)=="succeeded"
                        charged=gross();assert charged>7000
                        assert native_current(db,static) is True  # publication proof not a new-wire budget check
                        if already_marked:
                            assert launch(a) is False
                            assert val(db,"select dispatch_marked_at is not null from smartcampus_private.assistant_attempts where operation_id=%s",(a,))
                        else:
                            assert mark(a)=="skipped_daily_limit"
                            assert val(db,"select dispatch_marked_at is null from smartcampus_private.assistant_attempts where operation_id=%s",(a,))
                        assert gross()==charged  # no refund or new egress
                        raise RuntimeError("rollback static overrun fixture")
                except RuntimeError as e:assert str(e)=="rollback static overrun fixture"
            print("PASS late actual gross overrun: held mark/committed near-wire denied, static publication pin intact, no refund")
            # Future UTC calculation uses native aggregate + surviving attempts.
            # No clock/permit mutation and no provider calls; only this fixture
            # models a known response settling after next UTC midnight.
            future=val(db,"select date_trunc('day',clock_timestamp(),'UTC')+interval '24 hours 1 second'")
            if future.timestamp()<assured_until:
                try:
                    with db.transaction():
                        a=new_operation(db,uid)
                        assert reserve(a)=="ok" and mark(a)=="newly_marked" and settle(a,600_000)=="succeeded"
                        put(db,"update smartcampus_private.assistant_attempts set settled_at=%s where operation_id=%s",(future,a))
                        before=val(db,"select smartcampus_private.standing_cf_static_v3_cap(%s)",(future,))
                        put(db,"delete from smartcampus_private.assistant_operations where id=%s",(a,))
                        after=val(db,"select smartcampus_private.standing_cf_static_v3_cap(%s)",(future,))
                        assert after<=before,(before,after)
                        assert val(db,"select count(*) from smartcampus_private.assistant_attempts where operation_id=%s",(a,))==0
                        raise RuntimeError("rollback static rollover fixture")
                except RuntimeError as e:assert str(e)=="rollback static rollover fixture"
                print("PASS future UTC anonymous carry preserved after operation cascade deletion")
            # Optional fairshare serves the existing old behavior only when
            # separately configured; do not require or enable it in production.
            try:
                with db.transaction():
                    put(db,"update smartcampus_private.cf_fair_share_v1_config set enabled=true")
                    a=new_operation(db,uid)
                    assert reserve(a)=="ok"
                    assert val(db,"select count(*) from smartcampus_private.cf_fair_share_v1_windows")>0
                    raise RuntimeError("rollback optional fixture fairshare")
            except RuntimeError as e:assert str(e)=="rollback optional fixture fairshare"
            assert not val(db,"select enabled from smartcampus_private.cf_fair_share_v1_config")
            # Successor handoff on same account: owner explicitly cold rotates
            # to newly reviewed exact pair. Old live prior attempt is erased,
            # while static immutable seed still carries its late upper + Preview.
            # A lower current-day ceiling persists even in observed V2.
            try:
                with db.transaction():
                    assert val(db,"select frozen_prod_carry from smartcampus_private.standing_cf_static_v3_scope")==4000
                    assert val(db,"select frozen_preview_upper from smartcampus_private.standing_cf_static_v3_scope")==500
                    put(db,"delete from smartcampus_private.assistant_operations where id=%s",(prior,))
                    assert val(db,"select smartcampus_private.standing_cf_static_v3_prod_exposure(z,clock_timestamp()) from smartcampus_private.standing_cf_static_v3_scope z")==4000
                    put(db,"update smartcampus_private.standing_cf_static_v3_windows set ceiling_units=least(ceiling_units,4900)")
                    before_gross=int(gross())
                    put(db,"update smartcampus_private.assistant_config set rollout='off'")
                    d2="dpl_standingStaticSuccessor"
                    sha2="d"*40
                    raw2=json.dumps({"schema":"ordinary-v2-standing-cf","synthetic_target":d2},separators=(",",":"))
                    put(db,"insert into smartcampus_private.assistant_release_approvals(deployment_id,purpose,sequence,capsule) values(%s,'issue',1,%s),(%s,'revoke',1,%s)",(d2,ISSUE,d2,REVOKE))
                    put(db,"insert into smartcampus_private.assistant_release_evidence(deployment_id,sequence,proof) values(%s,1,%s)",(d2,raw2))
                    tick=epoch(db)
                    successor=dict(registration,deployment_id=d2,source_sha=sha2,static_proof_sha256=digest(raw2),
                        issue_not_before=tick-10,issue_accept_by=tick+500,revoke_not_before=tick-15,revoke_accept_by=tick+490,
                        dashboard_checked_at=tick-20,exclusive_until=tick+3600,prior_prod_carry_floor=1000)
                    reg(db,successor)
                    val(db,"select smartcampus_personal.pause()")
                    val(db,"select smartcampus_personal.resume_reviewed(%s,%s,%s,1,1,now()+interval '10 minutes',true,false)",(d2,sha2,REF))
                    val(db,"select smartcampus_private.rotate_standing_cf_runtime_v2(%s,1,1,1,%s,1,1,%s,%s)",
                        (DEPLOY,d2,sha2,digest(raw2)))
                    good=dict(receipt(db,2,derate=4900),deployment_id=d2,source_sha=sha2,
                        static_proof_sha256=digest(raw2),prod_gross=before_gross,
                        prod_carry=4000,preview_total=0,preview_gross=0,preview_carry=500)
                    fail(lambda:apply(db,dict(good,prod_carry=1000)),"static_cf_v3_inherited_carry")
                    fail(lambda:apply(db,dict(good,preview_carry=0)),"static_cf_v3_inherited_carry")
                    fail(lambda:apply(db,dict(good,prod_total=5200)),"static_cf_v3_inherited_ceiling")
                    assert apply(db,good)==2
                    assert gross()==before_gross and day_count(db)==2
                    assert native_current(db,static) is False
                    put(db,"update smartcampus_private.assistant_config set rollout='all'")
                    assert as_role(db,WORKSPACE_ROLE,"select smartcampus_private.standing_cf_day_v2_current(%s,%s,%s,1,1,%s,2)",(d2,sha2,REF,good["expires_at"])) is True
                    raise RuntimeError("rollback same-account lineage fixture")
            except RuntimeError as e:assert str(e)=="rollback same-account lineage fixture"
            assert native_current(db,static) is True and day_count(db)==1
            print("PASS same-account new signed scope observed V2 rejects erased historical carry/Preview and higher low-water; exact conservative successor succeeds")
            assert invalidate(db,1,"plan_changed") is True
            assert native_current(db,static) is False
            assert as_role(db,WORKSPACE_ROLE,"select smartcampus_private.read_standing_cf_v2(%s,'revoke')",(DEPLOY,)) is not None
            assert day_count(db)==1
            print("PASS optional fairshare, actual hard invalidation sticky, no fallback, withdrawal and old proof history retained")
            print("STATIC_V3_NATIVE_PASS")
            raise SystemExit(0)
'''
source=source.replace(anchor,anchor+extra)
# Distinct private disposable server port, never TCP.
assert source.count("PORT=55539")==1
source=source.replace("PORT=55539","PORT=55567")
exec(compile(source,str(original),"exec"),{"__name__":"__main__","__file__":str(original)})
