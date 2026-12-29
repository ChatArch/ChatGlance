"""Opt-in local credit imports, dates, failures and workbench projection."""
from datetime import datetime, timezone
import json

import pytest
import yaml

from chatglance import codex_collector, config, refresh
from chatglance.account_limits import render_account_limits_html
from chatglance.resource_subscriptions import (
    AZURE_TYPE, OPENAI_TYPE, collect_resources, load_resource_config,
)
from chatglance.workbench_pages import content


AZURE = {"id": "azure", "type": AZURE_TYPE, "enabled": True}
PRO = {"id": "pro", "type": OPENAI_TYPE, "enabled": True, "monthly_usd": "250"}
TODAY = "2026-03-21T22:30:00Z"
BALANCE = {"total_usd": "80.00", "remaining_usd": "62.50",
           "observed_on": "2026-03-21", "expires_on": "2027-03-20"}
EARLIER = {**BALANCE, "observed_on": "2026-03-18", "remaining_usd": "64.20"}


def state(**updates):
    return {**dict(schema=1, status="ok", attempted_at=TODAY, last_success_at=TODAY,
                   balance=BALANCE, history=[EARLIER, BALANCE]), **updates}


def write(root, source, data):
    folder = root / "private" / source["type"]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (source["id"] + ".browser.json")
    path.write_text(json.dumps(data))
    return path


def configure(root, sources):
    path = root / "config/resource-subscriptions.yml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(yaml.safe_dump({"sources": sources}))
    return load_resource_config(path)


def collect(root, source=AZURE, previous=None, now=TODAY):
    return collect_resources([source], previous or [], lambda _: pytest.fail("request"),
                             now=now, private_dir=root / "private")[0]


def render(row):
    return render_account_limits_html({"resources": [row]})


@pytest.mark.parametrize("value", [None, 200, True, "0", "-100", "1e3", "1234.567", "CANARY"])
def test_expected_plan_is_amount_string_only(tmp_path, value):
    with pytest.raises(ValueError):
        configure(tmp_path, [AZURE, {**PRO, "monthly_usd": value}])


def test_credit_sources_coexist_with_other_resources_and_require_explicit_enable(tmp_path):
    traffic = dict(id="traffic", type="aliyun-shared-traffic", profile="default", enabled=True)
    sources = [AZURE, PRO, traffic]
    assert configure(tmp_path, sources) == sources
    with pytest.raises(ValueError):
        configure(tmp_path, [AZURE, {**PRO, "monthly_usd": "250", "token": "CANARY"}])
    with pytest.raises(ValueError):
        configure(tmp_path, [{**AZURE, "monthly_usd": "250"}])
    with pytest.raises(ValueError):
        configure(tmp_path, [PRO, {**PRO, "id": "other"}])


def test_unknown_plan_balance_is_never_inferred(tmp_path):
    (tmp_path / "private" / OPENAI_TYPE).mkdir(parents=True)
    (tmp_path / "private" / OPENAI_TYPE / "pro.json").write_text(json.dumps(BALANCE))
    row = collect(tmp_path, PRO)
    html = render(row)
    assert "尚未同步" in html and "当前余额未知" in html
    assert "每月赠金 $250（Pro）" in html and "ChatGPT Pro · API 赠金" in html
    assert "https://platform.openai.com/settings/organization/billing/credit-grants" in html
    assert "https://platform.openai.com/usage" in html
    assert "$62.50" not in html and 'role="meter"' not in html
    assert "每月赠金" not in render(collect(tmp_path, {k: v for k, v in PRO.items() if k != "monthly_usd"}))
    write(tmp_path, PRO, state(status="auth_required", last_success_at=None, balance=None, history=[]))
    html = render(collect(tmp_path, PRO))
    assert "登录已失效" in html and "当前余额未知" in html and "尚未同步" not in html
    write(tmp_path, PRO, state())
    html = render(collect(tmp_path, PRO))
    assert "$62.50" in html and "$80.00" in html and "每月赠金 $250（Pro）" in html
    assert "当前余额未知" not in html and "Microsoft" not in html


def test_manual_azure_used_when_first_attempt_fails(tmp_path):
    path = write(tmp_path, AZURE, state(status="timeout", last_success_at=None, balance=None, history=[]))
    path.with_name("azure.json").write_text(json.dumps(EARLIER))
    html = render(collect(tmp_path))
    assert "加载余额页超时" in html and "显示人工核对值" in html and "$64.20" in html
    assert "上次成功" not in html and "数据截至 2026-03-18" in html


