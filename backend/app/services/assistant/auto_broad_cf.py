"""Internal broad Auto child: existing verified canonical CF-only route.

No new authority, credential, route catalog, provider adapter, retry or
history writer. Optional-provider selection is deliberately not consulted.
"""
import os

from ...routes.v2.assistant import AssistantFailure, AssistantStatus, get_assistant_service
from ...data.assistant_auto_pin import AutoSourcePin, auto_source_pin
from ...data.assistant_release_pg import ReleaseSequencePin
from .providers.cloudflare import MODEL


def _cf_notice(issue,*,production):
    notices=getattr(issue,"_approved_notices",None)
    if type(notices) is not dict or len(notices)!=1:
        return False
    from ...data.assistant_pg import RecipientNotice
    recipient,notice=next(iter(notices.items()))
    if type(notice) is not RecipientNotice:
        return False
    return ((not production or recipient=="cloudflare.glm47.flash.production-v1")
            and (notice.provider,notice.model,notice.operator)==("cloudflare",MODEL,"cloudflare"))


def _already_verified_resolver(request,actor):
    # Bypass normal production optional AxForge selection at resolution,
    # not merely after a potentially different sender is constructed.
    if getattr(request.app.state,"bound_syllabus_assistant",None) is not None:
        return None
    from .production_runtime import ProductionRuntimeAdapter
    adapter=getattr(request.app.state,"production_syllabus_runtime",None)
    if adapter is not None:
        return adapter.resolve(os.environ) if type(adapter) is ProductionRuntimeAdapter else None
    from .production_bootstrap import resolve_production
    return resolve_production(os.environ,actor,ordinary_only=True)


def _known_local_denial(service,actor):
    # Same independent revocation-only positive evidence as the existing
    # ProductionApprovalResolver.ask pre-dispatch unavailable lane.
    from .production_binding import ProductionRevocationAssistant
    try:
        revoke=service._revoke(actor)
        if type(revoke) is ProductionRevocationAssistant:
            status=revoke.status(actor=actor)
            if (type(status) is AssistantStatus and status.available is False
                    and status.used is not None and status.consent.has_unrevoked is True):
                return "assistant_unavailable"
    except Exception:
        pass
    return "assistant_disabled"


def ask_auto_cf_only(request,*,actor,key,thread_id,payload):
    return _ask_cf(request,actor=actor,key=key,thread_id=thread_id,payload=payload,broad_only=True)


def ask_auto_primary_cf(request,*,actor,key,thread_id,payload):
    """Nightly Auto: exact canonical CF only, including finite public intents."""
    if os.getenv("VERCEL_ENV")!="production":
        raise AssistantFailure("assistant_disabled")
    return _ask_cf(request,actor=actor,key=key,thread_id=thread_id,payload=payload,broad_only=False)


def _ask_cf(request,*,actor,key,thread_id,payload,broad_only):
    pin=auto_source_pin.get()
    if (type(pin) is not AutoSourcePin or broad_only and pin.broad_cf_only is not True or str(pin.owner)!=str(actor) or
            (pin.child,pin.thread,pin.document)!=(key,thread_id,payload.document_id)):
        raise AssistantFailure("assistant_disabled")
    if os.getenv("VERCEL_ENV")=="production":
        from .production_binding import _ProductionService
        from .release_resolver import ProductionApprovalResolver
        from .production_runtime import _RequestApprovalResolver
        from .standing_runtime_v2 import StandingProductionResolver
        service=_already_verified_resolver(request,actor)
        if type(service) not in (ProductionApprovalResolver,_RequestApprovalResolver,StandingProductionResolver):
            raise AssistantFailure("assistant_disabled")
        issue=service._issue(actor)
        # Exactly the existing signed host, source, consent, personal meter,
        # single CF recipient path (including standing V2). A mixed notice
        # or optional-provider wrapper is no authority for broad Auto.
        if (type(issue) is not _ProductionService or not _cf_notice(issue,production=True)
                or issue._enabled is not True or issue._production_scope is not True
                or issue._canonical_cf_long_read is not True or issue._shared_meter is not True
                or type(issue._release_pin) is not ReleaseSequencePin):
            raise AssistantFailure(_known_local_denial(service,actor))
        return issue.ask(actor=actor,key=key,thread_id=thread_id,payload=payload)
    # Only the existing exact isolated compact CF QA fixture; not arbitrary
    # nonproduction/synthetic/fixture authority. Native prepared and mark
    # gates still require that fixture's exact source, actor and question.
    from .preview_binding_v2 import _DiagnosedFixtureAssistant
    from .preview_fixture_v2 import PreviewV2FixtureGuard
    issue=get_assistant_service(request,actor)
    if (type(issue) is not _DiagnosedFixtureAssistant or not _cf_notice(issue,production=False)
            or issue._preview_cf_compact is not True or issue._v2 is not True
            or issue._production_scope is not False or issue._enabled is not True
            or type(issue._fixture_guard) is not PreviewV2FixtureGuard
            or not issue._fixture_guard.allows_question(str(actor),payload)):
        raise AssistantFailure("assistant_disabled")
    return issue.ask(actor=actor,key=key,thread_id=thread_id,payload=payload)
