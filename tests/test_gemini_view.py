"""The Gemini free-tier card reads synthetic project observations only."""

from datetime import datetime, timedelta, timezone

import pytest

from chatglance.gemini_view import render_gemini


NOW = datetime(2028, 2, 28, 16, 15, tzinfo=timezone.utc)
STAMP = "2028-02-28T16:05:00.54Z"
FEATURED = ("Gemini 4 Hydrogen", "Gemini 3.8 Flash", "Gemini 3.5 Flash Lite")


def model(name):
    return {"name": name, "rpm": [0, 5], "tpm": [1234, 250000], "rpd": [12, 20]}


@pytest.fixture
def snapshot():
    return {
        "id": "free", "type": "gemini-api-free", "status": "ok",
        "checked_at": STAMP, "last_successful_at": STAMP,
        "quota": {"tier": "free", "window_days": 1, "models": [
            model("Gemma 4"), model(FEATURED[2]), model(FEATURED[0]), model(FEATURED[1]),
            {"name": "Gemini Pro", "rpm": [0, 0], "tpm": [0, 0], "rpd": [0, 0]},
        ]},
    }


def test_featured_models_and_project_peak_semantics(snapshot):
    html = render_gemini(snapshot, now=NOW)
    assert '<article id="gemini-api-free" data-sync="ok"' in html
    front, more = html.split("<details", 1)
    assert front.index(FEATURED[0]) < front.index(FEATURED[1]) < front.index(FEATURED[2])
    assert "Gemma 4" not in front and "Gemma 4" in more and "<summary>" in more
    assert "Gemini Pro" not in html and " open" not in more
    for label in ("Gemini API", "免费层", "项目共享", "过去 1 天峰值 / 上限", "RPM", "TPM", "RPD",
                  "太平洋时间午夜", "北京时间", "2028-02-29 00:05", "1,234", "250,000"):
        assert label in html
    assert 'href="https://aistudio.google.com/rate-limit?timeRange=last-1-day"' in html
    assert 'rel="noopener noreferrer"' in html
    assert "剩余" not in html and "今日" not in html and "$" not in html


def test_missing_and_unlimited_are_distinct(snapshot):
    snapshot["quota"]["models"] = [{**model(FEATURED[0]), "rpm": None, "rpd": [0, None]}]
    html = render_gemini(snapshot, now=NOW)
    assert FEATURED[0] in html and FEATURED[1] not in html
    assert "—" in html and "不限" in html and "<details" not in html


@pytest.mark.parametrize("state", [
    "auth_required", "permission_required", "network_error",
    "timeout", "browser_error", "invalid_data", "overdue",
])
def test_failed_observation_marks_retained_free_values(snapshot, state):
    snapshot.update(status=state, checked_at="2028-02-29T00:13:00+08:00")
    html = render_gemini(snapshot, now=NOW)
    assert f'data-sync="{state}"' in html and 'role="status"' in html
    assert "显示上次成功值" in html and FEATURED[0] in html
    assert "2028-02-29 00:05" in html and "2028-02-29 00:13" in html


@pytest.mark.parametrize("state", ["account_mismatch", "not_free"])
def test_account_or_tier_change_hides_old_values(snapshot, state):
    snapshot.update(status=state, checked_at="2028-02-29T00:13:00+08:00")
    html = render_gemini(snapshot, now=NOW)
    assert f'data-sync="{state}"' in html and 'role="status"' in html
    assert "显示上次成功值" not in html and FEATURED[0] not in html
    assert "2028-02-29 00:05" not in html and "2028-02-29 00:13" in html


@pytest.mark.parametrize("state", ["pending", "auth_required", "not_free", "network_error", "availability_redirect"])
def test_first_attempt_never_invents_project_values(snapshot, state):
    snapshot.update(status=state, quota=None, last_successful_at=None)
    html = render_gemini(snapshot, now=NOW)
    assert f'data-sync="{state}"' in html and 'role="status"' in html
    assert "显示上次成功值" not in html and "<table" not in html


def test_success_age_and_future_clock_skew(snapshot):
    stamp = datetime(2028, 2, 28, 16, 5, 0, 540000, timezone.utc)
    assert 'data-sync="ok"' in render_gemini(snapshot, now=stamp + timedelta(hours=36))
    html = render_gemini(snapshot, now=stamp + timedelta(hours=36, seconds=1))
    assert 'data-sync="overdue"' in html and "显示上次成功值" in html
    future = render_gemini(snapshot, now=stamp - timedelta(minutes=6))
    assert 'data-sync="invalid_data"' in future and "<table" not in future


@pytest.mark.parametrize("field, value", [
    ("tier", "paid"), ("window_days", 7), ("models", []),
    ("models", [model('Gemini <script>CANARY</script>')]),
    ("models", [{**model(FEATURED[0]), "rpm": [0, 'CANARY']}]),
])
def test_invalid_or_nonfree_data_cannot_appear(snapshot, field, value):
    snapshot["quota"][field] = value
    html = render_gemini(snapshot, now=NOW)
    assert 'data-sync="invalid_data"' in html and "<table" not in html and "CANARY" not in html


def test_no_raw_status_identifier_error_or_url(snapshot):
    snapshot.update(status='ok" onload="CANARY', id="CANARY", checked_at=["CANARY"],
                    error="CANARY", url="https://example.org/CANARY")
    html = render_gemini(snapshot, now=NOW)
    assert 'data-sync="invalid_data"' in html and "CANARY" not in html


def test_availability_redirect_dates_history_without_promising_transient_retries(snapshot):
    snapshot.update(status="availability_redirect", checked_at="2028-02-29T00:13:00+08:00")
    html = render_gemini(snapshot, now=NOW, compact=True)
    assert 'data-sync="availability_redirect"' in html and '地区可用性说明页' in html
    assert "当前额度未知" in html and "2028-02-29 00:05 的历史读数" in html and FEATURED[0] in html
    assert "0.2.3" in html and "第 5 和第 30 分钟" in html and "每小时复查" in html
    assert "旧版本按每日计划" in html
