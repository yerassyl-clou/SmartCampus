"""Dormant protected operator entrypoint for unchanged public contract.

No paid API/inference, user data, credentials sent to vendor, wallet or cycle
claims. Owner reviews exact bytes and signs combined digest once; machine may
only observe same public terms, not approve changed terms. Scheduling and
restricted database login are separate owner-side deployment work.
"""
from hashlib import sha256
import http.client
import json
import os
import re
import ssl
from urllib.parse import urlsplit

URLS=(
    "https://axforge.ai/terms.html",
    "https://axforge.ai/privacy.html",
    "https://axforge.ai/dpa/",
    "https://axforge.ai/acceptable-use/",
    "https://axforge.ai/trust/retention/",
    "https://dev.axforge.ai/docs/regions-data/",
    "https://dev.axforge.ai/llms-full.txt",
)
MAX_BYTES=4_000_000
GATE="SC_AX_PUBLIC_CONTRACT_V3_OPERATOR"
ROLE="smartcampus_ax_contract_v3_reader"
LOGIN="sc_ax_contract_v3_reader_login"


def fetch_public(url):
    if url not in URLS:
        raise ValueError("contract source denied")
    u=urlsplit(url)
    conn=http.client.HTTPSConnection(u.hostname,443,timeout=10,context=ssl.create_default_context())
    try:
        conn.request("GET",u.path,headers={"Accept":"text/html,text/plain",
            "Accept-Encoding":"identity","Cache-Control":"no-cache","User-Agent":"SmartCampus-Contract-Observer/3"})
        with conn.getresponse() as response:
            if (response.status!=200 or response.getheader("Content-Encoding","identity").lower()!="identity"
                    or response.getheader("Content-Type","").split(";",1)[0].strip().lower()
                       not in ("text/html","text/plain","text/markdown")):
                raise ValueError("contract response denied")
            data=response.read(MAX_BYTES+1)
            if not 0<len(data)<=MAX_BYTES:
                raise ValueError("contract response denied")
            return data
    finally:
        conn.close()


def collect(read=fetch_public):
    # Hash exact reviewed response bodies, not AI/summarized snippets; even
    # unrelated content changes stop the lane pending a new owner review.
    rows=[]
    for url in sorted(URLS):
        body=read(url)
        if type(body) is not bytes or not 0<len(body)<=MAX_BYTES:
            raise ValueError("contract bytes denied")
        rows.append({"url":url,"sha256":sha256(body).hexdigest()})
    encoded=json.dumps({"schema":"axforge-public-contract-snapshot-v3","sources":rows},
        sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")
    return sha256(encoded).hexdigest(),rows


def _native_target(db):
    with db.transaction():
        db.execute("SET LOCAL ROLE smartcampus_ax_contract_v3_reader")
        db.execute("SET LOCAL statement_timeout='3000ms'")
        row=db.execute("SELECT smartcampus_ax_contract_operator_v3.current_target() AS target").fetchone()
    target=row["target"] if row else None
    if target is None:
        return None
    if (type(target) is not dict or set(target)!={"dpl","sequence"}
            or type(target["dpl"]) is not str or not re.fullmatch(r"dpl_[A-Za-z0-9]{8,64}",target["dpl"])
            or type(target["sequence"]) is not int or not 0<target["sequence"]<2**63):
        raise ValueError("native target denied")
    return target


def observe_cycle(db, read=fetch_public):
    """Read current native DPL/owner sequence, release transaction, GET public docs.

    Never hold DB transaction locks across internet access. DB re-verifies the
    exact same target on write; a deployment/owner sequence change cannot
    accidentally apply old observation. No data from the native target is
    sent to any public endpoint.
    """
    target=_native_target(db)
    if target is None:
        return {"state":"no_current_registration","contract_sha256":None,"wallet_observed":False}
    digest=None
    try:
        digest,_=collect(read)
    except Exception:
        pass
    with db.transaction():
        db.execute("SET LOCAL ROLE smartcampus_ax_contract_v3_reader")
        db.execute("SET LOCAL statement_timeout='3000ms'")
        if digest is None:
            db.execute("SELECT smartcampus_ax_contract_operator_v3.invalidate_contract(%s,%s)",
                       (target["dpl"],target["sequence"]))
            state="public_contract_unavailable"
        else:
            row=db.execute("SELECT smartcampus_ax_contract_operator_v3.observe_contract(%s,%s,%s) AS ok",
                           (target["dpl"],target["sequence"],digest)).fetchone()
            state="public_contract_observed" if row and row["ok"] is True else "public_contract_not_current"
    return {"state":state,"contract_sha256":digest,"wallet_observed":False}


def main():
    # Default disabled. No probe of connected services without explicit
    # protected operator setup; no owner key or vendor API token requested.
    if (os.environ.get("GITHUB_ACTIONS")!="true"
            or os.environ.get("GITHUB_REPOSITORY")!="yerassyl-clou/SmartCampus"
            or os.environ.get("GITHUB_REF")!="refs/heads/main"
            or os.environ.get("GITHUB_EVENT_NAME") not in ("schedule","workflow_dispatch")
            or os.environ.get(GATE)!="reviewed-byte-contract-observer-v3"):
        print('{"state":"disabled"}')
        return 2
    try:
        # Reuse the exact already-audited tenant/TLS/single-group login
        # verification, with an unrelated Ax-only group and login.
        from tools.full_syllabus.standing_cf_operator_v2 import _connection
        with _connection(os.environ["SC_AX_PUBLIC_CONTRACT_PROD_DSN"],"xfixvobhhzdvxajjwjlj",LOGIN,ROLE) as db:
            result=observe_cycle(db)
    except Exception:
        result={"state":"operator_unavailable","contract_sha256":None,"wallet_observed":False}
    print(json.dumps(result,separators=(",",":")))
    return 0 if result["state"] in ("public_contract_observed","no_current_registration") else 1


if __name__=="__main__":
    raise SystemExit(main())
