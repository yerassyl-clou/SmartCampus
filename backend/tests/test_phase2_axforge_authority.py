"""AxForge Preview keys are separate from the common/Groq Ed25519 key PINS."""
from base64 import urlsafe_b64encode
from pathlib import Path
from types import SimpleNamespace
import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.auth_v2 import require_actor
from backend.app.routes.v2 import phase2_axforge as ax_web
from backend.app.services.assistant import phase2_axforge_authority as auth, production_bootstrap as platform
from backend.app.services.assistant.release_capsule import PinnedPublicKey
from backend.tests.test_phase2_axforge_preview import ACTOR,fixtures


def fixture():
    now=int(time.time())
    private=Ed25519PrivateKey.generate()  # ephemeral local test, never written
    key=private.public_key()
    material=urlsafe_b64encode(key.public_bytes_raw()).rstrip(b"=").decode()
    row=dict(kid="phase2-axforge-preview-qa",purpose=auth.PURPOSE,public_key=material,valid_from=now-30,valid_until=now+300)
    def doc(*rows):
        return json.dumps({"schema":auth.SCHEMA,"keys":list(rows)})
    return key,row,doc


def test_empty_schema_and_reviewed_bundle_are_separate_from_production_registry():
    public,row,doc=fixture()
    assert auth.decode_public_review_pins(doc(),other_release_pins={})=={}
    p=auth.decode_public_review_pins(doc(row),other_release_pins={})
    assert p[row["kid"]].public_key.public_bytes_raw()==public.public_bytes_raw()
    other=platform._public_keys(platform._PINS)[1]
    bundled=auth.load_public_review_pins(other_release_pins=other)
    assert bundled.keys().isdisjoint(other.keys())
    assert all(kid.startswith("phase2-axforge-preview-") for kid in bundled)
    assert {pin.public_key.public_bytes_raw() for pin in bundled.values()}.isdisjoint(
        pin.public_key.public_bytes_raw() for pin in other.values()
    )


@pytest.mark.parametrize("purpose",["issue","revoke","groq-ordinary","groq-preview"])
def test_ax_rejects_reused_raw_public_keys_across_all_other_authority_purposes(purpose):
    key,row,doc=fixture()
    with pytest.raises(ValueError,match="unverified_ax_preview_review_pins"):
        auth.decode_public_review_pins(doc(row),other_release_pins={
            "sibling":PinnedPublicKey(purpose,key,row["valid_from"],row["valid_until"])
        })

@pytest.mark.parametrize("edits",[
    lambda x:{"kid":"ordinary-issue-qa"}, lambda x:{"purpose":"groq-ordinary"},
    lambda x:{"public_key":x["public_key"]+"="}, lambda x:{"public_key":"A"*43},
    lambda x:{"private_key":"fixture"},lambda x:{"valid_from":True},
    lambda x:{"valid_until":x["valid_from"]+31*86400+1},
])
def test_ax_public_registry_is_strict_and_not_a_generic_authority_grant(edits):
    _,row,doc=fixture()
    with pytest.raises(ValueError): auth.decode_public_review_pins(doc(row|edits(row)),other_release_pins={})

def test_duplicate_id_material_and_noncanonical_object_rejected():
    _,row,doc=fixture()
    for payload in (doc(row,row),doc(row,row|{"kid":"phase2-axforge-preview-other"}),
                    '{"schema":"phase2-preview-axforge-review-pins-v1","keys":[],"keys":[]}'):
        with pytest.raises(ValueError): auth.decode_public_review_pins(payload,other_release_pins={})


def test_actual_binder_mounts_only_exact_preview_and_verified_real_oidc(monkeypatch):
    env,target,pins,_,d=fixtures()
    pem=generate_private_key(public_exponent=65537,key_size=2048)
    monkeypatch.setattr(platform,"_public_keys",lambda _:({"fixture":pem.public_key()},{}))
    monkeypatch.setattr(auth,"load_public_review_pins",lambda **_:pins)
    async def readiness(env,actor,*,request,keys,platform_ok,store):
        permit=SimpleNamespace(vercel_team_id=d["team"],vercel_project_id=d["project"],
                               vercel_deployment_id=target.vercel_deployment_id)
        return actor==ACTOR and platform_ok(request,permit) is True
    monkeypatch.setattr(ax_web,"preview_readiness",readiness)
    app=FastAPI()
    app.dependency_overrides[require_actor]=lambda:ACTOR
    assert not ax_web.bind_phase2_axforge(FastAPI(),env|{"VERCEL_ENV":"production"})
    assert ax_web.bind_phase2_axforge(app,env)
    app.add_middleware(platform.FunctionIdentityBoundary)
    client=TestClient(app)
    now=int(time.time())
    def token(kind):
        return jwt.encode(dict(iss="https://oidc.vercel.com/yerassyl-clous-projects",
           aud="https://vercel.com/yerassyl-clous-projects",sub=f"owner:yerassyl-clous-projects:project:smartcampus-backend:environment:{kind}",
           iat=now-10,nbf=now-8,exp=now+90,owner="yerassyl-clous-projects",owner_id=d["team"],
           project="smartcampus-backend",project_id=d["project"],deployment_id=d["deployment"],environment=kind),
           pem,algorithm="RS256",headers={"typ":"JWT","kid":"fixture"})
    path="/_ops/phase2/axforge-canary"
    assert client.get(path).status_code==404
    assert client.get(path,headers={"x-vercel-oidc-token":token("production")}).status_code==404
    assert client.get(path,headers=[("x-vercel-oidc-token",token("preview")),("x-vercel-oidc-token",token("preview"))]).status_code==404
    assert client.get(path,headers={"x-vercel-oidc-token":token("preview")}).json()["data"]=={"status":"reviewed"}
