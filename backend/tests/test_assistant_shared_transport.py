import asyncio
from dataclasses import replace
import time
import httpx
import pytest

from app.services.assistant.contracts import AdmissionError, PromptEnvelope, RoutePolicy, WireReply, require_policy
from app.services.assistant.providers._http import bind_request, parse_openai, send_once, strict_json
from app.services.assistant.providers.openrouter import parse_response as parse_openrouter

MODEL = "z-ai/glm-5.3:free"
URL = "https://openrouter.ai/api/v1/chat/completions"
P = PromptEnvelope("test rules", '{"syllabus_text":"synthetic"}', 21000, 2000)
POL = RoutePolicy("openrouter", MODEL, "operator", True, True, True, 30000, 34000, 2000, int(time.time()) + 3600)
PAYLOAD = {"model": MODEL, "provider": {"only": ["operator"], "allow_fallbacks": False, "require_parameters": True},
           "transforms": [], "messages": [{"role":"system","content":P.system},{"role":"user","content":P.user}],
           "max_tokens": 2000, "stream": False, "temperature": 0.1,
           "reasoning": {"effort": "low", "exclude": True},
           "response_format": {"type": "json_schema"}}
PAYLOAD["provider"].update({"data_collection": "deny", "zdr": True,
                            "max_price": {"prompt":0,"completion":0,"request":0,"image":0}})


def req(**changes):
    base = dict(provider="openrouter", model=MODEL, url=URL, headers={"Authorization": "Bearer test-fake"},
                payload=PAYLOAD, policy=POL, prompt=P)
    base.update(changes)
    return bind_request(**base)


def mocked(transform, request=None):
    seen = []
    def handler(r):
        seen.append(r)
        return transform(r)
    result = send_once(request or req(), timeout_seconds=1, transport=httpx.MockTransport(handler))
    return result, len(seen)


@pytest.mark.parametrize("field,value", [
    ("privacy_verified", False), ("verified_free", False), ("account_verified", False),
    ("valid_until", 0), ("max_input_tokens", 20000), ("context_tokens", 22999),
    ("max_output_tokens", 1999), ("operator", ""), ("model", "paid"), ("max_input_tokens", True),
])
def test_admission_closed(field,value):
    with pytest.raises(AdmissionError):
        req(policy=replace(POL, **{field: value}))


def test_verified_larger_than_profile_is_allowed():
    require_policy(POL, replace(P, input_tokens=28000), provider="openrouter", models=(MODEL,))


@pytest.mark.parametrize("url", ["http://openrouter.ai/api/v1/chat/completions", URL+"?x=1", URL+"#", URL+"/",
                                 "https://openrouter.ai.example.invalid/api/v1/chat/completions"])
def test_fixed_destination(url):
    with pytest.raises(AdmissionError):
        req(url=url)


def test_absent_binding_or_wrong_model_never_sends():
    r = replace(req(), policy=None)
    result, sent = mocked(lambda _: pytest.fail("no I/O allowed"), r)
    assert result.error_class == "skipped_policy" and sent == 0


def test_no_cross_provider_auth_headers():
    with pytest.raises(AdmissionError):
        req(headers={"x-goog-api-key":"fake", "Authorization":"Bearer test"})


def test_openrouter_must_disable_routing_and_truncation():
    for field, value in (("transforms", ["middle-out"]), ("plugins", []), ("models", ["a", "b"])):
        with pytest.raises(AdmissionError):
            req(payload={**PAYLOAD,field:value})


def test_dispatch_rechecks_exact_approved_document_on_wire():
    r = req()
    payload = {**r.payload, "messages": [r.payload["messages"][0], {"role":"user","content":"other synthetic text"}]}
    result, sent = mocked(lambda _: pytest.fail("no I/O allowed"), replace(r, payload=payload))
    assert result.error_class == "skipped_policy" and sent == 0


