"""Exercise live updates on an offline page with synthetic, read-only snapshots."""
from datetime import datetime, timezone
from pathlib import Path
import re

import pytest

from chatglance import gemini, subscription_dashboard
from chatglance.resource_subscriptions import OPENAI_TYPE


ASSETS = Path(subscription_dashboard.__file__).parent / "resources/workbench"
STAMP = datetime.now(timezone.utc).isoformat()
ENDPOINT = "/api/pages/account-limits/content/"


def fragment(amount):
    models = [{"name": f"Gemini Test {index}", "rpm": [amount, 100], "tpm": None, "rpd": [1, 10]}
              for index in range(6)]
    html = subscription_dashboard.render_dashboard({
        "generated_at": STAMP,
        "reset_control_path": "/test-controls/",
        "resources": [
            {"type": OPENAI_TYPE, "status": "ok", "checked_at": STAMP, "last_successful_at": STAMP,
             "total_usd": "100", "remaining_usd": str(amount), "observed_on": STAMP[:10],
             "expires_on": "2099-12-31"},
            {"type": gemini.TYPE, "status": "ok", "checked_at": STAMP, "last_successful_at": STAMP,
             "quota": {"tier": "free", "window_days": 1, "models": models}},
        ],
        "codex": [
            {"profile": "alpha", "reset_credits": {"status": "ok", "available_count": 0},
             "windows": [{"window_seconds": 604800, "used_percent": amount}]},
            {"profile": "beta", "status": "error", "error": "401"},
        ],
    })
    # Neither the snapshots nor the initial document should open a control frame.
    return re.sub(r"<iframe .*?</iframe>", "", html)


MOCK = """
const live = window.live = {calls: [], timers: [], status: 304, tag: '"initial"', hidden: false};
window.setInterval = (fn, ms) => live.timers.push({fn, ms});
let now = Date.now();
Date.now = () => now;
Object.defineProperties(document, {
  hidden: {get: () => live.hidden},
  visibilityState: {get: () => live.hidden ? 'hidden' : 'visible'}
});
window.fetch = async (url, options = {}) => {
  const headers = new Headers(options.headers || url.headers);
  live.calls.push([options.method || url.method || 'GET', new URL(url.url || url, location.href).pathname,
                   headers.get('If-None-Match')]);
  return new Response(live.status === 304 ? null : live.body, {
    status: live.status, headers: {'Content-Type':'text/html', 'ETag':live.tag}
  });
};
live.trigger = (event, status, tag, body) => {
  now += 60000;
  Object.assign(live, {status, tag, body});
  if (event === 'tick') {
    for (const timer of live.timers) timer.fn();
  } else {
    live.hidden = event === 'hide';
    document.dispatchEvent(new Event('visibilitychange'));
  }
};
"""


@pytest.fixture(scope="module")
def driver():
    pytest.importorskip("selenium")
    from selenium import webdriver

    options = webdriver.ChromeOptions()
    for flag in ("headless=new", "disable-background-networking", "disable-extensions", "disable-sync",
                 "host-resolver-rules=MAP * ~NOTFOUND", "window-size=1260,840"):
        options.add_argument("--" + flag)
    with webdriver.Chrome(options=options) as chrome:
        chrome.execute_cdp_cmd("Network.enable", {})
        chrome.execute_cdp_cmd("Network.setBlockedURLs", {"urls": ["http://*", "https://*"]})
        yield chrome


@pytest.fixture
def page(driver, tmp_path):
    from selenium.webdriver.support.ui import WebDriverWait

    css = "".join((ASSETS / name).read_text() for name in (
        "app.css", "pages.css", "subscriptions.css", "subscription-accounts.css"))
    # Let the file fixture enter the HTTP polling branch. The mock intercepts
    # every fetch, and the browser also blocks HTTP and HTTPS at network level.
    script = (ASSETS / "subscriptions.js").read_text().replace("/^https?:$/.test(location.protocol)", "true")
    path = tmp_path / "subscriptions.html"
    path.write_text(f'<!doctype html><meta charset="utf-8"><style>{css}</style>'
                    f'<main id="work-content">{fragment(10)}</main><script>{MOCK}</script><script>{script}</script>')
    driver.get(path.as_uri())
    assert driver.execute_script("return live.timers.map(t => t.ms)") == [60000]
    driver.execute_script("live.calls.length = 0")

    def find(selector):
        return driver.find_element("css selector", selector)

    def select(view):
        find(f'[data-sub-view="{view}"]').click()
        WebDriverWait(driver, 3).until(lambda _: find('[data-sub-view][aria-current]').get_attribute(
            'data-sub-view') == view)

    return find, select


