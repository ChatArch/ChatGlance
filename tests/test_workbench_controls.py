"""Control sessions must be checked against exactly the selected browser origin."""
import json
import threading
from http.client import HTTPConnection

from chatglance import reset_control


def test_control_hosts_are_isolated(tmp_path, monkeypatch):
    origins = ["https://glance.local.example.org", "https://glance.public.example.org"]
    (tmp_path / "config").mkdir()
    (tmp_path / "config/workbench.json").write_text(json.dumps({
        "enabled": True, "host": "127.0.0.1", "origins": origins,
    }))
    seen = []

    def make_auth(url, host):
        assert url.endswith("/api/workbench/authorized")
        def verify(cookie):
            seen.append((host, cookie))
            return cookie == "session=" + host
        return verify

    monkeypatch.setattr(reset_control, "_remote_authenticator", make_auth)
    server = reset_control.make_control_server(runtime_home=tmp_path, public_origin=origins[1],
                                                home=tmp_path, port=0)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        def request(host, cookie):
            conn = HTTPConnection(*server.server_address, timeout=3)
            try:
                conn.request("GET", "/pages/control.js", headers={"Host": host, "Cookie": "session=" + cookie})
                return conn.getresponse().status
            finally:
                conn.close()
        local, public = [s.removeprefix("https://") for s in origins]
        assert request(local, local) == 200
        assert request(local, public) == 401
        assert request(public, public) == 200
        assert request(public, local) == 401
        assert request("other.example.org", public) == 403
        assert seen[0] == (local, "") and seen[1] == (local, "session=" + local)
    finally:
        server.shutdown()
        worker.join(3)
        server.server_close()


def test_runtime_serve_dispatch_without_binary(tmp_path, monkeypatch):
    import pytest
    pytest.importorskip("chatlogin.fastapi")
    pytest.importorskip("bcrypt")
    from chatglance import workbench, portable
    (tmp_path / "config").mkdir()
    (tmp_path / "config/workbench.json").write_text('{"enabled":true}')
    roots = []
    monkeypatch.setattr(workbench, "serve", roots.append)
    portable.serve(tmp_path)
    assert roots == [tmp_path]


def test_remote_website_checks_only_project_approved_fields(monkeypatch):
    import io
    import urllib.request
    import pytest
    from chatglance.sites import apply_remote_status

    class Feed:
        def open(self, request, timeout):
            assert request.full_url.startswith("https://monitor.example.org/api/v1/endpoints/statuses?")
            assert timeout <= 10 and not request.has_header("Cookie")
            return io.BytesIO(json.dumps([
                {"name": "docs", "group": "ChatArch Services", "results": [
                    {"timestamp": "2026-12-14T02:00:00.5Z", "success": False},
                    {"timestamp": "2026-12-14T02:00:00.520123456Z", "success": True, "status": 200, "errors": "private"}
                ]},
            ]).encode())

    monkeypatch.setattr(urllib.request, "build_opener", lambda *args: Feed())
    data = {"sites": [{"name": "docs", "uptime_url": "https://example.org"}, {"name": "unlisted"}]}
    for bad in ["http://example.org", "https://example.org/a", "https://u@example.org"]:
        with pytest.raises(ValueError):
            apply_remote_status(data, bad)
    result = apply_remote_status(data, "https://monitor.example.org")
    assert result["counts"] == {"monitored": 1, "sites": 2, "healthy": 1, "unhealthy": 0}
    assert result["sites"][0]["checked_at"] == "2026-12-14T10:00:00+08:00"
    assert "private" not in json.dumps(result)
    assert result["sites"][1]["status"] == "unknown"
