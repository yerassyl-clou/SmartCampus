"""Independently scoped one-fixture native PDF authorization, protected Preview only."""
from dataclasses import dataclass, field
import re
import time
from uuid import UUID

from ...data.workspace_pg import transaction
from .phase2_axforge_authority import KID, load_public_review_pins
from .phase2_axforge_preview import BRANCH, TENANT, ScopedReviewKey, Target, _DEP, _HOST, _SHA
from .production_bootstrap import _PINS, _TOKENS, _public_keys
from .release_capsule import _json_segment
from .vercel_identity import VerifiedPreviewIdentity, verify_vercel_preview_identity

GATE="SMARTCAMPUS_PHASE2_PREVIEW_NATIVE_PDF_GATE"
SCOPE="phase2-preview-native-pdf-upload-v1"
ISSUER="smartcampus-phase2-preview-native-pdf-authority"
AUDIENCE="urn:smartcampus:phase2:preview:native-pdf:upload"
TYP="smartcampus-preview-native-pdf+jwt"
ORIGINAL="44ec2ec6f690d35cfbadec9f094ffaba645e8adce89db207c281ca27e36edb74"
TEXT="015bdc913fec883fc1bee94c420c2a6a3c944863a319525958f401bbe0ddb464"
SOURCE_BYTES=2339
_FIELDS={"iss","aud","sub","iat","nbf","exp","scope","vercel_team","vercel_project","deployment",
         "git_sha","branch","hostname","tenant","course","document","original_sha","protected_evidence_sha"}
_DIGEST=re.compile(r"[0-9a-f]{64}\Z",re.ASCII)


def _uuid(value):
    try:
        return UUID(value) if type(value) is str and UUID(value).int and str(UUID(value))==value else None
    except ValueError:
        return None


def target_from_env(env):
    if (env.get(GATE)!=SCOPE or env.get("VERCEL")!="1"
        or env.get("VERCEL_ENV")!="preview" or env.get("VERCEL_TARGET_ENV")!="preview"
        or env.get("VERCEL_GIT_COMMIT_REF")!=BRANCH or env.get("SMARTCAMPUS_PREVIEW_SUPABASE_REF")!=TENANT
        or env.get("SMARTCAMPUS_PRODUCTION_SUPABASE_REF") or env.get("SMARTCAMPUS_PRODUCTION_WORKSPACE")
        or env.get("SMARTCAMPUS_SUPABASE_URL")!=f"https://{TENANT}.supabase.co"
        or env.get("SMARTCAMPUS_WORKSPACE_SERVICE")!="1" or env.get("SMARTCAMPUS_WORKSPACE_AUTH")!="1"
        or env.get("SMARTCAMPUS_RELEASE_MODE")!="workspace"):
        return None
    values=(env.get("VERCEL_DEPLOYMENT_ID"),env.get("VERCEL_GIT_COMMIT_SHA"),env.get("VERCEL_URL"))
    return Target(*values) if all(type(v) is str and p.fullmatch(v) for v,p in zip(values,(_DEP,_SHA,_HOST))) else None


def _review_identity(capsule, target, actor, course, document, keys, now):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from jwt import PyJWTError, decode
    from jwt.utils import base64url_decode, base64url_encode

    if type(capsule) is not str or not 64<=len(capsule)<=6000 or not capsule.isascii():
        return None
    try:
        h,p,_=capsule.split(".")
        head=_json_segment(h,base64url_decode,base64url_encode)
        raw=_json_segment(p,base64url_decode,base64url_encode)
        if (type(head) is not dict or set(head)!={"typ","alg","kid"} or head["typ"]!=TYP
            or head["alg"]!="EdDSA" or type(head["kid"]) is not str or not KID.fullmatch(head["kid"])
            or type(raw) is not dict or set(raw)!=_FIELDS):
            return None
        pinned=keys.get(head["kid"])
        if (type(pinned) is not ScopedReviewKey or not isinstance(pinned.public_key,Ed25519PublicKey)
            or any(type(raw[k]) is not int for k in ("iat","nbf","exp"))
            or not 0<pinned.valid_from<=raw["iat"]<=raw["nbf"]<=now<now+5<raw["exp"]
                   <=min(raw["iat"]+900,pinned.valid_until)
            or (raw["scope"],raw["deployment"],raw["git_sha"],raw["branch"],raw["hostname"],raw["tenant"],
                raw["course"],raw["document"],raw["original_sha"]) !=
               (SCOPE,target.vercel_deployment_id,target.git_sha,BRANCH,target.backend_hostname,TENANT,
                str(course),str(document),ORIGINAL)
            or type(raw["protected_evidence_sha"]) is not str or not _DIGEST.fullmatch(raw["protected_evidence_sha"])
            or raw["protected_evidence_sha"]=="0"*64):
            return None
        claims=decode(capsule,pinned.public_key,algorithms=["EdDSA"],issuer=ISSUER,audience=AUDIENCE,
            subject=actor,options={"require":sorted(_FIELDS),"strict_aud":True})
        if claims!=raw:
            return None
        return VerifiedPreviewIdentity(raw["vercel_team"],raw["vercel_project"],target.vercel_deployment_id)
    except (PyJWTError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
        return None


@dataclass(frozen=True,slots=True)
class Phase2NativeSourceProofRuntime:
    """Boot is inert until an exact, fresh signed record for this actor/lease."""
    target: Target
    platform_pins: object = field(repr=False)
    review_pins: object = field(repr=False)

    def allows(self, *, env, actor, course, document, original_sha256, mime, db=None):
        # OIDC cannot attest branch/SHA/tenant/protection; the independently
        # signed document authorizes those exact facts and records protection proof.
        tokens=_TOKENS.get()
        if (original_sha256!=ORIGINAL or mime!="application/pdf" or not _uuid(actor)
            or type(course) is not UUID or not course.int or type(document) is not UUID or not document.int
            or target_from_env(env)!=self.target or len(tokens)!=1):
            return False

        def allowed(conn):
            row=conn.execute(
                "SELECT smartcampus_private.phase2_native_pdf_upload_capsule(%s,%s,%s,%s,%s) AS capsule",
                (self.target.vercel_deployment_id,self.target.git_sha,TENANT,course,document)).fetchone()
            if not row:
                return False
            identity=_review_identity(row["capsule"],self.target,actor,course,document,self.review_pins,time.time())
            return (identity is not None and verify_vercel_preview_identity(
                tokens[0],expected=identity,public_keys=self.platform_pins) is identity and target_from_env(env)==self.target)
        try:
            if db is not None:
                return allowed(db)
            with transaction(actor,consent=True) as conn:
                return allowed(conn)
        except Exception:
            return False


def bind_phase2_native_proof(api, env):
    target=target_from_env(env)
    if target is None or getattr(api.state,"preview_source_proof_runtime",None) is not None:
        return False
    try:
        platform,others=_public_keys(_PINS)
        review=load_public_review_pins(other_release_pins=others)
        if not platform or not review:
            return False
        api.state.preview_source_proof_runtime=Phase2NativeSourceProofRuntime(target,platform,review)
        return True
    except (ImportError,ValueError,TypeError,OSError,AttributeError,KeyError):
        return False
