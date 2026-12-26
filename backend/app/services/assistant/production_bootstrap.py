"""Request-scoped production binding with independent platform and release signatures."""
from contextvars import ContextVar
from functools import lru_cache
import json
from pathlib import Path
import re

from .production_binding import TokenBound
from .production_runtime import ProductionRuntimeAdapter
from .providers import cloudflare
from .release_capsule import (
    DeploymentIdentity, PinnedPublicKey, _json_segment, _unique_pairs, verify_release_capsule,
)
from .release_resolver import _actor_only, read_latest_release_approval


_PINS = Path(__file__).with_name("authority_pins.json")
_TOKENS = ContextVar("assistant_function_identity", default=())
_HEADER = b"x-vercel-oidc-token"


class FunctionIdentityBoundary:
    """Consume the official Vercel Function header at the ASGI boundary.

    Header presence confers no access. Keep exactly one candidate in request
    context for the pinned signature check. Reject duplicate or joined fields.
    https://vercel.com/docs/oidc/reference
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        ordinary, candidates = [], []
        for name, value in scope.get("headers", ()):
            if name.lower() == _HEADER:
                candidates.append(value)
            else:
                ordinary.append((name, value))
        tokens = ()
        if (len(candidates) == 1 and len(candidates[0]) <= 16384
                and re.fullmatch(rb"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", candidates[0])):
            tokens = (candidates[0].decode("ascii"),)
        reset = _TOKENS.set(tokens)
        try:
            return await self.app({**scope, "headers": ordinary}, receive, send)
        finally:
            _TOKENS.reset(reset)


@lru_cache(maxsize=1)
def _public_keys(path):
    """Only immutable, bundled public material is cached across requests."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from jwt.algorithms import RSAAlgorithm
    from jwt.utils import base64url_decode, base64url_encode

    pins = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_pairs)
    if (set(pins) != {"release", "platform"} or set(pins["platform"]) != {"keys"}
            or not isinstance(pins["release"], list) or not isinstance(pins["platform"]["keys"], list)):
        raise ValueError("invalid authority pins")
    release, platform, raw_release_purposes = {}, {}, {}
    for row in pins["release"]:
        if set(row) != {"kid", "public_key", "purpose", "valid_from", "valid_until"} or row["kid"] in release:
            raise ValueError("invalid release pins")
        raw = base64url_decode(row["public_key"].encode("ascii"))
        if base64url_encode(raw).decode("ascii") != row["public_key"]:
            raise ValueError("invalid public key encoding")
        prior = raw_release_purposes.setdefault(raw, row["purpose"])
        if prior != row["purpose"]:
            # Alias kids cannot silently collapse issue/revoke and provider consent.
            raise ValueError("release signing key reused across purposes")
        release[row["kid"]] = PinnedPublicKey(
            row["purpose"], Ed25519PublicKey.from_public_bytes(raw), row["valid_from"], row["valid_until"],
        )
    for row in pins["platform"]["keys"]:
        if (row["kid"] in platform or row["kty"] != "RSA" or row.get("alg", "RS256") != "RS256"
                or row.get("use", "sig") != "sig" or row.get("key_ops", ["verify"]) != ["verify"]
                or {"d", "p", "q", "dp", "dq", "qi", "oth"}.intersection(row)):
            raise ValueError("invalid platform pins")
        platform[row["kid"]] = RSAAlgorithm.from_jwk(row)
    return platform, release


def _deployment(row, deployment_id, release_keys):
    """Decode only a candidate. No use until both authorities and the host agree."""
    from jwt.utils import base64url_decode, base64url_encode

    if (not row or set(row) != {"disabled", "capsule", "sequence"} or row["disabled"] is not False
            or type(row["capsule"]) is not str or not 0 < len(row["capsule"]) <= 32768):
        return None
    _, body, _ = row["capsule"].split(".")
    target = _json_segment(body, base64url_decode, base64url_encode)["target"]
    vercel, git, workspace = target["vercel"], target["git"], target["workspace"]
    candidate = DeploymentIdentity(
        vercel["team_id"], vercel["project_id"], deployment_id, vercel["backend_hostname"],
        git["repo_id"], git["branch"], git["sha"], workspace["production_supabase_ref"],
        workspace["preview_supabase_ref"], workspace["metrics_workspace_id"], workspace["metrics_release_id"],
    )
    return verify_release_capsule(
        row["capsule"], purpose="revoke", expected=candidate, sequence=row["sequence"], public_keys=release_keys,
    ).deployment


def _attestation(*, actor, deployment_id):
    # Proof availability is not a prerequisite for consent withdrawal.
    from ...data.assistant_release_pg import read_attestation
    return read_attestation(actor=actor, deployment_id=deployment_id)


def resolve_production(env, actor, *, ordinary_only=False):
    """Boot after authentication. No global service, cached grant or Preview fallback."""
    if (not _actor_only(actor) or not _TOKENS.get() or env.get("VERCEL") != "1"
            or env.get("VERCEL_ENV") != "production" or env.get("VERCEL_TARGET_ENV") != "production"
            or env.get("SMARTCAMPUS_ASSISTANT_PRODUCTION_REVOCATION_GATE") != "host-pinned-revocation-v1"):
        return None
    try:
        deployment_id = env["VERCEL_DEPLOYMENT_ID"]
        if not re.fullmatch(r"dpl_[A-Za-z0-9]{8,64}", deployment_id):
            return None
        platform_keys, release_keys = _public_keys(_PINS)
        if env.get("SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE") == "reviewed-ordinary-v2-standing-cf":
            from .standing_runtime_v2 import resolve_standing_production
            return resolve_standing_production(env, actor, deployment_id=deployment_id,
                platform_keys=platform_keys, release_keys=release_keys, platform_tokens=_TOKENS.get,
                token_bounds={"cloudflare.utf8.v1": TokenBound(
                    "cloudflare",cloudflare.MODEL,"cloudflare",cloudflare.utf8_token_bound)})
        current = read_latest_release_approval(actor=actor, deployment_id=deployment_id, purpose="revoke")
        expected = _deployment(current, deployment_id, release_keys)
        if not expected:
            return None
        adapter = ProductionRuntimeAdapter(
            expected=expected, platform_keys=platform_keys, release_keys=release_keys,
            platform_tokens=_TOKENS.get,
            token_bounds={"cloudflare.utf8.v1": TokenBound(
                "cloudflare", cloudflare.MODEL, "cloudflare", cloudflare.utf8_token_bound,
            )},
        )
        resolver = adapter.resolve(env, read_attestation=_attestation)
        # The resolver compares the signed target with live platform, Git,
        # tenant and metrics pins. Both approvals are read again for issuance.
        if not resolver or not resolver._verified_host():
            return None
        if not ordinary_only and env.get("SMARTCAMPUS_ASSISTANT_PRODUCTION_AXFORGE_GATE") == "signed-synthetic-v1":
            from .production_axforge_lane import select_production_axforge
            return select_production_axforge(env,actor,resolver)
        return resolver
    except Exception:
        # Configuration, dependency and DB errors cannot expose tokens, unlock
        # inference, or take the independent ordinary chat service down.
        return None
