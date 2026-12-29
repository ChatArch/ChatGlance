"""Offline checks of the Glance workbench with two isolated browser origins."""

from concurrent.futures import ThreadPoolExecutor
import html
import json
import re
import sqlite3

import pytest

from chatglance.layout import Conflict, LayoutStore, validate
from chatglance.workbench_data import bookmarks, summary

LOCAL = "https://glance.local.example.org"
PUBLIC = "https://glance.public.example.org"
LAYOUT = "/api/workbench/layout"
AUTHORIZED = "/api/workbench/authorized"
MODULES = ["projects", "sites", "account-limits"]


@pytest.fixture
def root(tmp_path):
    runtime = tmp_path / "glance"
    data = runtime / "data"
    data.mkdir(parents=True)
    snapshots = {
        "chatarch-projects": {"repositories": [
            {"name": "Published", "private": False, "open_prs": 2,
             "html_url": "https://github.com/example/Published"},
            {"name": "Confidential", "private": True, "open_prs": 13},
            {"name": "Unclassified", "open_prs": 5},
        ]},
        "site-services": {"sites": [
            {"name": "PrivateSite", "public_url": "https://site.example.org/", "status": "healthy"},
            {"name": "Unsafe", "public_url": "javascript:alert(1)"},
        ]},
        "account-limits": {"codex": [{"profile": "PrivateProfile", "status": "ok"}],
                           "resources": [{"title": "PrivateQuota"}]},
    }
    for name, snapshot in snapshots.items():
        (data / f"{name}.json").write_text(json.dumps(snapshot), encoding="utf-8")
    return runtime


@pytest.fixture
def config():
    return dict(origins=[LOCAL, PUBLIC], modules=list(MODULES),
                bookmarks=[dict(title="PrivateLink", url="https://example.org/")],
                public_bookmarks=[dict(title="Projects", url="/projects"),
                                  dict(title="Unsafe", url="javascript:alert(1)")])


def test_summary_projects_audience_and_partial_data(root, config):
    assert summary(root, ["sites"], private=False) == {}
    public = summary(root, MODULES, private=False)
    assert list(public) == ["projects"]
    assert public["projects"]["total"] == 1 and public["projects"]["prs"] == 2
    assert public["projects"]["rows"][0]["name"] == "Published"
    assert bookmarks(config, False) == [dict(title="Projects", url="/projects")]
    assert bookmarks(config, True) == config["bookmarks"]
    private = summary(root, MODULES, private=True)
    assert private["projects"]["total"] == 3 and private["projects"]["prs"] == 20
    assert private["sites"]["healthy"] == 1 and private["sites"]["rows"][1]["url"] is None
    assert private["account-limits"]["resources"] == ["PrivateQuota"]
    assert "PrivateProfile" not in json.dumps(private)
    (root / "data/site-services.json").write_text("{", encoding="utf-8")
    assert summary(root, MODULES, True) == {**private, "sites": None}


def test_summary_uses_names_for_configured_resources_only(root):
    (root / "config").mkdir()
    (root / "config/resource-subscriptions.yml").write_text(json.dumps({"sources": [
        {"type": "azure-student-credit", "id": "edu", "enabled": True},
        {"type": "openai-api-credit", "id": "pro", "enabled": True},
    ]}))
    (root / "data/account-limits.json").write_text(json.dumps({"codex": [], "resources": [
        {"type": "aliyun-shared-traffic"}, {"title": " "}, {},
        {"type": "chatclash-xmrth", "title": "old host"},
    ]}))
    assert summary(root, MODULES, True)["account-limits"]["resources"] == [
        "阿里云公网共享流量", "Azure for Students", "ChatGPT Pro API 赠金",
    ]


def test_existing_layout_filters_retired_calendar_and_preserves_revision(root):
    store = LayoutStore(root)
    layout = store.read("owner")
    assert all(w["kind"] != "calendar" for w in layout["pages"][0]["widgets"])
    layout["revision"] = 7
    layout["hidden"] = ["server"]
    layout["pages"].append({"id": "personal", "title": "Test", "widgets": [
        {"kind": "note", "wide": True, "title": "Title", "text": "calendar"},
    ]})
    saved = json.loads(json.dumps(layout))
    for page in saved["pages"]:
        page["widgets"].insert(0, {"kind": "calendar", "wide": True})
    from contextlib import closing
    with closing(sqlite3.connect(store.path)) as db:
        db.execute("INSERT INTO layouts VALUES (?,?)", ("owner", json.dumps(saved)))
        db.commit()
        assert store.read("owner") == layout
        assert json.loads(db.execute("SELECT body FROM layouts").fetchone()[0]) == saved
    assert store.write("owner", layout) == {**layout, "revision": 8}
    with pytest.raises(Conflict):
        store.write("owner", layout)


