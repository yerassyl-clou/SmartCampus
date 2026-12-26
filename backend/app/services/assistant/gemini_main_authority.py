"""Purpose-separated Gemini Main Free proof and trusted edge session assertion.

The existing issue signing key is the reviewed owner inference authority.
This lane requires an additional distinct signed JWS type/audience/manifest;
an ordinary Cloudflare V1 issue or standing V2 capsule cannot substitute.
No signing, key discovery, network, or provider activation in this module.
"""
from dataclasses import dataclass, field
from datetime import date,datetime,timezone
from hashlib import sha256
from hmac import compare_digest,new as hmac_new
import base64
import json
import re
from uuid import UUID
from zoneinfo import ZoneInfo

from .release_capsule import (CapsuleNotVerified,DeploymentIdentity,VerifiedCapsule,
    _expected_identity,_json_segment,_lookup_key,_match,_SAFE_ID,_uuid,_epoch,_sequence,
    verify_release_capsule)
from ...data.assistant_release_pg import ReleaseSequencePin
from .providers import gemini_interactions as gi

NOTICE="workspace-gemini-free-v1"
DISCLOSURE={
    "en":("Google Gemini Free receives a fixed educational question and only independently reviewed "
       "public, nonpersonal and nonconfidential course excerpts. Google may use free-tier inputs "
       "and outputs for service improvement; human reviewers may read them. Your name, account "
       "identity, uploaded private materials, free-form questions, tasks and chat history are not sent. "
       "Refusing or withdrawing leaves other eligible help available."),
    "ru":"Google Gemini Free получает только фиксированный учебный вопрос и проверенные общедоступные фрагменты курса без персональных и конфиденциальных данных. Google может использовать входные и выходные данные бесплатного тарифа для улучшения продуктов; их могут читать специалисты. Ваше имя, аккаунт, частные загруженные материалы, свободный текст вопросов, задачи и история чата не передаются. Отказ или отзыв не отключает другие доступные способы помощи.",
    "kk":"Google Gemini Free тек бекітілген оқу сұрағын және дербес не құпия деректері жоқ, тексерілген ашық курс үзінділерін алады. Google тегін тарифтің кіріс және шығыс деректерін өнімдерін жақсартуға пайдалана алады; оларды мамандар оқуы мүмкін. Атыңыз, аккаунтыңыз, жеке жүктелген құжаттарыңыз, еркін мәтіндегі сұрақтарыңыз, тапсырмалар мен чат тарихы жіберілмейді. Бас тарту немесе келісімді қайтарып алу басқа қолжетімді көмекті өшірмейді.",
}
def canonical(obj):
    return json.dumps(obj,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False)

NOTICE_SHA=sha256(canonical(DISCLOSURE).encode("ascii")).hexdigest()
PURPOSE="gemini-main"
AUDIENCE="https://smartcampus.live/assistant-authority/gemini-main"
ISSUER="smartcampus-release-authority-v1"
TYPE="smartcampus-gemini-main-free+jwt"
STANDING_TYPE="smartcampus-gemini-main-free-standing+jwt"
STANDING_AUDIENCE="https://smartcampus.live/assistant-authority/gemini-main-standing-v2"
OWNER_STATIC_TYPE="smartcampus-gemini-main-free-owner-static+jwt"
OWNER_STATIC_AUDIENCE="https://smartcampus.live/assistant-authority/gemini-main-owner-static-v1"
OWNER_STATIC_SCHEMA="gemini-main-free-public-excerpts-v4-owner-static"
# One exact owner attestation, not a current billing-status claim. Static grant
# remains bounded by current key validity and exact verified deployment.
OWNER_STATIC_MAX_SECONDS=365*86400
OWNER_STATIC_FIXED={
    "owner_free_no_billing_attested":True,
    "owner_single_writer_attested":True,
    "recurring_admission_witness":False,
}
OWNER_STATIC_EXTRA={"owner_scope_pin","initial_checked_epoch","static_valid_until_epoch"}
STANDING_MODE="reviewed-ordinary-v2-standing-cf"
FIXED={
    "schema":"gemini-main-free-public-excerpts-v2","provider":"gemini","model":gi.MODEL,
    "surface":"interactions","endpoint":gi.URL,"terms":"google-gemini-api-2026-03-23",
    "notice":NOTICE,"notice_sha256":NOTICE_SHA,"client_scope":"adult-professional-main-client",
    "whole_client_adult_professional_verified":True,"free_unbilled_verified":True,
    "single_project_writer_verified":True,"prior_usage_reconciled":True,
    "preview_wire_disabled":True,"no_paid_fallback":True,"public_nonpersonal_only":True,
    "country":"KZ","region_method":"vercel-direct-edge-hmac-v1","rpm":13,"input_tpm":225000,"rpd":450,
    "max_input":64000,"max_output":512,"prior_window_quiet_65s":True,
}
_DIGEST=re.compile(r"[a-f0-9]{64}\Z",re.ASCII)
_DPL=re.compile(r"dpl_[A-Za-z0-9]{8,64}\Z",re.ASCII)
_SHA=re.compile(r"[a-f0-9]{40}\Z",re.ASCII)
_BEARER=re.compile(r"Bearer [A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\Z",re.ASCII)
_B64=re.compile(r"[A-Za-z0-9_-]+\Z",re.ASCII)
_EXTRA={"project_pin","credential_pin","eligibility_evidence_pin","quota_evidence_pin","preview_fence_evidence_pin",
        "region_edge_evidence_pin","region_key_pin","frontend_deployment","frontend_sha","cohort_authority",
        "opening_epoch","opening_day","opening_used_upper","catalog","canonical_issue","canonical_revoke"}
