"""The workbench consumes only the corresponding account's latest browser result."""
from datetime import datetime, timedelta, timezone
import json

import pytest

from chatglance import google_ai
from chatglance.resource_subscriptions import collect_resources
from chatglance.workbench_data import summary
from chatglance.workbench_pages import content, subscription_snapshot

NOW = datetime.now(timezone.utc).replace(microsecond=0)
ACCOUNT = "a4" * 32
WEB = dict(type="google-ai", id="google-ai-team", label="Team", enabled=True, usage_source="gemini-web")


def utc(delta=timedelta()):
    return (NOW + delta).isoformat().replace("+00:00", "Z")


def reading(value):
    return {
        "observed_at": utc(),
        "5h": {"used_percent": value, "reset_at": utc(timedelta(hours=3))},
        "weekly": {"used_percent": 27.25, "reset_at": None},
    }


def receipt(**changes):
    return {
        "schema": 1, "id": WEB["id"], "account_sha256": ACCOUNT,
        "status": "ok", "attempted_at": utc(), "last_success_at": utc(),
        "gemini_usage": reading(12.3), **changes,
    }


def plan(**changes):
    return dict(id=WEB["id"], plan="Google AI Pro", plan_checked_on="2026-01-02",
                account_sha256=ACCOUNT, auto_update=True, gemini_usage=reading(89)) | changes


def load(raw, *, data=None, delta=timedelta()):
    row = google_ai.web_observation(WEB, data or plan(), NOW + delta, browser=raw)
    assert "account_sha256" not in row and ACCOUNT not in str(row)
    return row


@pytest.mark.parametrize("status", ["account_mismatch", "network_error", "invalid_data", "auth_error"])
def test_failed_attempt_is_visible_without_reusing_quota(status):
    row = load(receipt(status=status, last_success_at=None, gemini_usage=None))
    assert row["status"] == status and row["auto_update"] is True
    assert row["checked_at"] == NOW.isoformat() and row["last_successful_at"] is None
    assert row["windows"] == {} and not row["stale"] and row["plan"] == "Google AI Pro"


def test_real_observation_time_controls_expiry_even_if_attempt_is_later():
    raw = receipt(attempted_at=utc(timedelta(minutes=1)))
    row = load(raw, delta=timedelta(minutes=90))
    assert row["status"] == "ok" and row["checked_at"] != row["last_successful_at"] == NOW.isoformat()
    assert row["windows"]["gemini-weekly"] == {"used_percent": 27.25, "reset_at": None}
    late = load(raw, delta=timedelta(minutes=90, seconds=1))
    assert late["status"] == "overdue" and late["stale"] and len(late["windows"]) == 2
    assert list(load(raw, delta=timedelta(hours=3))["windows"]) == ["gemini-weekly"]
    assert load(raw, delta=timedelta(days=7))["windows"] == {}
    raw["gemini_usage"]["weekly"]["reset_at"] = utc(timedelta(minutes=1))
    expired = load(raw, delta=timedelta(minutes=1))
    assert expired["status"] == "overdue" and list(expired["windows"]) == ["gemini-5h"]


@pytest.mark.parametrize("changes", [
    {"schema": True}, {"schema": 2}, {"schema": 1.0}, {"unexpected": "secret-canary"},
    {"status": "pending"}, {"status": "auth_error"}, {"status": "network_error", "gemini_usage": None},
    {"attempted_at": utc(timedelta(minutes=6))}, {"attempted_at": utc(timedelta(seconds=-1))},
    {"attempted_at": utc().replace("Z", ".000Z")}, {"last_success_at": None},
    {"last_success_at": utc(timedelta(seconds=-2))}, {"gemini_usage": None},
    {"gemini_usage": dict(reading(25), extra="sensitive")},
    {"gemini_usage": dict(reading(25), observed_at=NOW.isoformat()), "last_success_at": NOW.isoformat()},
    {"gemini_usage": dict(reading(25), weekly=None)},
    {"gemini_usage": dict(reading(25), weekly={"used_percent": 22})},
    {"gemini_usage": dict(reading(25), weekly={"used_percent": 22, "reset_at": None, "email": "private"})},
    {"gemini_usage": dict(reading(25), weekly={"used_percent": 22, "reset_at": NOW.isoformat()})},
    {"gemini_usage": dict(reading(25), weekly={"used_percent": 22, "reset_at": utc()})},
    {"gemini_usage": dict(reading(25), weekly={"used_percent": 22, "reset_at": utc(timedelta(days=8))})},
    *({"gemini_usage": reading(value)} for value in [False, "21", -1, 101, float("nan"), float("inf")]),
])
def test_strict_browser_contract_rejects_malformed_data(changes):
    row = load(receipt(**changes))
    assert row["status"] == "invalid_data" and row["windows"] == {}
    assert row["last_successful_at"] is None and "secret-canary" not in str(row)


