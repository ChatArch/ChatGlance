"""Offline integration checks for the signed-in subscriptions overview."""

from datetime import datetime, timezone
import re

import pytest

from chatglance import gemini, subscription_dashboard, xmrth
from chatglance.resource_subscriptions import AZURE_TYPE, OPENAI_TYPE, SOURCE_TYPE, SOURCE_URL
from chatglance.subscription_dashboard import render_dashboard


STAMP = "2028-02-28T16:05:00Z"  # Already Feb 29 in Beijing.
BALANCE = {
    "type": OPENAI_TYPE, "status": "ok", "total_usd": "100", "remaining_usd": "62.50",
    "observed_on": "2028-02-28", "expires_on": "2028-03-01", "last_successful_at": STAMP,
}
OFFER = {
    "type": gemini.ULTRA_TYPE, "status": "ok", "checked_at": STAMP, "last_successful_at": STAMP,
    "grant": {"month": "2028-02", "monthly_usd": 40, "billing_available": False,
              "applied": False, "expires_on": "2028-02-29"},
}
PACKAGE = {
    "id": "flowpack-a", "label": "共享流量包", "total": 100, "remaining": 24,
    "used": 76, "unit": "GB", "progress_percent": 76, "expires_at": STAMP,
}


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2028, 2, 28, 16, 15, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(subscription_dashboard, "datetime", Clock)


def test_empty_snapshot_keeps_refresh_and_omits_empty_sections():
    output = render_dashboard({"resources": [None, {"kind": "codex"}, {"type": "unsupported"}]})
    assert "暂无订阅数据" in output and 'data-sub-view="all"' in output
    assert "data-sub-section" not in output and "data-sub-attention" not in output
    assert output.count("/_chatglance/reset-policy/pages/?page=account-limits&amp;view=icon") == 1


def test_refresh_help_distinguishes_server_snapshot_and_browser_reads():
    output = render_dashboard({"generated_at": "2028-02-28T16:14:00Z",
                               "resources": [{**BALANCE, "checked_at": STAMP}]})
    assert "服务端 02-29 00:14" in output and "上次成功 02-29 00:05" in output
    assert 'popovertarget="sub-refresh-scope"' in output and "浏览器来源只重读" in output
    assert "可见时每分钟" in output and "回到本页时" in output
    assert "ChatBrowser" in output and "北京时间 09:00" in output and "第 5 和第 30 分钟" in output
    assert "0.2.3" in output and "每小时检查 AI Studio" in output and "旧版本沿用每日计划" in output
    assert "手动刷新均不消耗重置卡" in output and "数据截至 2028-02-28" in output


def test_legacy_calendar_outage_is_absent_from_the_workbench():
    output = render_dashboard({
        "codex": [{"profile": "example", "observed_at": STAMP,
                   "reset_credits": {"status": "ok", "available_count": 0},
                   "windows": [{"window_seconds": 604800, "used_percent": 42}]}],
        "codex_reset": {"status": "error", "using_last_known_values": True,
                        "last_successful_at": "2028-02-27T17:20:00Z"},
    })
    assert 'data-account-state="ok"' in output and "上次成功 02-29 00:05" in output
    assert "公开重置记录" not in output and "上次成功 2028-02-28 01:20" not in output


@pytest.mark.parametrize("source", [
    {**BALANCE, "status": "timeout"},
    {**OFFER, "status": "timeout", "browser": True},
    {"type": gemini.TYPE, "status": "timeout", "last_successful_at": STAMP,
     "quota": {"tier": "free", "window_days": 1,
               "models": [{"name": "Gemini Example", "rpm": [2, 3], "rpd": None, "tpm": None}]}},
])
def test_browser_timeout_preserves_attempt_and_previous_success(source):
    output = render_dashboard({"resources": [{**source, "checked_at": "2028-02-28T16:12:00Z"}]})
    assert "上次尝试 2028-02-29 00:12" in output and "上次成功 2028-02-29 00:05" in output
    card = output.split('<article id="', 1)[1]
    assert "ChatBrowser 自动重试" in card and "第 5 和第 30 分钟" in card
    assert ("每小时复查" in card) == (source["type"] in {gemini.TYPE, gemini.ULTRA_TYPE})
    assert "重新加载本页" not in output and "刷新本页" not in output


def test_manual_and_overdue_credit_observations_are_labeled_separately():
    output = render_dashboard({"resources": [
        {**BALANCE, "type": AZURE_TYPE, "last_successful_at": None},
        {**BALANCE, "status": "overdue", "last_successful_at": "2028-02-25T16:30:00Z"},
    ]})
    assert "人工核对 2028-02-28" in output and "读数过期" in output
    assert "超过 36 小时" in output and "上次成功 2028-02-26 00:30" in output