_REQUIRED={"iss","aud","sub","iat","nbf","exp","jti","schema","purpose","sequence","target","review_ref","manifest_sha256"}


def pin(v): return type(v) is str and _DIGEST.fullmatch(v) is not None and v!="0"*64
def projection_pin(facts):
    # No quote text or document/actor ID needed in signed catalogue.
    return sha256(canonical([[f[k] for k in ("ordinal","topic","chunk_index","locator","start","end","hash")]
                             for f in sorted(facts,key=lambda x:x["ordinal"])]).encode("ascii")).hexdigest()


@dataclass(frozen=True,slots=True)
class StandingHostRelease:
    """Verified static Standing V2 host lifecycle, never a CF daily permit.

    Gemini has its own signed provider grant/expiry/quota. This contains
    no CF day/generation, CF account, credential, budget or wire authority.
    Native independently checks current exact mounted static binding,
    global active phase (pause respected), current heads and key states.
    """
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
        return {"mode":"standing-v2","deployment":self.deployment_id,"sha":self.source_sha,"db":self.db_ref,
                "issue":self.issue_sequence,"revoke":self.revoke_sequence,"issue_capsule":self.issue_capsule_sha,
                "revoke_capsule":self.revoke_capsule_sha,"static_proof":self.static_proof_sha,
                "issue_kid":self.issue_kid,"revoke_kid":self.revoke_kid}

    def manifest_fields(self):
        return {"canonical_mode":"standing-v2","standing_issue_capsule_sha":self.issue_capsule_sha,
                "standing_revoke_capsule_sha":self.revoke_capsule_sha,"standing_static_proof_sha":self.static_proof_sha,
                "standing_issue_kid":self.issue_kid,"standing_revoke_kid":self.revoke_kid}

    def valid(self,expected):
        return (_expected_identity(expected) and (self.deployment_id,self.source_sha,self.db_ref)
                ==(expected.vercel_deployment_id,expected.git_sha,expected.production_supabase_ref)
                and self.db_ref=="xfixvobhhzdvxajjwjlj" and _sequence(self.issue_sequence) and _sequence(self.revoke_sequence)
                and all(pin(v) for v in (self.issue_capsule_sha,self.revoke_capsule_sha,self.static_proof_sha))
                and _match(_SAFE_ID,self.issue_kid) and _match(_SAFE_ID,self.revoke_kid) and self.issue_kid!=self.revoke_kid)


