"""Read-only access checks for two synthetic users on a disposable Supabase lab.

Supply the same two live test sessions and object keys throughout. No passwords,
sign-in, SQL, policy changes or automatic access to any configured environment.
"""
import hashlib
import http.client
import re

from verify_final05 import BUCKET, LIMIT, pdf, require


def check(ref, publishable, users, allowed):
    """users = [(token_a, key_a), (token_b, key_b)], allowed = (bool, bool)."""
    require(re.fullmatch("[a-z]{20}", ref) and publishable.startswith("sb_publishable_"),
            "expected lab reference and publishable key")
    require(len(users) == len(allowed) == 2 and users[0][0] != users[1][0], "two sessions")
    require(users[0][1].split("/")[0] != users[1][1].split("/")[0], "distinct owners")

    def request(token, path, body=None):
        headers = {"apikey": publishable}
        if token:
            headers["Authorization"] = "Bearer " + token
        conn = http.client.HTTPSConnection(ref + ".supabase.co", timeout=45)
        try:
            conn.request("GET" if body is None else "POST", path, body, headers)
            response = conn.getresponse()
            return response.status, response.read(), response.headers
        finally:
            conn.close()

    for i, (token, key) in enumerate(users):
        require(re.fullmatch(r"(?:[a-f0-9-]{36}/){3}[a-f0-9-]{36}\.(pdf|docx)", key),
                "expected fixture key")
        label = "AB"[i]
        endpoint = "/functions/v1/private-document"
        for actor, expected in ((token, allowed[i]), (users[1 - i][0], False)):
            status, data, headers = request(actor, endpoint, key.encode())
            require("no-store" in headers.get("Cache-Control", "").lower(), "cache directive")
            require(not headers.get("Location"), "unexpected redirect")
            if expected:
                require(status == 200 and data == pdf((LIMIT, 1024)[i]), "owner content")
                print(label, status, len(data), hashlib.sha256(data).hexdigest())
            else:
                require(status == 403 and not data, "expected empty denial")
                print(label, "owner" if actor == token else "other", status, len(data))

        path = f"/storage/v1/object/authenticated/{BUCKET}/{key}"
        for suffix in ("", "?download=test.pdf"):
            status, data, _ = request(token, path + suffix)
            require(status in (400, 403, 404) and b"NoSuchKey" in data, "direct read")
        print(label, "direct and attachment denied")
