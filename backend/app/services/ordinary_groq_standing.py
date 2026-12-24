"""Groq-only static host capability. No Cloudflare day, route or budget."""
from dataclasses import dataclass, field
from time import time
import re

from .assistant.release_capsule import _expected_identity, _sequence, _match, _SAFE_ID

MODE="reviewed-ordinary-v2-standing-cf"
GATE="SMARTCAMPUS_GROQ_STANDING_PUBLIC_HELP_GATE"
VERSION="reviewed-static-groq-public-help-v1"
_HEX=re.compile(r"[a-f0-9]{64}\Z",re.ASCII)

def _pin(x):
    return type(x) is str and _HEX.fullmatch(x) is not None and x!="0"*64

@dataclass(frozen=True,slots=True)
class GroqStandingBase:
    deployment_id:str
    source_sha:str
    db_ref:str
    issue_sequence:int
    revoke_sequence:int
    issue_capsule_sha:str=field(repr=False)
    revoke_capsule_sha:str=field(repr=False)
    static_proof_sha:str=field(repr=False)
    issue_kid:str
    revoke_kid:str

    def native(self):
        return {"mode":"groq-standing-v2","deployment":self.deployment_id,"sha":self.source_sha,"db":self.db_ref,
                "issue":self.issue_sequence,"revoke":self.revoke_sequence,
                "issue_capsule":self.issue_capsule_sha,"revoke_capsule":self.revoke_capsule_sha,
                "static_proof":self.static_proof_sha,"issue_kid":self.issue_kid,"revoke_kid":self.revoke_kid}

    def valid(self,expected):
        return (_expected_identity(expected) and (self.deployment_id,self.source_sha,self.db_ref)==
                (expected.vercel_deployment_id,expected.git_sha,expected.production_supabase_ref)
                and self.db_ref=="xfixvobhhzdvxajjwjlj" and _sequence(self.issue_sequence) and _sequence(self.revoke_sequence)
                and all(_pin(v) for v in (self.issue_capsule_sha,self.revoke_capsule_sha,self.static_proof_sha))
                and _match(_SAFE_ID,self.issue_kid) and _match(_SAFE_ID,self.revoke_kid) and self.issue_kid!=self.revoke_kid)

@dataclass(frozen=True,slots=True)
class GroqStandingPin:
    base:GroqStandingBase
    recipient_sequence:int
    recipient_capsule_sha:str=field(repr=False)
    recipient_manifest_sha:str=field(repr=False)
    expires_at:int
    identity_alive:object=field(default=None,repr=False,compare=False)

    def identity_current(self):
        try:
            return callable(self.identity_alive) and self.identity_alive() is True
        except Exception:
            return False

    @property
    def deployment_id(self):return self.base.deployment_id
    @property
    def issue_sequence(self):return self.base.issue_sequence
    @property
    def revoke_sequence(self):return self.base.revoke_sequence

    def matches(self,writer):
        return (writer is not None and type(self.base) is GroqStandingBase
                and (writer.deployment_id,writer.git_sha,writer.production_ref)
                ==(self.base.deployment_id,self.base.source_sha,self.base.db_ref)
                and _sequence(self.recipient_sequence) and _pin(self.recipient_capsule_sha)
                and _pin(self.recipient_manifest_sha) and type(self.expires_at) is int
                and time()<self.expires_at)

    def accepts(self,grant):
        return (grant is not None and grant.standing_base==self.base
                and (grant.sequence,grant.capsule_sha256,grant.manifest_sha256,grant.expires_at)
                ==(self.recipient_sequence,self.recipient_capsule_sha,self.recipient_manifest_sha,self.expires_at))

    def native(self):
        return {"base":self.base.native(),"sequence":self.recipient_sequence,
                "capsule":self.recipient_capsule_sha,"manifest":self.recipient_manifest_sha,
                "expiry":self.expires_at}

def resolve_groq_standing_authority(resolver,actor,writer_account,writer_key):
    """Fresh separately signed Groq recipient and current exact static mount.

    The canonical V2 registration verifies both host signatures. This path
    never calls CF _current_standing, day receipts, generic personal marker,
    or any inference. A missing/invalid grant cannot select legacy.
    """
    try:
        from .assistant.standing_runtime_v2 import StandingProductionResolver,_registration
        from .assistant.release_scope_v2 import StandingGrant
        from .assistant.release_resolver import _actor_only
        from ..data.workspace_pg import transaction
        from psycopg.types.json import Jsonb
        from .ordinary_groq_authority import verify_recipient_row
        if (type(resolver) is not StandingProductionResolver or not _actor_only(actor)
                or resolver._env.get(GATE)!=VERSION or not resolver._verified_host()):
            return None
        expected=resolver._expected
        if not _expected_identity(expected):return None
        dpl=expected.vercel_deployment_id
        with transaction(actor,consent=True,repeatable=False) as db:
            db.execute("SET LOCAL statement_timeout='1500ms'")
            issue=_registration(db,dpl,"issue",resolver._keyring,expected)
            revoke=_registration(db,dpl,"revoke",resolver._keyring,expected)
            if (issue is None or revoke is None or issue.scope!=revoke.scope
                    or type(issue.grant) is not StandingGrant or type(revoke.grant) is not StandingGrant
                    or (issue.grant.purpose,revoke.grant.purpose)!=("issue","revoke")
                    or issue.grant.deployment!=expected or revoke.grant.deployment!=expected
                    or revoke.grant.attestation_sha256 is not None):
                return None
            s=issue.scope
            base=GroqStandingBase(dpl,expected.git_sha,expected.production_supabase_ref,
                 issue.grant.sequence,revoke.grant.sequence,issue.grant.capsule_sha256,revoke.grant.capsule_sha256,
                 issue.grant.attestation_sha256,issue.grant.kid,revoke.grant.kid)
            if (not base.valid(expected) or s.get("format")!="standing-v2"
                    or s.get("issue_capsule_sha256")!=base.issue_capsule_sha
                    or s.get("revoke_capsule_sha256")!=base.revoke_capsule_sha
                    or s.get("static_proof_sha256")!=base.static_proof_sha):
                return None
            row=db.execute("SELECT * FROM smartcampus_private.ordinary_groq_read_authorization(%s)",(dpl,)).fetchone()
            grant=verify_recipient_row(row,expected=expected,public_keys=resolver._keyring,
                writer_account=writer_account,writer_key=writer_key,standing=base)
            pin=GroqStandingPin(base,grant.sequence,grant.capsule_sha256,grant.manifest_sha256,grant.expires_at,
                                lambda:bool(resolver._verified_host()))
            check=db.execute("SELECT smartcampus_private.ordinary_groq_standing_base(%s) AS value",
                             (Jsonb(pin.native()),)).fetchone()
            if check!={"value":True} or not pin.identity_current():return None
        return pin,grant
    except Exception:
        return None
