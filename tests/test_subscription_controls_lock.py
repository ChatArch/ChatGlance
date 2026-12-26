"""Subscription mutations and consuming controls share one publication owner."""
from contextlib import contextmanager
import json

from chatenv import EnvStore, get_paths
from chatglance.config import ChatGlanceConfig
from chatglance.reset_control import ControlApp, ControlError
from chatglance import subscriptions
import pytest

KEY = "CHATGLANCE_ACCOUNT_LIMITS_SUBSCRIPTIONS"
POLICY = "CHATGLANCE_ACCOUNT_LIMITS_RESET_POLICIES"


def test_control_rechecks_tracking_after_acquiring_publication_lock(tmp_path, monkeypatch):
    monkeypatch.setenv("CHATARCH_HOME", str(tmp_path))
    monkeypatch.delenv(KEY, raising=False)
    monkeypatch.delenv(POLICY, raising=False)
    store = EnvStore(get_paths(tmp_path).envs_dir)
    row = {"crs_profile": "reader", "account_id": "id-demo", "enabled": True}
    store.save_active(ChatGlanceConfig, {KEY: json.dumps({"demo": row}), POLICY: '{"demo":{"enabled":true}}'})
    app = ControlApp(runtime_home=tmp_path/"glance", public_origin="https://dashboard.example", home=tmp_path, authenticate=lambda c: bool(c))
    binding, _ = app.binding("demo")
    token = app.token("cookie", "force", binding)
    calls = []
    @contextmanager
    def owner(home=None):
        calls.append(get_paths(home).home_dir)
        values = store.load_active(ChatGlanceConfig)
        values[KEY] = json.dumps({"demo": {**row, "enabled": False}})
        store.save_active(ChatGlanceConfig, values)
        yield
    monkeypatch.setattr(subscriptions, "subscription_lock", owner)
    # If the control reads before ownership it would call this old client path.
    monkeypatch.setattr(__import__("chatglance.codex_collector", fromlist=["x"]), "_managed_client_options", lambda *a: pytest.fail("stale subscription used"))
    with pytest.raises(ControlError):
        app.use_credit({"profile": "demo", "csrf": token, "action": "force", "confirm": "force-one-credit"}, "cookie", app.public_origin)
    assert calls == [tmp_path]


def test_ordinary_request_never_acquires_the_owner_or_reads_provider(tmp_path, monkeypatch):
    app = ControlApp(runtime_home=tmp_path/"glance", public_origin="https://dashboard.example",
                     home=tmp_path, authenticate=lambda c: bool(c))
    monkeypatch.setattr(subscriptions, "subscription_lock", lambda *a: pytest.fail("unexpected lock"))
    with pytest.raises(ControlError):
        app.use_credit({"profile": "demo", "csrf": "old-token", "confirm": "use-one-credit"},
                       "cookie", app.public_origin)
