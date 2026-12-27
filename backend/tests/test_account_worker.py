"""No real network, credentials, project, database or identity."""
import json
from uuid import uuid4

import httpx
import pytest

from tools.account_worker import tick

REF = "a" * 20
CONFIG = dict(SC_WORKER_PROJECT=REF, SC_WORKER_APPROVED_PROJECT=REF,
              SC_WORKER_SECRET="sb_secret_" + "x"*30, SC_WORKER_ENABLE="account-worker-held-v1")


@pytest.mark.parametrize("change", [dict(SC_WORKER_PROJECT="b"*20), dict(SC_WORKER_ENABLE=""),
    dict(SC_WORKER_PROJECT="https://example.org"), dict(VERCEL="1"), dict(SC_WORKER_SECRET="bad")])
def test_disabled(change):
    assert tick(CONFIG | change, transport=httpx.MockTransport(lambda _: pytest.fail())) == "disabled"


@pytest.mark.parametrize("case,expected,storage,auth", [
    ("ok","completed",1,1), ("idle","idle",0,0), ("course","held",0,0),
    ("lease","held",0,0), ("foreign","held",0,0), ("scope","held",0,0),
    ("expired","held",0,0), ("storage_down","held",1,0), ("wrong_key","held",1,0),
    ("storage_present","held",1,0), ("deferred","held",1,0), ("auth_missing","held",1,1),
    ("auth_lost","held",1,1), ("lost_ack_reclaim","completed",0,0),
    ("partial","completed",0,1), ("redirect","held",1,0), ("incomplete","held",1,1)])
def test_tick(case,expected,storage,auth):
    owner,job = str(uuid4()),str(uuid4())
    key = "/".join([owner]+[str(uuid4()) for _ in range(3)])+".pdf"
    events=[]
    token=None

    def handle(req):
        nonlocal token
        assert req.url.host==REF+".supabase.co" and req.headers["apikey"]==CONFIG["SC_WORKER_SECRET"]
        args=json.loads(req.content)
        if req.method=="DELETE":
            if req.url.path=="/storage/v1/object/smartcampus-documents":
                assert args=={"prefixes":[key]}
                events.append("storage")
                if case=="redirect":
                    return httpx.Response(307,headers={"location":"https://example.invalid"})
                if case=="storage_down":
                    return httpx.Response(503)
                return httpx.Response(200,json=[dict(name="wrong" if case=="wrong_key" else key)])
            assert req.url.path=="/auth/v1/admin/users/"+owner and args=={"should_soft_delete":False}
            events.append("auth")
            if case=="auth_lost":
                raise httpx.ReadTimeout("synthetic outage")
            return httpx.Response(404 if case=="auth_missing" else 200)
        name=req.url.path.split("/")[-1]
        events.append(name)
        if name=="next_account_cleanup":
            return httpx.Response(200,content=b"null") if case=="idle" else httpx.Response(200,json=job)
        assert args["p_job_id"]==job
        if name=="claim_cleanup":
            token=args["p_lease_token"]
            return httpx.Response(200,json=[dict(job_id=job,target_type="course" if case=="course" else "account",
                state="claimed",owner_key=owner,target_id=owner,lease_token=str(uuid4()) if case=="lease" else token,
                objects=[dict(bucket_id="smartcampus-documents",object_key="foreign/"+key if case=="foreign" else key)])])
        assert args["p_lease_token"]==token
        if name=="account_cleanup_step":
            assert args["p_owner"]==owner and args["p_key"] in (None,key)
            action="storage" if args["p_key"] else "auth"
            if case=="expired":
                action="hold"
            if case=="lost_ack_reclaim" or (case=="partial" and action=="storage"):
                action="absent"
            return httpx.Response(200,json=action)
        return httpx.Response(200,json={
            "verify_account_cleanup_scope":case!="scope",
            "verify_cleanup_storage":case=="lost_ack_reclaim" or (
                events.count("verify_cleanup_storage")==2 and case!="storage_present"),
            "verify_account_cleanup_ready":case!="deferred",
            "complete_cleanup":"unknown" if case=="incomplete" else "completed",
            "fail_cleanup":"failed",
        }[name])
    assert tick(CONFIG,transport=httpx.MockTransport(handle))==expected
    assert events.count("storage")==storage and events.count("auth")==auth
    if auth:
        assert events.index("verify_account_cleanup_ready")<events.index("auth")
    if expected=="completed":
        assert events[-1]=="complete_cleanup"
    if expected=="held" and case!="course":
        assert events[-1]=="fail_cleanup"


