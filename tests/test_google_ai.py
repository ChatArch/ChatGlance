"""Account-bound Google subscriptions are private and never collect on page views."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import subprocess

import pytest

from chatglance import google_ai
from chatglance.resource_subscriptions import collect_resources, load_resource_config
from chatglance.workbench_data import summary
from chatglance.workbench_pages import content, subscription_snapshot

NOW = datetime.now(timezone.utc).replace(microsecond=0)
LOGIN = "Signed in as User@example.org (Google OAuth)."
PLAN = {"plan": "Google AI Pro", "plan_checked_on": "2026-01-02",
        "account_sha256": hashlib.sha256(b"user@example.org").hexdigest()}
SOURCE = {"id": "google-ai", "type": "google-ai", "enabled": True}


def usage():
    buckets = [{"id": key, "window": key.split("-")[1], "remaining_fraction": 0.8}
               for key in ("gemini-weekly", "3p-5h", "3p-weekly", "gemini-5h")]
    buckets[0]["reset_time"] = "2027-01-01T02:00:00Z"
    return {"status": "SUCCESS", "response": "private text", "command": {"name": "usage", "data": {
        "groups": [{"description": "private text", "buckets": buckets}]}}}


def collect(monkeypatch, prior=None, *, after=LOGIN):
    responses = iter([LOGIN, json.dumps(usage()), after])
    calls = []

    def mock(args, **kwargs):
        assert kwargs["timeout"] <= 15 and kwargs["stdin"] == subprocess.DEVNULL
        assert kwargs["stderr"] == subprocess.DEVNULL and "SECRET" not in kwargs["env"]
        calls.append(args[1:])
        return subprocess.CompletedProcess(args, 0, next(responses).encode())

    monkeypatch.setenv("SECRET", "private text")
    monkeypatch.setattr(subprocess, "run", mock)
    data = google_ai.observation(PLAN, prior or {}, NOW, collect=True)
    assert calls == [["login", "--status"], ["usage", "--json"], ["login", "--status"]]
    assert not any(s in str(data) for s in ("@example.org", "private text", PLAN["account_sha256"]))
    return data


def test_identity_and_normalization(monkeypatch):
    result = collect(monkeypatch)
    assert result["status"] == "ok" and not result["stale"]
    assert result["windows"]["gemini-5h"] == {"used_percent": 20.0, "reset_at": None}
    assert result["windows"]["gemini-weekly"]["reset_at"] == "2027-01-01T02:00:00+00:00"
    assert google_ai.observation(PLAN, result, NOW) == result
    late = google_ai.observation(PLAN, result, NOW + timedelta(minutes=91))
    assert late["status"] == "overdue" and late["stale"]
    rebound = google_ai.observation(dict(PLAN, account_sha256="0"*64), result, NOW)
    assert rebound["status"] == "pending" and not rebound["windows"]
    switched = collect(monkeypatch, result, after=LOGIN.replace("User", "Other"))
    assert switched["status"] == "account_mismatch" and not switched["windows"]


@pytest.mark.parametrize("login,status", [("Logged out", "auth_error"), (LOGIN.replace("User", "A"), "account_mismatch")])
def test_wrong_login_never_requests_or_retains_usage(monkeypatch, login, status):
    prior = collect(monkeypatch)

    def wrong(*args):
        assert args == ("login", "--status")
        return login

    monkeypatch.setattr(google_ai, "_agy", wrong)
    result = google_ai.observation(PLAN, prior, NOW, collect=True)
    assert result["status"] == status and not result["windows"] and not result["last_successful_at"]


def test_timeout_hides_raw_errors_and_sanitizes_history(monkeypatch):
    prior = collect(monkeypatch)
    prior["windows"]["gemini-5h"]["private"] = "private text"

    def failure(*_):
        raise subprocess.TimeoutExpired("private text", 15)

    monkeypatch.setattr(google_ai, "_agy", failure)
    result = google_ai.observation(PLAN, prior, NOW + timedelta(minutes=30), collect=True)
    assert result["status"] == "network_error" and result["stale"] and result["windows"]
    assert "private text" not in str(result)
    assert result["checked_at"] != result["last_successful_at"] == prior["checked_at"]
    assert google_ai.observation(PLAN, result, NOW + timedelta(minutes=30)) == result


@pytest.mark.parametrize("bad", [
    {"remaining_fraction": False}, {"remaining_fraction": float("nan")}, {"remaining_fraction": 1.1},
    {"remaining_fraction": -1}, {"reset_time": "2026-01-01"}, {"window": "5h"}, {"id": "3p-weekly"},
])
def test_invalid_buckets(bad):
    raw = usage()
    raw["command"]["data"]["groups"][0]["buckets"][0].update(bad)
    with pytest.raises(ValueError):
        google_ai.parse_usage(raw)


def test_config_and_workbench_boundaries(tmp_path, monkeypatch):
    folder = tmp_path / "private/google-ai"
    folder.mkdir(parents=True)
    plan = folder / "plan.json"
    plan.write_text(json.dumps(PLAN))
    config = tmp_path / "config/resource-subscriptions.yml"
    config.parent.mkdir()
    config.write_text(json.dumps({"sources": [SOURCE]}))
    sources = load_resource_config(config)
    assert sources == [SOURCE]
    (tmp_path / "data").mkdir()
    data = tmp_path / "data/account-limits.json"
    data.write_text(json.dumps({"resources": [collect(monkeypatch)], "codex": [{"status": "ok"}]}))
    monkeypatch.setattr(google_ai, "_agy", lambda *_: pytest.fail("unexpected CLI call"))
    html = content(tmp_path, "account-limits", authenticated=True)
    assert "Google AI Pro" in html and "20.0%" in html
    result = summary(tmp_path, ["account-limits"], True)["account-limits"]
    health = result.pop("health")
    assert health["total"] == 2
    assert any(item["label"] == "Codex 账号 1" and "额度未知" in item["reason"] for item in health["issues"])
    assert result == {
        "resources": ["Google AI Pro"], "total": 2, "ok": 2, "stamp": None}
    assert not summary(tmp_path, ["account-limits"], False)
    with pytest.raises(PermissionError):
        content(tmp_path, "account-limits", authenticated=False)
    plan.rename(folder / "unused")
    plan.symlink_to(folder / "unused")
    assert subscription_snapshot(tmp_path)["resources"][0]["status"] == "invalid_data"
    disabled = dict(SOURCE, enabled=False)
    config.write_text(json.dumps({"sources": [disabled]}))
    assert collect_resources([disabled], [], None, now=NOW.isoformat()) == []
    assert not subscription_snapshot(tmp_path)["resources"]
    config.write_text(json.dumps({"sources": [dict(SOURCE, command="unsafe")]}))
    with pytest.raises(ValueError):
        load_resource_config(config)
    assert not subscription_snapshot(tmp_path)["resources"]


def test_enabled_snapshot_uses_only_cli_and_requires_main_workbench(tmp_path, monkeypatch):
    from chatglance import refresh
    config = tmp_path / "config/resource-subscriptions.yml"
    config.parent.mkdir()
    config.write_text(json.dumps({"sources": [SOURCE]}))
    with pytest.raises(refresh.RefreshError, match="Google AI"):
        refresh._collect_page("account-limits", tmp_path, tmp_path, profiles=[], actual_cli_tree=False,
                              allow_offline_regression=False)
    private = tmp_path / "private"
    folder = private / "google-ai"
    folder.mkdir(parents=True)
    (folder / "plan.json").write_text(json.dumps(PLAN))
    responses = iter([LOGIN, json.dumps(usage()), LOGIN])
    monkeypatch.setattr(google_ai, "_agy", lambda *_: next(responses))
    [row] = collect_resources([SOURCE], [], None, now=NOW.isoformat(), private_dir=private)
    assert row["status"] == "ok" and len(row["windows"]) == 4
    (tmp_path / "data").mkdir()
    (tmp_path / "data/account-limits.json").write_text(json.dumps({"resources": [row]}))
    monkeypatch.setattr("chatglance.instances.load_instance", lambda *a, **kw: object())
    assert subscription_snapshot(tmp_path)["resources"] == []


WEB = dict(SOURCE, id="google-ai-team", label="Team", usage_source="gemini-web")


def web_plan():
    return {
        "id": WEB["id"], "plan": "Google AI Pro", "plan_checked_on": PLAN["plan_checked_on"],
        "gemini_usage": {"observed_at": NOW.isoformat(),
                         "5h": {"used_percent": 0, "reset_at": (NOW + timedelta(hours=2)).isoformat()},
                         "weekly": {"used_percent": 8, "reset_at": (NOW + timedelta(days=4)).isoformat()}},
    }


def test_another_google_account_is_independent(tmp_path, monkeypatch):
    folder = tmp_path / "private/google-ai"
    folder.mkdir(parents=True)
    (folder / "plan.json").write_text(json.dumps(PLAN))
    (folder / (WEB["id"] + ".json")).write_text(json.dumps(web_plan()))
    config = tmp_path / "config/resource-subscriptions.yml"
    config.parent.mkdir()
    config.write_text(json.dumps({"sources": [dict(SOURCE, label="Main"), WEB]}))
    sources = load_resource_config(config)
    calls = iter([LOGIN, json.dumps(usage()), LOGIN])
    monkeypatch.setattr(google_ai, "_agy", lambda *_: next(calls))
    rows = collect_resources(sources, [], None, now=NOW.isoformat(), private_dir=folder.parent)
    assert [r["label"] for r in rows] == ["Main", "Team"]
    assert rows[0]["windows"]["gemini-5h"]["used_percent"] == 20
    assert rows[1]["windows"]["gemini-5h"]["used_percent"] == 0
    assert set(rows[1]["windows"]) == {"gemini-5h", "gemini-weekly"}
    assert rows[1]["usage_source"] == "gemini-web"
    (tmp_path / "data").mkdir()
    (tmp_path / "data/account-limits.json").write_text(json.dumps({"codex": [], "resources": rows[::-1]}))
    assert subscription_snapshot(tmp_path)["resources"] == rows
    info = summary(tmp_path, ["account-limits"], True)["account-limits"]
    assert info["total"] == info["ok"] == 2
    assert info["resources"] == ["Main · Google AI Pro", "Team · Google AI Pro"]
    config.write_text(json.dumps({"sources": [sources[0], dict(WEB, enabled=False)]}))
    assert subscription_snapshot(tmp_path)["resources"] == [rows[0]]
    config.write_text(json.dumps({"sources": [WEB]}))
    assert subscription_snapshot(tmp_path)["resources"] == [rows[1]]
    (folder / (WEB["id"] + ".json")).unlink()
    [missing] = subscription_snapshot(tmp_path)["resources"]
    assert missing["status"] == "invalid_data" and missing["windows"] == {} and "plan" not in missing


def test_web_readings_cannot_be_renewed_by_reloading_page():
    record = web_plan()
    late = google_ai.web_observation(WEB, record, NOW + timedelta(hours=3))
    assert late["status"] == "overdue" and late["stale"]
    assert late["checked_at"] == NOW.isoformat() and list(late["windows"]) == ["gemini-weekly"]
    expired = google_ai.web_observation(WEB, record, NOW + timedelta(days=5))
    assert expired["windows"] == {} and expired["plan"] == "Google AI Pro"
    assert not google_ai.web_observation(WEB, dict(record, id="google-ai-other"), NOW)["windows"]
    record["gemini_usage"]["5h"]["used_percent"] = False
    assert google_ai.web_observation(WEB, record, NOW)["status"] == "invalid_data"


@pytest.mark.parametrize("bad", [
    {"id": "google-ai-other", "usage_source": "antigravity"},
    {"label": "demo@example.org"}, {"id": "google-ai-../x"}, {"id": "google-ai"},
    {"label": ""}, {"label": "<script>"}, {"file": "/any"},
])
def test_bad_source_never_selects_another_account(tmp_path, bad):
    config = tmp_path / "sources.yml"
    config.write_text(json.dumps({"sources": [{**WEB, **bad}]}))
    with pytest.raises(ValueError):
        load_resource_config(config)