def trigger(driver, status, *, event="tick", amount=20):
    body = fragment(amount) if status == 200 else "private-error-canary"
    driver.execute_script("live.trigger(...arguments)", event, status, f'"reading-{amount}"', body)
    # Fetch and response parsing resolve asynchronously even with a local Response.
    driver.execute_async_script("const done = arguments[0]; requestAnimationFrame(() => done(true))")
    return driver.execute_script("return live.calls")


def test_live_changes_restore_filters_and_details_without_extra_listeners(driver, page):
    find, select = page
    find("#openai-api-credit summary").click()
    select("accounts")
    find("[data-sub-attention]").click()
    find('[data-account-state="attention"] summary').click()
    select("models")
    find("#gemini-api-free summary").click()
    find("[data-sub-model]").send_keys("Test 5")
    assert "Gemini Test 5" in find("tbody").text

    for index, amount in enumerate((20, 30), 1):
        calls = trigger(driver, 200, amount=amount)
        assert len(calls) == index and calls[-1][:2] == ["GET", ENDPOINT]
        rpm = "tbody tr:not([hidden]) td b"
        if index == 1:
            assert driver.switch_to.active_element == find("[data-sub-model]")
            assert find(rpm).text == "10"
            driver.execute_script("document.activeElement.blur()")
        assert find('[data-sub-view="models"]').get_attribute("aria-current") == "page"
        assert not find("#subscription-accounts").is_displayed()
        assert find("[data-sub-model]").get_property("value") == "Test 5"
        assert "Gemini Test 5" in find("tbody").text and "Test 0" not in find("tbody").text
        assert find(rpm).text == str(amount)
        assert find("#openai-api-credit details").get_property("open")
        assert find('[data-account-state="attention"] details').get_property("open")
        assert find("[data-sub-attention]").get_attribute("aria-pressed") == "true"
        assert driver.execute_script("return live.timers.length") == 1

    search = find("[data-sub-model]")
    search.clear()
    driver.execute_script("arguments[0].dispatchEvent(new Event('input'))", search)
    assert find("#gemini-api-free details").get_property("open")
    assert len(driver.find_elements("css selector", "#gemini-api-free tbody tr")) == 6
    select("accounts")
    assert not find('[data-account-state="ok"]').is_displayed()
    find("[data-sub-attention]").click()
    assert find('[data-account-state="ok"]').is_displayed()
    assert "30.0%" in find('[data-account-state="ok"]').text
    select("credits")
    assert "$30.00" in find("#openai-api-credit").text


def test_hidden_tabs_pause_and_visibility_resumes_with_conditional_get(driver, page):
    find, _ = page
    assert not trigger(driver, 200, event="hide")
    assert not trigger(driver, 200)
    assert len(trigger(driver, 200, event="show")) == 1
    card = find("#openai-api-credit")
    assert "$20.00" in card.text
    calls = trigger(driver, 304)
    assert len(calls) == 2 and calls[-1] == ["GET", ENDPOINT, '"reading-20"']
    assert find("#openai-api-credit") == card


def test_open_popover_defers_replacement_and_only_latest_result_is_applied(driver, page):
    from selenium.webdriver.support.ui import WebDriverWait

    find, _ = page
    find(".sub-refresh-help").click()
    popup = find("#sub-refresh-scope")
    for amount in (20, 30):
        trigger(driver, 200, amount=amount)
        assert popup.is_displayed() and "$10.00" in find("#openai-api-credit").text
    find("#sub-refresh-scope button").click()
    WebDriverWait(driver, 3).until(lambda _: "$30.00" in find("#openai-api-credit").text)
    assert not find("#sub-refresh-scope").is_displayed()


def test_http_errors_keep_prior_reading_until_recovery(driver, page):
    find, _ = page
    for status in (404, 503):
        trigger(driver, status)
        assert "自动重试" in find("#sub-live-status").text
        assert "private-error-canary" not in driver.page_source
        assert "$10.00" in find("#openai-api-credit").text
    trigger(driver, 200)
    assert not find("#sub-live-status").text.strip()
    assert "$20.00" in find("#openai-api-credit").text


