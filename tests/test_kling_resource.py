"""Kling is an opt-in main workbench source, using the normal subscription job."""
import json

import pytest

from chatglance import config, kling, refresh
from chatglance.resource_subscriptions import load_resource_config
from chatglance.workbench_data import summary
from chatglance.workbench_pages import subscription_snapshot, content


SOURCE = {"id": "kling", "type": "kling", "enabled": True}


def configure(root, source=SOURCE):
    path = root / "config/resource-subscriptions.yml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"sources": [source]}))
    return path


@pytest.mark.parametrize("changes", [{"id": "other"}, {"path": "bin"}, {"profile": "alternate"},
                                     {"enabled": "yes"}, {"account": "private"}])
def test_no_custom_commands_or_identity_in_config(tmp_path, changes):
    with pytest.raises(ValueError):
        load_resource_config(configure(tmp_path, {**SOURCE, **changes}))


@pytest.mark.parametrize("scheduled", [False, True])
def test_workbench_refresh_and_private_projection(tmp_path, monkeypatch, scheduled):
    configure(tmp_path)
    calls = []

    def mock(private, previous, now):
        calls.append(private)
        return {"type": "kling", "id": "kling", "status": "ok", "plan": "钻石会员",
                "checked_at": now, "last_successful_at": now, "balance": 2345, "stale": False}

    monkeypatch.setattr(kling, "collect", mock)
    monkeypatch.setattr(config, "collection_settings", lambda **kw: {"subscriptions": None})
    kw = dict(profiles=[], scheduled=scheduled, actual_cli_tree=False, allow_offline_regression=False)
    with pytest.raises(refresh.RefreshError, match="Kling"):
        refresh._collect_page("account-limits", tmp_path, tmp_path, **kw)
    assert not calls
    monkeypatch.setattr(refresh, "workbench_enabled", lambda root: True)
    update = refresh._collect_page("account-limits", tmp_path, tmp_path, **kw)
    assert not update.partial
    assert calls == [tmp_path / "private"]
    row, = update.data["resources"]
    assert row["balance"] == 2345
    (tmp_path / "data").mkdir()
    (tmp_path / "data/account-limits.json").write_text(json.dumps(update.data))
    with pytest.raises(PermissionError):
        content(tmp_path, "account-limits", authenticated=False)
    assert not summary(tmp_path, ["account-limits"], False)
    # A single published record cannot stand in for the personal account binding.
    assert "2,345" not in content(tmp_path, "account-limits", authenticated=True)
    monkeypatch.setattr(kling, "visible", lambda private, previous, now: row)
    body = content(tmp_path, "account-limits", authenticated=True)
    assert body.count('id="kling"') == 1 and "2,345" in body
    assert summary(tmp_path, ["account-limits"], True)["account-limits"]["health"]["ok"] == 1
    assert len(calls) == 1
    monkeypatch.setattr(kling, "collect", lambda *args: dict(row, status="timeout", stale=True))
    assert refresh._collect_page("account-limits", tmp_path, tmp_path, **kw).partial
    configure(tmp_path, dict(SOURCE, enabled=False))
    assert subscription_snapshot(tmp_path)["resources"] == []
    assert 'id="kling"' not in content(tmp_path, "account-limits", authenticated=True)
