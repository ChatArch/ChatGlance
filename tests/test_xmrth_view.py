"""XMRth subscription card rendered from synthetic account snapshots only."""

from datetime import datetime, timezone

import pytest

from chatglance.xmrth_view import render_xmrth


NOW = datetime(2028, 2, 28, 16, 15, tzinfo=timezone.utc)  # Beijing, February 29


@pytest.fixture
def snapshot():
    return {
        "id": "demo", "type": "chatclash-xmrth", "status": "ok", "stale": False,
        "checked_at": "2028-02-28T16:05:00Z", "last_successful_at": "2028-02-28T16:05:00Z",
        "account": {
            "plan": "V3-示例版", "expires_on": "2028-03-02", "reset_on": "2028-03-01",
            "relay": {"remaining": "1.5 GB", "used": "512 MB"},
            "direct": {"remaining": "1 TB", "used": "512 GB"},
            "checkin": {"date": "2028-02-29", "status": "checked_in", "reward": "80 MB"},
        },
    }


def test_mixed_units_and_beijing_dates(snapshot):
    card = render_xmrth(snapshot, now=NOW)
    assert '<article id="xmrth" data-sync="ok"' in card
    assert "V3-示例版" in card and "2028-03-02 到期" in card and "剩余 2 天" in card
    assert "中继" in card and "专线" in card and "直连" in card and "2028-03-01" in card
    assert card.count('class="resource-package"') == 2
    for value in ("1.5 GB", "512 MB", "1 TB", "512 GB"):
        assert value in card
    for percentage in ("25.0", "33.3"):
        assert f'width: {percentage}%' in card
        assert f'aria-valuenow="{percentage}"' in card
    assert "今日已签到" in card and "80 MB" in card
    assert "上次成功 2028-02-29 00:05" in card


@pytest.mark.parametrize("state", ["auth_error", "network_error", "invalid_data", "overdue"])
def test_failed_refresh_marks_retained_values_with_dates(snapshot, state):
    snapshot.update(status=state, stale=True, checked_at="2028-02-29T00:12:00+08:00")
    card = render_xmrth(snapshot, now=NOW)
    assert f'data-sync="{state}"' in card and 'role="status"' in card
    assert "显示上次成功值" in card and "512 MB" in card
    assert "今日已签到" not in card and "2028-02-29 已签到" in card
    assert "上次成功 2028-02-29 00:05" in card and "2028-02-29 00:12" in card


def test_failed_first_refresh_shows_no_invented_usage(snapshot):
    snapshot.update(status="network_error", account=None, last_successful_at=None)
    card = render_xmrth(snapshot, now=NOW)
    assert "网络" in card and "暂无" in card
    assert "显示上次成功值" not in card and "limit-progress" not in card and "已签到" not in card


@pytest.mark.parametrize(("status", "stamp", "label"), [
    ("already_checked_in", "2028-02-29", "今日已签到"),
    ("checked_in", "2028-02-28", "2028-02-28 已签到"),
    ("unconfirmed", "2028-02-29", "签到未确认"),
])
def test_checkin_requires_an_explicit_confirmation_for_today(snapshot, status, stamp, label):
    snapshot["account"]["checkin"] = {"date": stamp, "status": status}
    card = render_xmrth(snapshot, now=NOW)
    assert label in card and "奖励" not in card
    if label != "今日已签到":
        assert "今日已签到" not in card


def test_missing_or_empty_dimensions(snapshot):
    account = snapshot["account"]
    account.update(reset_on=None, expires_on="2028-02-28", checkin=None,
                   direct={"remaining": "0 B", "used": "0 B"})
    card = render_xmrth(snapshot, now=NOW)
    assert "已到期" in card and "剩余 -" not in card
    assert "签到未确认" in card and "重置日期未知" in card
    assert card.count('role="progressbar"') == 1


def test_raw_fields_and_status_cannot_inject_markup_or_leak_errors(snapshot):
    payload = '<script>alert(1)</script>" onload="bad'
    snapshot.update(id=payload, status=payload, error="private-error", checked_at=payload)
    snapshot["account"].update(plan=payload, secret="private-token", reset_on=payload)
    snapshot["account"]["checkin"]["reward"] = payload
    snapshot["account"]["relay"]["used"] = payload
    card = render_xmrth(snapshot, now=NOW)
    assert 'data-sync="invalid_data"' in card
    assert "<script" not in card and 'onload="bad' not in card
    assert "private-error" not in card and "private-token" not in card


def test_stale_flag_and_zero_remaining_quota(snapshot):
    snapshot["stale"] = True
    snapshot["account"].update(expires_on="2028-02-29", relay={"remaining": "0 GB", "used": "16 GiB"})
    card = render_xmrth(snapshot, now=NOW)
    assert 'data-sync="overdue"' in card and "今日已签到" not in card
    assert "今日到期" in card and 'aria-valuenow="100.0"' in card
