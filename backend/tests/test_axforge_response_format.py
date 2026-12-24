"""Closed-format regression: all provider responses are synthetic; no sockets."""
import json
import logging

import pytest

from backend.app.services.assistant import phase2_axforge_preview as canary
from backend.app.services.assistant import axforge_public_delivery as public
from backend.app.services.assistant.axforge_response_format import closed_response_object
from backend.app.services.assistant.contracts import WireReply
from backend.app.services.assistant.diagnostics import capture_preview_diagnostics

QUOTE = "Final line: The capstone is a folded river basin poster."
LINE = "Map exercise counts for twenty-five percent."
JSON_CANARY = json.dumps({"quote": QUOTE})
JSON_PUBLIC = json.dumps({"quotes":[{"slot":"S2","quote":LINE}]})
WIRE = public.SealedWire(b"synthetic", "fixture", 1000, 128, 12,
                         (("S2", "Assessment: "+LINE+" Final review counts separately."),))


def envelope(raw, *, model=canary.WIRE_ALIAS, message=None, choice=None, usage=None, **extra):
    msg = {"role":"assistant","content":raw,**(message or {})}
    item = {"finish_reason":"stop","message":msg,**(choice or {})}
    return WireReply(200,{"model":model,"usage":usage or
                 {"prompt_tokens":53,"completion_tokens":20,"total_tokens":73},
                 "choices":[item],**extra})


def fence(value, language="json", newline="\n"):
    return "```"+language+newline+value+newline+"```"


@pytest.mark.parametrize("raw",[JSON_CANARY," \r\n"+JSON_CANARY+"\t",
    fence(JSON_CANARY),fence(JSON_CANARY,""),fence(JSON_CANARY,newline="\r\n"),
    QUOTE," \r\n"+QUOTE+"\t"])
def test_canary_closed_positive_exact_quote(raw):
    assert canary._classify(envelope(raw),QUOTE,canary.WIRE_ALIAS)==(True,53,20)


@pytest.mark.parametrize("raw",[
    "Here is the quote: "+QUOTE, QUOTE+" Extra.", QUOTE+"\n"+QUOTE,
    fence(QUOTE), fence(JSON_CANARY)+" trailing", "prefix "+fence(JSON_CANARY),
    fence(fence(JSON_CANARY)), fence(JSON_CANARY,"python"),
    '\u00a0'+JSON_CANARY, JSON_CANARY+"\n{}",
    '{"quote":"wrong","quote":'+json.dumps(QUOTE)+'}',
    json.dumps({"quote":QUOTE,"extra":"x"}), json.dumps({"quote":"prefix "+QUOTE}),
    json.dumps({"quote":QUOTE.replace("poster","map")}), json.dumps(QUOTE),
    '{"quote":NaN}', '[{"quote":'+json.dumps(QUOTE)+'}]',
    '{"quote":'+json.dumps(QUOTE), "\x00"+JSON_CANARY,
])
def test_canary_never_extracts_from_untrusted_prose_or_malformed(raw):
    assert canary._classify(envelope(raw),QUOTE,canary.WIRE_ALIAS)==(False,53,20)


@pytest.mark.parametrize("message,choice",[
    ({"refusal":"No"},{}),({"function_call":{}},{}),({"tool_calls":[{}]},{}),
    ({"reasoning_content":"hidden"},{}),({"thinking":"hidden"},{}),
    ({"error":None},{}),({"role":"user"},{}),({},{"finish_reason":"length"}),
    ({},{"error":None}),({"thinking":0},{}),({"tool_calls":""},{})
])
def test_canary_raw_exact_cannot_bypass_outer_envelope(message,choice):
    assert canary._classify(envelope(QUOTE,message=message,choice=choice),QUOTE,canary.WIRE_ALIAS)==(False,53,20)


@pytest.mark.parametrize("reply",[
    envelope(QUOTE,model="wrong"),envelope(QUOTE,error=None),
    envelope(QUOTE,usage={"prompt_tokens":53,"completion_tokens":20,"total_tokens":74}),
    envelope(QUOTE,usage={"prompt_tokens":53,"completion_tokens":20,"total_tokens":73,
                         "completion_tokens_details":{"reasoning_tokens":1}}),
    WireReply(200.0,envelope(QUOTE).body),WireReply(200,envelope(QUOTE).body,error_class="unavailable"),
    envelope(QUOTE,cost=1),WireReply(503),
])
def test_canary_invalid_wire_or_usage_remains_unknown(reply):
    assert canary._classify(reply,QUOTE,canary.WIRE_ALIAS)==(False,None,None)