def test_layout_isolation_and_competing_writes(root):
    store = LayoutStore(root)
    initial = store.read("first")
    initial["hidden"].append("sites")
    assert store.read("second")["hidden"] == []
    assert store.path.stat().st_mode & 0o777 == 0o600

    def save(title):
        try:
            page = dict(id="home", title=title, widgets=[])
            return store.write("first", {**initial, "pages": [page]})
        except Conflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(save, ("one", "two")))
    winner, = [item for item in results if item is not None]
    assert winner["revision"] == 1 and LayoutStore(root).read("first") == winner
    assert store.read("second")["revision"] == 0


@pytest.mark.parametrize("widget", [
    dict(kind="link", wide=True, title="unsafe", url="javascript:alert(1)"),
    dict(kind="link", wide=False, title="credentials", url="https://guest@example.org/"),
    dict(kind="link", wide=False, title="local", url="https://127.0.0.1/"),
    dict(kind="note", wide=True, title="long", text="a" * 1601),
    dict(kind="calendar", wide=False), dict(kind="server", wide=False, owner="other"),
    dict(kind="unknown", wide=False),
])
def test_layout_rejects_untrusted_widget_fields(widget):
    with pytest.raises(ValueError):
        validate(dict(revision=0, hidden=[], pages=[dict(id="home", title="Home", widgets=[widget])]))


