"""Authenticated controls only expose status refresh and explicit force confirmation."""

import importlib
import importlib.util
import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest
from chatenv import EnvStore, get_paths
from chatglance.config import ChatGlanceConfig

ORIGIN = "https://dashboard.example.invalid"
COOKIE = "session=synthetic-valid"
POLICIES = "CHATGLANCE_ACCOUNT_LIMITS_RESET_POLICIES"
EXECUTE = "CHATGLANCE_ACCOUNT_LIMITS_RESET_EXECUTE"


@pytest.fixture
def control(tmp_path, monkeypatch):
    assert importlib.util.find_spec("chatglance.reset_control"), (
        "control server missing"
    )
    api = importlib.import_module("chatglance.reset_control")
    monkeypatch.delenv(POLICIES, raising=False)
    monkeypatch.delenv(EXECUTE, raising=False)
    home = tmp_path / "home"
    runtime = tmp_path / "glance"
    (runtime / "data").mkdir(parents=True)
    (runtime / "data/account-limits.json").write_text(
        json.dumps(
            {"codex": [{"profile": "demo", "account_name": "Demo", "status": "ok"}]}
        )
    )
    store = EnvStore(get_paths(home).envs_dir)
    store.save_active(
        ChatGlanceConfig,
        {
            POLICIES: json.dumps(
                {
                    "demo": {
                        "enabled": True,
                        "threshold_percent": 95,
                        "min_remaining_seconds": 129600,
                    }
                }
            ),

            "CHATGLANCE_ACCOUNT_LIMITS_SUBSCRIPTIONS": json.dumps({
                "demo": {"crs_profile": "reader", "account_id": "id-demo"},
                "disabled": {"crs_profile": "reader", "account_id": "id-disabled", "enabled": False},
            }),
            "CHATGLANCE_GITHUB_TOKEN": "synthetic-do-not-display",
        },
    )

    server = api.make_control_server(
        runtime_home=runtime,
        home=home,
        public_origin=ORIGIN,
        port=0,
        authenticate=lambda cookie: cookie == COOKIE,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server, store, "http://127.0.0.1:" + str(server.server_port)
    server.shutdown()
    server.server_close()
    thread.join(timeout=2)
    assert not thread.is_alive()


def request(base, path="/?profile=demo", cookie=COOKIE, values=None, origin=ORIGIN):
    headers = {}
    if cookie is not None:
        headers["Cookie"] = cookie
    data = None
    if values is not None:
        data = urllib.parse.urlencode(values).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        if origin is not None:
            headers["Origin"] = origin

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = urllib.request.build_opener(NoRedirect, urllib.request.ProxyHandler({}))
    try:
        with opener.open(
            urllib.request.Request(base + path, headers=headers, data=data), timeout=3
        ) as response:
            return response.status, response.read().decode(), dict(response.headers)
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode(), dict(error.headers)


def form(base, *, refresh=False, **updates):
    code, body, _ = request(base)
    assert code == 200
    name = "status-refresh" if refresh else "manual-credit"
    text = re.search(f'<form id="{name}".*?</form>', body, re.S)[0]
    values = dict(re.findall(r'<input[^>]+name="([^"]+)" value="([^"]*)"', text))
    values.update(updates)
    return values


def test_anonymous_and_unprotected_upstream_fail_closed(control):
    server, store, base = control
    assert request(base, cookie=None)[0] == 401
    assert request(base, cookie="forged")[0] == 401
    server.control_app.authenticate = lambda _: True
    assert request(base)[0] == 401
    assert EXECUTE not in store.load_active(ChatGlanceConfig)


def test_authenticated_popup_only_offers_refresh_and_confirmed_force(control):
    _, _, base = control
    code, body, headers = request(base)
    assert code == 200 and "可用重置卡" in body and "强制用一张卡" in body
    assert 'id="status-refresh"' in body and 'id="manual-credit"' in body
    for hidden in ("自动用卡", "检查并用卡", "toggle", "预测", "synthetic-do-not-display", COOKIE, "id-demo"):
        assert hidden not in body
    assert headers.get("Cache-Control") == "no-store"
    assert "frame-ancestors 'self'" in headers.get("Content-Security-Policy", "")
    for name in ("unknown", "disabled"):
        assert request(base, "/?profile=" + name)[0] == 404


def test_force_enforces_origin_form_and_one_time_scope_before_provider_access(control, monkeypatch):
    _, _, base = control
    monkeypatch.setattr("chatglance.codex_resets.force_profile", lambda *a, **kw: pytest.fail("unexpected force"))
    values = form(base, action="force", confirm="force-one-credit")
    assert request(base, "/use-credit", cookie=None, values=values)[0] == 401
    for origin in (None, "https://other.example"):
        assert request(base, "/use-credit", origin=origin, values=values)[0] == 403
    assert request(base, "/use-credit", values={**values, "csrf": "wrong"})[0] == 403
    assert request(base, "/use-credit", values=form(base, confirm="use-one-credit"))[0] == 400
    assert request(base, "/use-credit", values=form(base, refresh=True, action="force", confirm="force-one-credit"))[0] == 403
    assert request(base, "/refresh-status", values=form(base))[0] == 403


def test_error_links_work_under_the_served_no_script_csp(control):
    _, _, base = control
    code, body, _ = request(base, cookie=None)
    assert code == 401 and "javascript:" not in body and "/account-limits" in body


def test_upstream_error_is_not_evidence_of_an_auth_challenge(tmp_path, monkeypatch):
    import io

    api = importlib.import_module("chatglance.reset_control")
    (tmp_path / "config").mkdir()
    (tmp_path / "config/glance.yml").write_text(
        "server: {host: 127.0.0.1, port: 5678}\nauth: {users: {demo: {}}, secret-key: synthetic}\n"
    )

    class Reply:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    class Upstream:
        def open(self, request, timeout):
            if not request.get_header("Cookie"):
                raise urllib.error.HTTPError(
                    request.full_url, 500, "unavailable", {}, io.BytesIO()
                )
            return Reply()

    monkeypatch.setattr(api, "build_opener", lambda *a: Upstream())
    app = api.ControlApp(
        runtime_home=tmp_path, public_origin=ORIGIN, home=tmp_path / "home"
    )
    assert app.authorized(COOKIE) is False


@pytest.mark.parametrize("host", ["192.168.1.7", "127.0.0.1"])
def test_glance_login_delegate_uses_reviewed_native_host_and_both_cookie_probes(tmp_path, monkeypatch, host):
    import io
    from chatglance import reset_control
    (tmp_path / "config").mkdir()
    (tmp_path / "config/glance.yml").write_text(
        f"server: {{host: {host}, port: 15678}}\nauth: {{users: {{demo: {{}}}}, secret-key: synthetic}}\n"
    )
    seen = []
    class Upstream:
        def open(self, request, timeout):
            seen.append((request.full_url, request.get_header("Cookie"), timeout))
            if not request.get_header("Cookie"):
                raise urllib.error.HTTPError(request.full_url, 303, "login", {}, io.BytesIO())
            return type("Reply", (), {"status": 200, "__enter__": lambda self: self, "__exit__": lambda self, *args: None})()
    monkeypatch.setattr(reset_control, "build_opener", lambda *args: Upstream())
    app = reset_control.ControlApp(runtime_home=tmp_path, public_origin=ORIGIN)
    assert app.authorized(COOKIE) is True
    assert seen == [(f"http://{host}:15678/account-limits", None, 3),
                    (f"http://{host}:15678/account-limits", COOKIE, 3)]


@pytest.mark.parametrize("host", ["0.0.0.0", "203.0.113.7", "example.invalid"])
def test_glance_login_delegate_rejects_unsupported_host_before_probe(tmp_path, monkeypatch, host):
    from chatglance import reset_control
    (tmp_path / "config").mkdir()
    (tmp_path / "config/glance.yml").write_text(
        f"server: {{host: {host}, port: 15678}}\nauth: {{users: {{demo: {{}}}}, secret-key: synthetic}}\n"
    )
    monkeypatch.setattr(reset_control, "build_opener", lambda *args: pytest.fail("unexpected probe"))
    with pytest.raises(reset_control.ControlError):
        reset_control.glance_authenticator(tmp_path)


def test_explicit_private_bind_keeps_the_same_authenticator(tmp_path, monkeypatch):
    api = importlib.import_module("chatglance.reset_control")
    monkeypatch.setattr(api.ThreadingHTTPServer, "server_bind", lambda self: None)
    monkeypatch.setattr(api.ThreadingHTTPServer, "server_activate", lambda self: None)

    server = api.make_control_server(
        runtime_home=tmp_path,
        public_origin=ORIGIN,
        host="192.168.88.1",
        port=0,
        authenticate=lambda cookie: cookie == COOKIE,
    )
    try:
        assert server.server_address[0] == "192.168.88.1"
        assert server.control_app.authorized(COOKIE) is True
        assert server.control_app.authorized("forged") is False
    finally:
        server.server_close()


@pytest.mark.parametrize("host", ["0.0.0.0", "203.0.113.8", "localhost"])
def test_wildcard_public_and_hostname_binds_are_not_supported(tmp_path, host):
    assert importlib.util.find_spec("chatglance.reset_control"), (
        "control server missing"
    )
    api = importlib.import_module("chatglance.reset_control")
    with pytest.raises(api.ControlError):
        api.make_control_server(
            runtime_home=tmp_path, public_origin=ORIGIN, host=host, port=0
        )
