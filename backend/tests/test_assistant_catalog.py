from datetime import datetime, timezone
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

from app.services.assistant.catalog import ServerRouteCatalog, VerifiedCapacity


def row():
    return dict(provider="openrouter", model="z-ai/glm-5.3:free", operator="decart/fp4",
                recipient_id="preview-approved", verified_free=True, privacy_verified=True,
                account_verified=True, max_input_tokens=24_000, context_tokens=30_000,
                max_output_tokens=2_000, valid_until=datetime.fromtimestamp(700, timezone.utc))


def catalog(record=None, *, manifest=True, size=21000):
    row_config = row() if record is None else record
    read = Mock(return_value=[row_config])
    secret = Mock(return_value="synthetic-never-sent")
    proof = VerifiedCapacity("openrouter",row()["model"],row()["operator"],
                             23_000,30_000,2_000,600,lambda _s,_u:size,allow_ordinary=True)
    runner = ServerRouteCatalog(manifest={"preview-approved":proof} if manifest else {},
                                get_secret=secret,read_policies=read,clock=lambda:100,monotone=lambda:10)
    return runner, read, secret


def call(runner, allowed=("preview-approved",), deadline=30):
    return runner(actor="synthetic", prepared=SimpleNamespace(recipient_ids=allowed),
                  system="safe system", user='{"syllabus_text":"entire text"}', deadline=deadline)


def test_exact_recipient_preserves_payload_and_stricter_model_bound():
    c, _, key = catalog()
    route = call(c)["openrouter"]
    request = route.build()
    assert route.policy.max_input_tokens == 23_000
    assert request.payload["messages"][1]["content"] == '{"syllabus_text":"entire text"}'
    assert request.payload["provider"]["only"] == ["decart/fp4"]
    assert request.payload["provider"]["max_price"]["prompt"] == 0
    key.assert_called_once_with("OPENROUTER_API_KEY")


def test_unproved_or_excess_context_does_not_even_read_secret():
    for c, _, key in (catalog({**row(),"operator":"unapproved"}), catalog(size=23001),
                      catalog({**row(),"verified_free":False})):
        assert call(c) == {}
        key.assert_not_called()


def test_no_capability_or_no_consent_or_no_time_never_reads_db_or_secret():
    for manifest, recipients, deadline in ((False,("preview-approved",),30),
                                           (True,(),30),(True,("preview-approved",),9)):
        c, read, key = catalog(manifest=manifest)
        assert call(c,recipients,deadline) == {}
        read.assert_not_called()
        key.assert_not_called()


def test_cloudflare_only_reads_token_for_the_exact_verified_free_account():
    record = {**row(), "provider": "cloudflare", "model": "@cf/zai-org/glm-4.7-flash", "operator": "cloudflare"}
    proof = VerifiedCapacity("cloudflare", record["model"], "cloudflare", 23_000, 30_000, 2_000,
                             600, lambda _s, _u: 1000, allow_ordinary=True)
    for expected, configured, admissible in ((None, "a" * 32, False), ("A" * 32, "a" * 32, False),
                                              ("a" * 32, "b" * 32, False), ("a" * 32, "a" * 32, True)):
        values = {"CLOUDFLARE_API_TOKEN": "synthetic-never-sent", "CLOUDFLARE_ACCOUNT_ID": configured}
        keys = Mock(side_effect=values.get)
        runner = ServerRouteCatalog(manifest={"preview-approved": replace(proof, expected_account_id=expected)},
                                    get_secret=keys, read_policies=lambda _: [record],
                                    clock=lambda: 100, monotone=lambda: 10)
        assert bool(call(runner)) is admissible
        assert any(c.args == ("CLOUDFLARE_API_TOKEN",) for c in keys.call_args_list) is admissible
