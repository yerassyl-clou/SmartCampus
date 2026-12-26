"""Synthetic Gemini owner-static admission signature acceptance; no network."""
from dataclasses import replace
from datetime import datetime
from hashlib import sha256
from uuid import uuid4
from zoneinfo import ZoneInfo
import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from app.services.assistant import gemini_main_authority as ga
from app.services.assistant.release_capsule import PinnedPublicKey
from app.data.assistant_release_pg import ReleaseSequencePin
from test_gemini_main_authority import fixture


def test_owner_static_distinct_domain_unchanged_scope_long_lived_but_revocable_and_bounded():
    now,expected,_,_,m,*_=fixture()
    expected=replace(expected,production_supabase_ref="xfixvobhhzdvxajjwjlj",preview_supabase_ref="tuzspnktaesibhpecrzo")
    base=ga.StandingHostRelease(expected.vercel_deployment_id,expected.git_sha,expected.production_supabase_ref,
        1,1,"1"*64,"2"*64,"3"*64,"standing-issue","standing-revoke")
    key=Ed25519PrivateKey.generate()
    initial=now-2*86400; expiry=now+7*86400
    keys={"standing-issue":PinnedPublicKey("issue",key.public_key(),initial-100,now+20*86400)}
    m={**m,**base.manifest_fields(),"schema":ga.OWNER_STATIC_SCHEMA,**ga.OWNER_STATIC_FIXED,
       "owner_scope_pin":"b"*64,"initial_checked_epoch":initial,"static_valid_until_epoch":expiry,
       "opening_epoch":initial,"opening_day":datetime.fromtimestamp(initial,ZoneInfo("America/Los_Angeles")).date().isoformat()}
    def signed(manifest=m, *, typ=ga.OWNER_STATIC_TYPE,aud=ga.OWNER_STATIC_AUDIENCE,exp=expiry,iat=initial):
        raw=ga.canonical(manifest)
        claims=dict(iss=ga.ISSUER,aud=aud,sub=expected.subject,iat=iat,nbf=iat,exp=exp,
            jti=str(uuid4()),schema=1,purpose=ga.PURPOSE,sequence=1,target=expected.target_claim(),
            review_ref="owner-static-fixture",manifest_sha256=sha256(raw.encode("ascii")).hexdigest())
        return dict(sequence=1,disabled=False,capsule=jwt.encode(claims,key,algorithm="EdDSA",
            headers={"typ":typ,"kid":"standing-issue"}),manifest=raw)
    def verify(row,release=base,checked=now,ring=keys):
        return ga.verify_grant(row,expected=expected,release=release,public_keys=ring,now=checked)
    row=signed()
    assert verify(row) and verify(row).expires_at==expiry
    assert verify(row,checked=now+2*86400)
    assert verify(row,checked=expiry) is None
    assert verify(dict(row,disabled=True)) is None
    assert verify(row,release=replace(base,revoke_sequence=2)) is None
    assert verify(row,release=ReleaseSequencePin(expected.vercel_deployment_id,1,1,expiry)) is None
    assert verify(row,ring={"standing-issue":replace(keys["standing-issue"],valid_until=expiry-1)}) is None
    assert verify(signed(typ=ga.STANDING_TYPE)) is None
    assert verify(signed(aud=ga.STANDING_AUDIENCE)) is None
    for k,v in (("owner_scope_pin","0"*64),("owner_free_no_billing_attested",False),("owner_single_writer_attested",False),
            ("recurring_admission_witness",True),("initial_checked_epoch",initial+1),
            ("static_valid_until_epoch",expiry-1),("region_edge_evidence_pin","0"*64),
            ("rpd",500),("no_paid_fallback",False),("standing_static_proof_sha","c"*64)):
        assert verify(signed({**m,k:v})) is None, k
    for k in ga.OWNER_STATIC_EXTRA|set(ga.OWNER_STATIC_FIXED):
        altered={x:v for x,v in m.items() if x!=k}
        assert verify(signed(altered)) is None,k
    # The legacy schema does not gain long-lived authority by replacing
    # its header or borrowing the static public key and expiry.
    legacy={k:v for k,v in m.items() if k not in ga.OWNER_STATIC_EXTRA|set(ga.OWNER_STATIC_FIXED)}
    legacy["schema"]="gemini-main-free-public-excerpts-v3-standing"
    assert verify(signed(legacy,typ=ga.STANDING_TYPE,aud=ga.STANDING_AUDIENCE)) is None
    assert verify(signed(legacy)) is None
