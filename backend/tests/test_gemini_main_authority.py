"""Local EdDSA/HMAC tests; no configured secrets or provider requests."""
from copy import deepcopy
from datetime import datetime,timezone
from hashlib import sha256
from hmac import new as hmac_new
from types import SimpleNamespace
from uuid import uuid4
import base64
import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from app.services.assistant import gemini_main_authority as ga
from app.services.assistant.release_capsule import DeploymentIdentity,PinnedPublicKey,ISSUER,AUDIENCES,HEADER_TYPES
from app.data.assistant_release_pg import ReleaseSequencePin

def fixture():
    now=int(time.time()); key,rev=Ed25519PrivateKey.generate(),Ed25519PrivateKey.generate()
    expected=DeploymentIdentity("team_fixture123","prj_fixture123","dpl_fixture123456","smartcampus-backend-abcdefghi-yerassyl-clous-projects.vercel.app",
        "1234567","main","a"*40,"p"*20,"q"*20,str(uuid4()),"fixture")
    keys={"issuer":PinnedPublicKey("issue",key.public_key(),now-100,now+1000),
          "revoker":PinnedPublicKey("revoke",rev.public_key(),now-100,now+1000)}
    release=ReleaseSequencePin(expected.vercel_deployment_id,1,1,now+800)
    region_secret="5"*64
    facts=[dict(ordinal=1,topic="grading",chunk_index=0,locator="paragraph:1",start=0,end=4,hash="1"*64)]
    catalogue=[dict(source_sha="2"*64,text_sha="3"*64,rights_pin="4"*64,projection_pin=ga.projection_pin(facts))]
    manifest={**ga.FIXED,"project_pin":"6"*64,"credential_pin":"7"*64,"eligibility_evidence_pin":"8"*64,
      "quota_evidence_pin":"9"*64,"preview_fence_evidence_pin":"a"*64,"region_edge_evidence_pin":"b"*64,
      "region_key_pin":sha256(bytes.fromhex(region_secret)).hexdigest(),"frontend_deployment":"dpl_frontendfixture123",
      "frontend_sha":"c"*40,"cohort_authority":"d"*64,"opening_epoch":now-100,
      "opening_day":datetime.fromtimestamp(now-100,__import__("zoneinfo").ZoneInfo("America/Los_Angeles")).date().isoformat(),
      "opening_used_upper":3,"catalog":catalogue,"canonical_issue":1,"canonical_revoke":1}
    def provider(m=manifest,*,patch=None,k=key):
        raw=ga.canonical(m);claims=dict(iss=ga.ISSUER,aud=ga.AUDIENCE,sub=expected.subject,
          iat=now,nbf=now,exp=now+700,jti=str(uuid4()),schema=1,purpose=ga.PURPOSE,sequence=1,
          target=expected.target_claim(),review_ref="fixture",manifest_sha256=sha256(raw.encode("ascii")).hexdigest())
        if patch: claims.update(patch)
        token=jwt.encode(claims,k,algorithm="EdDSA",headers={"typ":ga.TYPE,"kid":"issuer"})
        return dict(sequence=1,disabled=False,capsule=token,manifest=raw)
    def ordinary(p,*,schema=1):
        claims=dict(iss=ISSUER,aud=AUDIENCES[p],sub=expected.subject,iat=now,nbf=now,exp=now+800,jti=str(uuid4()),
          schema=schema,purpose=p,sequence=1,target=expected.target_claim(),review_ref="fixture")
        if p=="issue":claims["attestation_sha256"]="e"*64
        return dict(sequence=1,disabled=False,capsule=jwt.encode(claims,key if p=="issue" else rev,algorithm="EdDSA",
          headers={"typ":HEADER_TYPES[p],"kid":"issuer" if p=="issue" else "revoker"}))
    return now,expected,keys,release,manifest,provider,ordinary,region_secret,facts