def verify_standing_host_release(resolver,actor):
    """Use the canonical runtime's exact static registration verifier only.
    Deliberately never calls _current_standing(), bind_standing_pin(), reads
    a CF day or claims its budget. V2 generic CF-only guard remains intact.
    """
    try:
        from .standing_runtime_v2 import StandingProductionResolver,_registration
        from .release_scope_v2 import StandingGrant
        from ...data.workspace_pg import transaction
        from psycopg.types.json import Jsonb
        if type(resolver) is not StandingProductionResolver or not resolver._verified_host():
            return None
        expected=resolver._expected
        if not _expected_identity(expected):
            return None
        with transaction(actor,consent=True) as db:
            db.execute("SET LOCAL statement_timeout='1500ms'")
            dpl=expected.vercel_deployment_id
            issue=_registration(db,dpl,"issue",resolver._keyring,expected)
            revoke=_registration(db,dpl,"revoke",resolver._keyring,expected)
            if (issue is None or revoke is None or issue.scope!=revoke.scope
                    or type(issue.grant) is not StandingGrant or type(revoke.grant) is not StandingGrant
                    or (issue.grant.purpose,revoke.grant.purpose)!=("issue","revoke")
                    or issue.grant.deployment!=expected or revoke.grant.deployment!=expected
                    or revoke.grant.attestation_sha256 is not None):
                return None
            s=issue.scope
            base=StandingHostRelease(dpl,expected.git_sha,expected.production_supabase_ref,
                 issue.grant.sequence,revoke.grant.sequence,issue.grant.capsule_sha256,revoke.grant.capsule_sha256,
                 issue.grant.attestation_sha256,issue.grant.kid,revoke.grant.kid)
            if (not base.valid(expected) or s.get("format")!="standing-v2"
                    or s.get("issue_capsule_sha256")!=base.issue_capsule_sha
                    or s.get("revoke_capsule_sha256")!=base.revoke_capsule_sha
                    or s.get("static_proof_sha256")!=base.static_proof_sha):
                return None
            row=db.execute("SELECT smartcampus_private.main_gemini_standing_base(%s) AS value",(Jsonb(base.native()),)).fetchone()
            if type(row) is not dict or row!={"value":True}:
                return None
        return base
    except Exception:
        return None


def verify_main_host_release(resolver,actor):
    try:
        # Explicit mode selection; a failed standing proof cannot select V1.
        if resolver._env.get("SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE")==STANDING_MODE:
            return verify_standing_host_release(resolver,actor)
        return verify_v1_host_release(resolver,actor)
    except Exception:
        return None


@dataclass(frozen=True,slots=True)
class Grant:
    sequence:int
    expires_at:int
    manifest_sha:str
    capsule_sha:str
    manifest:dict=field(repr=False)
    standing:StandingHostRelease|None=field(default=None,repr=False)

    def authorizes(self,scope):
        try:
            m=self.manifest
            edition=(scope["source_sha"],scope["text_sha"],scope["rights"],scope["edition"])
            return ((scope["project"],scope["credential"],scope["approval"],scope["cohort_authority"],
                      scope["rpm"],scope["input_tpm"],scope["rpd"],scope["opening_epoch"],scope["opening_day"],scope["opening_used_upper"])
                    ==(m["project_pin"],m["credential_pin"],self.manifest_sha,m["cohort_authority"],
                       m["rpm"],m["input_tpm"],m["rpd"],m["opening_epoch"],m["opening_day"],m["opening_used_upper"])
                    and edition in {tuple(v[k] for k in ("source_sha","text_sha","rights_pin","projection_pin")) for v in m["catalog"]}
                    and projection_pin(scope["facts"])==scope["edition"]
                    and (scope.get("standing")==self.standing.native() if self.standing is not None else "standing" not in scope))
        except (TypeError,ValueError,KeyError,AttributeError):
            return False


def verify_v1_host_release(resolver,actor):
    """Independently re-read and verify *ordinary V1* issue/revoke. V2/standing
    selects the independently scoped Standing verifier instead."""
    try:
        if not resolver._verified_host() or not _expected_identity(resolver._expected):
            return None
        rows=[]
        for purpose in ("issue","revoke"):
            row=resolver._read_approval(actor=actor,deployment_id=resolver._expected.vercel_deployment_id,purpose=purpose)
            if type(row) is not dict or set(row)!={"sequence","disabled","capsule"} or row["disabled"] is not False:
                return None
            verified=verify_release_capsule(row["capsule"],purpose=purpose,expected=resolver._expected,
                                           sequence=row["sequence"],public_keys=resolver._keyring)
            if type(verified) is not VerifiedCapsule:
                return None
            rows.append(verified)
        issue,revoke=rows
        if issue.attestation_sha256 is None or revoke.attestation_sha256 is not None:
            return None
        release=ReleaseSequencePin(resolver._expected.vercel_deployment_id,issue.sequence,revoke.sequence,min(issue.expires_at,revoke.expires_at))
        return release if resolver.personal_marker_pin(actor)==release else None
    except Exception:
        return None


