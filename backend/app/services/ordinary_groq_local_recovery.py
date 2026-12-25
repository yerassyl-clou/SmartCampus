"""Exact local help fallback shapes; no external transport or provider state mutation."""
from hashlib import sha256
import json
from uuid import UUID

from .ordinary_groq_public_help import PUBLIC_HELP

QUESTION=PUBLIC_HELP[0][1]
QUOTE=PUBLIC_HELP[0][2]
TEMPORARY="ordinary_groq_provisional_excerpt"
LOCAL_TEXT="From your reviewed public help file (local answer, no new AI request): «"+QUOTE+"»"
TEMPORARY_TEXT="Temporary local excerpt. This is not a saved answer."

def exact_question(body):
    return (body.locale=="en" and body.question==QUESTION and not getattr(body,"local_only",False)
            and getattr(body,"local_document_id",None) is None)


def fingerprint(path,body):
    return sha256(json.dumps(["POST",path,body],sort_keys=True).encode()).hexdigest()


def verify_source(row):
    if (not row or row.get("delivery_state") not in ("sending","uncertain","settled")
            or row.get("quote")!=QUOTE or row.get("page_or_section")!="paragraph:1"):
        return None
    try:
        document,chunk=(UUID(row[key]) for key in ("document_id","chunk_id"))
        if not document.int or not chunk.int:
            return None
    except (AttributeError,TypeError,ValueError,KeyError):
        return None
    return {"document_id":str(document),"chunk_id":str(chunk),"page_or_section":"paragraph:1","quote":QUOTE}


def temporary(row):
    source=verify_source(row)
    if source is None:
        return None
    return {"status":TEMPORARY,"locale":"en","text":TEMPORARY_TEXT,"citations":[source],
            "saved":False,"delivery_unconfirmed":row["delivery_state"]!="settled"}


def known_local(row):
    source=verify_source(row)
    if source is None or row["delivery_state"]!="settled":
        return None
    return {"kind":"grounded","locale":"en","text":LOCAL_TEXT,"citations":[source]}