@pytest.mark.parametrize(("status", "expected"), [
    ("auth_required", "登录已失效"), ("account_mismatch", "账号或订阅不匹配"),
    ("invalid_data", "无法核验"), ("network_error", "请检查网络"),
    ("timeout", "加载余额页超时"), ("browser_error", "浏览器采集失败"),
])
def test_failed_attempt_keeps_success_time_and_original_amount(tmp_path, status, expected):
    later = "2026-03-22T22:30:00Z"
    write(tmp_path, AZURE, state(status=status, attempted_at=later))
    html = render(collect(tmp_path, now=later))
    assert f'data-sync="{status}"' in html and expected in html
    assert "上次尝试 2026-03-23 06:30" in html and "上次成功 2026-03-22 06:30" in html
    assert "显示上次成功值" in html and "数据截至 2026-03-21" in html and "$62.50" in html
    assert "余额减少 $1.70" in html


def test_browser_fractional_seconds_preserve_order_and_render_local_time(tmp_path):
    success = "2026-03-21T22:30:00.37Z"
    attempt = "2026-03-21T22:31:00.12345Z"
    write(tmp_path, AZURE, state(status="timeout", attempted_at=attempt, last_success_at=success))
    row = collect(tmp_path, now=attempt)
    assert row["status"] == "timeout"
    assert row["checked_at"] == "2026-03-21T22:31:00.123450Z"
    assert row["last_successful_at"] == "2026-03-21T22:30:00.370000Z"
    html = render(row)
    assert "上次尝试 2026-03-22 06:31" in html and "上次成功 2026-03-22 06:30" in html
    write(tmp_path, AZURE, state(attempted_at=success, last_success_at=attempt))
    assert collect(tmp_path, now=attempt)["status"] == "invalid_data"


def test_overdue_and_recovery_use_automation_time_not_refresh_time(tmp_path):
    write(tmp_path, AZURE, state())
    later = "2026-03-23T22:30:00Z"
    stale = collect(tmp_path, now=later)
    assert stale["status"] == "overdue" and "超过 36 小时" in render(stale)
    write(tmp_path, AZURE, state(attempted_at=later, last_success_at=later))
    html = render(collect(tmp_path, now=later, previous=[stale]))
    assert 'class="credit-warning"' not in html and 'data-sync="ok"' in html
    assert "上次成功 2026-03-24 06:30" in html and "数据截至 2026-03-21" in html


@pytest.mark.parametrize("change", [{"total_usd": "90"}, {"expires_on": "2027-03-01"},
                                     {"remaining_usd": "45.50"}, {"observed_on": "2026-03-02"}])
def test_incomparable_history_never_computes_spend(tmp_path, change):
    write(tmp_path, AZURE, state(history=[{**EARLIER, **change}, BALANCE]))
    row = collect(tmp_path)
    assert row["status"] == "ok" and "comparison" not in row


@pytest.mark.parametrize("updates", [
    {"schema": True}, {"status": "other CANARY"}, {"status": []}, {"account": "CANARY"},
    {"balance": {**BALANCE, "token": "CANARY"}}, {"last_success_at": "2026-03-30T01:01:01Z"},
    {"balance": None}, {"attempted_at": "2000-03-30"}, {"attempted_at": "20260321T223000Z"}, {"history": [BALANCE, EARLIER]},
    {"history": []}, {"history": [BALANCE, BALANCE]}, {"history": [EARLIER]}, {"history": [None]},
    {"history": [{**EARLIER, "expires_on": "2026-03-17"}, BALANCE]}, {"history": [BALANCE] * 91}, {"history": [{"error": "CANARY"}]},
])
def test_untrusted_state_is_rejected_and_validated_prior_kept(tmp_path, updates):
    write(tmp_path, AZURE, state())
    prior = collect(tmp_path)
    write(tmp_path, AZURE, state(**updates))
    row = collect(tmp_path, previous=[{**prior, "raw": "CANARY"}])
    assert row["status"] == "invalid_data" and row["remaining_usd"] == "62.50"
    assert "CANARY" not in json.dumps(row)
    for changed in ({"id": "other"}, {"type": OPENAI_TYPE}, {"remaining_usd": "10000"}):
        assert "remaining_usd" not in collect(tmp_path, previous=[{**prior, **changed}])


def test_symlink_cannot_be_used_as_browser_state(tmp_path):
    path = write(tmp_path, AZURE, state())
    path.symlink_to(path.rename(tmp_path / "elsewhere.json"))
    assert collect(tmp_path)["status"] == "invalid_data"


