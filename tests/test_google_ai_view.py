"""Google's personal account shares the signed-in account list, never its controls."""

import pytest

from chatglance.subscription_dashboard import render_dashboard


def account(**overrides):
    return {
        "type": "google-ai", "plan": "Google AI Ultra 5×", "storage_tb": 20,
        "plan_checked_on": "2026-12-01", "managed_by": "Apple",
        "monthly_usd": "99.99", "member_since": "2026-11-01",
        "checked_at": "2026-12-01T03:00:00Z", "last_successful_at": "2026-12-01T03:00:00Z",
        "status": "ok", "windows": {
            "gemini-5h": {"used_percent": 5.4, "reset_at": "2026-12-01T07:00:00Z"},
            "gemini-weekly": {"used_percent": 45, "reset_at": "2026-12-06T22:00:00Z"},
            "3p-5h": {"used_percent": 0},
            "3p-weekly": {"used_percent": 92, "reset_at": "2026-12-04T22:00:00Z"},
        }, **overrides,
    }


def test_google_first_in_shared_list_without_codex_reset_permissions():
    output = render_dashboard({
        "resources": [account()], "reset_control_path": "/_controls/", "codex": [{"profile": "example"}],
    })
    assert "订阅账号" in output and "2 个账号" in output and "data-sub-attention" in output
    assert "按计划读取 Antigravity 额度" in output and "核验日期" in output
    assert output.count('id="google-ai"') == 1
    google, codex = output.split("</article>", 1)
    assert "example" in codex and "/_controls/?profile=example" in codex
    assert "reset-card-panel" not in google and "自动用卡设置" not in google
    summary, details = google.split("</summary>")
    assert 'data-account-state="ok"' in summary and 'data-account-key="google-ai"' in summary
    assert "Google AI Ultra 5×" in summary and "Antigravity · Gemini" in summary
    assert "5.4%" in summary and "45.0%" in summary and "92.0%" not in summary
    assert "12-01 15:00" in summary and "12-07 06:00" in summary
    assert "Claude 和 GPT" in details and "0.0%" in details and "92.0%" in details
    assert "12-05 06:00" in details and details.count("<time ") == 1
    assert "20 TB" in details and "Apple" in details and "套餐核验于 2026-12-01" in details
    assert "月费标价 US$99.99" in details and "入会 2026-11-01" in details and "续费" not in details
    assert 'href="https://one.google.com/"' in details


def test_gemini_only_subscription_has_no_unavailable_model_warning():
    windows = {key: value for key, value in account()["windows"].items() if key.startswith("gemini-")}
    output = render_dashboard({"resources": [account(windows=windows)]})
    assert 'data-account-state="ok"' in output and "Claude 和 GPT" not in output


def test_google_only_with_stale_readings_marks_history_and_distinct_times():
    output = render_dashboard({"resources": [account(
        status="network_error", checked_at="2026-12-01T04:00:00Z", stale=True,
    )]})
    assert "1 个账号" in output and "Codex 账号" not in output
    assert 'data-account-state="attention"' in output and "历史值" in output
    assert "5.4%" in output and "上次成功 2026-12-01 11:00" in output
    assert "上次尝试 2026-12-01 12:00" in output


@pytest.mark.parametrize("bad", [
    {"status": "account_mismatch", "stale": True},
    {"status": "pending", "windows": {}},
    {"status": [], "windows": []},
    {"windows": {"3p-5h": True, "gemini-5h": {"used_percent": 101}}},
])
def test_invalid_or_mismatched_readings_show_no_percentages_or_raw_errors(bad):
    source = account(**bad, plan="demo@example.org", error="private-message", managed_by="<img>")
    output = render_dashboard({"resources": [source]})
    assert 'data-account-state="attention"' in output and output.count("is-unknown") >= 2
    assert "--used:" not in output and "套餐待核验" in output
    assert all(value not in output for value in ("private-message", "example.org", "<img>"))
