from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.services.assistant.orchestrator import ProviderRoute, RoutingSkip, _production_quota_rejection, run_assistant
from app.services.assistant.contracts import ProviderResult, ROUTES, WireReply, WireRequest
from test_assistant_orchestrator import harness


def run(actions=None, *, omit=(), skips=(), durable=True):
    def make_hooks(base, clock, logs):
        def begin(w):
            if w.provider in skips:
                raise RoutingSkip('skipped_daily_limit')
            return base.begin(w)
        return replace(base, begin=begin,
            mark=(lambda a, w: logs.append(('mark', a))) if durable else None,
            settle_classified=(lambda a, r, definite: logs.append(('classified', a, definite))) if durable else None)
    t = harness(actions, set_hooks=make_hooks)
    routes = {p: r for p, r in t.routes.items() if p not in (*omit, 'groq')}
    result = run_assistant(routes, t.hooks, send=t.sender, monotonic=lambda: t.clock.now, production=True)
    return result, t.logs


def test_priority_is_eligible_order_not_input_order():
    result, _ = run()
    assert result.code == 'completed' and result.attempted == ('gemini',)
    result, logs = run(omit=('gemini',))
    assert result.code == 'completed' and result.attempted == ('cloudflare',)
    assert not any(row[:2] == ('build','gemini') for row in logs)


def test_pre_mark_quota_skip_does_not_charge_or_send():
    result, logs = run(skips=('gemini',))
    assert result.attempted == ('cloudflare',) and ('mark','gemini') not in logs


def test_exact_terminal_quota_can_forward_after_classified_settlement():
    result, logs = run({'gemini': {'status': 429, 'error':'rate_limit', 'body': {'error': {'code':429,'status':'RESOURCE_EXHAUSTED'}}}})
    assert result.code == 'completed' and result.attempted == ('gemini','cloudflare')
    assert logs.index(('classified','gemini',True)) < logs.index(('mark','cloudflare'))


@pytest.mark.parametrize('first', [
    {'status':429,'error':'rate_limit','body':{}},
    {'status':429,'error':'rate_limit','body':{'error':{'code':429,'status':'RESOURCE_EXHAUSTED'},'usageMetadata':{}}},
    {'status':429,'error':'rate_limit','body':{'error':{'code':429,'status':'RESOURCE_EXHAUSTED'}},'charged':True},
    {'status':429,'error':'rate_limit','body':{'error':{'code':429,'status':'RESOURCE_EXHAUSTED','output':'unexpected'}}},
    {'status':503,'error':'provider_unavailable','body':{}},
    {'status':401,'error':'auth'},
    {'send_error':True}, {'wire_uncertain':True},
])
def test_no_second_recipient_after_ambiguous_sent_rejection(first):
    result, logs = run({'gemini':first})
    assert result.attempted == ('gemini',)
    assert ('classified','gemini',False) in logs
    assert ('mark','cloudflare') not in logs


def test_durable_mark_and_settle_required():
    result, logs = run(durable=False)
    assert result.code=='operation_pending' and not result.attempted
    assert not any(x[0]=='send' for x in logs)


def test_at_most_two_actual_dispatches():
    result, logs = run({'gemini':{'status':429,'error':'rate_limit','body':{'error':{'code':429,'status':'RESOURCE_EXHAUSTED'}}},
                        'cloudflare':{'status':429,'error':'rate_limit','body':{'success':False,'result':None,'errors':[{'code':3036}]}}})
    assert result.attempted==('gemini','cloudflare')
    assert not any(x[:2]==('mark','openrouter') for x in logs)


@pytest.mark.parametrize('provider,body', [
    ('gemini', {'error':{'code':429,'status':'RESOURCE_EXHAUSTED','details':[{'usageMetadata':{'totalTokenCount':100}}]}}),
    ('gemini', {'error':{'code':429.0,'status':'RESOURCE_EXHAUSTED'}}),
    ('gemini', {'error':{'code':429,'status':'RESOURCE_EXHAUSTED','details':[{'reason':'BILLING_DISABLED'}]}}),
    ('cloudflare', {'success':False,'errors':[{'code':3036,'message':{'output_tokens':120}}]}),
    ('cloudflare', {'success':False,'errors':[{'code':3036}],'messages':[{'choices':[]}]}),
    ('axforge', {'error':{'code':'rate_limit_error','param':{'usage':{'total_tokens':52}}}}),
])
def test_ambiguous_nested_receipt_fails_closed(provider,body):
    assert not _production_quota_rejection(WireReply(429,body), ProviderResult(provider,'m',error_class='rate_limit'))