def test_account_refresh_collects_both_and_flags_partial_failures(tmp_path, monkeypatch):
    configure(tmp_path, [AZURE, PRO])
    monkeypatch.setattr(config, "collection_settings", lambda **kw: {"subscriptions": None})
    monkeypatch.setattr(codex_collector, "collect_account_limits", lambda **kw: pytest.fail("CRS request"))

    def update(scheduled):
        return refresh._collect_page("account-limits", tmp_path, tmp_path, profiles=[], scheduled=scheduled,
                                     actual_cli_tree=False, allow_offline_regression=False)

    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    fresh = state(attempted_at=now, last_success_at=now)
    write(tmp_path, AZURE, fresh)
    write(tmp_path, PRO, {**fresh, "status": "auth_required"})
    failed = update(True)
    assert failed.partial and "登录已失效" in str(failed.page)
    assert len(failed.data["resources"]) == 2
    write(tmp_path, PRO, fresh)
    assert not update(False).partial and not update(True).partial


def test_workbench_rereads_credit_files_but_not_disabled_sources(tmp_path):
    configure(tmp_path, [AZURE, PRO])
    write(tmp_path, AZURE, state())
    write(tmp_path, PRO, state())
    (tmp_path / "data").mkdir()
    snapshot = tmp_path / "data/account-limits.json"
    snapshot.write_text(json.dumps({"resources": [collect(tmp_path), collect(tmp_path, PRO)]}))
    before = snapshot.read_bytes()

    def page():
        return content(tmp_path, "account-limits", authenticated=True)

    assert page().count("$62.50") == 2
    write(tmp_path, PRO, state(status="account_mismatch"))
    assert "账号或订阅不匹配" in page() and snapshot.read_bytes() == before
    configure(tmp_path, [AZURE, {**PRO, "enabled": False}])
    assert "ChatGPT Pro" not in page() and "Azure for Students" in page()
    (tmp_path / "private/instance-owned").write_text("bad")
    assert "Azure for Students" not in page()
    with pytest.raises(PermissionError):
        content(tmp_path, "account-limits", authenticated=False)


def test_verified_empty_openai_grants_are_not_spend_or_missing_data(tmp_path):
    from chatglance.account_limits import _render_credit
    empty = {"no_grants": True, "observed_on": "2026-03-22"}
    path = write(tmp_path, PRO, state(balance=empty, history=[EARLIER, BALANCE, empty]))
    row = collect(tmp_path, PRO)
    assert row["status"] == "ok" and row["no_grants"] is True
    assert not ({"comparison", "remaining_usd", "expires_on", "total_usd"} & row.keys())
    for compact in (True, False):
        html = _render_credit(row, today=datetime(2026, 3, 22).date(), compact=compact)
        assert "$0.00" in html and "暂无赠金记录" in html
        assert "已用尽" not in html and "已用 $" not in html and "已到期" not in html
    stale = collect(tmp_path, PRO, now="2026-03-24T12:00:00Z")
    assert stale["status"] == "overdue"
    path.unlink()
    fallback = collect(tmp_path, PRO, [row])
    assert fallback["status"] == "invalid_data" and fallback["no_grants"]
    assert "$0.00" not in render(fallback)
    write(tmp_path, PRO, state(balance=BALANCE, history=[{**empty, "observed_on": "2026-03-19"}, BALANCE]))
    renewed = collect(tmp_path, PRO)
    assert renewed["status"] == "ok" and "comparison" not in renewed


@pytest.mark.parametrize("source, marker", [
    (AZURE, {"no_grants": True}), (PRO, {"no_grants": 1}),
    (PRO, {"no_grants": True, "remaining_usd": "0"}),
    (PRO, {"no_grants": True, "observed_on": "2027-04-12"}),
])
def test_empty_grants_reject_unverified_or_conflicting_data(tmp_path, source, marker):
    row = {"observed_on": "2026-03-22", **marker}
    write(tmp_path, source, state(balance=row, history=[row]))
    assert collect(tmp_path, source)["status"] == "invalid_data"


def test_grant_failure_and_history_visible_even_when_expired(tmp_path):
    from chatglance.account_limits import _render_credit
    write(tmp_path, PRO, state(status="auth_required"))
    row = collect(tmp_path, PRO)
    html = _render_credit(row, today=datetime(2027, 4, 2).date(), compact=True)
    top = html.split("<details>")[0]
    assert "登录已失效" in top and "历史值" in top and "到期前余额" in top
