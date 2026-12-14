"""Offline contract for the optional ChatClash subscription."""
import json
import subprocess
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from chatglance import xmrth
from chatglance.resource_subscriptions import collect_resources, load_resource_config

SOURCE = {"id": "vpn", "type": "chatclash-xmrth", "enabled": True, "ssh_host": "quota.example"}
NOW = "2028-12-10T23:00:00+00:00"
ACCOUNT = {"membership": "130 天；V5-专线版；2029-04-20 过期", "relay_traffic": "8 GB；已消耗 12 GB；下月7号重置",
           "direct_traffic": "1.6 TB；已消耗 10.25 GB", "balance": "ignored", "authenticated": True}
RECEIPT = {"date": "2028-12-11", "status": "checked_in", "reward": "85 MB"}


def snapshot():
    return xmrth.summary(ACCOUNT, RECEIPT, datetime.fromisoformat(NOW))


def collect(rows=(), source=SOURCE):
    return collect_resources([source], list(rows), lambda _: pytest.fail("cloud fetch"), now=NOW)


def test_config_has_no_arbitrary_commands_or_secrets(tmp_path):
    path = tmp_path / "inventory.yml"
    path.write_text(json.dumps({"sources": [SOURCE]}))
    assert load_resource_config(path) == [SOURCE]
    for extra in ({"ssh_host": "-F"}, {"ssh_host": "name x"}, {"ssh_host": "a;b"},
                  {"ssh_host": "user@example"}, {"command": "run"}, {"password": "ignored"}):
        path.write_text(json.dumps({"sources": [{**SOURCE, **extra}]}))
        with pytest.raises(ValueError):
            load_resource_config(path)
    path.write_text(json.dumps({"sources": [SOURCE, {**SOURCE, "id": "duplicate"}]}))
    with pytest.raises(ValueError):
        load_resource_config(path)


def test_only_required_statistics_leave_owner():
    row = snapshot()
    assert row == {"plan": "V5-专线版", "expires_on": "2029-04-20", "reset_on": "2029-01-07",
                   "relay": {"remaining": "8 GB", "used": "12 GB"},
                   "direct": {"remaining": "1.6 TB", "used": "10.25 GB"}, "checkin": RECEIPT}
    assert xmrth.summary(ACCOUNT, {**RECEIPT, "reward": "private"}, datetime.fromisoformat(NOW))["checkin"] is None
    for key, value in (("membership", "unverified"), ("relay_traffic", "8 GB；已消耗 12 GB；secret"),
                       ("direct_traffic", None), ("authenticated", False)):
        with pytest.raises(ValueError):
            xmrth.summary({**ACCOUNT, key: value}, None, datetime.fromisoformat(NOW))


def test_ssh_is_fixed_read_only_and_cache_is_bound(monkeypatch):
    calls = []
    def run(cmd, **kwargs):
        calls.append(cmd)
        assert kwargs["timeout"] <= 30 and not kwargs.get("shell")
        assert "BatchMode=yes" in cmd and "StrictHostKeyChecking=yes" in cmd
        return SimpleNamespace(returncode=0, stdout=json.dumps(snapshot()).encode())
    monkeypatch.setattr(subprocess, "run", run)
    assert collect(source={**SOURCE, "enabled": False}) == [] and not calls
    first, = collect()
    assert len(calls) == 1 and calls[0][-2] == SOURCE["ssh_host"]
    assert first["status"] == "ok" and first["account"] == snapshot()
    assert SOURCE["ssh_host"] not in json.dumps(first)

    def failed(*args, **kwargs):
        raise subprocess.TimeoutExpired("hidden", 20, output=b"private")
    monkeypatch.setattr(subprocess, "run", failed)
    second, = collect([first])
    assert second["status"] == "network_error" and second["stale"] and second["account"] == snapshot()
    assert "private" not in json.dumps(second)
    third, = collect([second], source={**SOURCE, "ssh_host": "new.example"})
    assert not third["stale"] and third["account"] is None
    corrupted, = collect([{**first, "account": {**snapshot(), "plan": "<secret>"}}])
    assert corrupted["account"] is None
    assert xmrth.visible(SOURCE, first, datetime.fromisoformat("2028-12-11T02:00:00+00:00"))["status"] == "overdue"


@pytest.mark.parametrize("code,payload,error", [
    (3, b"private", "auth_error"), (255, b"private", "network_error"),
    (0, b"{", "invalid_data"), (0, b"x" * 8193, "invalid_data"), (0, b"null", "invalid_data"),
    (0, b'{"plan":"unsafe"}', "invalid_data"),
])
def test_ssh_failure_redaction(monkeypatch, code, payload, error):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=code, stdout=payload))
    row, = collect()
    assert row["status"] == error and row["account"] is None
    assert "private" not in json.dumps(row) and "unsafe" not in json.dumps(row)


def test_cache_tolerates_only_five_minutes_of_clock_skew(monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=0, stdout=json.dumps(snapshot()).encode()))
    row, = collect()
    limit = datetime.fromisoformat(NOW) - timedelta(minutes=5)
    assert xmrth.visible(SOURCE, row, limit)["status"] == "ok"
    earlier = limit - timedelta(seconds=1)
    assert xmrth.visible(SOURCE, row, earlier) is None
    assert xmrth.visible(SOURCE, {**row, "status": "auth_error", "account": None}, earlier) is None


