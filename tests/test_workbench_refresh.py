"""Exercise the native workbench path with isolated runtime data and fake providers."""
import json
from pathlib import Path

from click.testing import CliRunner
import pytest
import yaml

from chatglance import codex_resets, page_control, refresh, runtime as maintenance
from chatglance.cli import main
from chatglance.refresh_history import show_refresh_run
from chatglance.workbench_mode import workbench_enabled
from test_codex_resets import FakeClient, NOW
from test_refresh import runtime as runtime


@pytest.fixture
def workbench(runtime, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected Go validation or web restart")

    for module in (refresh, maintenance):
        monkeypatch.setattr(module, "validate_glance_config", forbidden)
        monkeypatch.setattr(module, "restart_user_service", forbidden)
    (runtime / "bin/glance").unlink()
    (runtime / "config/glance.yml").unlink()
    (runtime / "config/workbench.json").write_text('{"enabled":true}')
    return runtime


@pytest.mark.parametrize("mode", ["manual", "browser", "scheduled"])
def test_accounts_keep_read_only_credit_details_and_private_history_without_go(workbench, monkeypatch, mode):
    client = FakeClient()
    monkeypatch.setattr(codex_resets.CodexClient, "from_profile", lambda *a, **kw: client)
    monkeypatch.setattr(codex_resets.time, "time", lambda: NOW)
    monkeypatch.setenv("CHATGLANCE_ACCOUNT_LIMITS_RESET_POLICIES", '{"work":{"enabled":true}}')
    config = workbench / "config/workbench.json"
    config.write_text('{"enabled":true,"refresh_pages":["account-limits","sites"]}')
    scheduled = mode == "scheduled"
    monkeypatch.setattr("chatglance.codex_collector.fetch_public_codex_reset",
                        lambda *a: pytest.fail("workbench consulted public reset source"))
    result = refresh.refresh_runtime(workbench, scheduled=scheduled, source=mode, profiles=["work"])
    saved = json.loads((workbench / "data/account-limits.json").read_text())
    assert saved["codex_reset"]["status"] == "skipped"
    assert saved["resources"][0]["sections"] == ["usage_cards"]
    assert all("calendar_status" not in row and "calendar_cached" not in row for row in result["pages"])
    assert result["ok"] and result["published"] and not result["restarted"]
    assert result["reset_execution"] is False and not client.posts
    assert saved["codex"][0]["auto_reset"]["execute"] is False
    assert saved["codex"][0]["auto_reset"]["policy"]["enabled"] is False
    assert saved["codex"][0]["reset_credits"]["available_count"] == 2
    record = show_refresh_run(workbench, result["run_id"])
    assert record["source"] == mode and record["status"] == "success"
    assert record["phases"]["validation"] == "passed" and record["phases"]["restart"] == "disabled"
    assert not (workbench / "config/glance.yml").exists()
    manifest = json.loads((Path(result["backup_dir"]) / "manifest.json").read_text())
    for key in ("sites", "account-limits"):
        _, snapshot, page = refresh.PAGE_SPECS[key]
        assert f"data/{snapshot}" in manifest and f"data/{page}" in manifest
        assert json.loads((workbench / "data" / snapshot).read_text())["generated_at"]
        assert yaml.safe_load((workbench / "data" / page).read_text())["columns"]
        for name in (snapshot, page):
            assert (workbench / "data" / name).stat().st_mode & 0o777 == 0o600


def test_workbench_ignores_legacy_enabled_policy_and_skips_forecast(workbench, monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(codex_resets.CodexClient, "from_profile", lambda *a, **kw: client)
    monkeypatch.setattr(codex_resets.time, "time", lambda: NOW)
    monkeypatch.setenv("CHATGLANCE_ACCOUNT_LIMITS_RESET_POLICIES",
                       '{"work":{"enabled":true,"skip_if_forecast_24h_above":70}}')
    monkeypatch.setattr("chatglance.codex_collector.fetch_public_codex_reset",
                        lambda *a: pytest.fail("workbench consulted public reset source"))
    result = refresh.refresh_runtime(workbench, pages=["account-limits"], scheduled=True, profiles=["work"])
    assert result["published"] and not client.posts
    saved = json.loads((workbench / "data/account-limits.json").read_text())
    assert saved["codex"][0]["auto_reset"]["reason"] == "disabled"


def test_existing_commands_skip_go_and_preserve_legacy_config(workbench, monkeypatch):
    legacy = workbench / "config/glance.yml"
    legacy.write_text("malformed archive [\n")
    # Even a pre-existing account snapshot does not schedule a reset implicitly.
    (workbench / "data/account-limits.json").write_text('{"codex":[{"profile":"old"}]}')
    result = CliRunner().invoke(main, ["refresh", "--runtime-home", str(workbench), "--json-output"])
    assert result.exit_code == 0, result.output
    assert [p["page"] for p in json.loads(result.output)["pages"]] == ["sites"]
    (workbench / "data/chatarch-projects.json").write_text('{"repositories":[]}')
    monkeypatch.setattr("chatglance.cli.discover_meaningful_mountpoints", lambda: {})
    for expected in ("true", "false"):
        result = CliRunner().invoke(main, ["runtime", "maintain", "--runtime-home", str(workbench),
                                           "--restart-service", "chatarch-glance.service"])
        assert result.exit_code == 0, result.output
        assert f"changed={expected} validated=true restarted=false" in result.output
    assert yaml.safe_load((workbench / "data/projects-page.yml").read_text())["slug"] == "projects"
    assert legacy.read_text() == "malformed archive [\n"


def test_server_snapshot_only_and_note_publication(workbench, monkeypatch):
    from chatglance import servers
    inventory = workbench / "config/server-inventory.yml"
    hosts = "inventory:\n  aliases: [unit-host]\n"
    inventory.write_text(hosts + "page:\n  publish: false\n")
    data = {"generated_at": "2026-10-05T08:00:00+00:00", "count": 1, "online": 1,
            "servers": [{"alias": "unit-host", "status": "online"}]}
    monkeypatch.setattr(servers, "collect_server_status", lambda *a, **kw: data)
    monkeypatch.setattr(servers, "ssh_target", lambda *a, **kw: (_ for _ in ()).throw(OSError()))
    result = refresh.refresh_runtime(workbench, pages=["servers"])
    assert result["published"] and not result["restarted"]
    assert (workbench / "data/server-status.json").is_file()
    assert (workbench / "private/server-last-good.json").is_file()
    assert not (workbench / "data/server-page.yml").exists()
    with pytest.raises(page_control.PageControlError):
        page_control.publish_notes(workbench, "unit-host", "blocked", "0")
    inventory.write_text(hosts)
    assert page_control.publish_notes(workbench, "unit-host", "new note", "0")["revision"] == "1"
    assert "new note" in (workbench / "data/server-page.yml").read_text()
    assert not (workbench / "config/glance.yml").exists()


def test_workbench_lock_bad_candidate_and_mode_change_preserve_snapshot(workbench, monkeypatch):
    snapshot = workbench / "data/site-services.json"
    before = snapshot.read_bytes()
    with refresh._refresh_lock(workbench), pytest.raises(refresh.RefreshError, match="another refresh"):
        refresh.refresh_runtime(workbench)
    with monkeypatch.context() as patch:
        patch.setattr(refresh, "render_page", lambda *args, **kwargs: {"columns": []})
        with pytest.raises(refresh.RefreshError, match="candidate validation failed"):
            refresh.refresh_runtime(workbench)
    assert snapshot.read_bytes() == before
    monkeypatch.setattr(refresh, "validate_workbench_artifacts",
                        lambda *args: (workbench / "config/workbench.json").write_text('{"enabled":false}'))
    with pytest.raises(refresh.RefreshError, match="config changed"):
        refresh.refresh_runtime(workbench)
    assert snapshot.read_bytes() == before
    assert not workbench_enabled(workbench)
    (workbench / "config/glance.yml").write_text("pages: []\n")
    with pytest.raises(refresh.RefreshError, match="validator is missing"):
        refresh.refresh_runtime(workbench, pages=["sites"])


@pytest.mark.parametrize("text", ['{}', '{"enabled":1}', '{"enabled":"true"}', "invalid"])
def test_bad_marker_fails_before_collection(workbench, monkeypatch, text):
    marker = workbench / "config/workbench.json"
    marker.write_text(text)
    monkeypatch.setattr(refresh, "_collect_page", lambda *a, **kw: pytest.fail("unexpected collector"))
    with pytest.raises(ValueError, match="workbench"):
        refresh.refresh_runtime(workbench)
    marker.unlink()
    marker.symlink_to(workbench / "data/site-services.json")
    with pytest.raises(ValueError, match="unsafe workbench"):
        refresh.refresh_runtime(workbench)


def test_linked_account_snapshot_cannot_influence_policy(workbench, monkeypatch):
    target = workbench / "data/site-services.json"
    (workbench / "data/account-limits.json").symlink_to(target)
    monkeypatch.setattr(refresh, "_collect_page", lambda *a, **kw: pytest.fail("unexpected collector"))
    with pytest.raises(ValueError, match="unsafe workbench snapshot"):
        refresh.refresh_runtime(workbench, pages=["account-limits"], scheduled=True)


def test_named_instance_ignores_workbench_marker(runtime, monkeypatch):
    from test_instances import initialized

    root = initialized(runtime)
    (root / "config/workbench.json").write_text('{"enabled":true}')
    monkeypatch.setattr(refresh, "_collect_page", lambda *a, **kw: pytest.fail("unexpected collector"))
    with pytest.raises(refresh.RefreshError, match="validator is missing"):
        refresh.refresh_runtime(root)