def test_exact_provider_requires_separate_signature_and_source_catalog():
    now,expected,keys,release,m,provider,ordinary,_,facts=fixture()
    row=provider()
    g=ga.verify_grant(row,expected=expected,release=release,public_keys=keys,now=now)
    assert g
    scope=dict(project=m["project_pin"],credential=m["credential_pin"],approval=g.manifest_sha,cohort_authority=m["cohort_authority"],
      rpm=13,input_tpm=225000,rpd=450,opening_epoch=m["opening_epoch"],opening_day=m["opening_day"],
      opening_used_upper=3,source_sha=m["catalog"][0]["source_sha"],text_sha=m["catalog"][0]["text_sha"],
      rights=m["catalog"][0]["rights_pin"],edition=m["catalog"][0]["projection_pin"],facts=facts)
    assert g.authorizes(scope)
    for k,v in (("rights","f"*64),("project","f"*64),("opening_used_upper",0),("rpm",14),("approval","f"*64)):
        assert not g.authorizes(dict(scope,**{k:v}))
    changed=deepcopy(scope);changed["facts"][0]["start"]=1
    assert not g.authorizes(changed)
    assert ga.verify_grant(dict(row,capsule=ordinary("issue")["capsule"]),expected=expected,release=release,public_keys=keys,now=now) is None
    assert ga.verify_grant(dict(row,disabled=True),expected=expected,release=release,public_keys=keys,now=now) is None

@pytest.mark.parametrize(("name","value"),[("preview_wire_disabled",False),("free_unbilled_verified",False),
    ("single_project_writer_verified",False),("country","US"),("region_method","browser"),
    ("rpm",14),("rpd",500),("notice_sha256","0"*64),("canonical_issue",2),("opening_used_upper",-1),
    ("catalog",[]),("provider","cloudflare")])
def test_signed_but_unapproved_manifest_rejected(name,value):
    now,expected,keys,release,m,provider,*_=fixture()
    row=provider({**m,name:value})
    assert ga.verify_grant(row,expected=expected,release=release,public_keys=keys,now=now) is None

def test_current_v1_only_standing_schema_denied():
    now,expected,keys,release,m,provider,ordinary,*_=fixture()
    rows={p:ordinary(p) for p in ("issue","revoke")}
    r=SimpleNamespace(_verified_host=lambda:True,_expected=expected,_keyring=keys,
        _read_approval=lambda **k:rows[k["purpose"]],personal_marker_pin=lambda _a:release)
    assert ga.verify_v1_host_release(r,str(uuid4()))==release
    rows["issue"]=ordinary("issue",schema=2)
    assert ga.verify_v1_host_release(r,str(uuid4())) is None

def test_region_proof_bearer_parent_frontend_backend_and_expiry():
    now,expected,keys,release,m,provider,ordinary,secret,_=fixture()
    g=ga.verify_grant(provider(),expected=expected,release=release,public_keys=keys,now=now)
    actor,session,thread,parent=uuid4(),uuid4(),uuid4(),uuid4()
    bearer="Bearer FixtureA.FixtureB.FixtureC"
    def make(claims):
        b=base64.urlsafe_b64encode(ga.canonical(claims).encode("ascii")).rstrip(b"=").decode()
        sig=base64.urlsafe_b64encode(hmac_new(bytes.fromhex(secret),b.encode("ascii"),sha256).digest()).rstrip(b"=").decode()
        return b+"."+sig
    c=dict(version=1,country="KZ",frontend=m["frontend_deployment"],frontend_sha=m["frontend_sha"],
      backend=expected.backend_hostname,thread=str(thread),parent=str(parent),bearer_sha=sha256(bearer.encode("ascii")).hexdigest(),
      iat=now,exp=now+90,nonce=str(uuid4()))
    def req(proof,auth=bearer,extra=()):
        return SimpleNamespace(scope={"headers":[(b"authorization",auth.encode()),(b"x-smartcampus-gemini-region",proof.encode()),*extra]})
    def check(r,**kw):
        return ga.verify_region(r,actor=str(actor),session=kw.get("session",session),thread=kw.get("thread",thread),
          parent_key=kw.get("parent",parent),grant=g,expected=expected,secret=kw.get("secret",secret),now=kw.get("now",now))
    valid=check(req(make(c)))
    assert valid and valid.session==session and valid.native()["proof"]==sha256(make(c).encode()).hexdigest()
    assert check(req(make(c),auth="Bearer OtherA.OtherB.OtherC")) is None
    assert check(req(make(c)),thread=uuid4()) is None
    assert check(req(make(c)),parent=uuid4()) is None
    assert check(req(make(c)),now=now+90) is None
    assert check(req(make(c)),secret="a"*64) is None
    assert check(req(make(c),extra=[(b"x-smartcampus-gemini-region",make(c).encode())])) is None
    assert check(req(make(c),extra=[(b"authorization",bearer.encode())])) is None
    for k,v in (("country","US"),("frontend","dpl_staleFrontend"),("frontend_sha","a"*40),("backend","evil.example"),("exp",now+121)):
        assert check(req(make(dict(c,**{k:v})))) is None


