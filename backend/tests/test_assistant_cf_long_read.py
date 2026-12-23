"""Exact 0256 timing regression. Uses only mocked wire and monotonic time."""
from dataclasses import replace
from types import SimpleNamespace
import json
import ssl
import time

import httpcore
import httpx
import pytest

from app.services.assistant.contracts import WireReply
from app.services.assistant.orchestrator import RoutingStop, run_assistant
from app.services.assistant.providers import _http
from app.services.assistant.providers._http import send_once
from app.services.assistant.providers.cloudflare import build_request
from test_assistant_cloudflare import _policy, _prompt, FIXTURE_ACCOUNT, FIXTURE_KEY
from test_assistant_orchestrator import harness
from test_assistant_production_binding import _candidates, _digest, _encoded, fixtures, NOW, gate as binding
from test_assistant_shared_transport import req


@pytest.mark.parametrize("mode", ("completed", "revoked", "uncertain", "expired"))
def test_long_read_fits_checked_publication_and_never_retries(mode):
    events = []
    trial = harness()
    trial.clock.now = 103.0
    def check(provider):
        if mode == "revoked" and trial.clock.now > 140:
            raise RoutingStop("assistant_consent_revoked")
        events.append(("check", provider))
    hooks = replace(trial.hooks, revalidate=check,
                    mark=lambda *_: events.append("marker"),
                    settle_classified=lambda op, result, definite:
                        events.append(("settled", result.error_class, definite)))
    def send(wire, *, timeout_seconds):
        assert timeout_seconds == 44.0  # entry=100 -> cutoff=147 (55s less 8s reserve)
        assert events[-1] == "marker"
        events.append("wire")
        if mode == "expired":
            trial.clock.now = 155
        else:
            trial.clock.now += 41.0
        return WireReply(status_code=200, delivery_uncertain=mode == "uncertain")
    got = run_assistant({"cloudflare": trial.routes["cloudflare"]}, hooks, send=send,
                        monotonic=lambda: trial.clock.now, started_at=100, production=True,
                        canonical_cf_long_read=True)
    assert got.code == {"completed":"completed", "revoked":"assistant_consent_revoked",
                        "uncertain":"uncertain", "expired":"deadline"}[mode]
    assert got.attempted == ("cloudflare",) and events.count("wire") == 1
    assert any(e[0] == "commit" for e in trial.logs) is (mode == "completed")


@pytest.mark.parametrize("route_names,production", [({"cloudflare"},False),
    ({"openrouter"},True),({"cloudflare","openrouter"},True)])
def test_long_mode_cannot_grow_legacy_or_mixed_route(route_names, production):
    trial = harness()
    got = run_assistant({p:trial.routes[p] for p in route_names}, trial.hooks,
        send=lambda *_a, **_kw: pytest.fail("noncanonical wire"),
        production=production, canonical_cf_long_read=True)
    assert got.code == "adapter_invalid" and trial.logs == []


def _wire():
    ts = int(time.time())
    return build_request(_prompt(), replace(_policy(),operator="cloudflare",valid_until=ts+90), secret=FIXTURE_KEY,
                         now=ts, account_id=FIXTURE_ACCOUNT)


@pytest.mark.parametrize("stage", ("success", "late_tls", "revoke_after_headers"))
def test_real_httpcore_path_reads_after_launch_fence_but_never_writes_late(monkeypatch, stage):
    monotone = SimpleNamespace(now=0)
    deadline = lambda: monotone.now < 5
    calls = []
    class FakePeer:
        async def start_tls(self, ctx, server_hostname=None, timeout=None):
            assert ctx.check_hostname and ctx.verify_mode == ssl.CERT_REQUIRED
            assert server_hostname == "api.cloudflare.com" and timeout <= 5
            if stage == "late_tls":
                monotone.now = 5
            return self
        async def write(self, data, timeout=None):
            assert timeout <= 5 and deadline()
            calls.append(data)
            if stage == "revoke_after_headers":
                monotone.now = 5
        async def read(self, max_bytes, timeout=None):
            # The fake peer simulates a response 38s after launch, crossing
            # the original 24s app deadline and the independent 5s launch.
            monotone.now = 38
            assert 44 < timeout <= 45
            return b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}"
        async def aclose(self):
            pass
        def get_extra_info(self, _):
            return None
    class FakeBackend:
        async def connect_tcp(self, host, port, timeout=None, **_):
            assert (host,port)==("api.cloudflare.com",443) and timeout <= 5
            return FakePeer()
    monkeypatch.setattr(httpcore,"AnyIOBackend",FakeBackend)
    result = send_once(_wire(), timeout_seconds=45, body_admission=deadline,
                       deadline_alive=deadline, canonical_cf_long_read=True)
    data = b"".join(calls)
    if stage == "success":
        assert result.status_code == 200 and not result.delivery_uncertain
        assert data.count(b"Authorization:") == 1 and data.count(b"syllabus_text") == 1
    else:
        assert result.delivery_uncertain and b"syllabus_text" not in data
        assert (b"Authorization:" in data) == (stage == "revoke_after_headers")