def test_account_binding_is_required_and_never_falls_back_to_manual():
    pending = load(None)
    assert pending["status"] == "pending" and pending["auto_update"] and not pending["windows"]
    for key in (None, True, "A"*64, "", "a"*63):
        assert load(receipt(), data=plan(account_sha256=key))["status"] == "invalid_data"
    for changes in (dict(id="google-ai-other"), dict(account_sha256="0"*64)):
        row = load(receipt(**changes))
        assert row["status"] == "account_mismatch" and not row["windows"] and not row["checked_at"]
    for value in (1, "yes", None):
        assert load(receipt(), data=plan(auto_update=value))["status"] == "invalid_data"
    manual = load(receipt(), data=plan(auto_update=False))
    assert manual["windows"]["gemini-5h"]["used_percent"] == 89 and "auto_update" not in manual


def test_private_workbench_picks_up_writes_without_waiting_for_server_collection(tmp_path, monkeypatch):
    monkeypatch.setattr(google_ai, "_agy", lambda *a: pytest.fail("web attempted Antigravity"))
    folder = tmp_path / "private/google-ai"
    folder.mkdir(parents=True)
    (folder / "google-ai-team.json").write_text(json.dumps(plan()))
    file = folder / "google-ai-team.browser.json"
    config = tmp_path / "config/resource-subscriptions.yml"
    config.parent.mkdir()
    config.write_text(json.dumps({"sources": [WEB]}))
    data = tmp_path / "data/account-limits.json"
    data.parent.mkdir()
    data.write_text(json.dumps({"codex": [], "resources": [load(receipt())]}))

    def live():
        [result] = subscription_snapshot(tmp_path)["resources"]
        assert result == collect_resources([WEB], [load(receipt())], None,
                                           now=NOW.isoformat(), private_dir=folder.parent)[0]
        return result

    assert live()["status"] == "pending"
    file.write_text(json.dumps(receipt()))
    assert live()["windows"]["gemini-5h"]["used_percent"] == 12.3
    page = content(tmp_path, "account-limits", authenticated=True)
    assert "12.3%" in page and "89.0%" not in page and "每 30 分钟" in page
    assert "最近自动检查" in page and "用量观测" in page and "套餐核验于 2026-01-02" in page
    assert "单次核验" not in page and "Antigravity" not in page and ACCOUNT not in page
    assert summary(tmp_path, ["account-limits"], True)["account-limits"]["ok"] == 1
    assert summary(tmp_path, ["account-limits"], False) == {}
    with pytest.raises(PermissionError):
        content(tmp_path, "account-limits", authenticated=False)
    file.write_text(json.dumps(receipt(status="auth_error", last_success_at=None, gemini_usage=None)))
    failed = content(tmp_path, "account-limits", authenticated=True)
    assert "请重新登录 Gemini 网页" in failed and "最近自动检查" in failed and "暂无有效读数" in failed
    assert "用量观测" not in failed and "--used:" not in failed
    assert summary(tmp_path, ["account-limits"], True)["account-limits"]["ok"] == 0
    for bad in ('{}', '{"schema":1,' + json.dumps(receipt())[1:], 'x' * 5000):
        file.write_text(bad)
        assert live()["status"] == "invalid_data" and not live()["windows"]
    other = file.with_name("google-ai-other.browser.json")
    file.rename(other)
    other.write_text(json.dumps(receipt()))
    file.symlink_to(other)
    assert live()["status"] == "invalid_data" and not live()["windows"]
    config.write_text(json.dumps({"sources": [dict(WEB, enabled=False)]}))
    assert not subscription_snapshot(tmp_path)["resources"]
