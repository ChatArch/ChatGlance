"""Private workbench rows should reflect the same windows and policy as standalone cards."""

import pytest

from chatglance.account_limits import normalize_account_limits_data
from chatglance.subscription_accounts import render_accounts


def render(*profiles, controls=True, path="/_controls/"):
    data = normalize_account_limits_data({"codex": list(profiles), "reset_control_path": path})
    return render_accounts(data, allow_controls=controls)


def account(name="demo"):
    return {
        "profile": name,
        "status": "ok",
        "subscription_tag": "Pro",
        "windows": [
            {"name": "secondary_window", "window_minutes": 10080, "used_percent": 89,
             "reset_at": "2027-01-31T21:23:00Z"},
            {"name": "primary_window", "window_seconds": 18000, "used_percent": 0,
             "reset_at": "2027-01-30T01:30:00Z"},
        ],
        "reset_credits": {"status": "ok", "available_count": 2},
        "auto_reset": {"policy": {"target_window_seconds": 604800}},
    }


def test_one_closed_disclosure_per_account_with_native_popover():
    output = render(*(account(f"demo {i}") for i in range(6)))
    assert output.count('data-account-state="ok"') == 6
    assert output.count('<details class="reset-card-panel">') == output.count("</details>") == 6
    assert output.count('<iframe loading="lazy"') == 6
    assert output.count('popovertargetaction="hide"') == 6
    assert output.count(">强制用卡…</button>") == 6
    assert "自动用卡" not in output and "检查并用卡" not in output
    assert "/_controls/?profile=demo+5" in output
    assert "重置卡</span>2 张" in output
    assert ">Pro</span>" in output


def test_short_and_weekly_windows_stay_paired_with_local_reset_times():
    row = render(account())
    short, week = row.split('data-window-seconds="604800"')
    assert "5 小时" in short and ">0.0%</strong>" in short
    assert "01-30 09:30" in short and "02-01" not in short
    assert "7 天" in week and ">89.0%</strong>" in week and "is-high" in week
    assert "02-01 05:23" in week and "01-30" not in week


def test_thirty_day_window_and_zero_cards():
    profile = account()
    profile["windows"][0].update(window_seconds=2592000, used_percent=99.2)
    profile["auto_reset"]["policy"]["target_window_seconds"] = 2592000
    profile["reset_credits"]["available_count"] = 0
    output = render(profile)
    assert "30 天" in output and "7 天" not in output
    assert "is-critical" in output and "99.2%" in output
    assert "重置卡</span>0 张" in output


def test_missing_weekly_window_does_not_reuse_short_window():
    profile = account()
    profile["windows"].pop(0)
    profile["auto_reset"]["reason"] = "target_window_missing"
    output = render(profile)
    assert 'data-account-state="attention"' in output
    weekly = output.split('data-window-seconds="604800"')[1].split("</summary>")[0]
    assert "is-unknown" in weekly and "0.0%" not in weekly and "01-30" not in weekly
    assert "总额度窗口未知（不用卡）" in output


@pytest.mark.parametrize("value", [True, float("nan"), "inf", -1])
def test_malformed_percentages_never_get_a_filled_meter(value):
    profile = account()
    profile["windows"][0]["used_percent"] = value
    output = render(profile)
    assert 'data-account-state="attention"' in output
    weekly = output.split('data-window-seconds="604800"')[1].split("</summary>")[0]
    assert "is-unknown" in weekly and "--used:" not in weekly


def test_stale_and_error_are_visible_while_diagnostics_are_escaped_and_collapsed():
    profile = account("<demo>")
    profile.update(status="error", error="401 <broken> token=private", subscription_tag="Plus & <x>",
                   using_last_known_values=True, last_successful_at="2027-01-29T10:00:00Z")
    output = render(profile)
    summary, details = output.split("</summary>")
    assert 'data-account-state="attention"' in summary
    assert "历史值" in summary and "需重新登录" in summary
    assert "Plus &amp; &lt;x&gt;" in summary and "&lt;demo&gt;" in summary
    assert "401" not in summary and "401 &lt;broken&gt;" in details
    assert "上次成功 01-29 18:00" in summary
    assert "上次成功 2027-01-29 18:00" in details and "核对该账号的登录授权" in details
    assert "private" not in output and "<broken>" not in output


@pytest.mark.parametrize("controls,path", [(False, "/_controls/"), (True, "//evil.example/")])
def test_read_only_or_invalid_path_hides_controls_but_keeps_policy(controls, path):
    output = render(account(), controls=controls, path=path)
    assert "最近到期" in output and "可用重置卡" in output
    assert "iframe" not in output and "popovertarget" not in output


def test_empty_profiles():
    assert "暂无 Codex 账号数据" in render()


def test_failed_probe_and_reset_card_have_independent_check_times():
    profile = account()
    profile.update(status="partial", credential_status="valid", using_last_known_values=True,
                   observed_at="2027-01-30T04:15:00Z", last_successful_at="2027-01-29T10:00:00Z",
                   reset_credits={"status": "count_only", "available_count": 1,
                                  "checked_at": "2027-01-30T04:14:00Z"})
    summary, details = render(profile).split("</summary>")
    assert "上次成功 01-29 18:00" in summary and "重置卡详情不完整" in summary
    assert "上次尝试 2027-01-30 12:15" in details and "上次成功 2027-01-29 18:00" in details
    assert "重置卡检查 2027-01-30 12:14" in details and "详情不完整，不执行" in details


def test_failed_observation_never_becomes_a_success_or_leaks_invalid_timestamp_text():
    profile = account()
    profile.update(status="error", observed_at="2027-01-30T04:15:00Z", last_successful_at="token=private")
    output = render(profile)
    assert "上次尝试 2027-01-30 12:15" in output and "暂无成功记录" in output
    assert "上次成功 2027-01-30" not in output and "private" not in output


@pytest.mark.parametrize("cards", [None, {}, {"status": "ok", "available_count": True},
                                   {"status": "ok", "available_count": -1}])
def test_missing_reset_credit_counts_are_flagged(cards):
    output = render({**account(), "reset_credits": cards}, controls=False)
    assert 'data-account-state="attention"' in output and "重置卡未知" in output
    assert "已核对" not in output and "data-account-key=" in output
