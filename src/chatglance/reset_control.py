"""Authenticated same-origin configuration and explicit manual reset control."""

from __future__ import annotations

from dataclasses import asdict
import hashlib
import hmac
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address, ip_address, ip_network
import json
import os
from pathlib import Path
import secrets
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

import yaml
from chatenv import EnvStore, get_paths
from .config import ChatGlanceConfig, collection_settings
from .codex_resets import _epoch, parse_policies
from .codex_forecast import forecast_snapshot
from .reset_control_view import CONTROL_CSP, render_control_page

POLICIES = "CHATGLANCE_ACCOUNT_LIMITS_RESET_POLICIES"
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


def read_status_account(profile, policy, home, *, public_reset=True):
    """Read the exact managed account; never evaluate an executing action."""
    from .codex_collector import _managed_client_options, fetch_public_codex_reset
    from .codex_resets import scan_profile
    settings = collection_settings(home=home)
    options = _managed_client_options(settings, [profile])
    if options.get("token_service") != "CRS":
        raise ControlError("账号映射不可用", 503)
    forecast = (fetch_public_codex_reset(3).get("forecast")
                if public_reset and policy.skip_if_forecast_24h_above is not None else None)
    return scan_profile(profile, policy=policy, execute=False, home=home,
                        timeout=8, forecast=forecast, **options)


def _subscription_guard(operation):
    """Serialize tracked-account writes and re-read selection after ownership."""
    from functools import wraps
    @wraps(operation)
    def guarded(self, values, cookie, origin):
        if origin != self.public_origin:
            raise ControlError("拒绝跨站操作", 403)
        from .subscriptions import parse_subscriptions, subscription_lock
        from .refresh import RefreshError
        try:
            parse_subscriptions(collection_settings(home=self.home).get("subscriptions"))
        except ValueError:
            raise ControlError("账号跟踪配置不可用", 503) from None
        try:
            with subscription_lock(self.home):
                return operation(self, values, cookie, origin)
        except RefreshError:
            if operation.__name__ == "use_credit":
                return {"state": "unmet", "reason": "busy", "checked_at": _iso_time()}
            raise ControlError("账号设置或采集正在使用配置锁，请稍后重试", 409) from None
    return guarded