def test_sender_defaults_and_hard_caps_preserve_no_io():
    denied = httpx.MockTransport(lambda _: pytest.fail("no egress"))
    assert send_once(_wire(), timeout_seconds=45, transport=denied).error_class == "deadline"
    assert send_once(_wire(), timeout_seconds=45, transport=denied,
        canonical_cf_long_read=True).error_class == "skipped_policy"
    assert send_once(_wire(), timeout_seconds=45.001, transport=denied,
        canonical_cf_long_read=True, body_admission=lambda:True,
        deadline_alive=lambda:True).error_class == "deadline"
    assert send_once(req(), timeout_seconds=45, transport=denied,
        body_admission=lambda:True, deadline_alive=lambda:True,
        canonical_cf_long_read=True).error_class == "skipped_policy"


@pytest.mark.parametrize("delay,lease_live", ((3,True),(45,True),(3,False)))
def test_long_read_debits_serialization_and_refuses_late_wire(monkeypatch, delay, lease_live):
    tick = SimpleNamespace(now=100.0)
    monkeypatch.setattr(_http,"monotonic",lambda:tick.now)
    def dumps(*args, **kw):
        tick.now += delay
        return json.dumps(*args, **kw)
    monkeypatch.setattr(_http,"json",SimpleNamespace(dumps=dumps,loads=json.loads))
    sent = []
    async def fake_send(_req, seconds, *_args, **_kw):
        sent.append(seconds)
        return WireReply(status_code=200)
    monkeypatch.setattr(_http,"_send",fake_send)
    result = send_once(_wire(),timeout_seconds=45,body_admission=lambda:True,
                       deadline_alive=lambda:lease_live,canonical_cf_long_read=True)
    if delay >= 45 or not lease_live:
        assert not sent and result.delivery_uncertain
    else:
        assert sent == [42] and result.status_code == 200


@pytest.mark.parametrize("limit,delay,expected", ((45,0,45),(45,2,43),(45,4.5,40.5),(45,5,None),(1,2,None)))
def test_exact_production_signed_singleton_requires_consumable_commit_receipt(monkeypatch, limit, delay, expected):
    env, approval, bounds, proofs = fixtures()
    env["SMARTCAMPUS_ASSISTANT_PERSONAL_METER_GATE"] = "personal-canonical-v1"
    proof = {"schema":"ordinary-v1","routes":[r for r in proofs["routes"] if r["provider"]=="cloudflare"]}
    encoded = _encoded(proof)
    env["SMARTCAMPUS_ASSISTANT_PRODUCTION_ATTESTATION"] = encoded
    approval = replace(approval, attestation_sha256=_digest(encoded))
    tick = SimpleNamespace(now=103.0)
    class Runtime:
        def _mark(self, *_args, **_kw):
            return self.lease
        def _personal_launch_ok(self, *_args):
            tick.now += delay
            return self.permit
    monkeypatch.setattr(binding, "ExternalRuntime", Runtime)
    original = binding.production_assistant
    def bound(*args, **kw):
        return original(*args, **kw, monotone=lambda:tick.now)
    monkeypatch.setattr(binding,"production_assistant",bound)
    service, kw = _candidates(monkeypatch, env, approval, bounds, proof, lambda: NOW)
    assert service._canonical_cf_long_read is True
    request = service._routes_factory(**kw)["cloudflare"].build()
    sent = []
    monkeypatch.setattr(binding,"send_once",lambda request, **opts:
        sent.append((request.provider, opts)) or WireReply(status_code=200))
    assert service._send(request, timeout_seconds=45).delivery_uncertain
    runtime = service._hooks_factory()
    runtime.lease = False
    assert runtime.mark(object(),request) is False
    assert service._send(request, timeout_seconds=45).delivery_uncertain and not sent
    runtime.lease,runtime.permit = tick.now+5,True
    assert runtime.mark(object(),request) is None
    got = service._send(request, timeout_seconds=limit)
    assert service._send(request, timeout_seconds=45).delivery_uncertain
    if expected is None:
        assert got.delivery_uncertain and not sent
    else:
        assert got.status_code == 200 and len(sent) == 1 and sent[0][0] == "cloudflare"
        opts = sent[0][1]
        assert opts["canonical_cf_long_read"] is True and opts["timeout_seconds"] == expected
        assert opts["deadline_alive"]()
        runtime.permit = False
        assert not opts["body_admission"]()