def test_dispatch_rechecks_route_price_and_privacy():
    r = req()
    for field, changed in (("zdr", False), ("max_price", {"prompt": 1})):
        payload = {**r.payload, "provider": {**r.payload["provider"], field: changed}}
        result, sent = mocked(lambda _: pytest.fail("no I/O allowed"), replace(r, payload=payload))
        assert result.error_class == "skipped_policy" and sent == 0


@pytest.mark.parametrize("status,body,headers,error,uncertain", [
    (307,{},{"location":"https://example.invalid"}, "uncertain", True),
    (429,{"error":{"code":429}},{}, "rate_limit", False),
    (429,{},{"retry-after":"5"}, "uncertain",True),
    (429,{},{},"uncertain",True),
    (403,{"error":{"code":"content_filter"}},{},"provider_blocked",False),
    (401,{"error":{"code":401}},{},"auth",False),
    (500,{},{},"uncertain",True),
    (400,{},{},"uncertain",True),
])
def test_classifies_exactly_one_request(status,body,headers,error,uncertain):
    wire, sends = mocked(lambda _: httpx.Response(status,json=body,headers=headers))
    result = parse_openrouter(wire, POL)
    assert (sends,result.error_class,result.delivery_uncertain) == (1,error,uncertain)
    assert result.content is None


def test_invalid_json_response_and_nan_rejected():
    for text in ('{"x":1,"x":3}', '{"x":NaN}', '[]', '{"":22}'):
        with pytest.raises(ValueError):
            strict_json(text)
    result, count = mocked(lambda _: httpx.Response(200,content=b"{}"*100000))
    assert count == 1 and result.error_class == "invalid_output"


def test_ambiguous_read_timeout_disallows_retry_and_hides_raw_cause():
    def handler(_):
        raise httpx.ReadTimeout("contains synthetic private words")
    result, count = mocked(handler)
    assert count == 1 and result.delivery_uncertain
    assert "private" not in repr(result)


def test_normalized_usage_includes_reasoning_exactly_once():
    raw = {"model": MODEL, "choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"{}",
           "reasoning":"do not show"}}], "usage":{"prompt_tokens":17,"completion_tokens":8,
           "completion_tokens_details":{"reasoning_tokens":6}}}
    parsed = parse_openai(WireReply(200,raw),provider="openrouter",model=MODEL)
    assert (parsed.content,parsed.usage_known,parsed.input_tokens,parsed.output_tokens,parsed.reasoning_tokens) == ("{}",True,17,8,6)
    assert "do not show" not in repr(parsed)
    raw["choices"][0]["finish_reason"] = "length"
    parsed = parse_openai(WireReply(200,raw),provider="openrouter",model=MODEL)
    assert parsed.error_class and parsed.content is None and parsed.usage_known


def test_one_operation_timeout_caps_slow_stream():
    class Drip(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'{"x":"'
            await asyncio.sleep(.08)
            yield b'"}'
    seen = []
    async def handler(r):
        seen.append(r)
        return httpx.Response(200, stream=Drip())
    reply = send_once(req(), timeout_seconds=.02, transport=httpx.MockTransport(handler))
    assert len(seen) == 1 and reply.delivery_uncertain


def test_canonical_lease_denied_before_transport_reads_body():
    checks = iter([True, False])
    async def handler(_):
        pytest.fail("HTTP handler must not see a body after its canonical lease expired")
    got = send_once(req(), timeout_seconds=1, transport=httpx.MockTransport(handler),
                    body_admission=lambda: next(checks))
    assert got.delivery_uncertain and got.error_class == "uncertain"


def test_canonical_lease_presents_exact_validated_body_once():
    bodies = []
    async def handler(request):
        data = await request.aread()
        assert int(request.headers["content-length"]) == len(data)
        bodies.append(strict_json(data))
        return httpx.Response(200, json={})
    got = send_once(req(), timeout_seconds=1, transport=httpx.MockTransport(handler), body_admission=lambda: True)
    assert got.status_code == 200 and bodies == [PAYLOAD]