class ControlApp:
    def __init__(
        self,
        *,
        runtime_home,
        public_origin,
        home=None,
        authenticate=None,
        diagnose=None,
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
        from .workbench_mode import workbench_enabled
        self.runtime_home = Path(runtime_home)
        self.workbench = workbench_enabled(self.runtime_home)
        self.public_origin = public_origin
        self.home = home
        self.store = EnvStore(get_paths(home).envs_dir)
        self.authenticate = authenticate or glance_authenticator(runtime_home)
        self.diagnose = diagnose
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

    def flags(self, profile):
        try:
            values = self.store.load_active(ChatGlanceConfig)
            settings = collection_settings(home=self.home)
            from .subscriptions import parse_subscriptions, selected_profiles
            if parse_subscriptions(settings.get("subscriptions")) is not None:
                try:
                    selected_profiles(settings, explicit=[profile])
                except ValueError:
                    raise ControlError("此账号已停止跟踪", 404) from None
            policies = parse_policies(settings["reset_policies"])
            if profile not in policies:
                raise ControlError("未知账号", 404)
            state = {"profile": profile, "policy": asdict(policies[profile])}
            revision = hashlib.sha256(
                json.dumps(state, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            return values, policies, revision
        except (OSError, ValueError, TypeError):
            raise ControlError("无法读取自动用卡配置", 503) from None

    def _snapshot_account(self, profile):
        fallback = {
            "profile": profile,
            "status": "error",
            "windows": [],
            "observed_at": None,
        }
        try:
            path = self.runtime_home / "data/account-limits.json"
            if path.stat().st_size > 2 * 1024 * 1024:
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

    def account(self, profile):
        snapshot = self._snapshot_account(profile)
        try:
            path = self._status_path(profile)
            if not path.exists() or path.stat().st_size > 256 * 1024:
                return snapshot
            cache = json.loads(path.read_text())
            if not isinstance(cache, dict):
                return snapshot
            fresh = cache.get("account")
            if (not isinstance(fresh, dict) or fresh.get("profile") != profile
                    or fresh.get("status") != "ok"
                    or (_epoch(fresh.get("observed_at")) or 0) <= (_epoch(snapshot.get("observed_at")) or 0)):
                return snapshot
            return {**fresh, "status_refresh": {"checked_at": cache["checked_at"],
                    "planned_at": snapshot.get("observed_at")}}
        except (OSError, ValueError, TypeError, KeyError, ControlError):
            return snapshot

    def refresh_status(self, values, cookie, origin):
        if origin != self.public_origin:
            raise ControlError("拒绝跨站操作", 403)
        if set(values) != {"profile", "csrf"}:
            raise ControlError("操作参数不完整")
        profile = values["profile"]
        _, policies, _ = self.flags(profile)
        self.consume_token(cookie, values["csrf"])
        with self.lock:
            guard = self.status_locks.setdefault(profile, threading.Lock())
        if not guard.acquire(blocking=False):
            return {"state": "busy", "error": "此账号已在刷新", "csrf": self.token(cookie)}
        try:
            path = self._status_path(profile)  # path safety before remote reads
            row = read_status_account(profile, policies[profile], self.home, public_reset=not self.workbench)
            if (not isinstance(row, dict) or row.get("profile") != profile
                    or row.get("status") != "ok" or not _epoch(row.get("observed_at"))):
                raise ValueError("status unavailable")
            allowed = {"profile", "account_name", "plan", "status", "credential_status",
                       "token_service", "observed_at", "last_successful_at", "windows",
                       "reset_credits", "reset_history", "auto_reset", "account_id"}
            row = {k: v for k, v in row.items() if k in allowed}
            cache = {"account": row, "checked_at": row["observed_at"]}
            if len(json.dumps(cache).encode()) > 256 * 1024:
                raise ValueError("status too large")
            from .page_control import _atomic_json
            _atomic_json(path, cache)
            return {"state": "success", "checked_at": row["observed_at"],
                    "csrf": self.token(cookie)}
        except Exception:
            return {"state": "error", "error": "状态读取失败，旧数据保留", "csrf": self.token(cookie)}
        finally:
            guard.release()

    def token(self, cookie):
        with self.lock:
            now = time.monotonic()
            self.tokens = {
                key: value for key, value in self.tokens.items() if value[1] > now
            }
            if len(self.tokens) >= 128:
                self.tokens.pop(next(iter(self.tokens)))
            nonce = secrets.token_urlsafe(24)
            self.tokens[nonce] = (hashlib.sha256(cookie.encode()).hexdigest(), now + 600)
            return nonce

    def consume_token(self, cookie, token):
        with self.lock:
            saved = self.tokens.pop(token, None)
            actual = hashlib.sha256(cookie.encode()).hexdigest()
            if (
                not saved
                or saved[1] <= time.monotonic()
                or not hmac.compare_digest(saved[0], actual)
            ):
                raise ControlError("操作凭据已失效，请刷新小窗", 403)

    def page(self, profile, cookie):
        _, policies, revision = self.flags(profile)
        if profile not in policies:
            raise ControlError("未知账号", 404)
        diagnose = self.diagnose
        if diagnose is None:
            from .reset_decisions import diagnose_account

            diagnose = diagnose_account
        account = self.account(profile)
        # The checklist is a record of the scheduled refresh that collected this
        # snapshot. Opening the page must never create a later, display-only
        # decision that disagrees with that refresh or implies a new redemption.
        now = _epoch(account.get("observed_at")) or time.time()
        # A pre-upgrade snapshot must not imply a public forecast is still available.
        if self.workbench and isinstance(account.get("auto_reset"), dict):
            account = {**account, "auto_reset": {**account["auto_reset"], "forecast": None}}
        report = diagnose(account, policies[profile], execute_enabled=True, now=now)
        auto = (
            account.get("auto_reset")
            if isinstance(account.get("auto_reset"), dict)
            else {}
        )
        report["forecast"] = forecast_snapshot(auto.get("forecast"), now=now)
        report["forecast_threshold"] = policies[profile].skip_if_forecast_24h_above
        report["policy"] = asdict(policies[profile])
        report["status_refresh"] = account.get("status_refresh", {})
        token = self.token(cookie)
        return render_control_page(
            report,
            token,
            revision,
            overridden=POLICIES in os.environ,
            refresh_token=self.token(cookie),
            workbench=self.workbench,
        )

    @_subscription_guard
    def change(self, values, cookie, origin):
        if origin != self.public_origin:
            raise ControlError("拒绝跨站操作", 403)
        required = {"profile", "scope", "enabled", "csrf", "revision"}
        if not required <= values.keys() or values.keys() - required - {"confirm"}:
            raise ControlError("操作参数不完整")
        if values["scope"] != "account" or values["enabled"] not in (
            "true",
            "false",
        ):
            raise ControlError("仅支持显式开启或关闭")
        enabled = values["enabled"] == "true"
        if enabled and values.get("confirm") != "enable":
            raise ControlError("开启操作需要明确确认")
        with self.lock:
            self.consume_token(cookie, values["csrf"])
            current, policies, revision = self.flags(values["profile"])
            if values["profile"] not in policies:
                raise ControlError("未知账号", 404)
            if values["revision"] != revision:
                raise ControlError("配置已变化，请刷新后重试", 409)
            if POLICIES in os.environ:
                raise ControlError("存在进程环境覆写，网页不能修改有效设置", 409)
            updated = dict(current)
            key = POLICIES
            raw = json.loads(current.get(POLICIES, "{}"))
            raw[values["profile"]]["enabled"] = enabled
            updated[key] = json.dumps(raw, ensure_ascii=False, separators=(",", ":"))
            try:
                self.store.save_active(ChatGlanceConfig, updated)
                readback = self.store.load_active(ChatGlanceConfig)
                if readback.get(key) != updated[key] or any(
                    readback.get(k) != v for k, v in current.items() if k != key
                ):
                    raise ValueError
            except (OSError, ValueError, TypeError):
                raise ControlError("配置写入或回读失败，请刷新核对", 503) from None
            print(
                json.dumps(
                    {
                        "event": "reset-control-switch",
                        "profile": values["profile"],
                        "scope": values["scope"],
                        "enabled": enabled,
                        "verified": True,
                    }
                ),
                flush=True,
            )

    @_subscription_guard
    def use_credit(self, values, cookie, origin):
        if origin != self.public_origin:
            raise ControlError("拒绝跨站操作", 403)
        normal = set(values) == {"profile", "csrf", "confirm"} and values["confirm"] == "use-one-credit"
        force = (set(values) == {"profile", "csrf", "action", "confirm"}
                 and values["action"] == "force" and values["confirm"] == "force-one-credit")
        if not (normal or force):
            raise ControlError("操作参数不完整")
        with self.lock:
            self.consume_token(cookie, values["csrf"])
        _, policies, _ = self.flags(values["profile"])
        policy = policies[values["profile"]]
        from .codex_collector import _managed_client_options, fetch_public_codex_reset
        from .codex_resets import force_profile, scan_profile
        settings = collection_settings(home=self.home)
        try:
            options = _managed_client_options(settings, [values["profile"]])
            if options.get("token_service") != "CRS":
                raise ValueError
        except (ValueError, TypeError, KeyError):
            raise ControlError("账号映射不可用") from None
        if not force and not policy.enabled:
            return {"state": "unmet", "reason": "disabled", "checked_at": _iso_time()}
        forecast = (fetch_public_codex_reset(3).get("forecast")
                    if not self.workbench and not force and policy.skip_if_forecast_24h_above is not None else None)
        if force:
            row = force_profile(values["profile"], policy=policy,
                                home=self.home, timeout=8, **options)
        else:
            row = scan_profile(values["profile"], policy=policy, execute=True,
                               home=self.home, timeout=8, forecast=forecast,
                               require_exact_credit=True, **options)
        auto = row["auto_reset"]
        status = auto["status"]
        reason = auto["reason"] if status == "conditions_not_met" else status
        allowed = {"reset_verified", "disabled", "query_failed", "no_credit",
                   "no_exact_credit", "conditions_not_met", "query_failed_or_stale",
                   "credits_unknown", "forecast_unavailable", "forecast_above_threshold",
                   "target_window_missing", "target_window_ambiguous", "cooldown",
                   "already_processed", "blocked_pending", "uncertain", "state_error",
                   "conditions_expired", "nothing_to_reset", "pending"}
        if reason not in allowed:
            reason = "unavailable"
        state = ("success" if reason == "reset_verified" else
                 "uncertain" if reason in {"uncertain", "blocked_pending", "state_error", "pending"}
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
    diagnose=None,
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
                       authenticate=check, diagnose=diagnose),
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
            location=None,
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
            if location:
                self.send_header("Location", location)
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
                self.handle_error(ControlError("判据暂不可用，请稍后刷新", 503))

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
                if target.query or target.path not in ("/toggle", "/use-credit", "/refresh-status"):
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
                if target.path == "/refresh-status":
                    result = app.refresh_status(values, cookie, self.headers.get("Origin"))
                    self.respond(200, json.dumps(result, ensure_ascii=False), content_type="application/json")
                elif target.path == "/use-credit":
                    result = app.use_credit(values, cookie, self.headers.get("Origin"))
                    self.respond(200, json.dumps(result), content_type="application/json")
                else:
                    app.change(values, cookie, self.headers.get("Origin"))
                    self.respond(303, location="./?" + urlencode({"profile": values["profile"]}))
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
