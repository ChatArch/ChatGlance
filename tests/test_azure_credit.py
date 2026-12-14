"""Student credits are a dated, private observation, independent of refresh time."""
from datetime import date
import json

import pytest
import yaml

from chatglance import codex_collector, config, refresh
from chatglance.account_limits import _render_credit, render_account_limits_html
from chatglance.instances import scope_account_data
from chatglance.resource_subscriptions import AZURE_TYPE, collect_resources, load_resource_config


SOURCE = {"id": "students", "type": AZURE_TYPE, "enabled": True}
OTHER = {"id": "traffic", "type": "aliyun-shared-traffic", "enabled": True, "profile": "example"}
FIELDS = {"total_usd": "80.00", "remaining_usd": "64.20",
          "observed_on": "2025-03-05", "expires_on": "2025-09-30"}


def write_credit(root, fields):
    path = root / "private" / AZURE_TYPE / "students.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(fields))
    return path


def collect(root, sources=None, previous=None):
    def fetch(source):
        assert source == OTHER
        return []
    return collect_resources(sources or [SOURCE], previous or [], fetch, now="2025-03-04T16:00:00Z",
                             private_dir=root / "private")


def test_sources_are_opt_in_scoped_and_allow_one_of_each_type(tmp_path):
    config_file = tmp_path / "resources.yml"
    config_file.write_text(yaml.safe_dump({"sources": [OTHER, SOURCE]}))
    sources = load_resource_config(config_file)
    assert sources == [OTHER, SOURCE]
    assert collect(tmp_path, [{**SOURCE, "enabled": False}]) == []
    write_credit(tmp_path, FIELDS)
    rows = collect(tmp_path, sources)
    assert [row["status"] for row in rows] == ["empty", "ok"]
    assert scope_account_data({"codex": [], "resources": rows}, ())["resources"] == []
    html = render_account_limits_html({"resources": rows})
    assert html.count("Azure for Students") == html.count("阿里云公网共享流量") == 1
    for extra in ({"id": "../copy"}, {"id": "traffic"}, {"profile": "other"}, {"enabled": 1},
                  {"url": "https://invalid.example"}, {"type": "other"}):
        config_file.write_text(yaml.safe_dump({"sources": [OTHER, {**SOURCE, **extra}]}))
        with pytest.raises(ValueError):
            load_resource_config(config_file)
    config_file.write_text(yaml.safe_dump({"sources": [SOURCE, {**SOURCE, "id": "another"}]}))
    with pytest.raises(ValueError):
        load_resource_config(config_file)


def test_azure_card_has_decimal_arithmetic_expiry_and_dated_links():
    def render(day, **fields):
        return _render_credit({**FIELDS, **fields}, today=date.fromisoformat(day))
    html = render("2025-03-05")
    assert 'aria-label="剩余 80.25%"' in html and "width: 80.25%" in html
    assert all(text in html for text in ("$64.20", "$15.80", "$80.00", "2025-03-05", "2025-09-30", "还剩 209 天"))
    assert "人工核对" in html and "待核对" not in html
    for page in ("Balance", "Usage"):
        assert f'https://www.microsoftazuresponsorships.com/{page}" target="_blank" rel="noopener noreferrer"' in html
    assert "待核对" in render("2025-03-12")
    assert "已用尽" in render("2025-03-05", remaining_usd="0")
    assert "今天到期" in render("2025-09-30")
    expired = render("2025-10-01")
    assert "已到期" in expired and "到期前余额" in expired and 'role="meter"' not in expired
    assert "暂无有效余额快照" in render("2025-03-04")
    assert "CANARY" not in render("2025-03-05", remaining_usd='<svg onload="CANARY">')


@pytest.mark.parametrize("change", [
    {"total_usd": "0"}, {"remaining_usd": "-1"}, {"remaining_usd": "80.01"},
    {"remaining_usd": "1e9"}, {"remaining_usd": "NaN"}, {"total_usd": True},
    {"remaining_usd": "0.012"}, {"expires_on": "2025-02-30"}, {"observed_on": "2025-03-06"},
    {"observed_on": "CANARY"}, {"access_token": "CANARY"},
])
def test_reject_bad_observation_without_leaking_or_reusing_previous(tmp_path, change):
    write_credit(tmp_path, {**FIELDS, **change})
    rows = collect(tmp_path, [SOURCE, OTHER], previous=[{**SOURCE, **FIELDS, "status": "ok"}])
    assert rows[0] == {"id": "students", "type": AZURE_TYPE, "status": "invalid_data"}
    assert rows[1]["status"] == "empty"
    assert "暂无有效余额快照" in render_account_limits_html({"resources": rows})


def test_private_snapshot_not_followed_through_symlink(tmp_path):
    path = write_credit(tmp_path, FIELDS)
    path.symlink_to(path.rename(tmp_path / "other.json"))
    assert collect(tmp_path)[0]["status"] == "invalid_data"


def test_manual_and_scheduled_refresh_reread_only_the_private_observation(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config/resource-subscriptions.yml").write_text(yaml.safe_dump({"sources": [SOURCE]}))
    monkeypatch.setattr(config, "collection_settings", lambda **kw: {"subscriptions": None})
    monkeypatch.setattr(codex_collector, "collect_account_limits", lambda **kw: pytest.fail("unexpected CRS request"))

    def update(scheduled):
        return refresh._collect_page("account-limits", tmp_path, tmp_path, profiles=[], scheduled=scheduled,
                                     actual_cli_tree=False, allow_offline_regression=False)

    assert update(False).partial
    write_credit(tmp_path, FIELDS)
    first = update(False)
    assert not first.partial and first.data["resources"] == update(True).data["resources"]
    assert first.data["resources"][0]["observed_on"] == FIELDS["observed_on"]
    assert "Azure for Students" in str(first.page) and "$64.20" in str(first.page)
    write_credit(tmp_path, {**FIELDS, "remaining_usd": "51.30"})
    assert "$51.30" in str(update(True).page)


def test_duplicate_balance_key_is_rejected(tmp_path):
    path = write_credit(tmp_path, FIELDS)
    path.write_text('{"remaining_usd":"0",' + path.read_text()[1:])
    assert collect(tmp_path)[0]["status"] == "invalid_data"