@pytest.mark.parametrize("level", ["INFO", "ERROR", "DEBUG"])
@pytest.mark.parametrize("fault", ["auth_response", "auth_timeout", "storage_timeout", "lost_ack"])
def test_private_tick_and_retry(level, fault, caplog, capsys):
    """Capture scheduler output and logger records without printing fixture data."""
    import logging

    job, owner = str(uuid4()), str(uuid4())
    key = "/".join([owner] + [str(uuid4()) for _ in range(3)]) + ".docx"
    marker = "private-provider-diagnostic"
    leases, failures, deletes = [], [], []
    storage, auth = True, True

    def handle(req):
        nonlocal storage, auth
        assert req.extensions["timeout"] == httpx.Timeout(5).as_dict()
        assert req.url.scheme == "https" and req.url.host == REF + ".supabase.co"
        assert req.headers["apikey"] == CONFIG["SC_WORKER_SECRET"]
        body = json.loads(req.content)
        if req.method == "DELETE":
            if req.url.path.startswith("/storage/"):
                assert storage and body == {"prefixes": [key]}
                storage = False
                deletes.append("storage")
                if fault == "storage_timeout":
                    raise httpx.ReadTimeout(marker + key, request=req)
                return httpx.Response(200, json=[{"name": key}])
            assert req.url.path == "/auth/v1/admin/users/" + owner and auth and not storage
            deletes.append("auth")
            if fault == "auth_response" and len(leases) == 1:
                return httpx.Response(503, text=marker, headers={"location": str(req.url)})
            auth = False
            if fault == "auth_timeout":
                raise httpx.ReadTimeout(marker + str(req.url), request=req)
            return httpx.Response(204)
        name = req.url.path.split("/")[-1]
        if name == "next_account_cleanup":
            return httpx.Response(200, json=job)
        if name == "claim_cleanup":
            leases.append(body["p_lease_token"])
            return httpx.Response(200, json=[dict(
                job_id=job, target_type="account", state="claimed", owner_key=owner,
                target_id=owner, lease_token=leases[-1],
                objects=[dict(bucket_id="smartcampus-documents", object_key=key)],
            )])
        assert body["p_job_id"] == job and body["p_lease_token"] == leases[-1]
        if name == "account_cleanup_step":
            action = ("storage" if storage else "absent") if body["p_key"] else ("auth" if auth else "absent")
            return httpx.Response(200, json=action)
        if name == "fail_cleanup":
            failures.append(body["p_error_code"])
            return httpx.Response(200, json="failed")
        if name == "complete_cleanup":
            assert not storage and not auth
            if fault == "lost_ack" and len(leases) == 1:
                raise httpx.ReadTimeout(marker + leases[-1], request=req)
            return httpx.Response(200, json="completed")
        return httpx.Response(200, json={
            "verify_account_cleanup_scope": True,
            "verify_cleanup_storage": not storage,
            "verify_account_cleanup_ready": not storage,
        }[name])

    with caplog.at_level(level):
        first = tick(CONFIG, transport=httpx.MockTransport(handle))
        # Only a new, deliberate scheduler invocation can claim a new lease.
        second = tick(CONFIG, transport=httpx.MockTransport(handle))
        logging.getLogger("httpx").log(getattr(logging, level), "unrelated-control")
    captured = capsys.readouterr()
    output = caplog.text + captured.out + captured.err + repr([r.args for r in caplog.records])
    forbidden = [owner, job, key, marker, CONFIG["SC_WORKER_SECRET"], REF, "/auth/", "/storage/",
                 "/rest/", "https://", *leases]
    leak = any(word in output for word in forbidden)
    control = "unrelated-control" in output
    caplog.clear()
    assert not leak and control
    assert (first, second) == ("held", "completed")
    assert len(set(leases)) == 2 and failures == ["cleanup_dependency_unavailable"]
    assert deletes == (["storage", "auth", "auth"] if fault == "auth_response" else ["storage", "auth"])


def test_http_transport_private_at_info(monkeypatch, caplog, capsys):
    """Exercise HTTPX and HTTP/1.1 parsing against in-memory bytes, never a socket."""
    import logging

    import httpcore

    from backend.app.data.cleanup import CleanupDependencyError
    from tools.account_worker import _Service

    owner, job, lease = (str(uuid4()) for _ in range(3))
    provider = "synthetic-diagnostic"
    frames = [
        b'HTTP/1.1 200 OK\r\nContent-Length: 6\r\n\r\n"auth"',
        (f"HTTP/1.1 503 Unavailable\r\nX-Error: {provider}\r\n"
         f"Content-Length: {len(owner)}\r\n\r\n{owner}").encode(),
    ]
    factory = httpcore.ConnectionPool

    def pool(**kwargs):
        assert kwargs["retries"] == 0
        return factory(network_backend=httpcore.MockBackend(frames), **kwargs)

    monkeypatch.setattr(httpcore, "ConnectionPool", pool)
    with caplog.at_level(logging.INFO), httpx.HTTPTransport(trust_env=False, retries=0) as transport:
        service = _Service(transport, REF, CONFIG["SC_WORKER_SECRET"])
        service.scope = {"p_job_id": job, "p_lease_token": lease}
        service.owner = owner
        with pytest.raises(CleanupDependencyError) as failure:
            service.delete_user(owner)
    std = capsys.readouterr()
    output = caplog.text + std.out + std.err + str(failure.value)
    leak = any(value in output for value in (
        "https://", "/auth/", "/rest/", REF, owner, job, lease, provider, CONFIG["SC_WORKER_SECRET"],
    ))
    caplog.clear()
    assert not leak
