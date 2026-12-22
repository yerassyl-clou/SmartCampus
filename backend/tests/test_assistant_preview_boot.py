from unittest.mock import Mock

import pytest

from backend.app.routes.v2.application import _bind_hosted_preview_assistant
from backend.app.services.assistant import preview_binding, preview_binding_v2

V1 = "SMARTCAMPUS_ASSISTANT_PREVIEW_GATE"
V2 = "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE"
REVOKE = "SMARTCAMPUS_ASSISTANT_PREVIEW_REVOKE_GATE"


@pytest.fixture
def factories(monkeypatch):
    old = Mock(return_value=object())
    new = Mock(return_value=object())
    revoke = Mock(return_value=object())
    monkeypatch.setattr(preview_binding, "preview_assistant", old)
    monkeypatch.setattr(preview_binding, "preview_revocation_assistant", revoke)
    monkeypatch.setattr(preview_binding_v2, "preview_assistant_v2", new)
    return old, new, revoke


def test_preview_defaults_off_and_non_preview_never_mounts(factories):
    assert _bind_hosted_preview_assistant({"VERCEL_ENV": "preview"}) is None
    assert _bind_hosted_preview_assistant({"VERCEL_ENV": "production", V2: "yes"}) is None
    for call in factories:
        call.assert_not_called()


def test_legacy_v1_only_when_v2_flag_absent(factories):
    old, new, revoke = factories
    env = {"VERCEL_ENV": "preview", V1: "v1"}
    assert _bind_hosted_preview_assistant(env) is old.return_value
    old.assert_called_once_with(env)
    new.assert_not_called()
    revoke.assert_not_called()


@pytest.mark.parametrize("flag", ["", "malformed", "protected-synthetic-v2"])
def test_v2_failure_or_double_configuration_never_falls_back(factories, flag):
    old, new, revoke = factories
    new.return_value = None
    env = {"VERCEL_ENV": "preview", V1: "v1", V2: flag, REVOKE: "r"}
    assert _bind_hosted_preview_assistant(env) is revoke.return_value
    new.assert_called_once_with(env)
    old.assert_not_called()
    revoke.assert_called_once_with(env)


def test_explicit_v2_uses_exact_composed_service(factories):
    old, new, revoke = factories
    env = {"VERCEL_ENV": "preview", V2: "protected-synthetic-v2", REVOKE: "r"}
    assert _bind_hosted_preview_assistant(env) is new.return_value
    new.assert_called_once_with(env)
    old.assert_not_called()
    revoke.assert_not_called()
