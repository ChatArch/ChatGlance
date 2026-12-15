"""The monthly Ultra benefit remains distinct from project limits and cash balances."""
from datetime import datetime, timedelta, timezone
import json

import pytest

from chatglance import config, gemini, instances, refresh
from chatglance.gemini_view import render_ultra
from chatglance.resource_subscriptions import collect_resources, load_resource_config, ultra_snapshot
from chatglance.workbench_data import summary
from chatglance.workbench_pages import content, subscription_snapshot

SOURCE = {"id": "ultra", "type": gemini.ULTRA_TYPE, "enabled": True}
NOW = datetime(2028, 6, 14, 17, tzinfo=timezone.utc)
STAMP = "2028-06-14T17:00:00Z"
GRANT = dict(month="2028-06", monthly_usd=40, expires_on="2029-06-15", applied=False, billing_available=False)
SEED = dict(observed_at=STAMP, grant=GRANT)
BROWSER = dict(schema=1, attempted_at=STAMP, last_success_at=STAMP, grant=GRANT, status="ok")


def write(path, obj):
    path.write_text(json.dumps(obj))
    path.chmod(0o600)


@pytest.fixture
def seed(tmp_path):
    file = tmp_path / "private" / gemini.ULTRA_TYPE / "ultra.json"
    file.parent.mkdir(parents=True)
    write(file, SEED)
    return file


def view(seed, now=NOW):
    return ultra_snapshot(seed.parents[1], now=now)


def test_offer_without_an_available_account(seed):
    row = view(seed)
    assert row["status"] == "ok" and row["grant"] == GRANT and not row["browser"]
    assert collect_resources([SOURCE], [], lambda *_: pytest.fail("network access"),
                             now=STAMP, private_dir=seed.parents[1]) == [row]
    page = render_ultra(row, now=NOW)
    for text in ('data-sync="unapplied"', "Gemini Ultra 开发者赠金", "$40", "2029-06-15", "未应用",
                 "无可用结算账号", "余额未知", "人工核验", "可能产生自付费用", "2028-06-15 01:00"):
        assert text in page
    assert not any(s in page for s in ("剩余", "已用", "已领取", "自动停", "<form", "<button", "API_KEY"))
    assert page.count('rel="noopener noreferrer"') == 2


@pytest.mark.parametrize("applied", [True, False])
def test_browser_overrides_manual_without_inventing_balance(seed, applied):
    write(seed.with_suffix(".browser.json"), {**BROWSER, "grant": dict(
        GRANT, applied=applied, billing_available=True, monthly_usd=100)})
    row = view(seed)
    page = render_ultra(row, now=NOW)
    assert row["browser"] and "浏览器同步" in page and "余额未知" in page and "$100" in page
    assert "$40" not in page and "无可用结算账号" not in page
    assert ("已应用至结算账号" if applied else "待选择结算账号") in page


@pytest.mark.parametrize("bad", [
    {"billing_account": "CANARY"}, {"monthly_usd": "$40"}, {"monthly_usd": True}, {"monthly_usd": 4},
    {"applied": True}, {"billing_available": 1}, {"applied": None}, {"month": "2028-05"},
    {"month": "CANARY"}, {"expires_on": "2030-01-01"}, {"expires_on": "2028-06-14"},
    {"expires_on": "2029-01-02<svg>"}, {"expires_on": "2029-02-29"}, {"expires_on": None},
])
def test_reject_unexpected_grant(seed, bad):
    grant = {**GRANT, **bad}
    write(seed, dict(SEED, grant=grant))
    row = view(seed)
    assert row["status"] == "invalid_data" and row["grant"] is None and "CANARY" not in str(row)
    page = render_ultra(dict(row, grant=grant, status="ok", last_successful_at=STAMP), now=NOW)
    assert "CANARY" not in page and "$" not in page and "<svg" not in page


