"""Authenticated, same-origin status reads and explicitly confirmed one-credit use."""

from __future__ import annotations

import hashlib
import hmac
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address, ip_address, ip_network
import json
from pathlib import Path
import secrets
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

import yaml
from .config import collection_settings
from .codex_resets import _epoch
from .reset_control_view import CONTROL_CSP, render_control_page

PRIVATE_CONTROL_NETWORKS = tuple(
    ip_network(value) for value in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)


def validated_private_host(host):
    try:
        address = ip_address(host)
    except (TypeError, ValueError):
        raise ValueError("host must be a literal private IPv4 address") from None
    if not isinstance(address, IPv4Address) or not (
        address.is_loopback or any(address in network for network in PRIVATE_CONTROL_NETWORKS)
    ):
        raise ValueError("host must be a literal private IPv4 address")
    return str(address)



class ControlError(RuntimeError):
    def __init__(self, message, status=400):
        self.status = status
        super().__init__(message)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def glance_authenticator(runtime_home):
    """Delegate both anonymous-denial and cookie acceptance to Glance itself."""
    try:
        config = yaml.safe_load((Path(runtime_home) / "config/glance.yml").read_text())
        auth = config.get("auth") or {}
        server = config.get("server") or {}
        port = server.get("port", 8080)
        if port == "${CHATGLANCE_WEB_PORT}":
            if (Path(runtime_home) / "private/managed.json").is_file():
                from .managed import runtime_environment
                port = int(runtime_environment(runtime_home)["CHATGLANCE_WEB_PORT"])
            else:
                from .portable import bridge_environment
                port = int(bridge_environment()["CHATGLANCE_WEB_PORT"])
        if not auth.get("users") or not auth.get("secret-key"):
            raise ValueError
        host = validated_private_host(server.get("host", "127.0.0.1"))
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError
    except (OSError, ValueError, TypeError, AttributeError, yaml.YAMLError):
        raise ControlError("Glance 本地登录配置不可用", 503) from None
    return _remote_authenticator(f"http://{host}:{port}/account-limits")


def _remote_authenticator(url, authority=None):
    opener = build_opener(ProxyHandler({}), _NoRedirect())

    def authenticate(cookie):
        try:
            headers = {"Host": authority} if authority else {}
            if cookie:
                headers["Cookie"] = cookie
            request = Request(url, headers=headers)
            with opener.open(request, timeout=3) as response:
                return response.status == 200
        except HTTPError as error:
            challenged = error.code in (301, 302, 303, 401, 403)
            error.close()
            if not challenged:
                raise ControlError("登录校验服务暂不可用", 503) from None
            return False
        except (OSError, URLError, ValueError):
            raise ControlError("登录校验服务暂不可用", 503) from None

    return authenticate


def read_status_account(profile, home, options):
    """Read only the selected management account, with no fallback credentials."""
    from .codex_resets import scan_profile
    if options.get("token_service") != "CRS" or not callable(options.get("client_factory")):
        raise ControlError("账号映射不可用", 503)
    return scan_profile(profile, home=home, execute=False, timeout=8, **options)