def verify_grant(row,*,expected,release,public_keys,now):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from jwt import decode
    from jwt.utils import base64url_decode,base64url_encode
    try:
        if (type(row) is not dict or set(row)!={"sequence","disabled","capsule","manifest"}
                or row["disabled"] is not False or not _sequence(row["sequence"])
                or not _expected_identity(expected) or type(release) not in (ReleaseSequencePin,StandingHostRelease)
                or release.deployment_id!=expected.vercel_deployment_id or type(now) is not int):
            return None
        standing=type(release) is StandingHostRelease
        if standing and not release.valid(expected):
            return None
        if not standing and getattr(release,"standing_generation",None) is not None:
            return None
        fixed=dict(FIXED)
        if standing:
            fixed["schema"]="gemini-main-free-public-excerpts-v3-standing"
            fixed.update(release.manifest_fields())
        audience=STANDING_AUDIENCE if standing else AUDIENCE
        typ=STANDING_TYPE if standing else TYPE
        raw,token=row["manifest"],row["capsule"]
        if type(raw) is not str or not raw.isascii() or not 0<len(raw)<=16000 or type(token) is not str or not token.isascii() or not 0<len(token)<=32768:
            return None
        from .release_capsule import _unique_pairs
        m=json.loads(raw,object_pairs_hook=_unique_pairs,parse_constant=lambda _:None)
        if type(m) is not dict or canonical(m)!=raw:
            return None
        owner_static=standing and m.get("schema")==OWNER_STATIC_SCHEMA
        if owner_static:
            fixed.update(schema=OWNER_STATIC_SCHEMA,**OWNER_STATIC_FIXED)
            audience,typ=OWNER_STATIC_AUDIENCE,OWNER_STATIC_TYPE
        additional=OWNER_STATIC_EXTRA if owner_static else set()
        if set(m)!=set(fixed)|_EXTRA|additional:
            return None
        if owner_static and (not pin(m["owner_scope_pin"])
            or not _epoch(m["initial_checked_epoch"])
            or not _epoch(m["static_valid_until_epoch"])):
            return None
        if any(type(m[k]) is not type(v) or m[k]!=v for k,v in fixed.items()):
            return None
        if not all(pin(m[k]) for k in ("project_pin","credential_pin","eligibility_evidence_pin","quota_evidence_pin",
                "preview_fence_evidence_pin","region_edge_evidence_pin","region_key_pin","cohort_authority")):
            return None
        if (not _DPL.fullmatch(m["frontend_deployment"]) or not _SHA.fullmatch(m["frontend_sha"])
                or not _epoch(m["opening_epoch"]) or m["opening_epoch"]>now
                or m["opening_day"]!=datetime.fromtimestamp(m["opening_epoch"],ZoneInfo("America/Los_Angeles")).date().isoformat()
                or type(m["opening_used_upper"]) is not int or not 0<=m["opening_used_upper"]<=450
                or type(m["canonical_issue"]) is not int or type(m["canonical_revoke"]) is not int
                or (m["canonical_issue"],m["canonical_revoke"])!=(release.issue_sequence,release.revoke_sequence)
                or type(m["catalog"]) is not list or not 1<=len(m["catalog"])<=8):
            return None
        editions=[]
        for e in m["catalog"]:
            if type(e) is not dict or set(e)!={"source_sha","text_sha","rights_pin","projection_pin"} or not all(pin(v) for v in e.values()):
                return None
            editions.append((e["source_sha"],e["text_sha"]))
        if editions!=sorted(set(editions)):
            return None
        h,b,s=token.split(".")
        if not _B64.fullmatch(s) or len(s)!=86 or len(base64url_decode(s.encode("ascii")))!=64:
            return None
        header,claims=(_json_segment(part,base64url_decode,base64url_encode) for part in (h,b))
        if (type(header) is not dict or set(header)!={"alg","typ","kid"} or
                (header["alg"],header["typ"])!=("EdDSA",typ) or not _match(_SAFE_ID,header["kid"])
                or standing and header["kid"]!=release.issue_kid):
            return None
        # Same independent owner issue signer, DIFFERENT domain/type/purpose.
        # A CF issue JWS is cryptographically unusable for this provider.
        key=_lookup_key(public_keys,header["kid"],"issue",Ed25519PublicKey)
        digest=sha256(raw.encode("ascii")).hexdigest()
        if (type(claims) is not dict or set(claims)!=_REQUIRED or claims["iss"]!=ISSUER or claims["aud"]!=audience
                or claims["sub"]!=expected.subject or type(claims["schema"]) is not int or claims["schema"]!=1
                or claims["purpose"]!=PURPOSE or not _sequence(claims["sequence"]) or claims["sequence"]!=row["sequence"]
                or claims["target"]!=expected.target_claim() or claims["manifest_sha256"]!=digest
                or not _uuid(claims["jti"]) or not _match(_SAFE_ID,claims["review_ref"])):
            return None
        i,n,e=(claims[k] for k in ("iat","nbf","exp"))
        if (not all(_epoch(v) for v in (i,n,e)) or not key.valid_from<=i<=n<=now<e<=key.valid_until
                or e-i>(OWNER_STATIC_MAX_SECONDS if owner_static else 86400)
                or not standing and e>release.expires_at):
            return None
        # Enrollment's actual Free/no-billing and sole-writer proof must be
        # contemporaneous at issuance, but never require a daily refresh of
        # the same unchanged owner-approved scope. The key, host, consent and
        # native provider authority still fail closed on any material change.
        if owner_static and (
                not m["opening_epoch"]<=m["initial_checked_epoch"]<=i
                or i-m["initial_checked_epoch"]>86400
                or m["static_valid_until_epoch"]!=e):
            return None
        verified=decode(token,key.public_key,algorithms=["EdDSA"],issuer=ISSUER,audience=audience,subject=expected.subject,
                        leeway=0,options={"require":sorted(_REQUIRED),"strict_aud":True})
        return Grant(row["sequence"],e,digest,sha256(token.encode("ascii")).hexdigest(),m,release if standing else None) if verified==claims else None
    except Exception:
        return None


