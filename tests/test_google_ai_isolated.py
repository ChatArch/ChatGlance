"""Named Antigravity subscriptions use only their own verified, noninteractive reads."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess

import pytest

from chatglance.resource_subscriptions import collect_resources, google_snapshot, load_resource_config
from chatglance.workbench_data import summary
from chatglance.workbench_pages import content, subscription_snapshot


NOW = datetime.now(timezone.utc).replace(microsecond=0)
MAIN = {"id": "google-ai", "type": "google-ai", "enabled": True, "label": "Main"}
TEAM = dict(MAIN, id="google-ai-team", label="Team", usage_source="antigravity-cli")
WEB = dict(TEAM, usage_source="gemini-web")
TEAM_LOGIN = "Signed in as Team@example.invalid (Google OAuth)."
MAIN_LOGIN = "Signed in as Main@example.invalid (Google OAuth)."
TEAM_PLAN = {"id": TEAM["id"], "plan": "Google AI Pro", "plan_checked_on": NOW.date().isoformat(),
             "account_sha256": hashlib.sha256(b"team@example.invalid").hexdigest()}
MAIN_PLAN = {"plan": "Google AI Ultra", "plan_checked_on": NOW.date().isoformat(),
             "account_sha256": hashlib.sha256(b"main@example.invalid").hexdigest()}


def usage(left=0.63):
    buckets = [{"id": key, "window": key.split("-")[1], "remaining_fraction": left,
                "reset_time": (NOW + timedelta(hours=4)).isoformat()}
               for key in ("gemini-weekly", "3p-5h", "3p-weekly", "gemini-5h")]
    return json.dumps({"status": "SUCCESS", "response": "PRIVATE_CANARY", "command": {
        "name": "usage", "data": {"groups": [{"buckets": buckets}]}}})


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    path.chmod(0o600)


def forbid(*args, **kwargs):
    pytest.fail("no process, browser or network access is allowed")


@pytest.fixture
def root(tmp_path, monkeypatch):
    tmp_path = tmp_path.resolve()
    home = tmp_path / "operator"
    home.mkdir(mode=0o700)
    base = tmp_path / "chatarch"
    base.mkdir(mode=0o700)
    for subdir in ("tokens", "tokens/Antigravity", "tokens/Antigravity/google-ai-team"):
        (base / subdir).mkdir(mode=0o700)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CHATARCH_HOME", str(base))
    monkeypatch.setenv("BROWSER", "PRIVATE_CANARY")
    monkeypatch.setenv("GEMINI_API_KEY", "PRIVATE_CANARY")
    monkeypatch.setattr(subprocess, "run", forbid)
    monkeypatch.setattr(subprocess, "Popen", forbid)
    monkeypatch.setattr(socket, "create_connection", forbid)
    runtime = base / "glance"
    write(runtime / "config/resource-subscriptions.yml", {"sources": [TEAM]})
    write(runtime / "private/google-ai/google-ai-team.json", TEAM_PLAN)
    write(runtime / "private/google-ai/plan.json", MAIN_PLAN)
    return runtime


def mock_cli(monkeypatch, root, responses):
    calls = []
    operator = Path.home()
    isolated = root.parent / "tokens/Antigravity/google-ai-team"
    sequence = iter(responses)

    def run(args, **kw):
        assert Path(args[0]) == operator / ".local/bin/agy"
        assert kw["stdin"] == kw["stderr"] == subprocess.DEVNULL
        assert kw["stdout"] == subprocess.PIPE and kw["check"] and 0 < kw["timeout"] <= 15
        env = kw["env"]
        assert "PRIVATE_CANARY" not in env.values() and env["BROWSER"] == "/usr/bin/false"
        home = Path(env["HOME"])
        assert home in (operator, isolated) and Path(kw["cwd"]) == home
        if home == isolated:
            assert env["AGY_CLI_FORCE_FILE_TOKEN_STORAGE"] == "1"
            assert Path(env["USERPROFILE"]) == home
        argv = tuple(args[1:])
        assert argv in (("login", "--status"), ("usage", "--json"))
        calls.append(("team" if home == isolated else "main", argv[0]))
        response = next(sequence)
        if isinstance(response, Exception):
            raise response
        return subprocess.CompletedProcess(args, 0, response.encode())

    monkeypatch.setattr(subprocess, "run", run)
    return calls


def collect(root, previous=(), now=NOW):
    sources = load_resource_config(root / "config/resource-subscriptions.yml")
    return collect_resources(sources, list(previous), forbid, now=now.isoformat(), private_dir=root / "private")


def assert_private(value):
    for marker in ("@example.invalid", "PRIVATE_CANARY", TEAM_PLAN["account_sha256"],
                   MAIN_PLAN["account_sha256"], os.environ["CHATARCH_HOME"]):
        assert marker not in str(value)


@pytest.mark.parametrize("bad", [
    dict(TEAM, id="google-ai"), dict(TEAM, id="google-ai-../other"),
    dict(TEAM, label=""), {k: v for k, v in TEAM.items() if k != "label"},
    dict(TEAM, home="/any"), dict(TEAM, command="custom"), dict(TEAM, account_sha256="0"*64),
])
def test_only_named_cli_sources_with_labels_and_no_overrides(root, bad):
    config = root / "config/resource-subscriptions.yml"
    write(config, {"sources": [bad]})
    with pytest.raises(ValueError):
        load_resource_config(config)


def test_independent_identity_before_and_after_usage_and_no_process_on_page_views(root, monkeypatch):
    write(root / "config/resource-subscriptions.yml", {"sources": [MAIN, TEAM]})
    calls = mock_cli(monkeypatch, root, [MAIN_LOGIN, usage(0.89), MAIN_LOGIN, TEAM_LOGIN, usage(), TEAM_LOGIN])
    main, team = collect(root)
    assert calls == [(owner, command) for owner in ("main", "team") for command in ("login", "usage", "login")]
    assert main["id"] == MAIN["id"] and main["windows"]["gemini-5h"]["used_percent"] == 11
    assert team["id"] == TEAM["id"] and team["usage_source"] == "antigravity-cli"
    assert team["status"] == "ok" and team["label"] == "Team" and team["plan"] == "Google AI Pro"
    assert team["windows"]["gemini-weekly"]["used_percent"] == 37
    assert team["windows"]["3p-5h"]["used_percent"] == 37 and len(team["windows"]) == 4
    assert team["checked_at"] == team["last_successful_at"] == NOW.isoformat()
    assert_private([team, main])
    monkeypatch.setattr(subprocess, "run", forbid)
    write(root / "data/account-limits.json", {"resources": [team, main], "codex": []})
    assert subscription_snapshot(root)["resources"] == [main, team]
    assert summary(root, ["account-limits"], True)["account-limits"]["ok"] == 2
    html = content(root, "account-limits", authenticated=True)
    card = html.split('id="google-ai-team"', 1)[1].split("</article>", 1)[0]
    assert all(token in card for token in ("Team", "Google AI Pro", "Antigravity", "Claude", "37.0%"))
    assert not any(token in card for token in ("11.0%", "Main", "Gemini 网页", "reset-policy"))
    assert_private(html)
    assert not summary(root, ["account-limits"], False)
    with pytest.raises(PermissionError):
        content(root, "account-limits", authenticated=False)
    write(root / "config/resource-subscriptions.yml", {"sources": [dict(TEAM, enabled=False)]})
    assert not subscription_snapshot(root)["resources"] and not collect(root, [team])


@pytest.mark.parametrize("responses,status", [
    ([MAIN_LOGIN], "account_mismatch"),
    ([TEAM_LOGIN, usage(), MAIN_LOGIN], "account_mismatch"),
    (["Not signed in"], "auth_error"),
    ([TEAM_LOGIN, usage(), "Not signed in"], "auth_error"),
    ([subprocess.CalledProcessError(1, "PRIVATE_CANARY")], "auth_error"),
    ([TEAM_LOGIN, subprocess.TimeoutExpired("PRIVATE_CANARY", 15)], "network_error"),
    ([TEAM_LOGIN, "PRIVATE_CANARY", TEAM_LOGIN], "invalid_data"),
])
def test_failed_refresh_hides_last_good_usage_and_never_falls_back(root, monkeypatch, responses, status):
    mock_cli(monkeypatch, root, [TEAM_LOGIN, usage(), TEAM_LOGIN])
    [prior] = collect(root)
    calls = mock_cli(monkeypatch, root, responses)
    [row] = collect(root, [prior], NOW + timedelta(seconds=1))
    assert calls == [("team", name) for name in ("login", "usage", "login")[:len(responses)]]
    assert row["status"] == status and not row["windows"]
    assert_private(row)
    monkeypatch.setattr(subprocess, "run", forbid)
    write(root / "data/account-limits.json", {"resources": [row], "codex": []})
    assert not subscription_snapshot(root)["resources"][0]["windows"]
    html = content(root, "account-limits", authenticated=True)
    assert 'data-account-state="attention"' in html and "37.0%" not in html
    assert_private(html)


@pytest.mark.parametrize("patch", [{"id": "google-ai-other"}, {"id": None}, {"account_sha256": "bad"}])
def test_inconsistent_plan_does_not_probe_default_account(root, patch):
    write(root / "private/google-ai/google-ai-team.json", {**TEAM_PLAN, **patch})
    [row] = collect(root)
    assert row["status"] != "ok" and not row["windows"]


@pytest.mark.parametrize("mode", ["missing", "symlink", "public", "symlink-parent"])
def test_unsafe_home_never_selects_default_login(root, mode):
    directory = root.parent / "tokens/Antigravity/google-ai-team"
    if mode == "public":
        directory.chmod(0o755)
    elif mode == "symlink-parent":
        moved = directory.parent.rename(root.parent / "moved")
        directory.parent.symlink_to(moved, target_is_directory=True)
    else:
        directory.rmdir()
        if mode == "symlink":
            directory.symlink_to(Path.home(), target_is_directory=True)
    [row] = collect(root)
    assert row["status"] == "auth_error" and not row["windows"]


@pytest.mark.parametrize("age", [-1, 15])
def test_cli_never_exposes_windows_after_provider_reset(root, monkeypatch, age):
    raw = json.loads(usage())
    raw["command"]["data"]["groups"][0]["buckets"][0]["reset_time"] = (NOW + timedelta(minutes=age)).isoformat()
    mock_cli(monkeypatch, root, [TEAM_LOGIN, json.dumps(raw), TEAM_LOGIN])
    [row] = collect(root)
    if age < 0:
        assert row["status"] == "invalid_data" and not row["windows"]
    else:
        assert row["status"] == "ok"
        late = google_snapshot(TEAM, root / "private", row, NOW + timedelta(minutes=age))
        assert late["status"] == "overdue" and not late["windows"]


def test_cache_is_bound_to_source_and_identity_and_expires_after_90_minutes(root, monkeypatch):
    mock_cli(monkeypatch, root, [TEAM_LOGIN, usage(), TEAM_LOGIN])
    [prior] = collect(root)
    monkeypatch.setattr(subprocess, "run", forbid)
    private = root / "private"
    assert google_snapshot(TEAM, private, prior, NOW + timedelta(minutes=90))["status"] == "ok"
    expired = google_snapshot(TEAM, private, prior, NOW + timedelta(minutes=90, seconds=1))
    assert expired["status"] == "overdue" and not expired["windows"]
    for changes in ({"status": "network_error", "stale": True}, {"id": "google-ai-other"},
                    {"usage_source": "gemini-web"}, {"selector": "0" * 64}):
        assert not google_snapshot(TEAM, private, {**prior, **changes}, NOW)["windows"]
    assert not google_snapshot(WEB, private, prior, NOW)["windows"]
    assert not google_snapshot(MAIN, private, prior, NOW)["windows"]
    write(private / "google-ai/google-ai-team.json", {**TEAM_PLAN, "account_sha256": MAIN_PLAN["account_sha256"]})
    assert not google_snapshot(TEAM, private, prior, NOW)["windows"]


def test_prior_web_observations_cannot_reappear_in_cli_mode(root):
    stamp = NOW.strftime("%Y-%m-%dT%H:%M:%SZ")
    reading = {"observed_at": stamp, "5h": {"used_percent": 71, "reset_at": None},
               "weekly": {"used_percent": 90, "reset_at": None}}
    plan = dict(TEAM_PLAN, auto_update=True, gemini_usage=reading)
    write(root / "private/google-ai/google-ai-team.json", plan)
    write(root / "private/google-ai/google-ai-team.browser.json", {
        "schema": 1, "id": TEAM["id"], "account_sha256": TEAM_PLAN["account_sha256"], "status": "ok",
        "attempted_at": stamp, "last_success_at": stamp, "gemini_usage": reading,
    })
    web = google_snapshot(WEB, root / "private", {}, NOW)
    assert web["status"] == "ok" and web["windows"]["gemini-5h"]["used_percent"] == 71
    write(root / "data/account-limits.json", {"resources": [web], "codex": []})
    row = subscription_snapshot(root)["resources"][0]
    assert row["status"] != "ok" and not row["windows"]
    assert "71.0%" not in content(root, "account-limits", authenticated=True)
