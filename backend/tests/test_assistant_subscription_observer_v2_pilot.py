"""No network: exact official Billing Read observer using HTTPX MockTransport."""
from dataclasses import replace
from hashlib import sha256
import json
import unittest
from uuid import UUID

import httpx

from app.services.assistant.release_capsule import DeploymentIdentity
from app.services.assistant.release_scope_v2 import StandingCloudflareRoute
from app.services.assistant.release_daily_guard_v2 import StandingFreeWitness
from app.services.assistant import release_subscription_observer_v2 as observer

NOW=1798107120
ACCOUNT="a"*32
TOKEN="offline-only-Billing-Read-fixture"
READ=sha256(TOKEN.encode()).hexdigest()
CRED="b"*64
IDENT=DeploymentIdentity("team_fixture123","prj_fixture123","dpl_fixture123",
    "smartcampus-backend-abcde1234-yerassyl-clous-projects.vercel.app","123456","main",
    "c"*40,"d"*20,"e"*20,str(UUID(int=1)),"fixture")
ROUTE=StandingCloudflareRoute(IDENT,2,"f"*64,ACCOUNT,CRED,
    "cloudflare.glm47.flash.production-v1","@cf/zai-org/glm-4.7-flash","cloudflare",
    "Fixture privacy","evidence-fixture","provider-policy","terms-fixture","bound-fixture","writer-fixture")
WITNESS=StandingFreeWitness(ACCOUNT,CRED,READ,"writer-fixture","terms-fixture","0"*64,
    NOW-900,NOW+86400,True,True,True)
DATA={"success":True,"result":[],"result_info":{"page":1,"per_page":25,"next_page":False}}


def success(payload=None,headers=None,status=200):
    raw=payload if payload is not None else json.dumps(DATA).encode()
    return httpx.Response(status,headers={"content-type":"application/json",**(headers or {})},
                          stream=httpx.ByteStream(raw))


class TestStandingObserver(unittest.TestCase):
    def run_observer(self,reply,**changes):
        seen=[]
        def capture(req):
            seen.append(req)
            self.assertEqual(req.method,"GET")
            self.assertEqual(str(req.url),"https://api.cloudflare.com/client/v4/accounts/"+ACCOUNT+"/subscriptions")
            self.assertEqual(req.headers["authorization"],"Bearer "+TOKEN)
            self.assertEqual(req.headers["accept-encoding"],"identity")
            return reply(req) if callable(reply) else reply
        args=dict(route=ROUTE,witness=WITNESS,billing_token=TOKEN,clock=lambda:NOW,
                  transport=httpx.MockTransport(capture))
        args.update(changes)
        return observer._observe(**args),seen

    def test_exact_success_1_get(self):
        result,seen=self.run_observer(success())
        self.assertEqual(len(seen),1)
        self.assertEqual(result.response,DATA)
        self.assertEqual(result.account_id,ACCOUNT)
        self.assertEqual(result.billing_token_fingerprint,READ)
        self.assertEqual(result.observed_at,NOW)
        self.assertTrue(result.exact_readonly_request)

    def test_rejects_non_success_redirect_and_no_retry(self):
        for status in (301,401,403,429,503):
            seen=[]
            def capture(req):
                seen.append(req.url)
                return success(status=status,headers={"location":"https://wrong.invalid/ai/run"})
            with self.subTest(status=status),self.assertRaises(observer.SubscriptionReadNotVerified) as e:
                observer._observe(ROUTE,WITNESS,TOKEN,clock=lambda:NOW,
                                  transport=httpx.MockTransport(capture))
            self.assertEqual(len(seen),1)
            self.assertEqual(e.exception.status,status)
            self.assertNotIn(TOKEN,str(e.exception))

    def test_rejects_bad_payload_and_scope_before_http(self):
        for payload,headers in ((b"x"*65537,{}),(b'{"result":[],"result":[]}',{}),
                               (json.dumps({**DATA,"result":[{"private_plan_details":TOKEN}]}).encode(),{}),
                               (b'\xff',{}),(b'{}',{"content-encoding":"gzip"}),
                               (b'{}',{"content-type":"text/html"}),
                               (b'{}',{"content-length":"100"})):
            with self.subTest(headers=headers,payload_size=len(payload)),self.assertRaises(observer.SubscriptionReadNotVerified):
                self.run_observer(success(payload,headers))
        def never(req): raise AssertionError("unexpected request")
        for w,t in ((replace(WITNESS,positive_dashboard_free=False),TOKEN),
                    (replace(WITNESS,exclusive_until=NOW),TOKEN),
                    (WITNESS,"wrong-credential")):
            with self.assertRaises(observer.SubscriptionReadNotVerified):
                observer._observe(ROUTE,w,t,clock=lambda:NOW,transport=httpx.MockTransport(never))

    def test_known_nonempty_subscription_is_severe_without_body(self):
        payload=json.dumps({**DATA,"result":[{"private_plan_details":TOKEN}]}).encode()
        with self.assertRaises(observer.SubscriptionReadNotVerified) as e:
            self.run_observer(success(payload))
        self.assertEqual(e.exception.reason,"subscription_plan_changed")
        self.assertNotIn(TOKEN,str(e.exception))

    def test_unknown_transport_and_cross_day_fail(self):
        def broken(req): raise httpx.ReadTimeout("don't surface "+TOKEN,request=req)
        with self.assertRaises(observer.SubscriptionReadNotVerified) as e:self.run_observer(broken)
        self.assertNotIn(TOKEN,str(e.exception))
        before=(NOW//86400+1)*86400-1
        times=iter([before,before+1])
        with self.assertRaises(observer.SubscriptionReadNotVerified):
            observer._observe(ROUTE,replace(WITNESS,exclusive_until=before+100),TOKEN,
                 clock=lambda:next(times),transport=httpx.MockTransport(lambda req:success()))

if __name__=="__main__":unittest.main()
