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


def web_account(**overrides):
    return {**account(), "id": "google-ai-work", "label": "Work", "usage_source": "gemini-web",
            "plan": "Google AI Pro", "storage_tb": 2, "monthly_usd": "19.99", **overrides}


def test_two_google_accounts_have_independent_disclosures_and_sources_before_codex():
    output = render_dashboard({"resources": [account(label="Home"), web_account()],
                               "codex": [{"profile": "example"}]})
    assert "3 个账号" in output and "按计划读取 Antigravity" in output and "不会自动更新" in output
    first, second, rest = output.split("</article>", 2)
    assert "example" in rest and "example" not in second
    assert 'id="google-ai"' in first and 'data-account-key="google-ai"' in first
    assert 'id="google-ai-work"' in second and 'data-account-key="google-ai-work"' in second
    assert "<strong>Home</strong>" in first and "<strong>Work</strong>" in second
    for row in (first, second):
        assert row.count("<details>") == 1 and row.count("</details>") == 1
        assert 'data-account-state="ok"' in row and "reset-card-panel" not in row
    assert "Google AI Ultra" in first and "Claude 和 GPT" in first and "92.0%" in first
    assert "Google AI Pro" in second and "Gemini 网页 · 单次核验" in second
    assert "网页核验 12-01 11:00" in second and "https://gemini.google.com/usage" in second
    assert second.count("data-window-seconds") == 2 and "12-07 06:00" in second
    assert all(value not in second for value in ("Antigravity", "Claude 和 GPT", "92.0%", "Ultra", "Home"))


def test_web_only_empty_snapshot_and_overdue_times():
    empty = render_dashboard({"resources": [web_account(status="pending", windows={},
                                                       checked_at=None, last_successful_at=None)]})
    assert "Antigravity" not in empty and "暂无网页核验记录" in empty and "等待网页核验" in empty
    assert 'data-account-state="attention"' in empty and empty.count("is-unknown") == 2
    expired = render_dashboard({"resources": [web_account(status="overdue", stale=True)]})
    assert "额度读数过期" in expired and "历史值" in expired and "<time " not in expired
    assert 'data-account-state="attention"' in expired and "5.4%" in expired
    assert "网页核验 2026-12-01 11:00" in expired and "上次尝试" not in expired


def test_web_auto_update_must_be_explicit():
    output = render_dashboard({"resources": [web_account(auto_update=True)]})
    assert "Gemini 网页 · 自动采集" in output and "单次核验" not in output
    assert "Antigravity" not in output and "已启用自动采集" in output


def test_duplicate_or_malformed_key_cannot_create_duplicate_fragments_or_expose_labels():
    output = render_dashboard({"resources": [account(), account(id="bad#", label="demo@example.org")]})
    assert "1 个账号" in output and output.count('id="google-ai"') == 1
    assert "bad#" not in output and "example.org" not in output


def test_google_first_in_shared_list_without_codex_reset_permissions():
    output = render_dashboard({
        "resources": [account()], "reset_control_path": "/_controls/", "codex": [{"profile": "example"}],
    })
    assert "订阅账号" in output and "2 个账号" in output and "data-sub-attention" in output
    assert "按计划读取 Antigravity 额度" in output and "核验日期" in output
    assert output.count('id="google-ai"') == 1
    google, codex = output.split("</article>", 1)
    assert "example" in codex and "/_controls/?profile=example" in codex
    assert "reset-card-panel" not in google and "强制用卡" not in google and "自动用卡" not in google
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
