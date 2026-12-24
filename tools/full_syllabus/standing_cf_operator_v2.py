"""Private control-plane cycle. NOT imported by or mounted in learner app.

The caller supplies separately authorized, TLS-pinned dedicated Prod and
Preview psycopg connections (autocommit, independent identities), exact
approved Billing Read key fingerprint and separate non-inference read key.
There is no credential discovery/copying, scheduled job or public endpoint.
An independent protected operator job/signal may invoke this bounded cycle.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
import time
from collections.abc import Mapping

from backend.app.services.assistant.release_scope_v2 import StandingRegistration, verify_standing_scope, verify_standing_cf_proof
from backend.app.services.assistant.release_daily_guard_v2 import (
    StandingFreeWitness, LedgerCut, derive_daily_candidate, DailyGuardNotVerified,
)
from backend.app.services.assistant.release_subscription_observer_v2 import (
    read_subscriptions_observation, SubscriptionReadNotVerified,
)
from backend.app.services.assistant.standing_scope_metadata_v2 import db_epoch as _epoch, candidate_target as _target

_PROD_ROLE="smartcampus_cf_day_v2_writer"
_PREVIEW_ROLE="smartcampus_cf_day_v2_preview_reader"
# Separate control-plane session lock, never native quota lock during network.
_LOCK_SQL="SELECT pg_try_advisory_lock(11706031,2) AS value"
_UNLOCK_SQL="SELECT pg_advisory_unlock(11706031,2) AS value"


@dataclass(frozen=True)
class CycleResult:
    state: str
    generation: int | None = None


def _value(row):
    if isinstance(row,Mapping) and set(row)=={"value"}:
        return row["value"]
    if type(row) is tuple and len(row)==1:
        return row[0]
    raise ValueError("standing operator receipt invalid")


def _execute(db,sql,params=(),*,role,readonly=False):
    with db.transaction():
        if readonly:
            db.execute("SET TRANSACTION READ ONLY")
        # Fixed constants, never supplied by learner or a request.
        if role==_PROD_ROLE:
            db.execute("SET LOCAL ROLE smartcampus_cf_day_v2_writer")
        elif role==_PREVIEW_ROLE:
            db.execute("SET LOCAL ROLE smartcampus_cf_day_v2_preview_reader")
        else:
            raise ValueError("standing operator role invalid")
        db.execute("SET LOCAL statement_timeout='4000ms'")
        db.execute("SET LOCAL lock_timeout='1200ms'")
        return _value(db.execute(sql,params).fetchone())


def _prod(db):
    return _execute(db,"SELECT smartcampus_private.read_standing_cf_operator_v2() AS value",role=_PROD_ROLE,readonly=True)


def _preview(db):
    return _execute(db,"SELECT smartcampus_private.read_standing_cf_preview_v2() AS value",role=_PREVIEW_ROLE,readonly=True)


def _apply(db,fields):
    return _execute(db,"SELECT smartcampus_private.apply_standing_cf_day_v2(%s::jsonb) AS value",
                    (json.dumps(fields,separators=(",",":"),sort_keys=True),),role=_PROD_ROLE)


def _invalidate(db,p,reason):
    # The current scope/generation comes solely from the private native
    # snapshot and is independently checked by invalidate, never user input.
    try:
        g=p["generation"]
        if type(g) is not int or g<=0:
            return
        account=p["scope"]["account_id"]
        evidence=sha256(json.dumps({"generation":g,"kind":reason,"observed_at":p["observed_at"]},
                                   sort_keys=True,separators=(",",":")).encode()).hexdigest()
        _execute(db,"SELECT smartcampus_private.invalidate_standing_cf_day_v2(%s,%s,%s,%s) AS value",
                 (account,g,reason,evidence),role=_PROD_ROLE)
    except Exception:
        # No retry or claimed success; native expiry and exact guard still close.
        pass


def _candidate(p,q,billing_key,billing_key_fingerprint,keys,*,observe,now):
    s=p["scope"]
    if (p["heads_current"] is not True or p["activation_exact"] is not True
            or s["format"]!="standing-v2" or q["preview_ref"]!=s["preview_ref"]
            or q["window_start"]!=p["window_start"]
            or q["preview_off"] is not True or q["preview_expired"] is not True):
        raise DailyGuardNotVerified()
    ident=_target(p["revoke_capsule"],s["deployment_id"])
    if (ident.git_sha,ident.production_supabase_ref,ident.preview_supabase_ref)!=(s["source_sha"],s["prod_ref"],s["preview_ref"]):
        raise DailyGuardNotVerified()
    def verify(purpose):
        latest=StandingRegistration(purpose,s[purpose+"_sequence"],_epoch(s["accepted_at"]),
            s[purpose+"_kid"],s[purpose+"_capsule_sha256"],s[purpose+"_key_state"],True,s["format"])
        return verify_standing_scope(p[purpose+"_capsule"],purpose=purpose,expected=ident,latest=latest,
                                     public_keys=keys,now=now)
    issue,withdraw=verify("issue"),verify("revoke")
    route=verify_standing_cf_proof(p["proof"],issue,expected_account=s["account_id"],
        expected_credential_fingerprint=s["credential_fingerprint"],expected_token_bound_id="cloudflare.utf8.v1")
    if route.writer_fence_id!=s["writer_fence_id"] or route.proof_sha256!=s["static_proof_sha256"]:
        raise DailyGuardNotVerified()
    # These positive flags derive exclusively from immutable reviewed owner
    # scope/witness read through the narrow operator-only DB, not an empty API
    # response or learner flags. Placement must control all other writers.
    witness=StandingFreeWitness(route.account_id,route.credential_fingerprint,billing_key_fingerprint,
        route.writer_fence_id,route.terms_review_id,s["free_dashboard_sha256"],_epoch(s["dashboard_checked_at"]),
        _epoch(s["exclusive_until"]),True,True,True)
    cut=LedgerCut(s["prod_ref"],s["preview_ref"],min(p["observed_at"],q["observed_at"]),
        p["window_start"],p["prod_gross"],q["preview_gross"],p["prod_carry"],
        max(q["preview_carry"],s["prior_preview_carry_floor"]),
        s["prior_prod_carry_floor"]+s["prior_preview_carry_floor"],p["prod_pending"],q["preview_pending"],
        q["preview_receipt_sha256"],q["preview_off"],q["preview_expired"],True,True,0,p["same_day_prod_ceiling"])
    # No read at all if evidence clearly invalid or not drained.
    if (cut.prod_pending or cut.preview_pending or not witness.dashboard_checked_at<=now<witness.exclusive_until
            or cut.window_start!=now//86400*86400 or not 0<=now-cut.observed_at<=300):
        raise DailyGuardNotVerified()
    observation=observe(route,witness,billing_key)
    after=int(time.time())
    return derive_daily_candidate(route=route,withdrawal=withdraw,witness=witness,observation=observation,
                                 cut=cut,now=after,generation=p["generation"]+1).fields


def run_cycle(prod,preview,*,billing_key,billing_key_fingerprint,public_keys):
    """One actual current-day refresh, no signer/inference, no alternate route.

    One session advisory lease across the observation only; the two DB reads
    never share a transaction or write to Preview. No retry after unknown ACK.
    Callers never disclose exceptions, raw snapshots, tokens or DSNs. The
    operator must not reuse app connections, privileges or external trigger
    inputs. Service/credential scheduling and real placement are separate.
    """
    if prod is preview or prod.autocommit is not True or preview.autocommit is not True:
        return CycleResult("unavailable")
    locked=False
    p=None
    try:
        locked=_value(prod.execute(_LOCK_SQL).fetchone()) is True
        if not locked:
            return CycleResult("busy")
        p=_prod(prod)
        if type(p) is not dict:
            return CycleResult("unavailable")
        q=_preview(preview)
        if type(q) is not dict:
            _invalidate(prod,p,"evidence_unavailable")
            return CycleResult("hold")
        if q.get("preview_off") is False or q.get("preview_expired") is False:
            _invalidate(prod,p,"fence_lost")
            return CycleResult("hold")
        if q.get("preview_pending"):
            # Preview is independently fenced OFF, expired AND drained.
            # Any new unresolved work invalidates that evidence; do not
            # leave a possibly over-allocated whole-account permit active.
            _invalidate(prod,p,"evidence_unavailable")
            return CycleResult("hold")
        if p.get("prod_pending"):
            return CycleResult("busy")
        try:
            fields=_candidate(p,q,billing_key,billing_key_fingerprint,public_keys,
                              observe=read_subscriptions_observation,now=int(time.time()))
        except SubscriptionReadNotVerified as exc:
            _invalidate(prod,p,"plan_changed" if exc.reason=="subscription_plan_changed" else "evidence_unavailable")
            return CycleResult("hold")
        except Exception:
            _invalidate(prod,p,"evidence_unavailable")
            return CycleResult("hold")
        try:
            result=_apply(prod,fields)
            if type(result) is int and result==fields["generation"]:
                return CycleResult("renewed",result)
        except Exception:
            pass
        # Lost/ambiguous acknowledgement: one exact readback, NEVER resend.
        try:
            actual=_prod(prod)
            day_start=int(time.time())//86400*86400
            if (type(actual) is dict and type(actual.get("generation")) is int
                    and actual["generation"]==fields["generation"]
                    and actual.get("current_proof_sha256")==fields["proof_sha256"]
                    and actual.get("heads_current") is True and actual.get("activation_exact") is True
                    and actual.get("current_guard_active") is True
                    and type(actual.get("current_effective_expiry")) is int
                    and actual["current_effective_expiry"]==fields["expires_at"]
                    and actual["current_effective_expiry"]>int(time.time())+5
                    and type(actual.get("current_guard_day_start")) is int
                    and actual["current_guard_day_start"]==actual.get("window_start")==day_start
                    and fields["utc_day"]==time.strftime("%Y-%m-%d",time.gmtime(day_start))):
                return CycleResult("confirmed",fields["generation"])
        except Exception:
            pass
        return CycleResult("unconfirmed")
    except Exception:
        if type(p) is dict:
            _invalidate(prod,p,"evidence_unavailable")
        return CycleResult("unavailable")
    finally:
        if locked:
            try:
                prod.execute(_UNLOCK_SQL)
            except Exception:
                # Caller owns a dedicated disposable connection. If unlock
                # ACK is lost, close rather than allow a retained session lease.
                try:prod.close()
                except Exception:pass

# Private CLI for reviewed protected GitHub environment only. No user-supplied
# arguments and no learner API hook. Exact session pooler port is essential
# for the process-scoped advisory lease across transactions.
def _connection(secret,ref,login,group):
    import os,re
    from pathlib import Path
    import psycopg
    from psycopg.conninfo import conninfo_to_dict
    from psycopg.rows import dict_row
    p=conninfo_to_dict(secret)
    if (set(p)-{"host","port","dbname","user","password","sslmode","connect_timeout"}
            or p.get("port")!="5432" or p.get("dbname")!="postgres"
            or p.get("user")!=f"{login}.{ref}" or not p.get("password")
            or not re.fullmatch(r"[a-z0-9-]+\.pooler\.supabase\.com",p.get("host",""))
            or any(k.startswith("PG") for k in os.environ)):
        raise ValueError("standing operator tenant invalid")
    ca=Path(__file__).resolve().parents[2]/"backend/app/data/supabase-root-2021.crt"
    db=psycopg.connect(secret,autocommit=True,row_factory=dict_row,prepare_threshold=None,
        connect_timeout=5,sslmode="verify-full",sslrootcert=str(ca),gssencmode="disable")
    try:
        row=db.execute("""
           SELECT current_user AS login,session_user AS session_login,
                  r.rolcanlogin AND NOT (r.rolinherit OR r.rolsuper OR r.rolbypassrls OR r.rolcreaterole
                   OR r.rolcreatedb OR r.rolreplication) AS safe,
                  (SELECT jsonb_agg(jsonb_build_object('role',g.rolname,'admin',m.admin_option,
                       'inherit',m.inherit_option,'set',m.set_option))
                   FROM pg_catalog.pg_auth_members m JOIN pg_catalog.pg_roles g ON g.oid=m.roleid
                   WHERE m.member=r.oid) AS memberships
           FROM pg_catalog.pg_roles r WHERE r.rolname=current_user
        """).fetchone()
        if (not row or row["login"]!=login or row["session_login"]!=login or row["safe"] is not True
                or row["memberships"]!=[{"role":group,"admin":False,"inherit":False,"set":True}]):
            raise ValueError("standing operator role invalid")
        return db
    except Exception:
        db.close()
        raise ValueError("standing operator role invalid") from None


def _public_pins():
    from pathlib import Path
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from backend.app.services.assistant.release_capsule import PinnedPublicKey,_unique_pairs
    from backend.app.services.assistant.release_scope_v2 import _b64_decode
    p=Path(__file__).resolve().parents[2]/"backend/app/services/assistant/authority_pins.json"
    pins=json.loads(p.read_text(encoding="utf-8"),object_pairs_hook=_unique_pairs)
    keys={}
    for row in pins["release"]:
        if set(row)!={"kid","public_key","purpose","valid_from","valid_until"} or row["kid"] in keys:
            raise ValueError("standing operator pin invalid")
        keys[row["kid"]]=PinnedPublicKey(row["purpose"],Ed25519PublicKey.from_public_bytes(_b64_decode(row["public_key"])),
                                          row["valid_from"],row["valid_until"])
    return keys


def main():
    import os
    # Only exact protected workflow on repository default main. No PR events,
    # no local ad-hoc secret loading, no app routes, no runner debug trace.
    if (os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GITHUB_REPOSITORY")!="yerassyl-clou/SmartCampus"
            or os.environ.get("GITHUB_REF")!="refs/heads/main"
            or os.environ.get("GITHUB_EVENT_NAME") not in ("schedule","workflow_dispatch")
            or os.environ.get("SMARTCAMPUS_STANDING_CF_OPERATOR_MODE")!="protected-github-actions-v2"):
        print('{"state":"disabled"}')
        return 2
    try:
        with _connection(os.environ["STANDING_CF_PROD_DSN"],"xfixvobhhzdvxajjwjlj",
                       "sc_standing_cf_prod_operator_login",_PROD_ROLE) as prod, \
             _connection(os.environ["STANDING_CF_PREVIEW_DSN"],"tuzspnktaesibhpecrzo",
                       "sc_standing_cf_preview_reader_login",_PREVIEW_ROLE) as preview:
            result=run_cycle(prod,preview,billing_key=os.environ["STANDING_CF_BILLING_READ_TOKEN"],
                            billing_key_fingerprint=os.environ["STANDING_CF_BILLING_READ_FINGERPRINT"],
                            public_keys=_public_pins())
    except Exception:
        result=CycleResult("unavailable")
    print(json.dumps({"state":result.state,"generation":result.generation},separators=(",",":")))
    return 0 if result.state in ("renewed","confirmed","busy") else 1


if __name__=="__main__":
    raise SystemExit(main())
