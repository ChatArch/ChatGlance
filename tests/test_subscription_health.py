"""The signed-in home and detail pages count sources, not just accounts."""

from datetime import datetime, timedelta, timezone

from chatglance import gemini, google_ai, xmrth
from chatglance.resource_subscriptions import AZURE_TYPE, OPENAI_TYPE, SOURCE_TYPE
from chatglance.subscription_dashboard import render_dashboard
from chatglance.subscription_health import subscription_health


NOW = datetime(2028, 6, 7, 10, tzinfo=timezone(timedelta(hours=8)))
STAMP = NOW.isoformat()
PAST = (NOW - timedelta(hours=2)).isoformat()


def test_all_sources_counted_once_and_empty_grants_are_a_success():
    profile = {"profile": "test", "status": "ok", "observed_at": STAMP,
               "windows": [{"used_percent": 23}], "reset_credits": {"status": "ok", "available_count": 0}}
    data = {"codex": [profile] * 4, "resources": [
        {"kind": "codex", "profiles": ["test"]},
        {"type": OPENAI_TYPE, "status": "ok", "no_grants": True, "last_successful_at": STAMP},
        {"type": AZURE_TYPE, "status": "auth_required", "remaining_usd": "0.00",
         "checked_at": STAMP, "last_successful_at": PAST},
        {"type": gemini.ULTRA_TYPE, "status": "ok", "last_successful_at": PAST},
        {"type": gemini.TYPE, "status": "ok", "last_successful_at": PAST},
        {"type": google_ai.TYPE, "status": "network_error", "stale": True, "label": "First"},
        {"type": google_ai.TYPE, "id": "google-ai-second", "status": "ok", "label": "Second"},
        {"type": xmrth.TYPE, "status": "ok", "last_successful_at": STAMP},
        {"type": SOURCE_TYPE, "status": "empty", "last_successful_at": STAMP},
    ]}
    health = subscription_health(data, now=NOW)
    assert (health["ok"], health["total"]) == (9, 12)
    azure, free, google = health["issues"]
    assert azure == dict(label="Azure for Students", anchor="azure-for-students", reason="登录已失效 · 历史值",
                         timing="尝试 06-07 10:00 · 上次成功 06-07 08:00")
    assert free["reason"] == "读数过期"
    assert google["label"] == "Google AI First" and google["reason"] == "网络异常 · 历史值"


def test_age_and_card_warnings_and_no_raw_errors_in_summary():
    data = {"codex": [
        {"profile": "private", "status": "ok", "observed_at": PAST, "windows": [{"used_percent": 0}],
         "reset_credits": {"status": "stale", "available_count": 0}},
    ], "resources": [
        {"type": SOURCE_TYPE, "status": "ok", "last_successful_at": PAST, "records": [{}]},
        {"type": OPENAI_TYPE, "status": "invalid_data", "error": "do-not-echo"},
        {"type": AZURE_TYPE, "status": "ok", "expires_on": "2028-06-06"},
    ]}
    health = subscription_health(data, now=NOW)
    assert "private" not in str(health) and "do-not-echo" not in str(health)
    assert health["ok"] == 0
    traffic, credit, expired, account = health["issues"]
    assert traffic["reason"] == "读数过期 · 历史值" and expired["reason"] == "已到期"
    assert credit["reason"] == "数据无法核验" and credit["timing"] == "暂无成功记录"
    assert "重置卡为历史值" in account["reason"] and "读数过期" in account["reason"]


def test_banner_appears_before_collapsed_cards_and_clears_on_recovery():
    data = {"resources": [{"type": OPENAI_TYPE, "status": "auth_required"}]}
    output = render_dashboard(data)
    assert output.index('class="sub-health"') < output.index('<article id="openai-api-credit"')
    assert '<a href="#openai-api-credit">OpenAI API 赠金</a>' in output
    assert "登录已失效" in output.split("<article", 1)[0]
    data["resources"][0].update(status="ok", no_grants=True, last_successful_at=datetime.now(timezone.utc).isoformat())
    assert 'class="sub-health"' not in render_dashboard(data)