def test_standing_grant_is_independent_distinct_domain_exact_static_and_own_expiry():
    from dataclasses import replace
    now,expected,_,_,m,_,_,_,facts=fixture()
    expected=replace(expected,production_supabase_ref="xfixvobhhzdvxajjwjlj",preview_supabase_ref="tuzspnktaesibhpecrzo")
    base=ga.StandingHostRelease(expected.vercel_deployment_id,expected.git_sha,expected.production_supabase_ref,
      1,1,"1"*64,"2"*64,"3"*64,"standing-issue","standing-revoke")
    key,other=Ed25519PrivateKey.generate(),Ed25519PrivateKey.generate()
    keys={"standing-issue":PinnedPublicKey("issue",key.public_key(),now-30,now+1200),
          "other-issue":PinnedPublicKey("issue",other.public_key(),now-30,now+1200)}
    manifest={**m,"schema":"gemini-main-free-public-excerpts-v3-standing",**base.manifest_fields()}
    def signed(data=manifest,*,typ=ga.STANDING_TYPE,aud=ga.STANDING_AUDIENCE,k=key,kid="standing-issue",expires=now+700):
        raw=ga.canonical(data)
        claims=dict(iss=ga.ISSUER,aud=aud,sub=expected.subject,iat=now-20,nbf=now-20,exp=expires,
             jti=str(uuid4()),schema=1,purpose=ga.PURPOSE,sequence=1,target=expected.target_claim(),
             review_ref="fixture",manifest_sha256=sha256(raw.encode("ascii")).hexdigest())
        return dict(sequence=1,disabled=False,capsule=jwt.encode(claims,k,algorithm="EdDSA",headers={"typ":typ,"kid":kid}),manifest=raw)
    def check(row,release=base):return ga.verify_grant(row,expected=expected,release=release,public_keys=keys,now=now)
    row=signed();g=check(row)
    assert g and g.standing==base and g.expires_at==now+700
    scope=dict(project=m["project_pin"],credential=m["credential_pin"],approval=g.manifest_sha,cohort_authority=m["cohort_authority"],
      rpm=13,input_tpm=225000,rpd=450,opening_epoch=m["opening_epoch"],opening_day=m["opening_day"],opening_used_upper=3,
      source_sha=m["catalog"][0]["source_sha"],text_sha=m["catalog"][0]["text_sha"],rights=m["catalog"][0]["rights_pin"],
      edition=m["catalog"][0]["projection_pin"],facts=facts,standing=base.native())
    assert g.authorizes(scope)
    assert not g.authorizes(dict(scope,standing=dict(base.native(),issue=2)))
    del scope["standing"];assert not g.authorizes(scope)
    assert check(signed(m,typ=ga.TYPE,aud=ga.AUDIENCE)) is None
    assert check(signed(typ=ga.TYPE)) is None and check(signed(aud=ga.AUDIENCE)) is None
    assert check(signed(k=other,kid="other-issue")) is None
    assert check(signed(expires=now-1)) is None
    assert check(signed(dict(manifest,standing_static_proof_sha="a"*64))) is None
    assert check(row,replace(base,revoke_sequence=2)) is None
    assert check(row,replace(base,db_ref="p"*20)) is None
    assert check(row,ReleaseSequencePin(expected.vercel_deployment_id,1,1,now+800)) is None
    # Existing signed V1 still bounded by its own V1 release and cannot be
    # implicitly upgraded to V2 after a selected standing host rotation.
    v1=signed(m,typ=ga.TYPE,aud=ga.AUDIENCE)
    assert check(v1,ReleaseSequencePin(expected.vercel_deployment_id,1,1,now+800))
    assert check(v1,ReleaseSequencePin(expected.vercel_deployment_id,1,1,now+1)) is None
