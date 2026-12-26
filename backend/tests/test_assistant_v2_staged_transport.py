"""No-network proof of the staged v2 compiler and both shared dispatch denials."""
import asyncio
from dataclasses import replace
from unittest import TestCase, mock

import httpx

from app.services.assistant.contracts import AdmissionError, PromptEnvelope, ROUTES, RoutePolicy, WireRequest
from app.services.assistant.providers import _http, axforge, zai
from app.services.assistant.validate import response_schema

NOW = 100
ADAPTERS = (zai, axforge)
TEST_TOKEN = "synthetic-stage-credential"
TEST_SOURCE = "synthetic source from the controlled fixture"


def _inputs(adapter, size=23_100, max_output=500):
    policy = RoutePolicy(
        adapter.PROVIDER, adapter.MODEL, adapter.OPERATOR, True, True, True,
        80_000, 100_000, 2_000, NOW + 30,
    )
    return policy, PromptEnvelope("return one grounded JSON object", TEST_SOURCE, size, max_output)


def _staged(adapter, *, size=23_100, max_output=500):
    policy, prompt = _inputs(adapter, size=size, max_output=max_output)
    return adapter.build_request(prompt, policy, secret=TEST_TOKEN, now=NOW, schema=response_schema())


class StagedTransportTests(TestCase):
    def setUp(self):
        # This local temporary dictionary entry exercises the compiler only.
        # No real provider account or credential, no network client.
        keys = {a.PROVIDER: frozenset({a.MODEL}) for a in ADAPTERS}
        stage = mock.patch.dict(ROUTES, keys)
        stage.start()
        self.addCleanup(stage.stop)
        self.transport = httpx.MockTransport(self.unreachable)

    def unreachable(self, request):
        self.fail("staged request must not reach the transport")

    def test_both_long_profiles_preserve_full_exact_input_without_egress(self):
        for adapter in ADAPTERS:
            for size in (12_100, 23_100):
                with self.subTest(provider=adapter.PROVIDER, size=size):
                    request = _staged(adapter, size=size)
                    self.assertIs(type(request), _http.StagedV2WireRequest)
                    self.assertEqual(request.prompt.input_tokens, size)
                    self.assertEqual(request.payload["messages"][1]["content"], TEST_SOURCE)
                    self.assertEqual(request.url, adapter.URL)
                    self.assertEqual(request.model, adapter.MODEL)
                    self.assertNotIn(TEST_TOKEN, repr(request))
                    self.assertNotIn(TEST_SOURCE, repr(request))
                    self.assertEqual(_http.send_once(
                        request, timeout_seconds=1, transport=self.transport,
                    ).error_class, "skipped_policy")
                    self.assertEqual(asyncio.run(_http._send(
                        request, 1, self.transport,
                    )).error_class, "skipped_policy")

    def test_neither_env_keys_nor_a_plain_wire_activate_a_provider(self):
        for adapter in ADAPTERS:
            with self.subTest(provider=adapter.PROVIDER):
                stage = _staged(adapter)
                forged = WireRequest(**vars(stage))
                with mock.patch.dict("os.environ", {"ZAI_API_KEY": TEST_TOKEN, "AXFORGE_API_KEY": TEST_TOKEN}):
                    self.assertEqual(_http.send_once(
                        forged, timeout_seconds=1, transport=self.transport,
                    ).error_class, "skipped_policy")
                    self.assertEqual(asyncio.run(_http._send(
                        forged, 1, self.transport,
                    )).error_class, "skipped_policy")
                    with self.assertRaisesRegex(AdmissionError, "route_unverified"):
                        _http.bind_request(**vars(forged), now=NOW)
                # The marker's denial remains even if its provider is edited.
                altered = replace(stage, provider="openrouter")
                self.assertEqual(_http.send_once(altered, timeout_seconds=1, transport=self.transport).error_class,
                                 "skipped_policy")

    def test_reject_host_path_model_header_and_policy_mutations_before_network(self):
        for adapter in ADAPTERS:
            r = _staged(adapter)
            for change in (
                {"url": adapter.URL + "/"}, {"url": adapter.URL + "?opaque=1"},
                {"url": adapter.URL.replace("https://", "http://")},
                {"url": adapter.URL.replace("https://", "https://example.invalid/")},
                {"model": "unknown"},
                {"headers": {**r.headers, "authorization": r.headers["Authorization"]}},
                {"headers": {**r.headers, "Authorization": "Bearer malformed\nkey"}},
                {"headers": {**r.headers, "Content-Type": "text/plain"}},
                {"headers": {**r.headers, "X-Test-Header": "never-send"}},
                {"policy": replace(r.policy, valid_until=NOW)},
                {"policy": replace(r.policy, account_verified=False)},
                {"policy": replace(r.policy, operator="unknown")},
            ):
                with self.subTest(provider=adapter.PROVIDER, fields=tuple(change)), self.assertRaises(AdmissionError):
                    _http.bind_staged_v2_request(**{**vars(r), **change}, now=NOW)

    def test_exact_nested_options_and_canonical_prompt_are_checked_after_build(self):
        for adapter in ADAPTERS:
            r = _staged(adapter, max_output=1)
            specific = ({"thinking": {"type": "enabled"}} if adapter is zai
                        else {"chat_template_kwargs": {"enable_thinking": 0}})
            for change in (
                {"messages": [*r.payload["messages"][:1], {"role":"user", "content":"other synthetic source"}]},
                {"tools": []}, {"stream": 0}, {"max_tokens": True}, {"model": "other"}, specific,
            ):
                with self.subTest(provider=adapter.PROVIDER, fields=tuple(change)), self.assertRaises(AdmissionError):
                    _http.bind_staged_v2_request(**{**vars(r), "payload": {**r.payload, **change}}, now=NOW)

    def test_staged_shared_body_limit_in_bytes_even_for_a_bad_local_token_estimate(self):
        for adapter in ADAPTERS:
            with self.subTest(provider=adapter.PROVIDER):
                policy, prompt = _inputs(adapter)
                prompt = replace(prompt, user="Ω" * 2_097_153)
                with self.assertRaisesRegex(AdmissionError, "invalid_payload"):
                    adapter.build_request(prompt, policy, secret=TEST_TOKEN, now=NOW, schema=response_schema())