def _b64(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")
def _decode(value):
    if type(value) is not str or not _B64.fullmatch(value):
        raise ValueError("region_proof")
    raw=base64.urlsafe_b64decode(value+"="*((-len(value))%4))
    if _b64(raw)!=value:
        raise ValueError("region_proof")
    return raw


@dataclass(frozen=True,slots=True)
class Region:
    session:UUID
    evidence_pin:str=field(repr=False)
    frontend_deployment:str
    frontend_sha:str
    country:str
    checked_at:int
    expires_at:int

    def native(self):
        return {"session":str(self.session),"proof":self.evidence_pin,"frontend":self.frontend_deployment,
                "frontend_sha":self.frontend_sha,"country":self.country,"checked":self.checked_at,"expires":self.expires_at}


def verify_region(request,*,actor,session,thread,parent_key,grant,expected,secret,now):
    """Proof issued by a *direct frontend Vercel Function* after trusted
    edge country review. Binds one bearer digest, parent, backend and exact
    frontend DPL/SHA. The browser's own country/forwarded headers are ignored.
    """
    try:
        if (type(actor) is not str or not _uuid(actor) or type(grant) is not Grant or type(session) is not UUID or not session.int or type(thread) is not UUID
                or type(parent_key) is not UUID or not parent_key.int or type(now) is not int
                or not _expected_identity(expected) or not pin(secret)
                or sha256(bytes.fromhex(secret)).hexdigest()!=grant.manifest["region_key_pin"]):
            return None
        headers=request.scope["headers"]
        auth=[v.decode("ascii") for k,v in headers if k.lower()==b"authorization"]
        proof=[v.decode("ascii") for k,v in headers if k.lower()==b"x-smartcampus-gemini-region"]
        if len(auth)!=1 or not _BEARER.fullmatch(auth[0]) or len(auth[0])>8192 or len(proof)!=1 or not 0<len(proof[0])<=2500:
            return None
        body,sig=proof[0].split(".")
        mac=_decode(sig)
        if len(mac)!=32 or not compare_digest(mac,hmac_new(bytes.fromhex(secret),body.encode("ascii"),sha256).digest()):
            return None
        from .release_capsule import _unique_pairs
        c=json.loads(_decode(body).decode("ascii"),object_pairs_hook=_unique_pairs,parse_constant=lambda _:None)
        fields={"version","country","frontend","frontend_sha","backend","thread","parent","bearer_sha","iat","exp","nonce"}
        if type(c) is not dict or set(c)!=fields or _b64(canonical(c).encode("ascii"))!=body:
            return None
        if (type(c["version"]) is not int or c["version"]!=1 or c["country"]!="KZ"
                or c["frontend"]!=grant.manifest["frontend_deployment"] or c["frontend_sha"]!=grant.manifest["frontend_sha"]
                or c["backend"]!=expected.backend_hostname or c["thread"]!=str(thread) or c["parent"]!=str(parent_key)
                or c["bearer_sha"]!=sha256(auth[0].encode("ascii")).hexdigest() or not _uuid(c["nonce"])
                or not all(_epoch(c[k]) for k in ("iat","exp")) or not c["iat"]<=now<c["exp"]<=c["iat"]+120):
            return None
        # No raw bearer, geo-IP, or signed token persisted. Verified Supabase
        # session is asserted independently by the normal auth dependency.
        return Region(session,sha256(proof[0].encode("ascii")).hexdigest(),c["frontend"],c["frontend_sha"],
                      c["country"],c["iat"],c["exp"])
    except Exception:
        return None