@pytest.mark.parametrize("raw",[JSON_PUBLIC,fence(JSON_PUBLIC),fence(JSON_PUBLIC,""),"\n"+fence(JSON_PUBLIC)+"\t"])
def test_public_only_closed_structured_exact_source_citation(raw):
    result=public.certify_response(envelope(raw),WIRE)
    # A literal excerpt is safe but does not cover the entire reviewed section.
    assert (result.outcome,result.input_tokens,result.output_tokens)==("partial",53,20)
    assert result.citations==(public.CertifiedCitation("S2",LINE),)


def test_public_complete_reviewed_section_is_grounded():
    full = WIRE.allowed_spans[0][1]
    raw = json.dumps({"quotes": [{"slot": "S2", "quote": full}]})
    result = public.certify_response(envelope(raw), WIRE)
    assert result == public.VendorResult("grounded", 53, 20, (public.CertifiedCitation("S2", full),))


@pytest.mark.parametrize("raw",[
    LINE,fence(LINE),JSON_PUBLIC+" extra","prefix "+fence(JSON_PUBLIC),
    fence(fence(JSON_PUBLIC)),fence(JSON_PUBLIC,"python"),
    '{"quotes":[{"slot":"S2","slot":"S1","quote":'+json.dumps(LINE)+'}]}',
    json.dumps({"quotes":[{"slot":"S1","quote":LINE}]}),
    json.dumps({"quotes":[{"slot":"S2","quote":"prefix "+LINE}]}),
    json.dumps({"quotes":[{"slot":"S2","quote":LINE,"extra":"x"}]}),
    json.dumps({"quotes":[{"slot":"S2","quote":LINE},{"slot":"S2","quote":LINE}]}),
    '{"quotes":[{"slot":"S2","quote":NaN}]}',
    json.dumps({"quotes":[{"slot":"S2","quote":LINE}],"extra":"x"}),
    json.dumps({"quotes":[]}),
])
def test_public_remains_strict_slot_schema_exact_quote_and_no_raw_line(raw):
    result=public.certify_response(envelope(raw),WIRE)
    assert result==public.VendorResult("invalid",53,20)


@pytest.mark.parametrize("kwargs",[
    {"message":{"refusal":"No"}},{"message":{"function_call":{}}},
    {"message":{"tool_calls":[{}]}},{"message":{"reasoning_content":"hidden"}},
    {"message":{"thinking":0}},{"message":{"error":None}},{"choice":{"error":None}},
])
def test_public_fence_never_bypasses_forbidden_side_channel(kwargs):
    assert public.certify_response(envelope(fence(JSON_PUBLIC),**kwargs),WIRE)==public.VendorResult("uncertain")


def test_closed_parser_strict_nested_duplicates_and_nonfinite():
    for raw in ('{"a":{"x":1,"x":2}}','{"a":[Infinity]}','{}\n{}','\u00a0{}',fence("{}")+"extra"):
        with pytest.raises(ValueError):
            closed_response_object(raw,max_chars=4000)


def test_diagnostics_are_closed_request_local_labels_only(caplog):
    caplog.set_level(logging.WARNING)
    sentinel="PRIVATE_CONTENT_MUST_NEVER_BE_LOGGED"
    canary._classify(envelope(sentinel),QUOTE,canary.WIRE_ALIAS)
    assert not caplog.records
    with capture_preview_diagnostics():
        canary._classify(envelope(sentinel),QUOTE,canary.WIRE_ALIAS)
        canary._classify(envelope(json.dumps({"quote":sentinel})),QUOTE,canary.WIRE_ALIAS)
        canary._classify(envelope(json.dumps({"quote":QUOTE,"extra":sentinel})),QUOTE,canary.WIRE_ALIAS)
    assert "answer_json_invalid" in caplog.text
    assert "quote_location_rejected" in caplog.text
    assert "answer_schema_invalid" in caplog.text
    assert sentinel not in caplog.text and QUOTE not in caplog.text
