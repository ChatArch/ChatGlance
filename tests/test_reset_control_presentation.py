"""Only the explicit one-card form can request a redemption."""
import base64
import hashlib
import re

from chatglance.reset_control import CONTROL_CSP, render_control_page


def report():
    return {
        "profile": "Example", "observed_at": "2027-01-15T08:00:00Z", "status": "ok",
        "windows": [{"window_seconds": 18000, "used_percent": 71, "reset_at": "2027-01-15T10:00:00Z"},
                    {"window_seconds": 604800, "used_percent": 25.4, "reset_at": "2027-01-20T00:00:00Z"}],
        "reset_credits": {"available_count": 2, "status": "ok", "next_expires_at": "2027-01-31T11:00:00Z"},
        "auto_reset": {"policy": {"enabled": True, "threshold_percent": 95}, "forecast": {"status": "ok"},
                       "last_action": {"status": "reset_verified", "at": "2027-01-15T02:00:00Z"}},
        "reset_history": [{"profile": "Example", "observed_at": "2027-01-15T00:00:00Z",
                           "reset_at": "2027-01-15T03:00:00Z", "used_percent": 12},
                          {"profile": "another", "reset_at": "2027-01-16T02:00:00Z", "used_percent": 93}],
    }


def test_popup_displays_window_history_without_exposing_policy_or_identifiers():
    text = render_control_page(report(), "force-credential", "refresh-credential")
    assert "2 张" in text and "01-31 19:00" in text and "上次用卡请求" in text
    assert "已确认重置" in text and "5 小时" in text and "7 天" in text
    assert "71.0%" in text and "25.4%" in text and "01-20 08:00" in text
    assert "<details>" in text and "12.0%" in text and "93.0%" not in text
    assert text.count("强制用一张卡") == 1
    for hidden in ("自动用卡", "阈值", "检查并用卡", "预测", "95%", "toggle", "name=\"confirm\"", "name=\"action\""):
        assert hidden not in text
    assert 'name="csrf" value="force-credential"' in text and 'name="csrf" value="refresh-credential"' in text


def test_unknown_and_stale_data_are_distinct_from_zero_usage():
    data = report()
    data.update(profile='<b>"profile"</b>', status="error", last_successful_at="2027-01-14T00:00:00Z",
                reset_credits={"status": "stale", "available_count": 4}, error="internal-info")
    data["windows"][0]["used_percent"] = False
    data["windows"][1]["used_percent"] = 0
    text = render_control_page(data, "force", "refresh")
    assert "&lt;b&gt;" in text and "<b>" not in text and "internal-info" not in text
    assert "上次成功 01-14 08:00" in text and "4 张（历史值）" in text
    assert "已用 —" in text and "已用 0.0%" in text
    empty = render_control_page({"profile": "demo"}, "force", "refresh")
    assert "暂无额度读数" in empty and "暂无记录" in empty and "未知" in empty


def test_theme_and_action_scripts_have_exact_csp_hashes():
    text = render_control_page(report(), "force", "refresh")
    scripts = re.findall(r"<script>(.*?)</script>", text, re.S)
    assert len(scripts) == 3
    for script in scripts:
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        assert f"'sha256-{digest}'" in CONTROL_CSP
    assert "script-src 'unsafe-inline'" not in CONTROL_CSP
    assert "form-action 'self'" in CONTROL_CSP and "frame-ancestors 'self'" in CONTROL_CSP
    assert "parent.document" in scripts[0] and "fetch(" not in scripts[0] and "localStorage" not in scripts[0]
    assert "window.confirm(" in scripts[1] and "fetch(form.action" in scripts[1]
    assert "force-one-credit" not in scripts[2] and "use-credit" not in scripts[2]
