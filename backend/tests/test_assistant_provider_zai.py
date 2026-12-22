import copy
from unittest import TestCase, mock

from app.services.assistant import contracts
from app.services.assistant.providers import zai


def policy(**overrides):
    return contracts.RoutePolicy(**{
        "provider": "zai", "model": "glm-4.7-flash", "operator": "Z.AI",
        "verified_free": True, "privacy_verified": True, "account_verified": True,
        "max_input_tokens": 80_000, "context_tokens": 200_000, "max_output_tokens": 2_000,
        "valid_until": 100,
    } | overrides)


def reply_body(**overrides):
    return {
        "model": "glm-4.7-flash",
        "usage": {"prompt_tokens": 23_000, "completion_tokens": 100, "total_tokens": 23_100},
        "choices": [{
            "index": 0, "finish_reason": "stop",
            "message": {"role": "assistant", "content": "{\"answer\":\"synthetic\"}"},
        }],
    } | overrides


class ZaiAdapterTests(TestCase):
    def setUp(self):
        self.prompt = contracts.PromptEnvelope("JSON OBJECT", "complete synthetic syllabus", 23_000, 2_000)

    def parse(self, status, body, **values):
        return zai.parse_response(contracts.WireReply(status, body, **values), policy())

    def test_no_registration_or_credential_lookup(self):
        with mock.patch.dict(contracts.ROUTES):
            contracts.ROUTES.pop("zai", None)
            with self.assertRaisesRegex(contracts.AdmissionError, "route_unverified"):
                zai.build_request(self.prompt, policy(), secret="test-credential", now=90, schema={"type": "object"})

    def test_build_one_exact_public_standard_api_body_without_tools_or_hidden_history(self):
        with mock.patch.dict(contracts.ROUTES, {"zai": {"glm-4.7-flash"}}), mock.patch.object(zai, "bind_staged_v2_request") as binder:
            zai.build_request(self.prompt, policy(), secret="test-credential", now=90, schema={"type": "object"})
        sent = binder.call_args.kwargs
        self.assertEqual(sent["url"], "https://api.z.ai/api/paas/v4/chat/completions")
        self.assertEqual(sent["payload"], {
            "model": "glm-4.7-flash",
            "messages": [{"role": "system", "content": "JSON OBJECT"},
                         {"role": "user", "content": "complete synthetic syllabus"}],
            "max_tokens": 2_000, "stream": False, "do_sample": False,
            "thinking": {"type": "disabled"},
        })

    def test_pin_proof_secret_and_limits_fail_without_wire_construction(self):
        with mock.patch.dict(contracts.ROUTES, {"zai": {"glm-4.7-flash"}}), mock.patch.object(zai, "bind_staged_v2_request") as binder:
            for proof, secret in (
                (policy(model="glm-4.7-flashx"), "test"),
                (policy(operator="other"), "test"),
                (policy(valid_until=90), "test"),
                (policy(account_verified=False), "test"),
                (policy(max_input_tokens=22_999), "test"),
                (policy(), "invalid\nsecret"),
            ):
                with self.subTest(proof=proof), self.assertRaises(contracts.AdmissionError):
                    zai.build_request(self.prompt, proof, secret=secret, now=90, schema={"type": "object"})
            binder.assert_not_called()

    def test_accepts_200_exact_model_and_retains_provider_counts_without_adding_cache(self):
        body = reply_body()
        body["usage"]["prompt_tokens_details"] = {"cached_tokens": 1_200}
        outcome = self.parse(200, body)
        self.assertEqual((outcome.error_class, outcome.finish_reason), (None, "stop"))
        self.assertEqual((outcome.usage_known, outcome.input_tokens, outcome.output_tokens), (True, 23_000, 100))
        self.assertEqual(outcome.content, "{\"answer\":\"synthetic\"}")

    def test_429_is_not_proof_of_no_generation(self):
        for value in ("1302", "1305", "1308", "1310", "1311", "9999", None):
            with self.subTest(value=value):
                result = self.parse(429, {"error": {"code": value}}, retry_after_seconds=10)
                self.assertTrue(result.delivery_uncertain)
                self.assertEqual(result.error_class, "uncertain")
                self.assertIsNone(result.retry_after_seconds)

    def test_documented_auth_or_insufficient_balance_without_usage(self):
        for status, inner, expected in (
            (401, "1003", "auth"), (403, 1220, "auth"), (429, "1113", "skipped_billing"),
        ):
            with self.subTest(status=status):
                result = self.parse(status, {"error": {"code": inner}})
                self.assertEqual((result.error_class, result.delivery_uncertain), (expected, False))
                # Even an expected machine code does not neutralize a partial receipt.
                self.assertTrue(self.parse(status, {"error": {"code": inner}, "usage": {}}).delivery_uncertain)

    def test_wrong_model_nonzero_charge_and_tool_output_do_not_publish(self):
        for body in (
            reply_body(model="glm-4.7-flashx"), reply_body(cost="0.000001"),
            reply_body(web_search=[{"opaque": "never-return"}]),
        ):
            with self.subTest(body=body):
                result = self.parse(200, body)
                self.assertEqual(result.error_class, "provider_blocked")
                self.assertIsNone(result.content)

    def test_missing_or_mismatched_usage_is_not_a_charge_receipt(self):
        for usage in (
            None, {"prompt_tokens": True, "completion_tokens": 0, "total_tokens": 1},
            {"prompt_tokens": 12_000, "completion_tokens": 50, "total_tokens": 12_051},
        ):
            with self.subTest(usage=usage):
                result = self.parse(200, reply_body(usage=usage))
                self.assertEqual((result.error_class, result.usage_known), ("invalid_output", False))
                self.assertIsNone(result.content)

    def test_bad_json_tools_hidden_reasoning_and_partial_finish_do_not_publish(self):
        mutations = (
            ({"content": "{\"a\":1,\"a\":2}"}, {}),
            ({"content": "\x60\x60\x60json\n{}\n\x60\x60\x60"}, {}),
            ({"tool_calls": [{"id": "never-call"}]}, {}),
            ({"reasoning_content": "never-copy-hidden"}, {}),
            ({}, {"finish_reason": "length"}),
            ({}, {"finish_reason": "sensitive"}),
            ({}, {"finish_reason": "network_error"}),
        )
        for message, choice in mutations:
            with self.subTest(choice=choice, message=message):
                body = copy.deepcopy(reply_body())
                body["choices"][0]["message"].update(message)
                body["choices"][0].update(choice)
                result = self.parse(200, body)
                self.assertIsNotNone(result.error_class)
                self.assertIsNone(result.content)
                self.assertNotIn("never-copy-hidden", repr(result))

    def test_preserves_an_ambiguous_transport_outcome(self):
        result = self.parse(200, reply_body(), delivery_uncertain=True)
        self.assertTrue(result.delivery_uncertain)
        self.assertIsNone(result.content)
