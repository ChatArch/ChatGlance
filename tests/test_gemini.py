"""Free-tier snapshots are scoped to the configured signed-in workbench."""
from datetime import datetime, timedelta, timezone
import json

import pytest

from chatglance import config, gemini, instances, refresh
from chatglance.resource_subscriptions import collect_resources, gemini_snapshot, load_resource_config
from chatglance.workbench_data import summary
from chatglance.workbench_pages import content, subscription_snapshot

SOURCE = {"id": "free", "type": gemini.TYPE, "enabled": True}
NOW = datetime.now(timezone.utc).replace(microsecond=0)
STAMP = NOW.isoformat().replace("+00:00", "Z")
MODEL = {"name": "Gemini Example", "rpm": [3, 5], "tpm": [500, 250000], "rpd": [12, 20]}
QUOTA = {"tier": "free", "window_days": 1, "models": [MODEL]}
RAW = dict(schema=1, status="ok", attempted_at=STAMP, last_success_at=STAMP, quota=QUOTA)


@pytest.fixture
def state(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "data").mkdir()
    (tmp_path / "config/resource-subscriptions.yml").write_text(json.dumps({"sources": [SOURCE]}))
    path = tmp_path / "private" / gemini.TYPE / "free.browser.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(RAW))
    return path


@pytest.mark.parametrize("bad", [
    {"api_key": "sensitive"}, {"project": "other"}, {"id": "new"},
    {"enabled": 1}, {"ssh_host": "test"}, {"monthly_usd": "10"},
])
def test_config(tmp_path, bad):
    path = tmp_path / "config.yml"
    path.write_text(json.dumps({"sources": [{**SOURCE, **bad}]}))
    with pytest.raises(ValueError):
        load_resource_config(path)


@pytest.mark.parametrize("bad", [
    {"tier": "paid"}, {"tier": "free", "window_days": True}, {"window_days": 28},
    {"project": "sensitive"}, {"models": []}, {"models": [MODEL, MODEL]},
    {"models": [MODEL] * 101}, {"models": [{**MODEL, "raw": "sensitive"}]},
    {"models": [{**MODEL, "rpm": None, "tpm": None, "rpd": [0, 0]}]},
    *({"models": [{**MODEL, "name": value}]} for value in
      ("Gemini <script>", "Gemini x@test.org", "Gemini projects/example", "Gemini 123456789012",
       "Gemini Project ID", "Gemini projectId", "Gemini  Extra", "Other", "Gemini " + "a"*24, "Gemini " + "a "*40)),
    *({"models": [{**MODEL, "tpm": value}]} for value in
      ([True, 10], [3, -1], [None, 1], [1, 1.2], [2], [1, 10**12+1], "1 / 2")),
])
def test_strict_model_fields(bad):
    with pytest.raises(ValueError):
        gemini.validate_quota({**QUOTA, **bad})


def test_missing_and_unlimited_and_disabled_models():
    none = {"name": "Gemini Example", "rpm": [0, 0], "tpm": None, "rpd": [0, 0]}
    active = {**none, "name": "Gemma Example", "rpm": [10, None]}
    assert gemini.validate_quota({**QUOTA, "models": [none, active]})["models"] == [active]


def read(state, delta=timedelta()):
    return gemini_snapshot(state.parents[1], now=NOW + delta)


@pytest.mark.parametrize("bad", [
    {"unexpected": "sensitive"}, {"schema": True}, {"schema": 2}, {"quota": None},
    {"last_success_at": None}, {"status": []}, {"status": "custom"},
    {"attempted_at": STAMP[:-1]}, {"last_success_at": "2000-01-01T00:00:00Z"},
    {"attempted_at": "2100-01-01T00:00:00Z"}, {"status": "timeout", "last_success_at": None},
])
def test_untrusted_snapshot(state, bad):
    state.write_text(json.dumps({**RAW, **bad}))
    result = read(state)
    assert result["status"] == "invalid_data" and result["quota"] is None
    assert "sensitive" not in str(result)


def test_missing_invalid_duplicate_oversize_and_symlink(state):
    for bad in ("{", '{"schema":1,' + json.dumps(RAW)[1:], json.dumps(RAW) + " " * 65536):
        state.write_text(bad)
        assert read(state)["status"] == "invalid_data"
    state.write_text(json.dumps(RAW))
    other = state.rename(state.with_suffix(".saved"))
    assert read(state)["status"] == "pending"
    state.symlink_to(other)
    assert read(state)["status"] == "invalid_data"


def test_age_and_failures(state):
    assert read(state, timedelta(hours=36))["status"] == "ok"
    assert read(state, timedelta(hours=36, seconds=1))["status"] == "overdue"
    for status in ["browser_error", "timeout", "auth_required", "network_error", "invalid_data", "availability_redirect"]:
        state.write_text(json.dumps({**RAW, "status": status}))
        assert read(state)["status"] == status and read(state)["quota"] == QUOTA
    for status in ["account_mismatch", "not_free"]:
        state.write_text(json.dumps({**RAW, "status": status}))
        assert read(state)["status"] == status and not read(state)["quota"] and not read(state)["last_successful_at"]
    state.write_text(json.dumps({**RAW, "status": "auth_required", "quota": None, "last_success_at": None}))
    assert read(state)["status"] == "auth_required" and read(state)["quota"] is None


def test_signed_in_main_workbench_only(state, tmp_path, monkeypatch):
    def page():
        return content(tmp_path, "account-limits", authenticated=True)
    existing = collect_resources([SOURCE], [], lambda *_: pytest.fail("network call"),
                                 now=STAMP, private_dir=tmp_path / "private")
    assert existing == [read(state)]
    snapshot = {"resources": existing, "codex": []}
    assert not instances.scope_account_data(snapshot, ()).get("resources")
    (tmp_path / "data/account-limits.json").write_text(json.dumps(snapshot))
    with pytest.raises(PermissionError):
        content(tmp_path, "account-limits", authenticated=False)
    assert summary(tmp_path, ["account-limits"], False) == {}
    assert summary(tmp_path, ["account-limits"], True)["account-limits"]["resources"] == ["Gemini API 免费额度"]
    assert page().count('id="gemini-api-free"') == 1 and "Gemini Example" in page()
    state.write_text(json.dumps({**RAW, "status": "not_free"}))
    assert "Gemini Example" not in page() and 'data-sync="not_free"' in page()
    state.write_text(json.dumps(RAW))
    cfg = tmp_path / "config/resource-subscriptions.yml"
    for source in ({**SOURCE, "enabled": False}, {**SOURCE, "key": "sensitive"}):
        cfg.write_text(json.dumps({"sources": [source]}))
        assert not subscription_snapshot(tmp_path)["resources"]
    cfg.write_text(json.dumps({"sources": [SOURCE]}))
    monkeypatch.setattr(instances, "load_instance", lambda *a, **kw: object())
    assert not subscription_snapshot(tmp_path)["resources"]


def test_scheduled_refresh_requires_workbench_and_marks_failure_partial(state, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "collection_settings", lambda **kw: {"subscriptions": None})

    def run():
        return refresh._collect_page("account-limits", tmp_path, tmp_path, profiles=[], actual_cli_tree=False,
                                     allow_offline_regression=False, scheduled=True)
    with pytest.raises(refresh.RefreshError, match="signed-in workbench"):
        run()
    (tmp_path / "config/workbench.json").write_text('{"enabled":true}')
    update = run()
    assert not update.partial and update.data["resources"] == [read(state)]
    state.write_text(json.dumps({**RAW, "status": "timeout"}))
    assert run().partial