@pytest.mark.parametrize("bad", [
    {"schema": True}, {"status": "<script>"}, {"at": "CANARY"}, {"last_success_at": None},
    {"grant": None}, {"attempted_at": "2028-06-15T01:00:00Z"}, {"status": []},
    {"last_success_at": "2028-06-13T17:00:00Z"},
])
def test_no_manual_fallback_on_corrupt_browser_data(seed, bad):
    write(seed.with_suffix(".browser.json"), {**BROWSER, **bad})
    row = view(seed)
    assert row["status"] == "invalid_data" and row["grant"] is None and "CANARY" not in str(row)


def test_failure_clocks_and_month_boundary(seed):
    browser = seed.with_suffix(".browser.json")
    write(browser, {**BROWSER, "status": "timeout"})
    page = render_ultra(view(seed), now=NOW)
    assert "上次未应用" in page and "采集超时" in page
    write(browser, BROWSER)
    assert view(seed, NOW + timedelta(hours=36))["status"] == "ok"
    assert view(seed, NOW + timedelta(hours=37))["status"] == "overdue"
    next_month = datetime(2028, 6, 30, 16, tzinfo=timezone.utc)
    assert view(seed, next_month)["status"] == "outdated"
    assert "$40" not in render_ultra(view(seed), now=next_month)
    for status in ("account_mismatch", "invalid_data"):
        write(browser, dict(BROWSER, status=status))
        assert view(seed)["grant"] is None


def test_no_unsafe_paths_or_duplicate_fields(seed):
    seed.chmod(0o644)
    assert view(seed)["status"] == "invalid_data"
    seed.chmod(0o600)
    seed.write_text('{"grant":null,' + json.dumps(SEED)[1:])
    assert view(seed)["status"] == "invalid_data"
    other = seed.rename(seed.with_suffix(".bak"))
    assert view(seed)["status"] == "pending"
    seed.symlink_to(other)
    assert view(seed)["status"] == "invalid_data"


def test_workbench_only_with_free_quota_and_without_remote_access(seed, tmp_path, monkeypatch):
    cfg = tmp_path / "config/resource-subscriptions.yml"
    cfg.parent.mkdir()
    (tmp_path / "data").mkdir()
    free = {"id": "free", "type": gemini.TYPE, "enabled": True}
    for bad in (dict(SOURCE, id="other"), dict(SOURCE, api_key="CANARY"), dict(SOURCE, monthly_usd=40)):
        write(cfg, {"sources": [bad]})
        with pytest.raises(ValueError):
            load_resource_config(cfg)
    write(cfg, {"sources": [SOURCE]})
    monkeypatch.setattr(config, "collection_settings", lambda **kw: {"subscriptions": None})
    now = datetime.now(timezone.utc)
    local = now.astimezone(timezone(timedelta(hours=8)))
    grant = dict(GRANT, month=local.strftime("%Y-%m"), expires_on=(local.date() + timedelta(days=365)).isoformat())
    write(seed, dict(grant=grant, observed_at=now.isoformat().replace("+00:00", "Z")))

    def run():
        return refresh._collect_page("account-limits", tmp_path, tmp_path, profiles=[], actual_cli_tree=False,
                                     allow_offline_regression=False, scheduled=True)
    with pytest.raises(refresh.RefreshError, match="signed-in workbench"):
        run()
    write(cfg.parent / "workbench.json", {"enabled": True})
    update = run()
    assert not update.partial and update.data["resources"][0]["grant"] == grant
    write(tmp_path / "data/account-limits.json", update.data)
    write(cfg, {"sources": [free, SOURCE]})
    with pytest.raises(PermissionError):
        content(tmp_path, "account-limits", authenticated=False)
    assert summary(tmp_path, ["account-limits"], False) == {}
    assert summary(tmp_path, ["account-limits"], True)["account-limits"]["resources"] == [
        "Gemini API 免费额度", "Gemini Ultra 开发者赠金"]
    html = content(tmp_path, "account-limits", authenticated=True)
    assert html.count('id="gemini-ultra-credit"') == 1 and 'id="gemini-api-free"' in html
    write(cfg, {"sources": [dict(SOURCE, enabled=False)]})
    assert not subscription_snapshot(tmp_path)["resources"]
    write(cfg, {"sources": [SOURCE]})
    monkeypatch.setattr(instances, "load_instance", lambda *a, **kw: object())
    assert not subscription_snapshot(tmp_path)["resources"]