def test_traffic_failure_times_and_recovery_actions_are_provider_specific():
    failed = {"checked_at": "2028-02-28T16:12:00Z", "last_successful_at": STAMP}
    output = render_dashboard({"resources": [
        {**failed, "type": SOURCE_TYPE, "status": "permission_denied", "stale": True, "records": [PACKAGE]},
        {**failed, "type": xmrth.TYPE, "status": "auth_error"},
    ]})
    assert output.count("上次尝试 2028-02-29 00:12") == 2
    assert output.count("上次成功 2028-02-29 00:05") == 2
    assert "核对资源包查询权限" in output and "在 ChatClash 恢复服务商登录" in output


def test_group_navigation_and_existing_deep_links_resolve_once():
    output = render_dashboard({
        "generated_at": STAMP,
        "codex": [{"profile": "example", "status": "error", "error": "401"}],
        "resources": [
            {"type": SOURCE_TYPE, "status": "empty"}, {"type": xmrth.TYPE, "status": "network_error"},
            {"type": gemini.TYPE, "status": "pending"}, OFFER, BALANCE, {**BALANCE, "type": AZURE_TYPE},
        ],
    })
    views = ["credits", "accounts", "models", "traffic"]
    assert re.findall(r'data-sub-view="([^"]+)"', output) == ["all", *views]
    assert re.findall(r'data-sub-section="([^"]+)"', output) == views
    for key in views:
        assert f'href="#subscription-{key}"' in output and f'id="subscription-{key}"' in output
        assert f'id="subscription-{key}-heading"' in output
    for anchor in ("openai-api-credit", "azure-for-students", "gemini-ultra-credit",
                   "gemini-api-free", "xmrth", "aliyun-shared-traffic"):
        assert output.count(f'id="{anchor}"') == 1
    assert "服务端 02-29 00:05" in output
    assert 'data-account-state="attention"' in output and "data-sub-attention" in output
    assert "data-sub-model" not in output and "等待首次采集免费额度" in output
    assert output.count("$62.50") == 2
    assert "<style" not in output and "<script" not in output


def test_monthly_developer_offer_does_not_imply_a_spendable_balance():
    output = render_dashboard({"resources": [OFFER]})
    assert 'data-sync="unapplied"' in output and "无可用结算账号" in output
    assert "$40" in output and "每月赠金" in output and "余额未知" in output
    assert "可能产生自付费用" in output and 'role="meter"' not in output
    assert "https://me.developers.google.com/benefits" in output
    assert "data-sub-model" not in output and "data-sub-attention" not in output


def test_expired_offer_and_expired_balance_are_not_presented_as_available():
    stamp = "2028-02-28T15:20:00Z"
    expired = {**OFFER, "checked_at": stamp, "last_successful_at": stamp,
               "grant": {**OFFER["grant"], "expires_on": "2028-02-28"}}
    output = render_dashboard({"resources": [expired, {**BALANCE, "expires_on": "2028-02-28"}]})
    assert 'data-sync="outdated"' in output and "$40" not in output
    assert "已到期" in output and "到期前余额" in output and "$62.50" in output
    assert 'role="meter"' not in output


def test_failed_sync_retains_last_balance_but_future_observations_are_rejected():
    failed = {**BALANCE, "status": "auth_required", "expires_on": "2028-02-29"}
    output = render_dashboard({"resources": [failed]})
    assert "登录已失效" in output and "显示上次成功值" in output
    assert "今天到期" in output and 'aria-valuenow="62.5"' in output
    future = render_dashboard({"resources": [{**BALANCE, "observed_on": "2028-03-01"}]})
    assert "当前余额未知" in future and "$62.50" not in future


def test_free_models_keep_more_rows_and_search_in_the_models_section():
    models = [{"name": f"Gemini Test {i}", "rpm": [3, 5], "tpm": None, "rpd": [10, None]}
              for i in range(4)]
    resource = {"type": gemini.TYPE, "status": "ok", "checked_at": STAMP, "last_successful_at": STAMP,
                "quota": {"tier": "free", "window_days": 1, "models": models}}
    output = render_dashboard({"resources": [resource]})
    assert "data-sub-model" in output and "data-sub-empty" in output
    assert "其他免费模型（1）" in output and "不限" in output
    assert all(output.count(row["name"]) == 1 for row in models)
    assert 'data-sub-section="credits"' not in output


def test_cloud_packages_are_separate_and_legacy_codex_metadata_is_ignored():
    second = {**PACKAGE, "id": "flowpack-b", "unit": "TB", "remaining": 92, "used": 8, "progress_percent": 8}
    exhausted = {**PACKAGE, "id": "flowpack-c", "remaining": 0, "used": 100, "progress_percent": 100}
    output = render_dashboard({"resources": [
        {"kind": "codex", "title": "legacy-only"},
        {"type": SOURCE_TYPE, "status": "permission_denied", "stale": True,
         "records": [PACKAGE, second, exhausted, None, {**PACKAGE, "remaining": 101}]},
    ]})
    assert "legacy-only" not in output and 'data-sub-section="accounts"' not in output
    assert "权限不足" in output and "历史数据" in output
    assert output.count('role="meter"') == 2 and "24 GB" in output and "92 TB" in output
    assert "flowpack-a" in output and "flowpack-b" in output and "flowpack-c" not in output
    assert "1 个已耗尽资源包" in output and "到期 2028-02-29" in output


