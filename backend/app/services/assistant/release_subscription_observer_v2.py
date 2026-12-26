"""Dormant read-only control-plane subscription observer, not inference.

Only the authorized machine job may load the separately scoped Billing Read
credential from its protected server store. Never mount a client endpoint or
give the app workspace DB role a writer. This module never signs, never calls
Workers AI, and never emits a vendor body/header/token in an error or log.
"""
from hashlib import sha256
from hmac import compare_digest
import json
import re
import time

import httpx

from .release_scope_v2 import StandingCloudflareRoute
from .release_daily_guard_v2 import (DailyGuardNotVerified, StandingFreeWitness,
                                    SubscriptionObservation, _complete_empty_subscription)

_ACCOUNT = re.compile(r"[a-f0-9]{32}\Z", re.ASCII)
_HEX = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
_MAX_BODY = 65536


class SubscriptionReadNotVerified(ValueError):
    """Only closed diagnosis and bounded status; no arbitrary vendor text."""
    def __init__(self, reason="subscription_read_failed", status=0):
        allowed = frozenset({"subscription_scope_denied","subscription_read_failed",
                             "subscription_http_non_success","subscription_envelope_invalid","subscription_plan_changed"})
        self.reason = reason if type(reason) is str and reason in allowed else "subscription_read_failed"
        self.status = status if type(status) is int and 100 <= status <= 599 else 0
        super().__init__(self.reason)


def _refuse(reason="subscription_read_failed", status=0):
    raise SubscriptionReadNotVerified(reason,status) from None


def _object(pairs):
    out = {}
    for k,v in pairs:
        if not k or k in out:
            _refuse("subscription_envelope_invalid")
        out[k] = v
    return out


def _observe(route, witness, billing_token, *, clock, transport=None):
    # Explicit exact standing route and independent read-only witness. Passing
    # a mock transport is only a private offline fixture seam. Production uses
    # the public wrapper below with real TLS, no caller-provided URL/transport.
    now = int(clock())
    if (type(route) is not StandingCloudflareRoute or type(witness) is not StandingFreeWitness
            or type(route.account_id) is not str or _ACCOUNT.fullmatch(route.account_id) is None
            or route.account_id != witness.account_id
            or route.credential_fingerprint != witness.credential_fingerprint
            or route.writer_fence_id != witness.writer_fence_id
            or route.terms_review_id != witness.terms_review_id
            or witness.positive_dashboard_free is not True or witness.no_paid_path is not True
            or witness.sole_fenced_writer is not True
            or type(witness.dashboard_checked_at) is not int or type(witness.exclusive_until) is not int
            or not witness.dashboard_checked_at <= now < witness.exclusive_until
            or type(billing_token) is not str or not 1 <= len(billing_token) <= 512
            or not billing_token.isascii() or any(ord(c)<33 or ord(c)>126 for c in billing_token)):
        _refuse("subscription_scope_denied")
    fingerprint = sha256(billing_token.encode("ascii")).hexdigest()
    if (type(witness.billing_token_fingerprint) is not str
            or _HEX.fullmatch(witness.billing_token_fingerprint) is None
            or not compare_digest(fingerprint,witness.billing_token_fingerprint)
            or fingerprint == route.credential_fingerprint):
        _refuse("subscription_scope_denied")
    url = "https://api.cloudflare.com/client/v4/accounts/"+route.account_id+"/subscriptions"
    try:
        args = dict(verify=True,trust_env=False,follow_redirects=False,
                    timeout=httpx.Timeout(10.0,connect=5.0))
        if transport is not None:
            args["transport"] = transport
        with httpx.Client(**args) as client:
            with client.stream("GET",url,headers={"Authorization":"Bearer "+billing_token,
                              "Accept":"application/json","Accept-Encoding":"identity"}) as response:
                if response.status_code != 200:
                    _refuse("subscription_http_non_success",response.status_code)
                encoding = response.headers.get("content-encoding","identity").lower()
                content_type = response.headers.get("content-type","").split(";",1)[0].strip().lower()
                size_header = response.headers.get("content-length")
                if (encoding != "identity" or content_type != "application/json"
                        or size_header is not None and (not size_header.isascii()
                          or not size_header.isdecimal() or len(size_header)>6
                          or int(size_header)>_MAX_BODY)):
                    _refuse("subscription_envelope_invalid",200)
                chunks=[];total=0
                for chunk in response.iter_raw():
                    total+=len(chunk)
                    if total>_MAX_BODY:
                        _refuse("subscription_envelope_invalid",200)
                    chunks.append(chunk)
                if size_header is not None and total!=int(size_header):
                    _refuse("subscription_envelope_invalid",200)
                parsed=json.loads(b"".join(chunks).decode("utf-8","strict"),
                                  object_pairs_hook=_object,
                                  parse_constant=lambda _: _refuse("subscription_envelope_invalid",200))
                if type(parsed) is not dict:
                    _refuse("subscription_envelope_invalid",200)
        after = int(clock())
        if not now<=after<witness.exclusive_until or now//86400!=after//86400 or after-now>20:
            _refuse()
        # A successful nonempty subscription collection is positive plan
        # drift, not a transient read error. Do not expose the contents.
        if parsed.get("success") is True and type(parsed.get("result")) is list and parsed["result"]:
            _refuse("subscription_plan_changed",200)
        observation=SubscriptionObservation(route.account_id,fingerprint,after,200,parsed,True)
        # The actual observed complete empty envelope is the only response
        # returned. A nonempty subscription may contain private billing data:
        # do not return it to downstream logging or persistence.
        try:
            _complete_empty_subscription(observation)
        except DailyGuardNotVerified:
            _refuse("subscription_envelope_invalid",200)
        return observation
    except SubscriptionReadNotVerified:
        raise
    except (httpx.HTTPError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
        _refuse()


def read_subscriptions_observation(route: StandingCloudflareRoute,
                                   witness: StandingFreeWitness, billing_token: str):
    """One real HTTPS read, no retries, no alternate route. Not invoked by pilot."""
    return _observe(route,witness,billing_token,clock=time.time)