class ControlApp:
    def __init__(
        self,
        *,
        runtime_home,
        public_origin,
        home=None,
        authenticate=None,
    ):
        from .instances import load_instance
        if load_instance(runtime_home, required=False):
            raise ControlError("read-only instance controls are unavailable", 403)
        origin = urlsplit(public_origin)
        if (
            origin.scheme != "https"
            or not origin.netloc
            or origin.username
            or origin.password
            or origin.path
            or origin.query
            or origin.fragment
        ):
            raise ControlError("需要不含路径的 HTTPS 公共 origin")
        self.runtime_home = Path(runtime_home)
        self.public_origin = public_origin
        self.home = home
        self.authenticate = authenticate or glance_authenticator(runtime_home)
        self.tokens = {}
        self.lock = threading.RLock()
        self.status_locks = {}

    def authorized(self, cookie):
        if not cookie or len(cookie) > 8192:
            return False
        try:
            # Never trust a 200 if the upstream has stopped requiring login.
            return not self.authenticate("") and bool(self.authenticate(cookie))
        except Exception:
            return False

    def binding(self, profile):
        """Use the active subscription mapping as the only source of client identity."""
        from .codex_collector import _managed_client_options
        from .subscriptions import parse_subscriptions, selected_profiles

        try:
            settings = collection_settings(home=self.home)
            registry = parse_subscriptions(settings.get("subscriptions"))
            if registry is not None:
                if profile not in selected_profiles(settings):
                    raise ControlError("此账号未跟踪", 404)
                row = registry[profile]
                owner, account = row["crs_profile"], row["account_id"]
            else:
                # The legacy form still requires an explicit CRS account mapping.
                accounts = json.loads(settings.get("crs_accounts") or "{}")
                selected = selected_profiles(settings, fallback=accounts)
                if not isinstance(accounts, dict) or profile not in accounts or profile not in selected:
                    raise ControlError("此账号未跟踪", 404)
                owner, account = settings.get("crs_profile"), accounts[profile]
            options = _managed_client_options(settings, [profile])
            if options.get("token_service") != "CRS" or not callable(options.get("client_factory")):
                raise ControlError("账号映射不可用", 503)
            identity = json.dumps([profile, owner, account], separators=(",", ":"))
            return hashlib.sha256(identity.encode()).hexdigest(), options
        except (OSError, ValueError, TypeError, KeyError):
            raise ControlError("账号跟踪配置不可用", 503) from None

    def _snapshot_account(self, profile):
        fallback = {
            "profile": profile,
            "status": "error",
            "windows": [],
            "observed_at": None,
        }
        try:
            path = self.runtime_home / "data/account-limits.json"
            if path.is_symlink() or path.stat().st_size > 2 * 1024 * 1024:
                return fallback
            data = json.loads(path.read_text())
            rows = data.get("codex", [])
            matches = [
                row
                for row in rows
                if isinstance(row, dict) and row.get("profile") == profile
            ]
            return matches[0] if len(matches) == 1 else fallback
        except (OSError, ValueError, TypeError, AttributeError):
            return fallback

    def _status_path(self, profile):
        from .page_control import _private_dir
        directory = _private_dir(self.runtime_home) / "account-status"
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink() or not directory.is_dir():
            raise ControlError("状态缓存不可用", 503)
        directory.chmod(0o700)
        path = directory / (hashlib.sha256(profile.encode()).hexdigest() + ".json")
        if path.is_symlink():
            raise ControlError("状态缓存不可用", 503)
        return path

    def account(self, profile, binding=None):
        binding = binding or self.binding(profile)[0]
        snapshot = self._snapshot_account(profile)
        try:
            path = self._status_path(profile)
            if not path.exists() or path.stat().st_size > 256 * 1024:
                return snapshot
            cache = json.loads(path.read_text())
            if not isinstance(cache, dict) or cache.get("binding") != binding:
                return snapshot
            fresh = cache.get("account")
            if (not isinstance(fresh, dict) or fresh.get("profile") != profile
                    or fresh.get("status") != "ok"
                    or (_epoch(fresh.get("observed_at")) or 0) <= (_epoch(snapshot.get("observed_at")) or 0)):
                return snapshot
            from .codex_collector import merge_history
            history = [event for row in (fresh, snapshot)
                       for event in (row.get("reset_history") or [])
                       if isinstance(event, dict) and event.get("profile") == profile]
            return {**fresh, "reset_history": merge_history(history, []),
                    "status_refresh": {"checked_at": cache["checked_at"],
                                       "planned_at": snapshot.get("observed_at")}}
        except (OSError, ValueError, TypeError, KeyError, ControlError):
            return snapshot

    def refresh_status(self, values, cookie, origin):
        if origin != self.public_origin:
            raise ControlError("拒绝跨站操作", 403)
        if set(values) != {"profile", "csrf"}:
            raise ControlError("操作参数不完整")
        profile = values["profile"]
        binding, options = self.binding(profile)
        self.consume_token(cookie, values["csrf"], "refresh", binding)
        with self.lock:
            guard = self.status_locks.setdefault(profile, threading.Lock())
        if not guard.acquire(blocking=False):
            return {"state": "busy", "error": "此账号已在刷新", "csrf": self.token(cookie, "refresh", binding)}
        try:
            path = self._status_path(profile)  # path safety before remote reads
            row = read_status_account(profile, self.home, options)
            if (not isinstance(row, dict) or row.get("profile") != profile
                    or row.get("status") != "ok" or not _epoch(row.get("observed_at"))):
                raise ValueError("status unavailable")
            allowed = {"profile", "account_name", "plan", "status", "credential_status",
                       "token_service", "observed_at", "last_successful_at", "windows",
                       "reset_credits", "reset_history", "auto_reset", "account_id"}
            row = {k: v for k, v in row.items() if k in allowed}
            cache = {"account": row, "checked_at": row["observed_at"], "binding": binding}
            if len(json.dumps(cache).encode()) > 256 * 1024:
                raise ValueError("status too large")
            from .page_control import _atomic_json
            _atomic_json(path, cache)
            return {"state": "success", "checked_at": row["observed_at"],
                    "csrf": self.token(cookie, "refresh", binding)}
        except Exception:
            return {"state": "error", "error": "状态读取失败，旧数据保留", "csrf": self.token(cookie, "refresh", binding)}
        finally:
            guard.release()

    @staticmethod
    def _scope(cookie, operation, binding):
        return hashlib.sha256(json.dumps([cookie, operation, binding]).encode()).digest()

    def token(self, cookie, operation=None, binding=None):
        with self.lock:
            now = time.monotonic()
            self.tokens = {
                key: value for key, value in self.tokens.items() if value[1] > now
            }
            if len(self.tokens) >= 128:
                self.tokens.pop(next(iter(self.tokens)))
            nonce = secrets.token_urlsafe(24)
            self.tokens[nonce] = (self._scope(cookie, operation, binding), now + 600)
            return nonce

    def consume_token(self, cookie, token, operation=None, binding=None):
        with self.lock:
            saved = self.tokens.pop(token, None)
            actual = self._scope(cookie, operation, binding)
            if (
                not saved
                or saved[1] <= time.monotonic()
                or not hmac.compare_digest(saved[0], actual)
            ):
                raise ControlError("操作凭据已失效，请刷新小窗", 403)

    def page(self, profile, cookie):
        binding, _ = self.binding(profile)
        return render_control_page(
            self.account(profile, binding),
            self.token(cookie, "force", binding),
            self.token(cookie, "refresh", binding),
        )

    def use_credit(self, values, cookie, origin):
        """Only an exact, confirmed force request can reach the consuming adapter."""
        from .codex_resets import force_profile
        from .refresh import RefreshError
        from .subscriptions import subscription_lock

        if origin != self.public_origin:
            raise ControlError("拒绝跨站操作", 403)
        if (set(values) != {"profile", "csrf", "action", "confirm"}
                or values["action"] != "force" or values["confirm"] != "force-one-credit"):
            raise ControlError("必须确认强制使用一张卡")
        profile = values["profile"]
        try:
            # Recheck the selected account under the same lock as tracking mutations.
            with subscription_lock(self.home):
                binding, options = self.binding(profile)
                self.consume_token(cookie, values["csrf"], "force", binding)
                row = force_profile(profile, home=self.home, timeout=8, **options)
        except RefreshError:
            return {"state": "unmet", "reason": "busy", "checked_at": _iso_time()}

        result = row["auto_reset"]
        reason = result.get("reason") if result["status"] == "conditions_not_met" else result["status"]
        allowed = {"reset_verified", "query_failed", "no_credit", "no_exact_credit",
                   "query_failed_or_stale", "credits_unknown", "blocked_pending", "uncertain",
                   "state_error", "conditions_expired", "nothing_to_reset", "pending"}
        if reason not in allowed:
            reason = "unavailable"
        state = ("success" if reason == "reset_verified" else
                 "uncertain" if reason in {"uncertain", "blocked_pending", "state_error", "pending", "unavailable"}
                 else "unmet")
        return {"state": state, "reason": reason, "checked_at": row["observed_at"],
                "available_count": row["reset_credits"]["available_count"],
                "windows": [{"name": window["name"], "used_percent": window["used_percent"]}
                            for window in row["windows"]]}