@pytest.mark.parametrize("status", [401, 403])
def test_session_expiry_prompts_sign_in_or_reloads(driver, page, status):
    from selenium.webdriver.support.ui import WebDriverWait

    driver.execute_script("live.trigger('tick',arguments[0],'','')", status)
    WebDriverWait(driver, 3).until(lambda browser: browser.execute_script("""
      return performance.getEntriesByType('navigation')[0].type === 'reload'
        || document.getElementById('sub-live-status')?.textContent.includes('登录')
    """))


def test_job_completion_requests_current_data_without_reloading(driver, page):
    find, select = page
    select("accounts")
    find("[data-sub-attention]").click()
    find('[data-account-state="attention"] summary').click()
    original = find("#subscription-dashboard")
    driver.execute_script("""
        const dash = document.querySelector('#subscription-dashboard');
        if (!dash.hasAttribute('data-live-updates')) throw Error('missing listener');
        Object.assign(live, {status:200, tag:'"finished"', body:arguments[0]});
        dash.dispatchEvent(new Event("subscription-refresh"));
    """, fragment(75))
    driver.execute_async_script("requestAnimationFrame(arguments[0])")
    assert driver.execute_script("return live.calls") == [["GET", ENDPOINT, None]]
    assert original == find("#subscription-dashboard")
    assert find('[data-sub-attention]').get_attribute("aria-pressed") == "true"
    assert find('[data-account-state="attention"] details').get_property("open")
    select("credits")
    assert "$75.00" in find("#openai-api-credit").text


def test_banner_tracks_new_readings_without_reloading(driver, page):
    find, _ = page
    assert "Codex beta" in find(".sub-health").text
    clean = subscription_dashboard.render_dashboard({"generated_at": STAMP, "resources": []})
    clean = re.sub(r"<iframe .*?</iframe>", "", clean)
    driver.execute_script("live.trigger('tick',200,'clean',arguments[0])", clean)
    driver.execute_async_script("const done = arguments[0]; requestAnimationFrame(() => done(true))")
    assert not driver.find_elements("css selector", ".sub-health")
    trigger(driver, 200)
    assert "Codex beta" in find(".sub-health").text


def test_mobile_home_health_refresh_disconnection_and_recovery(driver, tmp_path):
    import json
    from string import Template

    from chatglance.subscription_health import subscription_health

    snapshot = {"stamp": STAMP, "resources": ["OpenAI API"], "health": subscription_health({
        "resources": [{"type": OPENAI_TYPE, "status": "auth_required", "remaining_usd": "2",
                       "last_successful_at": STAMP}]})}
    payload = {"signedIn": True, "key": "home", "modules": ["account-limits"], "bookmarks": [],
               "layout": {"pages": [{"id": "home", "title": "工作台", "widgets": [{"kind": "account-limits"}]}],
                          "hidden": []}, "summary": {"account-limits": snapshot}}
    template = Template((ASSETS / "index.html").read_text()).substitute(payload=json.dumps(payload), fragment="")
    body = template[template.index("<body>"):template.index("</body>")]
    css = "".join((ASSETS / name).read_text() for name in ("app.css", "subscriptions.css"))
    script = (ASSETS / "app.js").read_text().replace("/^https?:$/.test(location.protocol)", "true")
    path = tmp_path / "home.html"
    path.write_text(f'<!doctype html><meta charset="utf-8"><style>{css}</style>{body}'
                    f'<script>{MOCK}</script><script>{script}</script></body>')
    driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride",
                           {"width": 320, "height": 730, "mobile": False, "deviceScaleFactor": 1})
    try:
        driver.get(path.as_uri())
        tile = driver.find_element("css selector", "[data-sub-summary]")
        assert "登录已失效 · 历史值" in tile.text
        assert driver.execute_script("return document.documentElement.scrollWidth") <= 320
        assert trigger(driver, 503)[-1][1] == "/api/workbench/subscriptions"
        assert "订阅更新失败" in tile.text and "历史值" in tile.text
        snapshot["health"] = {"total": 1, "ok": 1, "issues": []}
        driver.execute_script("live.trigger('tick',200,'ok',arguments[0])", json.dumps(snapshot))
        driver.execute_async_script("const done = arguments[0]; requestAnimationFrame(() => done(true))")
        assert "项订阅正常" in tile.text and "登录已失效" not in tile.text and "订阅更新失败" not in tile.text
    finally:
        driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