def test_normalized_partial_meter_without_known_flag_is_not_terminal():
    assert not _production_quota_rejection(WireReply(429,{'error':{'code':429,'status':'RESOURCE_EXHAUSTED'}}),
        ProviderResult('gemini','m',error_class='rate_limit',input_tokens=10))


def test_axforge_ranked_before_openrouter_when_both_are_admitted(monkeypatch):
    # The installed catalogue still has no AxForge route. This is a pure
    # synthetic fixture, not a registration or ordinary-data authorization.
    monkeypatch.setitem(ROUTES,'axforge',frozenset({'qwen3.8-27b'}))
    trial=harness(set_hooks=lambda base,clock,logs: replace(base,mark=lambda *_:None,settle_classified=lambda *_:None))
    other=trial.routes['openrouter']
    policy=replace(other.policy,provider='axforge',model='qwen3.8-27b')
    ax=ProviderRoute(policy,other.prompt,lambda:WireRequest('axforge',policy.model,'https://local.invalid/',{}, {},policy,other.prompt),
                     lambda wire,p:ProviderResult('axforge',p.model,finish_reason='stop',content='{"status":"missing"}'))
    result=run_assistant({'openrouter':other,'axforge':ax},trial.hooks,send=lambda *_a,**_k:WireReply(200),monotonic=lambda:0,production=True)
    assert result.code=='completed' and result.attempted==('axforge',)


def test_false_settlement_ack_never_authorizes_second_recipient():
    trial=harness({'gemini':{'status':429,'error':'rate_limit','body':{'error':{'code':429,'status':'RESOURCE_EXHAUSTED'}}}},
        set_hooks=lambda base,clock,logs:replace(base,mark=lambda *a: None,settle_classified=lambda *a:False))
    routes={p:r for p,r in trial.routes.items() if p!='groq'}
    result=run_assistant(routes,trial.hooks,send=trial.sender,monotonic=lambda:0,production=True)
    assert result.code=='operation_pending' and result.attempted==('gemini',)
    assert not any(x[:2]==('send','cloudflare') for x in trial.logs)


@pytest.mark.parametrize('wire,result', [
    (WireReply(429.0,{'error':{'code':429,'status':'RESOURCE_EXHAUSTED'}}),ProviderResult('gemini','m',error_class='rate_limit')),
    (WireReply(429,{'error':{'code':429,'status':'RESOURCE_EXHAUSTED'}},delivery_uncertain=None),ProviderResult('gemini','m',error_class='rate_limit')),
    (WireReply(429,{'error':{'code':429,'status':'RESOURCE_EXHAUSTED'}}),ProviderResult('gemini','m',error_class='rate_limit',usage_known=None)),
    (WireReply(429,{'error':{'code':429,'status':'RESOURCE_EXHAUSTED'}}),ProviderResult('gemini','m',error_class='rate_limit',delivery_uncertain=0)),
])
def test_exact_transport_and_normalized_types(wire,result):
    assert not _production_quota_rejection(wire,result)


@pytest.mark.parametrize("primary_marked", [True, False])
def test_production_ax_is_only_a_first_physical_route(monkeypatch, primary_marked):
    monkeypatch.setitem(ROUTES,'axforge',frozenset({'qwen3.8-27b'}))
    def configure(base,clock,logs):
        def begin(w):
            if w.provider=="cloudflare" and not primary_marked:
                raise RoutingSkip("skipped_daily_limit")
            return base.begin(w)
        return replace(base,begin=begin,mark=lambda *_:None,settle_classified=lambda *_:None)
    trial=harness({'cloudflare':{'status':429,'error':'rate_limit','body':
        {'success':False,'result':None,'errors':[{'code':3036}]} }},set_hooks=configure)
    other=trial.routes["openrouter"]
    policy=replace(other.policy,provider="axforge",model="qwen3.8-27b")
    ax=ProviderRoute(policy,other.prompt,lambda:WireRequest("axforge",policy.model,"https://local.invalid/",
           {},{},policy,other.prompt),
           lambda wire,p:ProviderResult("axforge",p.model,error_class="rate_limit"))
    def sender(w,**kw):
        return WireReply(429,{"error":{"code":"rate_limit_error"}}) if w.provider=="axforge" else trial.sender(w,**kw)
    routes={"cloudflare":trial.routes["cloudflare"],"axforge":ax,"openrouter":other}
    out=run_assistant(routes,trial.hooks,send=sender,monotonic=lambda:0,production=True)
    if primary_marked:
        assert "axforge" not in out.attempted and ("axforge","skipped_policy") in out.skipped
    else:
        assert out.attempted==("axforge",) and out.code=="rate_limit"