def _iso_time():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def make_control_server(
    *,
    runtime_home,
    public_origin,
    host="127.0.0.1",
    port=5679,
    home=None,
    authenticate=None,
):
    try:
        host = validated_private_host(host)
    except ValueError:
        raise ControlError("控制服务只能监听 IPv4 loopback 或显式私有接口") from None
    if type(port) is not int or not 0 <= port <= 65535:
        raise ControlError("控制服务只能监听 IPv4 loopback 或显式私有接口")
    from .page_control import PageControlApp, PageControlError, CONTROL_JS, render_page, publish_notes
    from .workbench_mode import workbench_config
    config = workbench_config(runtime_home)
    apps = {}
    if config:
        from .portable import bridge_environment
        bind = validated_private_host(config["host"])
        web_port = int(bridge_environment(home=home, environ={})["CHATGLANCE_WEB_PORT"])
        if public_origin not in config["origins"] or not 1 <= web_port <= 65535:
            raise ControlError("控制服务与工作台入口不一致")
    for origin in config["origins"] if config else [public_origin]:
        authority = urlsplit(origin).netloc
        check = authenticate
        if config and not check:
            check = _remote_authenticator(f"http://{bind}:{web_port}/api/workbench/authorized", authority)
        apps[authority] = (
            ControlApp(runtime_home=runtime_home, public_origin=origin, home=home,
                       authenticate=check),
            PageControlApp(runtime_home, origin),
        )

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def log_message(self, *args):
            pass

        def respond(
            self,
            status,
            body="",
            *,
            content_type="text/html; charset=utf-8",
            csp=CONTROL_CSP,
        ):
            payload = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                csp,
            )
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(payload)

        def handle_error(self, error):
            self.respond(
                error.status,
                '<meta charset="utf-8"><p>'
                + escape(str(error))
                + '</p><a href="/account-limits" target="_top">返回订阅详情，重新打开小窗</a>',
            )

        def services(self):
            if not config:
                return next(iter(apps.values()))
            hosts = self.headers.get_all("Host", [])
            if len(hosts) != 1 or hosts[0] not in apps:
                raise ControlError("无效工作台入口", 403)
            return apps[hosts[0]]

        def require_module(self, key):
            if config and (key not in ("account-limits", "projects", "sites")
                           or key not in config.get("modules", [])):
                raise ControlError("页面控制未启用", 403)

        def check_auth(self):
            app, _ = self.services()
            if len(self.headers.get_all("Cookie", [])) != 1:
                raise ControlError("请先登录一览台后重新打开小窗", 401)
            cookie = self.headers.get("Cookie", "")
            if not app.authorized(cookie):
                raise ControlError("请先登录一览台后重新打开小窗", 401)
            return cookie

        def do_GET(self):
            try:
                target = urlsplit(self.path)
                if target.path == "/health":
                    self.respond(
                        200, '{"status":"ok"}', content_type="application/json"
                    )
                    return
                app, page_app = self.services()
                if target.path.startswith("/pages/"):
                    cookie = self.check_auth()
                    if target.path == "/pages/control.js" and not target.query:
                        self.respond(200, CONTROL_JS, content_type="text/javascript; charset=utf-8", csp="default-src 'none'")
                        return
                    query = parse_qs(target.query, max_num_fields=3)
                    self.require_module(query.get("page", [None])[0])
                    if target.path == "/pages/status" and set(query) in ({"page"}, {"page", "run_id"}) and all(len(value) == 1 for value in query.values()):
                        self.respond(200, json.dumps(page_app.status(query["page"][0], run_id=query.get("run_id", [None])[0])), content_type="application/json")
                        return
                    if target.path == "/pages/" and set(query) in ({"page", "view"}, {"page", "view", "alias"}) and all(len(value) == 1 for value in query.values()):
                        self.respond(200, render_page(page_app, query["page"][0], cookie, query.get("alias", [None])[0], view=query["view"][0]), csp="default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; connect-src 'self'; form-action 'self'; frame-ancestors 'self'; base-uri 'none'")
                        return
                    raise ControlError("页面不存在", 404)
                if target.path != "/":
                    raise ControlError("页面不存在", 404)
                cookie = self.check_auth()
                self.require_module("account-limits")
                query = parse_qs(target.query, max_num_fields=2)
                if set(query) != {"profile"} or len(query["profile"]) != 1:
                    raise ControlError("请选择账号")
                self.respond(200, app.page(query["profile"][0], cookie))
            except ControlError as error:
                self.handle_error(error)
            except PageControlError as error:
                self.handle_error(ControlError(str(error), error.status))
            except Exception:
                self.handle_error(ControlError("重置卡信息暂不可用，请稍后刷新", 503))

        def do_POST(self):
            try:
                app, page_app = self.services()
                target = urlsplit(self.path)
                if target.path in ("/pages/refresh", "/pages/note") and not target.query:
                    cookie = self.check_auth()
                    if self.headers.get("Content-Type", "").split(";")[0] != "application/x-www-form-urlencoded":
                        raise ControlError("请求格式无效", 415)
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= 8192:
                        raise ControlError("请求过长", 413)
                    raw = parse_qs(self.rfile.read(length).decode(), keep_blank_values=True, max_num_fields=6)
                    if any(len(value) != 1 for value in raw.values()):
                        raise ControlError("不接受重复参数")
                    values = {key: value[0] for key, value in raw.items()}
                    self.require_module(values.get("page") if target.path == "/pages/refresh" else "servers")
                    if target.path == "/pages/refresh":
                        result = page_app.start(values, cookie, self.headers.get("Origin"))
                    else:
                        if set(values) != {"alias", "note", "revision", "action", "csrf"} or values["action"] != "save":
                            raise ControlError("操作参数不完整")
                        page_app.verify(values, cookie, self.headers.get("Origin"))
                        result = {"state": "saved", **publish_notes(page_app.root, values["alias"], values["note"], values["revision"])}
                    self.respond(200, json.dumps(result, ensure_ascii=False), content_type="application/json")
                    return
                if target.query or target.path not in ("/use-credit", "/refresh-status"):
                    raise ControlError("操作不存在", 404)
                cookie = self.check_auth()
                self.require_module("account-limits")
                if (
                    self.headers.get("Content-Type", "").split(";")[0]
                    != "application/x-www-form-urlencoded"
                ):
                    raise ControlError("不支持的请求格式", 415)
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 8192:
                    raise ControlError("请求长度无效", 413)
                raw = parse_qs(
                    self.rfile.read(length).decode(),
                    keep_blank_values=True,
                    max_num_fields=8,
                )
                if any(len(value) != 1 for value in raw.values()):
                    raise ControlError("不接受重复参数")
                values = {key: value[0] for key, value in raw.items()}
                if len(self.headers.get_all("Origin", [])) != 1:
                    raise ControlError("拒绝跨站操作", 403)
                if target.path == "/refresh-status":
                    result = app.refresh_status(values, cookie, self.headers.get("Origin"))
                    self.respond(200, json.dumps(result, ensure_ascii=False), content_type="application/json")
                elif target.path == "/use-credit":
                    result = app.use_credit(values, cookie, self.headers.get("Origin"))
                    self.respond(200, json.dumps(result), content_type="application/json")
            except ControlError as error:
                if urlsplit(self.path).path == "/refresh-status":
                    self.respond(error.status, '{"state":"error","error":"刷新请求未获授权，请重新打开小窗"}', content_type="application/json")
                elif urlsplit(self.path).path == "/use-credit":
                    self.respond(error.status, '{"state":"unmet","reason":"invalid_request"}',
                                 content_type="application/json")
                elif urlsplit(self.path).path.startswith("/pages/"):
                    self.respond(error.status, json.dumps({"error": str(error)}, ensure_ascii=False), content_type="application/json")
                else:
                    self.handle_error(error)
            except PageControlError as error:
                self.respond(error.status, json.dumps({"error": str(error)}, ensure_ascii=False), content_type="application/json")
            except (ValueError, UnicodeError):
                if urlsplit(self.path).path == "/use-credit":
                    self.respond(400, '{"state":"unmet","reason":"invalid_request"}',
                                 content_type="application/json")
                elif urlsplit(self.path).path.startswith("/pages/"):
                    self.respond(400, '{"error":"请求格式无效"}', content_type="application/json")
                else:
                    self.handle_error(ControlError("请求格式无效"))
            except Exception:
                if urlsplit(self.path).path == "/use-credit":
                    self.respond(503, '{"state":"uncertain","reason":"unavailable"}',
                                 content_type="application/json")
                elif urlsplit(self.path).path.startswith("/pages/"):
                    self.respond(503, '{"error":"操作未完成，请刷新核对"}', content_type="application/json")
                else:
                    self.handle_error(ControlError("操作未完成，请刷新核对", 503))

    class Server(ThreadingHTTPServer):
        allow_reuse_address = True
        daemon_threads = True

    server = Server((host, port), Handler)
    server.control_app = apps[urlsplit(public_origin).netloc][0]
    return server


def serve_controls(*, runtime_home, public_origin, host="127.0.0.1", port=5679, home=None):
    server = make_control_server(
        runtime_home=runtime_home,
        public_origin=public_origin,
        host=host,
        port=port,
        home=home,
    )
    try:
        server.serve_forever()
    finally:
        server.server_close()
