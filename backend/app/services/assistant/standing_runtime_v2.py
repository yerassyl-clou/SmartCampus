"""Explicit CF-only standing runtime. No observer, credentials or writer in app.

The app only reads current owner registration and authoritative same-day
native permit, verifies the two distinct accepted signatures and rechecks
them plus platform/actor/lease on each existing dispatch boundary.
"""
from dataclasses import dataclass, field
import time

from ...data.assistant_release_pg import ReleaseSequencePin, bind_standing_pin
from ...data.workspace_pg import transaction
from .production_binding import (
    StandingProductionAuthorization, ProductionRevocationAuthorization,
    production_assistant, production_revoke_only_assistant,
)
from .standing_scope_metadata_v2 import db_epoch as _epoch, candidate_target as _target
from .release_scope_v2 import (
    StandingRegistration, verify_standing_scope, verify_standing_cf_proof,
)
from .release_resolver import ProductionApprovalResolver, _actor_only
from .vercel_identity import verify_vercel_identity

MODE = "reviewed-ordinary-v2-standing-cf"
# Owner-reviewed exact static admission only. The native immutable row is
# mandatory; this environment marker alone has zero dispatch authority.
STATIC_FREE_GATE = "SMARTCAMPUS_ASSISTANT_CF_OWNER_STATIC_FREE_GATE"
STATIC_FREE_MODE = "reviewed-owner-static-free-v3"


@dataclass(frozen=True)
class _Current:
    grant: object
    scope: dict = field(repr=False)


def _registration(db, deployment_id, purpose, keys, expected=None):
    row = db.execute("""
        SELECT smartcampus_private.read_standing_cf_v2(%s,%s) AS scope,
               a.sequence,a.disabled,a.capsule
        FROM smartcampus_private.assistant_read_release_approval(%s,%s) a
        """, (deployment_id,purpose,deployment_id,purpose)).fetchone()
    if (not row or row["disabled"] is not False or type(row["scope"]) is not dict
            or type(row["capsule"]) is not str):
        return None
    s = row["scope"]
    if s["format"] != "standing-v2" or s["deployment_id"] != deployment_id:
        return None
    ident = expected if expected is not None else _target(row["capsule"],deployment_id)
    if ((s["source_sha"],s["prod_ref"],s["preview_ref"])
            != (ident.git_sha,ident.production_supabase_ref,ident.preview_supabase_ref)
            or row["sequence"] != s[purpose+"_sequence"]):
        return None
    latest = StandingRegistration(purpose,row["sequence"],_epoch(s["accepted_at"]),
        s[purpose+"_kid"],s[purpose+"_capsule_sha256"],s[purpose+"_key_state"],True,s["format"])
    grant = verify_standing_scope(row["capsule"],purpose=purpose,expected=ident,latest=latest,
                                  public_keys=keys,now=int(time.time()))
    if purpose=="issue" and grant.attestation_sha256!=s["static_proof_sha256"]:
        return None
    return _Current(grant,s)


@dataclass(frozen=True)
class _Issue:
    issue: _Current
    revoke: _Current
    route: object
    pin: ReleaseSequencePin
    raw: str = field(repr=False)
    admission_mode: str = "observed_v2"


