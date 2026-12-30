"""Personal CLI credits belong to the signed-in account table and its health rollup."""

from datetime import datetime, timedelta, timezone

import pytest

from chatglance import kling, workbench_data, workbench_pages
from chatglance.subscription_dashboard import render_dashboard
from chatglance.subscription_health import subscription_health


def account(**changes):
    stamp = datetime.now(timezone.utc).isoformat()
    return {"type": kling.TYPE, "id": "kling", "plan": "钻石会员", "balance": 2345,
            "status": "ok", "checked_at": stamp, "last_successful_at": stamp, **changes}


def test_personal_balance_in_shared_account_list_with_no_usage_meter_or_controls():
    html = render_dashboard({"resources": [account(), account(balance=1234.5)],
                             "codex": [{"profile": "example"}], "reset_control_path": "/_controls/"})
    assert "订阅账号" in html and "2 个账号" in html and html.count('id="kling"') == 1
    assert "服务端定时或手动刷新" in html and "官方 CLI" in html
    article = html.split('<article id="kling"', 1)[1].split("</article>", 1)[0]
    summary, details = article.split("</summary>")
    assert 'data-account-state="ok"' in summary and 'data-account-key="kling"' in summary
    assert "可灵 AI" in summary and "钻石会员" in summary and "上次成功" in summary
    assert "1,234.5 点" in summary and "灵感值余额" in summary
    assert "https://klingai.com/app/membership/membership-plan" in details and "北京时间" in details
    assert not any(s in article for s in ("已用", "acct-bar", "reset-policy", "/_controls/", "日赠"))
    assert "/_controls/?profile=example" in html


def test_zero_and_missing_are_distinct():
    zero = render_dashboard({"resources": [account(balance=0, plan=None)]})
    assert "1 个账号" in zero and "个人空间" in zero and "0 点" in zero
    assert 'data-account-state="ok"' in zero and "开发者赠金" not in zero
    missing = render_dashboard({"resources": [account(balance=None)]})
    assert "数据无法核验" in missing and 'data-account-state="attention"' in missing
    assert 'href="#kling"' in missing and "0 点" not in missing


@pytest.mark.parametrize("status", ["auth_error", "account_mismatch", "pending"])
def test_unverified_accounts_never_expose_old_amounts_or_provider_messages(status):
    row = account(status=status, stale=True, error="private provider error", label="secret identity")
    html = render_dashboard({"resources": [row]})
    assert 'data-account-state="attention"' in html and 'href="#kling"' in html
    assert not any(s in html for s in ("2,345", "private provider error", "secret identity"))


def test_rollover_and_stale_history():
    now = datetime(2020, 2, 3, 16, 1, tzinfo=timezone.utc)
    stamp = (now - timedelta(minutes=2)).isoformat()
    row = account(checked_at=stamp, last_successful_at=stamp)
    issue, = subscription_health({"resources": [row]}, now=now)["issues"]
    assert issue["reason"] == "读数过期 · 历史值" and "02-03 23:59" in issue["timing"]
    row.update(status="network_error", stale=True, checked_at=now.isoformat())
    html = render_dashboard({"resources": [row]})
    assert "网络异常 · 历史值" in html and "2,345 点" in html
    assert "上次尝试 2020-02-04 00:01" in html and "上次成功 2020-02-03 23:59" in html


def test_account_and_health_totals_only_for_authenticated_summary(tmp_path, monkeypatch):
    row = account()
    monkeypatch.setattr(workbench_pages, "subscription_snapshot",
                        lambda root: {"resources": [row], "codex": []})
    assert workbench_data.summary(tmp_path, ["account-limits"], False) == {}
    for status, count in (("ok", 1), ("cli_unavailable", 0)):
        row.update(status=status)
        data = workbench_data.summary(tmp_path, ["account-limits"], True)["account-limits"]
        assert data["total"] == data["health"]["total"] == 1
        assert data["ok"] == data["health"]["ok"] == count
        assert data["resources"] == ["可灵 AI"]
        if not count:
            issue, = data["health"]["issues"]
            assert issue["anchor"] == "kling" and "CLI 不可用" in issue["reason"]