@pytest.mark.parametrize("bad", [{"status": []}, {"records": None}, {"records": 7}])
def test_invalid_cloud_fields_do_not_break_other_sections(bad):
    output = render_dashboard({"resources": [OFFER, {"type": SOURCE_TYPE, **bad}]})
    assert 'id="gemini-ultra-credit"' in output and "$40" in output
    assert 'role="meter"' not in output


def test_snapshot_text_is_escaped_and_untrusted_links_and_css_are_not_used():
    record = {**PACKAGE, "region": "<region>", "label": "<script>x</script>",
              "id": "x & y", "progress_percent": '75" onmouseover="attack()'}
    output = render_dashboard({
        "generated_at": "<img src=x>", "reset_control_path": "//evil.example/",
        "codex": [{"profile": "<example>", "status": "error", "error": "token=sensitive"}],
        "resources": [{"type": SOURCE_TYPE, "source_url": "javascript:attack()", "records": [record]}],
    })
    assert "&lt;region&gt;" in output and "&lt;script&gt;" in output and "x &amp; y" in output
    assert SOURCE_URL in output
    for unsafe in ("<script", "<img", "<example>", "onmouseover", "javascript:", "evil.example", "sensitive"):
        assert unsafe not in output


def test_invalid_quota_omits_search():
    data = {"type": gemini.TYPE, "status": "ok", "checked_at": STAMP,
            "last_successful_at": STAMP, "quota": {"tier": "paid"}}
    output = render_dashboard({"resources": [data]})
    assert "data-sub-model" not in output and "无法核验" in output


def test_dashboard_navigation_and_filters_in_browser(tmp_path):
    """Exercise the packaged assets against a local page with no control endpoints."""
    pytest.importorskip("selenium")
    from pathlib import Path

    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait

    assets = Path(subscription_dashboard.__file__).parent / "resources/workbench"
    models = [dict(name=f"Gemini Test {i}", rpm=[0, 2], tpm=None, rpd=[0, 100]) for i in range(6)]
    data = {"type": gemini.TYPE, "status": "ok", "checked_at": STAMP, "last_successful_at": STAMP,
            "quota": {"tier": "free", "window_days": 1, "models": models}}
    body = render_dashboard({
        "resources": [OFFER, BALANCE, data],
        "codex": [
            {"profile": "alpha", "reset_credits": {"status": "ok", "available_count": 0},
             "windows": [{"window_seconds": 604800, "used_percent": 70}]},
            {"profile": "beta", "status": "error", "error": "401"},
        ],
    })
    body = re.sub(r'<iframe .*?</iframe>', '', body)
    page = tmp_path / "test.html"
    css = "".join((assets / name).read_text() for name in ("app.css", "pages.css", "subscriptions.css",
                                                          "subscription-accounts.css"))
    js = (assets / "subscriptions.js").read_text()
    page.write_text(f'<!doctype html><meta charset="utf-8"><style>{css}</style>{body}<script>{js}</script>')
    options = webdriver.ChromeOptions()
    for opt in ("headless=new", "disable-background-networking", "disable-extensions", "disable-sync",
                "host-resolver-rules=MAP * ~NOTFOUND"):
        options.add_argument("--" + opt)
    with webdriver.Chrome(options=options) as driver:
        def find(selector):
            return driver.find_element(By.CSS_SELECTOR, selector)

        def select(view):
            find(f'[data-sub-view="{view}"]').click()
            WebDriverWait(driver, 3).until(lambda _: find('[data-sub-view][aria-current]').get_attribute(
                'data-sub-view') == view)

        driver.get(page.as_uri() + "#gemini-ultra-credit")
        assert find("#gemini-ultra-credit details").get_property("open")
        assert not find("#subscription-accounts").is_displayed()
        for width in (320, 390, 1024, 1360):
            driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
                "width": width, "height": 850, "deviceScaleFactor": 1, "mobile": False})
            assert all(el.text.strip() for el in driver.find_elements(By.CSS_SELECTOR, "[data-sub-view]"))
            assert driver.execute_script("return document.body.scrollWidth <= innerWidth")
        select("accounts")
        find("[data-sub-attention]").click()
        assert not find('[data-account-state="ok"]').is_displayed()
        assert find('[data-account-state="attention"]').is_displayed()
        select("models")
        box = find("[data-sub-model]")
        box.send_keys("TEST 5")
        assert find('tbody').text.startswith("Gemini Test 5")
        box.send_keys("9")
        assert find("[data-sub-empty]").is_displayed()
        box.clear()
        driver.execute_script("arguments[0].dispatchEvent(new Event('input'))", box)
        assert not find("#gemini-api-free details").get_property("open")
        assert "Gemini Test 0" in find('tbody').text and "Test 5" not in find('tbody').text
        select("all")
        assert all(s.is_displayed() for s in driver.find_elements(By.CSS_SELECTOR, "[data-sub-section]"))