class StandingProductionResolver(ProductionApprovalResolver):
    def __init__(self,*args,identity_alive,**kwargs):
        super().__init__(*args,**kwargs)
        self._identity_alive=identity_alive

    def _verified_host(self):
        if (self._env.get("SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE")!=MODE
                or not self._identity_alive()):
            return None
        return super()._verified_host()

    def _revocation(self,actor):
        if not _actor_only(actor) or self._verified_host() is None:
            return None
        try:
            with transaction(actor,consent=False,repeatable=False) as db:
                db.execute("SELECT set_config('statement_timeout','1500ms',true)")
                return _registration(db,self._expected.vercel_deployment_id,"revoke",
                                     self._keyring,self._expected)
        except Exception:
            return None

    def _revoke(self,actor,current=None):
        # Never use an issue/daily value to authorize independent withdrawal.
        if self._revocation(actor) is None:
            return None
        fields=self._verified_host()
        if fields is not None:
            return production_revoke_only_assistant(self._env,
                authorization=ProductionRevocationAuthorization(**fields))
        return None

    def _current_standing(self,actor):
        if not _actor_only(actor) or self._verified_host() is None:
            return None
        try:
            with transaction(actor,consent=True,repeatable=False) as db:
                db.execute("SELECT set_config('statement_timeout','1500ms',true)")
                dpl=self._expected.vercel_deployment_id
                revoke=_registration(db,dpl,"revoke",self._keyring,self._expected)
                issue=_registration(db,dpl,"issue",self._keyring,self._expected)
                if issue is None or revoke is None or issue.scope!=revoke.scope:
                    return None
                s=issue.scope
                proof=db.execute("SELECT smartcampus_private.assistant_read_attestation(%s) AS proof",(dpl,)).fetchone()
                raw=proof["proof"] if proof else None
                route=verify_standing_cf_proof(raw,issue.grant,expected_account=s["account_id"],
                    expected_credential_fingerprint=s["credential_fingerprint"],
                    expected_token_bound_id="cloudflare.utf8.v1")
                if route.writer_fence_id!=s["writer_fence_id"]:
                    return None
                day=db.execute("SELECT smartcampus_private.read_standing_cf_day_v2(%s,%s,%s) AS day",
                    (dpl,issue.grant.sequence,revoke.grant.sequence)).fetchone()
                day=day["day"] if day else None
                if (type(day) is not dict or day["invalidated"] is not False
                    or day["account_id"]!=route.account_id or type(day["generation"]) is not int
                    or (day["deployment_id"],day["issue_sequence"],day["revoke_sequence"])
                    != (dpl,issue.grant.sequence,revoke.grant.sequence)):
                    return None
                admission_mode=day.get("admission_mode","observed_v2")
                if (admission_mode not in ("observed_v2","owner_static_free_v3")
                        or (admission_mode=="owner_static_free_v3" and
                            self._env.get(STATIC_FREE_GATE)!=STATIC_FREE_MODE)):
                    return None
                expiry=_epoch(day["expires_at"])
                if expiry<=time.time()+5 or expiry>_epoch(s["exclusive_until"]):
                    return None
                pin=ReleaseSequencePin(dpl,issue.grant.sequence,revoke.grant.sequence,expiry,
                                       day["generation"],self._expected.git_sha,
                                       self._expected.production_supabase_ref)
                # This authoritative SQL read revalidates exact current
                # mode, function preimages, day, key state, activation/head,
                # resource caps, and actor. JSON alone cannot authorize.
                bind_standing_pin(db,pin)
                return _Issue(issue,revoke,route,pin,raw,admission_mode)
        except Exception:
            return None

    def _issue(self,actor):
        current=self._current_standing(actor)
        if current is None:
            return None
        fields=self._verified_host()
        if fields is None or self._revoke(actor) is None:
            return None
        def alive():
            # No cache, no legacy or other provider fallback. If renewal or
            # revocation races a marked operation, existing uncertain/local
            # paths retain the hold; never dispatch again.
            return self._current_standing(actor)==current
        return production_assistant(self._env,
            authorization=StandingProductionAuthorization(**fields,attestation_sha256=current.route.proof_sha256),
            token_bounds=self._token_bounds,approved_attestation=current.raw,approval_alive=alive,
            release_pin=current.pin,standing_route=current.route)

    def axforge_public_revocation(self,actor):
        """Ax-only independent static withdrawal; never require a daily issue."""
        from .axforge_standing_base import AxStandingRevoke
        current=self._revocation(actor)
        if current is None:
            return None
        try:
            return AxStandingRevoke(self._expected.vercel_deployment_id,self._expected.git_sha,
                self._expected.production_supabase_ref,current.grant.sequence,
                current.scope["revoke_capsule_sha256"])
        except (KeyError,TypeError,ValueError):
            return None

    def axforge_public_base(self,actor,revocation):
        """Current static base-release fence only, NOT permission for AxForge."""
        from .axforge_standing_base import AxStandingBase, AxStandingRevoke
        if type(revocation) is not AxStandingRevoke or not _actor_only(actor) or self._verified_host() is None:
            return None
        try:
            from psycopg.types.json import Jsonb
            with transaction(actor,consent=True,repeatable=False) as db:
                db.execute("SELECT set_config('statement_timeout','1500ms',true)")
                dpl=self._expected.vercel_deployment_id
                revoke=_registration(db,dpl,"revoke",self._keyring,self._expected)
                issue=_registration(db,dpl,"issue",self._keyring,self._expected)
                if issue is None or revoke is None or issue.scope!=revoke.scope:
                    return None
                if ((dpl,self._expected.git_sha,self._expected.production_supabase_ref,
                     revoke.grant.sequence,revoke.scope["revoke_capsule_sha256"])
                    != (revocation.deployment_id,revocation.sha,revocation.ref,
                        revocation.revoke_sequence,revocation.revoke_capsule_sha)):
                    return None
                base=AxStandingBase(revocation,issue.grant.sequence,issue.scope["issue_capsule_sha256"])
                row=db.execute("SELECT smartcampus_private.axp_static_pair_current(%s) AS admitted",
                               (Jsonb(base.guard()),)).fetchone()
                return base if row and row["admitted"] is True else None
        except Exception:
            return None

    def _current(self,actor,purpose):
        # Legacy verifier is deliberately unavailable from this mode.
        return None

    def personal_marker_pin(self,actor):
        return None

    def ordinary_recipient_pin(self,actor,writer_account,writer_key):
        return None


def resolve_standing_production(env,actor,*,deployment_id,platform_keys,release_keys,token_bounds,platform_tokens):
    if not _actor_only(actor) or env.get("SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE")!=MODE:
        return None
    try:
        with transaction(actor,consent=False,repeatable=False) as db:
            db.execute("SELECT set_config('statement_timeout','1500ms',true)")
            current=_registration(db,deployment_id,"revoke",release_keys)
            if current is None:
                return None
        expected=current.grant.deployment
        tokens=platform_tokens()
        if type(tokens) is not tuple or len(tokens)!=1:
            return None
        token,=tokens
        def identity_alive():
            return verify_vercel_identity(token,expected=expected,public_keys=platform_keys) is expected
        resolver=StandingProductionResolver(env,verified_deployment=expected,public_keys=release_keys,
            token_bounds=token_bounds,identity_alive=identity_alive)
        return resolver if resolver._verified_host() is not None else None
    except Exception:
        return None
