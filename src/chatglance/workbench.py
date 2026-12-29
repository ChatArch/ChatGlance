"""Glance's own ASGI entry point. One host policy and session namespace per origin."""
from __future__ import annotations

import argparse
import hashlib
from html import escape
import json
from pathlib import Path
from string import Template
from urllib.parse import quote, urlsplit

import bcrypt
from chatlogin import CallbackBackend, Principal, Role, SQLiteSessionStore, SessionManager
from chatlogin.fastapi import CookieSettings, FastAPIAuth
from chatlogin.ui import LoginUI
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.gzip import GZipMiddleware
from starlette.routing import Host, Router

from . import __version__
from .layout import Conflict, LayoutStore, MODULES
from .managed import _home
from .portable import bridge_environment
from .reset_control import validated_private_host
from .workbench_data import bookmarks, summary
from .workbench_mode import check_workbench_storage, workbench_config
from .workbench_pages import content

ASSETS = Path(__file__).parent / "resources/workbench"


def _site(home, root, config, auth, username, layouts):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    app.include_router(auth.router)
    app.add_api_route("/login", auth.login_page, methods=["GET"])
    app.add_api_route("/api/authenticate", auth.login, methods=["POST"])
    app.mount("/workbench-assets", StaticFiles(directory=ASSETS))
    template = Template((ASSETS / "index.html").read_text(encoding="utf-8"))
    modules = config["modules"]
    if "server" in modules:
        from chatserve.integration import create_module
        app.mount("/server", create_module(home=home, auth=auth))

        @app.get("/server")
        def server():
            return RedirectResponse("/server/", status_code=303)

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers.setdefault("Content-Security-Policy", (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https:; object-src 'none'; base-uri 'none'; "
            "form-action 'self'; frame-src 'self'; frame-ancestors 'none'"
        ))
        return response

    @app.get("/healthz")
    def health():
        return {"ok": True, "app": "workbench"}

    async def operator(request, *, optional=False, write=False):
        try:
            principal = await (auth.csrf_user if write else auth.current_user)(request)
        except HTTPException as exc:
            if optional and exc.status_code == 401:
                return None
            raise
        if principal.user_id != username or principal.role is not Role.ADMIN:
            raise HTTPException(403)
        return principal

    @app.get("/api/workbench/authorized")
    async def authorized(request: Request):
        await operator(request)
        return Response(status_code=200)

    @app.get("/api/workbench/subscriptions")
    async def subscription_summary(request: Request):
        if "account-limits" not in modules:
            raise HTTPException(404)
        await operator(request)
        result = await run_in_threadpool(summary, root, ["account-limits"], True)
        if result["account-limits"] is None:
            raise HTTPException(503, "暂无可用快照")
        return result["account-limits"]

    @app.get("/api/workbench/layout")
    async def layout(request: Request):
        user = await operator(request)
        return await run_in_threadpool(layouts.read, user.user_id)

    @app.put("/api/workbench/layout")
    async def save(request: Request):
        user = await operator(request, write=True)
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 128 * 1024:
                raise HTTPException(413)
            body.extend(chunk)
        try:
            return await run_in_threadpool(layouts.write, user.user_id, json.loads(body))
        except Conflict:
            raise HTTPException(409, "布局已在其他窗口更新，请刷新后重试") from None
        except (ValueError, RecursionError):
            raise HTTPException(400, "请检查页面名称、组件数量和 HTTPS 链接") from None

    def fragment(key, private):
        try:
            return content(root, key, authenticated=private)
        except (OSError, ValueError, TypeError, KeyError):
            raise HTTPException(503, "暂无可用快照") from None

    @app.get("/api/pages/{key}/content/", response_class=HTMLResponse)
    async def legacy(request: Request, key: str):
        if key not in modules or key == "server":
            raise HTTPException(404)
        user = await operator(request, optional=key == "projects")
        body = await run_in_threadpool(fragment, key, bool(user))
        if key == "account-limits":
            # Check authorization and render current sidecars before testing freshness.
            tag = 'W/"' + hashlib.sha256(body.encode()).hexdigest() + '"'
            headers = {"ETag": tag}
            if request.headers.get("if-none-match") == tag:
                return Response(status_code=304, headers=headers)
            return HTMLResponse(body, headers=headers)
        return body

    def render(key, user, custom):
        private = bool(user)
        layout = layouts.read(user.user_id) if user else None
        if custom and not any(p["id"] == key and key != "home" for p in layout["pages"]):
            raise HTTPException(404)
        allowed = modules if private else [k for k in modules if k == "projects"]
        page = not custom and key in modules
        data = dict(signedIn=private, layout=layout, key=key, custom=custom, modules=allowed,
                    summary={} if page else summary(root, allowed, private),
                    bookmarks=bookmarks(config, private), version=__version__ if private else None)
        body = fragment(key, private) if page else ""
        return HTMLResponse(template.substitute(
            payload=escape(json.dumps(data, ensure_ascii=False), quote=False),
            fragment=body,
        ))

    @app.get("/")
    @app.get("/p/{key}")
    @app.get("/{key}")
    async def view(request: Request, key: str = "home"):
        custom = request.url.path.startswith("/p/")
        if not custom and key not in ("home", "settings", *(m for m in modules if m != "server")):
            raise HTTPException(404)
        user = await operator(request, optional=True)
        if not user and (custom or key not in ("home", "projects")):
            return RedirectResponse("/login?next=" + quote(request.url.path), status_code=303)
        return await run_in_threadpool(render, key, user, custom)

    return app