def test_workbench_reads_only_configured_cache(monkeypatch, tmp_path):
    from chatglance.workbench_data import summary
    from chatglance import instances
    from chatglance.workbench_pages import content
    from chatglance.instances import scope_account_data

    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=0, stdout=json.dumps({**snapshot(), "private": "sensitive"}).encode()))
    first, = collect()
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("GET must not use SSH"))
    (tmp_path / "config").mkdir()
    (tmp_path / "data").mkdir()
    config = tmp_path / "config/resource-subscriptions.yml"
    stamp = datetime.now(timezone.utc).isoformat()
    first.update(checked_at=stamp, last_successful_at=stamp)
    sample = {"resources": [first], "codex": []}
    assert not scope_account_data(sample, ()).get("resources")
    (tmp_path / "data/account-limits.json").write_text(json.dumps(sample))
    with pytest.raises(PermissionError):
        content(tmp_path, "account-limits", authenticated=False)

    def page():
        return content(tmp_path, "account-limits", authenticated=True)

    assert 'id="xmrth"' not in page()
    for source in ({**SOURCE, "enabled": False}, {**SOURCE, "ssh_host": "other.example"},
                   {**SOURCE, "id": "other"}, {**SOURCE, "command": "ignored"}):
        config.write_text(json.dumps({"sources": [source]}))
        assert 'id="xmrth"' not in page()
        assert summary(tmp_path, ["account-limits"], True)["account-limits"]["resources"] == []
    config.write_text(json.dumps({"sources": [SOURCE]}))
    assert summary(tmp_path, ["account-limits"], True)["account-limits"]["resources"] == ["XMRth"]
    assert summary(tmp_path, ["account-limits"], False) == {}
    html = page()
    assert html.count('id="xmrth"') == 1 and "V5-专线版" in html
    assert "sensitive" not in html and "quota.example" not in html
    monkeypatch.setattr(instances, "load_instance", lambda *a, **kw: object())
    assert 'id="xmrth"' not in page()


def test_schedule_collects_once_and_marks_failure_partial(monkeypatch, tmp_path):
    from chatglance import config, refresh

    (tmp_path / "config").mkdir()
    (tmp_path / "data").mkdir()
    (tmp_path / "config/resource-subscriptions.yml").write_text(json.dumps({"sources": [SOURCE]}))
    monkeypatch.setattr(config, "collection_settings", lambda **kw: {"subscriptions": None})
    calls = []

    def run(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0 if len(calls) == 1 else 3, stdout=json.dumps(snapshot()).encode())

    monkeypatch.setattr(subprocess, "run", run)

    def scheduled():
        return refresh._collect_page("account-limits", tmp_path, tmp_path, profiles=[], actual_cli_tree=False,
                                     allow_offline_regression=False, scheduled=True)

    with pytest.raises(refresh.RefreshError, match="signed-in workbench"):
        scheduled()
    assert not calls
    (tmp_path / "config/workbench.json").write_text('{"enabled":true}')
    update = scheduled()
    assert len(calls) == 1 and not update.partial and "V5-专线版" in str(update.page)
    (tmp_path / "data/account-limits.json").write_text(json.dumps(update.data))
    failed = scheduled()
    assert len(calls) == 2 and failed.partial and "显示上次成功值" in str(failed.page)
    assert failed.data["resources"][0]["status"] == "auth_error"


def test_export_uses_saved_read_only_client(tmp_path, monkeypatch, capsys):
    import sys

    class LoginRequired(Exception):
        pass

    class Provider:
        def __init__(self, name, *, base_url, timeout):
            assert name == "xmrth" and base_url == "https://xmrth.lol" and timeout == 12

        def _client(self):
            return SimpleNamespace(account=lambda: ACCOUNT), {"cookies": "secret"}

        def account(self):
            pytest.fail("must not use the session-writing wrapper")

    proxy = {"https_proxy": "http://127.0.0.1:7890"}
    monkeypatch.setenv("https_proxy", "")
    monkeypatch.setitem(sys.modules, "chatclash", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "chatclash.provider", SimpleNamespace(AuthenticationError=LoginRequired))
    monkeypatch.setitem(sys.modules, "chatclash.provider_store", SimpleNamespace(ProviderAccount=Provider))
    monkeypatch.setitem(sys.modules, "chatclash.proxy", SimpleNamespace(get_proxy_env=lambda no_mask: proxy))
    monkeypatch.setattr(xmrth, "__file__", str(tmp_path / "glance.py"))
    receipt = tmp_path / "latest.json"
    receipt.write_text(json.dumps({**RECEIPT, "private": "secret"}))
    assert xmrth._export() == 0
    output = json.loads(capsys.readouterr().out)
    assert output["checkin"] == RECEIPT and output["plan"] == snapshot()["plan"]
    assert "secret" not in str(output) and "balance" not in output
    receipt.write_text("broken")
    assert xmrth._export() == 0
    assert json.loads(capsys.readouterr().out)["checkin"] is None
    monkeypatch.setattr(Provider, "_client", lambda _: (_ for _ in ()).throw(LoginRequired("private")))
    assert xmrth._export() == 3 and not capsys.readouterr().out
    proxy["https_proxy"] = "http://remote.example:7890"
    assert xmrth._export() == 2 and not capsys.readouterr().out
