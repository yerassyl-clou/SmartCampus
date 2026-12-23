from asyncio import run
import ssl

import pytest

from app.services.assistant.providers._canonical_tls import CanonicalWriteFence, NoCanonicalWire


class Wire:
    def __init__(self, during_tls=lambda: None):
        self.during_tls = during_tls
        self.bytes = []

    async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        self.during_tls()
        return self

    async def write(self, data, timeout=None):
        self.bytes.append(data)


def test_header_and_body_require_current_live_binding_after_tls():
    alive = True
    wire = Wire()
    gate = CanonicalWriteFence(wire, lambda: alive, lambda: True)

    async def test():
        nonlocal alive
        await gate.start_tls(ssl.create_default_context(), server_hostname="api.cloudflare.com")
        await gate.write(b"headers")
        alive = False
        with pytest.raises(NoCanonicalWire):
            await gate.write(b"body")

    run(test())
    assert wire.bytes == [b"headers"]


def test_lease_can_expire_during_tls_before_any_authorization_bytes():
    alive = True

    def expire():
        nonlocal alive
        alive = False

    wire = Wire(expire)
    gate = CanonicalWriteFence(wire, lambda: True, lambda: alive)

    async def test():
        await gate.start_tls(ssl.create_default_context(), server_hostname="api.cloudflare.com")
        with pytest.raises(NoCanonicalWire):
            await gate.write(b"Authorization: fixture sentinel")

    run(test())
    assert wire.bytes == []


def test_wrong_tls_destination_never_hits_handshake():
    wire = Wire(lambda: pytest.fail("unknown destination receives no handshake"))
    gate = CanonicalWriteFence(wire, lambda: True, lambda: True)
    with pytest.raises(NoCanonicalWire):
        run(gate.start_tls(ssl.create_default_context(), server_hostname="else.invalid"))


def test_pre_tls_plaintext_never_leaves_stream():
    wire = Wire()
    gate = CanonicalWriteFence(wire, lambda: True, lambda: True)
    with pytest.raises(NoCanonicalWire):
        run(gate.write(b"Authorization: fixture sentinel"))
    assert wire.bytes == []


@pytest.mark.parametrize("lag_during_tls", (False, True))
def test_real_httpcore_header_and_body_path_without_network(monkeypatch, lag_during_tls):
    from dataclasses import replace
    import time

    import httpcore

    from app.services.assistant.providers._http import send_once
    from app.services.assistant.providers.cloudflare import build_request
    from test_assistant_cloudflare import _policy, _prompt, FIXTURE_ACCOUNT, FIXTURE_KEY

    active = True

    class FakePeer(Wire):
        async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
            nonlocal active
            assert ssl_context.check_hostname and ssl_context.verify_mode == ssl.CERT_REQUIRED
            assert server_hostname == "api.cloudflare.com"
            if lag_during_tls:
                active = False
            return self

        async def read(self, max_bytes, timeout=None):
            return b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}"

        async def aclose(self):
            return None

        def get_extra_info(self, info):
            return None

    peer = FakePeer()

    class FakeBackend:
        async def connect_tcp(self, host, port, **kwargs):
            assert host == "api.cloudflare.com" and port == 443
            return peer

    monkeypatch.setattr(httpcore, "AnyIOBackend", FakeBackend)
    now = int(time.time())
    request = build_request(_prompt(), replace(_policy(), valid_until=now+60),
                            secret=FIXTURE_KEY, now=now, account_id=FIXTURE_ACCOUNT)
    reply = send_once(request, timeout_seconds=2, body_admission=lambda: active, deadline_alive=lambda: active)
    written = b"".join(peer.bytes)
    if lag_during_tls:
        assert reply.delivery_uncertain and not written
    else:
        assert reply.status_code == 200
        assert b"Authorization:" in written and FIXTURE_KEY.encode() in written and b"syllabus_text" in written