def validate_settings(*, home: Path, root: Path, config: dict, accounts: dict):
    """Single-owner host. Reject ambiguous account sets rather than granting extra access."""
    check_workbench_storage(root)
    if not isinstance(accounts, dict) or len(accounts) != 1:
        raise ValueError("Configure exactly one workbench owner in ChatEnv")
    account = next(iter(accounts.values()))
    username, verifier = account["username"], account["password_hash"].encode()
    if not username or len(verifier) != 60 or not verifier.startswith((b"$2b$", b"$2a$", b"$2y$")):
        raise ValueError("Expected a named user with a bcrypt verifier")
    modules = config.get("modules")
    if not isinstance(modules, list) or len(set(modules)) != len(modules) or not set(modules) <= set(MODULES):
        raise ValueError("Invalid module list")
    pages = config.get("refresh_pages", [])
    if not isinstance(pages, list) or any(p not in ("servers", "projects", "sites", "account-limits") for p in pages):
        raise ValueError("Invalid refresh page list")
    origins = config.get("origins")
    if not isinstance(origins, list) or not origins or len(set(origins)) != len(origins):
        raise ValueError("Missing or duplicate origins")

    for origin in origins:
        parsed = urlsplit(origin)
        if (not parsed.hostname or parsed.scheme not in ("http", "https")
                or parsed.username is not None or parsed.password is not None
                or parsed.scheme != "https" and parsed.hostname not in ("127.0.0.1", "localhost", "::1")
                or origin != f"{parsed.scheme}://{parsed.netloc.lower()}"):
            raise ValueError("Expected HTTPS origin without path")
    if "server" in modules:
        from chatserve.integration import operator_for
        if operator_for(home) != username or root.resolve() != (home / "glance").resolve():
            raise ValueError("Server requires the same ChatEnv operator and main runtime")
    return username, verifier


def create_app(*, home: Path, root: Path, config: dict, accounts: dict):
    username, verifier = validate_settings(home=home, root=root, config=config, accounts=accounts)

    def authenticate(user, password):
        value = password.encode()
        if len(value) <= 72 and bcrypt.checkpw(value, verifier) and user == username:
            return Principal(username, username, Role.ADMIN)
        return None

    layouts = LayoutStore(root)
    sessions = SQLiteSessionStore(home / "tokens/ChatGlance/workbench.sqlite3", max_sessions=256)
    routes = []
    for origin in config["origins"]:
        parsed = urlsplit(origin)
        # Password or account changes invalidate previous sessions on restart.
        instance = hashlib.sha256(origin.encode() + b"\0" + username.encode() + verifier).hexdigest()[:32]
        auth = FastAPIAuth(
            CallbackBackend(authenticate), SessionManager(sessions, instance="glance-" + instance, ttl=43200),
            origin=origin, ui=LoginUI(title="Glance", subtitle="登录你的个人工作台"),
            cookie=CookieSettings(name="glance_session", max_age=43200, secure=parsed.scheme == "https"),
        )
        routes.append(Host(auth.host, _site(home, root, config, auth, username, layouts)))
    return GZipMiddleware(Router(routes=routes, redirect_slashes=False), minimum_size=2000, compresslevel=4)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-home", type=Path, required=True)
    args = parser.parse_args()
    serve(args.runtime_home.expanduser())


def serve(root: Path):
    import uvicorn
    config = workbench_config(root)
    if not config:
        raise ValueError("Enable config/workbench.json first")
    home = _home(root)
    env = bridge_environment(home=home, environ={})
    app = create_app(home=home, root=root, config=config, accounts=json.loads(env["CHATGLANCE_LOGIN_ACCOUNTS"]))
    uvicorn.run(app, host=validated_private_host(config["host"]), port=int(env["CHATGLANCE_WEB_PORT"]),
                proxy_headers=False, access_log=False, server_header=False)


if __name__ == "__main__":
    main()
