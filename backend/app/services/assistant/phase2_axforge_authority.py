"""Read only independent public Ed25519 pins for the Ax protected Preview operator."""
from base64 import b64decode, urlsafe_b64encode
from binascii import Error as EncodingError
from collections.abc import Mapping
import json
from pathlib import Path
import re

from .phase2_axforge_preview import ScopedReviewKey

PATH=Path(__file__).with_name("phase2_axforge_authority_pins.json")
SCHEMA="phase2-preview-axforge-review-pins-v1"
PURPOSE="phase2-axforge-preview"
KID=re.compile(r"phase2-axforge-preview-[a-z0-9][a-z0-9._-]{0,63}\Z",re.ASCII)
KEY=re.compile(r"[A-Za-z0-9_-]{43}\Z",re.ASCII)
_FIELDS=frozenset(("kid","purpose","public_key","valid_from","valid_until"))


def _pairs(items):
    found={}
    for k,v in items:
        if k in found: raise ValueError("unverified_ax_preview_review_pins")
        found[k]=v
    return found


def decode_public_review_pins(text, *, other_release_pins):
    """Separate from release/Groq verifier registry. Cross-purpose raw reuse is denied."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    if (type(text) is not str or not 1<=len(text)<=8192 or not text.isascii()
        or not isinstance(other_release_pins,Mapping)):
        raise ValueError("unverified_ax_preview_review_pins")
    try:
        doc=json.loads(text,object_pairs_hook=_pairs)
        if (type(doc) is not dict or doc.keys()!={"schema","keys"} or doc["schema"]!=SCHEMA
            or type(doc["keys"]) is not list or len(doc["keys"])>4):
            raise ValueError
        foreign=set()
        for pin in other_release_pins.values():
            if not isinstance(pin.public_key,Ed25519PublicKey):
                raise ValueError
            foreign.add(pin.public_key.public_bytes_raw())
        result={}
        used=set()
        for entry in doc["keys"]:
            if type(entry) is not dict or entry.keys()!=_FIELDS or entry["purpose"]!=PURPOSE:
                raise ValueError
            kid,public,a,b=(entry[k] for k in ("kid","public_key","valid_from","valid_until"))
            if (type(kid) is not str or not KID.fullmatch(kid) or kid in result
                or type(public) is not str or not KEY.fullmatch(public)
                or type(a) is not int or type(b) is not int or not 0<a<b<=min(a+31*86400,4102444800)):
                raise ValueError
            raw=b64decode(public.encode("ascii")+b"=",altchars=b"-_",validate=True)
            if (len(raw)!=32 or raw==b"\0"*32 or raw in used or raw in foreign
                or urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")!=public):
                raise ValueError
            result[kid]=ScopedReviewKey(Ed25519PublicKey.from_public_bytes(raw),a,b)
            used.add(raw)
        return result
    except (ValueError,TypeError,AttributeError,KeyError,RecursionError,EncodingError):
        raise ValueError("unverified_ax_preview_review_pins") from None


def load_public_review_pins(*, other_release_pins):
    with PATH.open("r",encoding="ascii") as handle:
        return decode_public_review_pins(handle.read(8193),other_release_pins=other_release_pins)
