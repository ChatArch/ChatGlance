"""Offline checks for the snapshot-backed personal workbench pages."""

import html
import json
import re

import pytest

from chatglance.workbench_pages import calendar_widget, content


def snapshot(root, name, data):
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")


def test_projects_filter_before_rendering_every_view(tmp_path):
    snapshot(tmp_path, "chatarch-projects", {
        "source": {"owner": "InternalOwner"},
        "repositories": [
            {"private": True, "name": "Confidential", "open_prs": 732,
             "html_url": "https://github.com/InternalOwner/Confidential"},
            {"name": "Unclassified"},
            {"private": False, "visibility": "internal", "name": "Internal"},
            {"private": False, "name": "Visible", "html_url": "https://github.com/Published/Visible",
             "open_prs": 2, "description": "<img src=x>", "cli": {"commands": ["internal-command"]}},
        ],
    })
    private = content(tmp_path, "projects", authenticated=True)
    assert "InternalOwner/Confidential" in private
    assert private.count('title="项目手动刷新"') == 1
    guest = content(tmp_path, "projects", authenticated=False)
    assert "Published/Visible" in guest and "PR <strong>2</strong>" in guest
    assert "&lt;img src=x&gt;" in guest
    assert all(f'id="projects-view-{i}"' in guest for i in range(4))
    for forbidden in ("Internal", "Confidential", "Unclassified", "internal-command",
                      "732", "<img", "<iframe", "_chatglance", "可见性"):
        assert forbidden not in guest


def test_projects_reread_snapshot_on_refresh(tmp_path):
    snapshot(tmp_path, "chatarch-projects", {"repositories": [{"private": False, "name": "Published"}]})
    assert "Published" in content(tmp_path, "projects", authenticated=False)
    snapshot(tmp_path, "chatarch-projects", {"repositories": [{"private": True, "name": "Published"}]})
    assert "Published" not in content(tmp_path, "projects", authenticated=False)


@pytest.mark.parametrize("key", ["sites", "account-limits"])
def test_private_access_denied_before_opening_data(tmp_path, key):
    with pytest.raises(PermissionError):
        content(tmp_path, key, authenticated=False)
    with pytest.raises(FileNotFoundError):
        content(tmp_path, key, authenticated=True)


def test_no_unregistered_paths_or_symlink_reads(tmp_path):
    with pytest.raises(KeyError):
        content(tmp_path, "../data/account-limits", authenticated=True)
    snapshot(tmp_path, "other", {"repositories": []})
    (tmp_path / "data/chatarch-projects.json").symlink_to("other.json")
    with pytest.raises(ValueError):
        content(tmp_path, "projects", authenticated=False)


def test_private_site_links_and_covers(tmp_path):
    snapshot(tmp_path, "site-services", {"sites": [
        {"name": "Dashboard", "public_url": "https://dashboard.example.org/", "status": "healthy",
         "cover_url": "https://example.org/cover.svg", "uptime_url": "https://status.example.org/"},
        {"name": "<script>", "public_url": "javascript:alert(1)", "cover_url": "javascript:alert(2)",
         "uptime_url": "javascript:alert(3)"},
    ]})
    fragment = content(tmp_path, "sites", authenticated=True)
    assert 'href="https://dashboard.example.org/"' in fragment
    assert 'href="https://status.example.org/"' in fragment
    assert 'src="https://example.org/cover.svg"' in fragment and "data:image/svg+xml;base64," in fragment
    assert "javascript:" not in fragment and "<script>" not in fragment


def test_private_subscription_controls_and_calendar(tmp_path):
    snapshot(tmp_path, "account-limits", {
        "reset_control_path": "/_chatglance/reset-policy/",
        "codex": [{"profile": "demo", "windows": [
            {"window_seconds": 604800, "reset_at": "2099-12-02T01:20:00+08:00"},
            {"window_seconds": 18000, "reset_at": "2099-12-03T01:20:00+08:00"},
        ]}],
        "codex_reset": {"status": "ok", "events": [
            {"scope": "Confirmed <script>", "time_bjt": "2099-12-02 07:00:00 +0800"},
        ]},
    })
    fragment = content(tmp_path, "account-limits", authenticated=True)
    assert "/_chatglance/reset-policy/pages/?page=account-limits&amp;view=icon" in fragment
    assert "/_chatglance/reset-policy/?profile=demo" in fragment
    calendar = calendar_widget(tmp_path)
    assert '<script>' not in calendar
    days = json.loads(html.unescape(re.search(r'data-days="([^"]+)"', calendar)[1]))
    assert days == {"2099-12-02": {"official": ["Confirmed <script>"], "forecast": ["demo · 7天窗口"]}}
    assert "实线" in calendar and "虚线" in calendar


def test_home_calendar_survives_unavailable_snapshot(tmp_path):
    assert 'data-days="{}"' in calendar_widget(tmp_path)
    snapshot(tmp_path, "account-limits", [])
    assert "官方重置记录暂不可用" in calendar_widget(tmp_path)
