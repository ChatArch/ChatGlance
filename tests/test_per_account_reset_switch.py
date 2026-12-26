"""Legacy flags are never a route to redeeming a credit."""
import json

import pytest

from chatenv import EnvStore, get_paths
from chatglance.config import ChatGlanceConfig, collection_settings
from chatglance import codex_collector as collector
from test_reset_control import control as control, request, form, POLICIES

LEGACY = 'CHATGLANCE_ACCOUNT_LIMITS_RESET_EXECUTE'


def test_provider_has_no_persistent_global_execution_switch(tmp_path):
    assert not hasattr(ChatGlanceConfig, LEGACY)
    assert 'execute_resets' not in collection_settings(home=tmp_path)


def test_unmigrated_legacy_state_fails_closed_instead_of_enabling_accounts(tmp_path):
    EnvStore(get_paths(tmp_path).envs_dir).save_active(ChatGlanceConfig, {
        LEGACY: 'false', POLICIES: json.dumps({'one': {'enabled': True}}),
    })
    with pytest.raises(ValueError, match='migrat'):
        collection_settings(home=tmp_path)


@pytest.mark.parametrize("override", [None, False])
def test_existing_switches_cannot_enable_a_regular_scan(tmp_path, monkeypatch, override):
    calls = []
    def payload(name, timeout, **kw):
        calls.append((name, kw["execute"], kw["policy"].enabled))
        return {"profile": name, "status": "ok", "windows": [], "reset_history": []}
    monkeypatch.setattr(collector, "profile_payload", payload)
    collector.collect_account_limits(
        profiles=["one", "two"], output_path=tmp_path/"scan.json", home=tmp_path,
        reset_policies=json.dumps({"one": {"enabled": True}, "two": {"enabled": False}}),
        execute_resets=override, no_public_reset=True,
    )
    assert calls == [("one", False, False), ("two", False, False)]


def test_retired_toggle_is_not_routable_or_writable(control):
    server, store, base = control
    before = store.load_active(ChatGlanceConfig)
    for scope in ("account", "global"):
        for enabled in ("true", "false"):
            data = form(base, scope=scope, enabled=enabled, revision="old", confirm="enable")
            assert request(base, "/toggle", values=data)[0] == 404
            assert request(base, "/use-credit", values=data)[0] == 400
    assert not hasattr(server.control_app, "change")
    assert store.load_active(ChatGlanceConfig) == before