@pytest.fixture
def web():
    pytest.importorskip("bcrypt")
    pytest.importorskip("chatlogin.fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    from chatglance import workbench
    return workbench, TestClient


@pytest.fixture
def accounts(web):
    import bcrypt
    return {"one": {"username": "owner", "password_hash": bcrypt.hashpw(b"test", bcrypt.gensalt(4)).decode()}}


@pytest.fixture
def client(web, accounts, root, config):
    workbench, test_client = web
    app = workbench.create_app(home=root.parent, root=root, config=config, accounts=accounts)
    with test_client(app, base_url=LOCAL, follow_redirects=False) as session:
        yield session


def login(client, origin=LOCAL):
    response = client.post(origin + "/auth/login", json=dict(username="owner", password="test"),
                           headers={"Origin": origin})
    assert response.status_code == 200
    return {"Origin": origin, "X-CSRF-Token": response.json()["csrf_token"]}


def payload(response):
    assert response.status_code == 200
    match = re.search(r'<template id="bootstrap">(.*?)</template>', response.text, re.S)
    assert match
    return json.loads(html.unescape(match[1]))


def test_guest_routes_and_public_summary(client):
    assert client.get("/healthz").json()["app"] == "workbench"
    assert client.get("https://unknown.example.org/").status_code == 404
    home = client.get("/")
    public = payload(home)
    assert not public["signedIn"] and public["layout"] is None
    assert public["modules"] == ["projects"] and public["version"] is None
    assert home.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in home.headers["content-security-policy"]
    for response in (home, client.get("/projects"), client.get("/api/pages/projects/content/")):
        assert response.status_code == 200 and "Published" in response.text
        for marker in ("PrivateSite", "PrivateQuota", "PrivateLink", "Confidential", "Unclassified"):
            assert marker not in response.text
    for path in ("/sites", "/account-limits", "/settings", "/p/example"):
        response = client.get(path)
        assert response.status_code == 303 and response.headers["location"] == "/login?next=" + path
    for path in (LAYOUT, AUTHORIZED, "/api/pages/sites/content/", "/api/pages/account-limits/content/"):
        assert client.get(path).status_code == 401
    for path in ("/server", "/api/pages/server/content/", "/unknown"):
        assert client.get(path).status_code == 404


def test_login_ownership_across_origins_and_logout(client):
    local_headers = login(client)
    assert client.get(AUTHORIZED).status_code == 200
    assert "Confidential" in client.get("/projects").text
    assert "PrivateSite" in client.get("/api/pages/sites/content/").text
    assert payload(client.get("/"))["modules"] == MODULES
    assert client.get(PUBLIC + AUTHORIZED).status_code == 401
    cookie = client.cookies.get("glance_session")
    assert client.get(PUBLIC + AUTHORIZED, headers={"Cookie": f"glance_session={cookie}"}).status_code == 401
    public_headers = login(client, PUBLIC)
    assert client.get(PUBLIC + AUTHORIZED).status_code == 200
    layout = client.get(LAYOUT).json()
    assert client.put(PUBLIC + LAYOUT, json=layout, headers={**local_headers, "Origin": PUBLIC}).status_code == 403
    assert client.post("/auth/logout", headers=local_headers).status_code == 200
    assert client.get(AUTHORIZED).status_code == 401
    assert client.post(PUBLIC + "/auth/logout", headers=public_headers).status_code == 200


def test_layout_csrf_validation_and_request_size(client):
    headers = login(client)
    initial = client.get(LAYOUT).json()
    for invalid in ({"Origin": LOCAL}, {**headers, "Origin": PUBLIC},
                    {**headers, "X-CSRF-Token": "wrong"}, {**headers, "Sec-Fetch-Site": "cross-site"}):
        assert client.put(LAYOUT, json=initial, headers=invalid).status_code == 403
    assert client.put(LAYOUT, content=b"{}", headers=headers).status_code == 415
    raw = {**headers, "Content-Type": "application/json"}
    assert client.put(LAYOUT, content=b"{", headers=raw).status_code == 400
    assert client.put(LAYOUT, content=b"x" * (128 * 1024 + 1), headers=raw).status_code == 413
    page = initial["pages"][0]
    for invalid in ({"revision": True}, {"owner": "other"}, {"pages": []}, {"pages": [page, page]},
                    {"pages": [{**page, "id": "../sites"}]}, {"hidden": ["sites", "sites"]}):
        assert client.put(LAYOUT, json={**initial, **invalid}, headers=headers).status_code == 400
    assert client.get(LAYOUT).json() == initial


def test_private_page_save_escape_and_revision_conflict(client):
    local = login(client)
    public = login(client, PUBLIC)
    original = client.get(LAYOUT).json()
    note = "</template><script>bad()</script>"
    page = dict(id="my-page", title="Example", widgets=[
        dict(kind="note", wide=True, title="Reminder", text=note),
        dict(kind="link", wide=False, title="Docs", url="https://example.org/"),
    ])
    changed = {**original, "pages": [*original["pages"], page], "hidden": ["sites"]}
    saved = client.put(LAYOUT, json=changed, headers=local)
    assert saved.status_code == 200 and saved.json() == {**changed, "revision": 1}
    assert client.put(PUBLIC + LAYOUT, json=original, headers=public).status_code == 409
    assert client.get(PUBLIC + LAYOUT).json() == saved.json()
    custom = client.get("/p/my-page")
    data = payload(custom)
    assert data["custom"] and data["key"] == "my-page" and data["layout"]["pages"][-1] == page
    assert note not in custom.text
    assert client.get("/p/missing").status_code == client.get("/p/home").status_code == 404
    assert client.get("/sites").status_code == 200  # Hidden modules remain available to their owner.
    assert client.get("/server").status_code == 404


@pytest.mark.parametrize("user_id,role", [("other", "ADMIN"), ("owner", "USER")])
def test_existing_sessions_still_require_exact_admin(client, web, monkeypatch, user_id, role):
    workbench, _ = web

    async def wrong_user(self, request):
        return workbench.Principal(user_id, "owner", workbench.Role[role])

    monkeypatch.setattr(workbench.FastAPIAuth, "current_user", wrong_user)
    monkeypatch.setattr(workbench.FastAPIAuth, "csrf_user", wrong_user)
    for path in (LAYOUT, AUTHORIZED, "/settings", "/sites", "/api/pages/sites/content/"):
        assert client.get(path).status_code == 403
    assert client.put(LAYOUT, json={}).status_code == 403


def test_startup_enforces_origin_operator_and_storage(web, root, accounts, config):
    workbench, _ = web

    def create(users=accounts, **overrides):
        return workbench.create_app(home=root.parent, root=root, config={**config, **overrides}, accounts=users)

    for wrong in ({}, {**accounts, "two": accounts["one"]}):
        with pytest.raises(ValueError):
            create(wrong)
    for override in (dict(origins=[]), dict(origins=[LOCAL, LOCAL]), dict(origins=["http://example.org"]),
                     dict(modules=["unknown"]), dict(modules=["sites", "sites"])):
        with pytest.raises(ValueError):
            create(**override)
    (root / "staging").symlink_to(root / "data", target_is_directory=True)
    with pytest.raises(ValueError):
        create()


def test_disabled_modules_and_broken_snapshot(web, root, accounts, config):
    workbench, test_client = web
    app = workbench.create_app(home=root.parent, root=root, config={**config, "modules": ["sites"]},
                               accounts=accounts)
    with test_client(app, base_url=LOCAL, follow_redirects=False) as session:
        assert payload(session.get("/"))["summary"] == {}
        assert session.get("/projects").status_code == 404
        login(session)
        assert session.get("/api/pages/projects/content/").status_code == 404
        assert session.get("/account-limits").status_code == 404
        (root / "data/site-services.json").write_text("{", encoding="utf-8")
        assert payload(session.get("/"))["summary"] == {"sites": None}
        assert session.get("/sites").status_code == 503


def test_rotating_verifier_invalidates_existing_sessions(client, web, accounts, config, root):
    import bcrypt

    workbench, test_client = web
    login(client)
    cookie = {"Cookie": "glance_session=" + client.cookies.get("glance_session")}
    for expected in (200, 401):
        app = workbench.create_app(home=root.parent, root=root, config=config, accounts=accounts)
        with test_client(app, base_url=LOCAL) as session:
            assert session.get(AUTHORIZED, headers=cookie).status_code == expected
        accounts["one"]["password_hash"] = bcrypt.hashpw(b"changed", bcrypt.gensalt(4)).decode()


def test_private_grants_update_without_general_refresh(client, root):
    (root / "config").mkdir(exist_ok=True)
    (root / "config/resource-subscriptions.yml").write_text(json.dumps({"sources": [
        dict(id="pro", type="openai-api-credit", enabled=True, monthly_usd="250")
    ]}))
    folder = root / "private/openai-api-credit"
    folder.mkdir(parents=True, exist_ok=True)
    sidecar = folder / "pro.browser.json"
    api = "/api/pages/account-limits/content/"
    assert client.get(api).status_code == 401
    assert "ChatGPT Pro" not in client.get("/").text
    login(client)
    assert "尚未同步" in client.get("/account-limits").text
    initial = client.get(api)
    tag = initial.headers["etag"]
    assert tag.startswith('W/"')
    conditional = {"If-None-Match": tag}
    unchanged = client.get(api, headers=conditional)
    assert unchanged.status_code == 304 and not unchanged.content and unchanged.headers["etag"] == tag
    assert client.get(PUBLIC + api, headers=conditional).status_code == 401
    sidecar.write_text(json.dumps(dict(schema=1, status="auth_required", attempted_at="2025-01-01T00:00:00Z",
                                      last_success_at=None, balance=None, history=[])))
    latest = client.get(api, headers=conditional)
    assert latest.status_code == 200 and latest.headers["etag"] != tag
    assert "登录已失效" in latest.text
    assert "当前余额未知" in client.get("/account-limits").text
    assert client.get(PUBLIC + api).status_code == 401


def test_project_catalog_is_read_from_config_on_each_view(client, root):
    path = root / "config/project-catalog.json"
    path.parent.mkdir(exist_ok=True)
    catalog = {
        "example/Published": dict(category="渲染库", tags=["图形"], public=True),
        "example/Missing": dict(category="无对应仓库", public=True),
    }
    path.write_text(json.dumps(catalog))
    for url in ("/projects", "/api/pages/projects/content/"):
        page = client.get(url)
        assert page.status_code == 200
        assert "渲染库" in page.text and 'data-tag>图形' in page.text
        assert "无对应仓库" not in page.text
    assert '/workbench-assets/catalog.js' in client.get("/projects").text
    script = client.get("/workbench-assets/catalog.js")
    assert script.status_code == 200 and 'data-catalog' in script.text
    assert client.get("/config/project-catalog.json").status_code == 404
    catalog["example/Published"]["public"] = False
    path.write_text(json.dumps(catalog))
    assert "渲染库" not in client.get("/projects").text
    login(client)
    assert "渲染库" in client.get("/projects").text
    assert "渲染库" not in client.get(PUBLIC + "/projects").text


def test_workbench_removes_calendar_assets_and_editor_choice(client):
    login(client)
    for path in ("/", "/settings", "/account-limits", "/workbench-assets/app.js", "/workbench-assets/pages.css"):
        response = client.get(path)
        assert response.status_code == 200
        assert "calendar" not in response.text and "重置日历" not in response.text
    assert client.get("/workbench-assets/calendar.js").status_code == 404


def test_subscription_summary_requires_login_and_reads_only_current_snapshot(client, root):
    path = "/api/workbench/subscriptions"
    assert client.get(path).status_code == 401
    login(client)
    response = client.get(path)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert response.json() == payload(client.get("/"))["summary"]["account-limits"]
    assert "PrivateProfile" not in response.text
    assert response.json()["health"]["total"] == 1
    (root / "data/account-limits.json").write_text('{"codex": [], "resources": []}')
    assert client.get(path).json()["health"] == {"ok": 0, "total": 0, "issues": []}
    (root / "data/account-limits.json").write_text("{")
    assert client.get(path).status_code == 503
