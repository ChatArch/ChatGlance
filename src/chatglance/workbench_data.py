"""Small, audience-specific dashboard projections. No collectors on request paths."""
from __future__ import annotations

import json
from pathlib import Path

from .projects import load_inventory, project_public_inventory, sorted_repos
from .urls import safe_external_url


def bookmarks(config: dict, private: bool):
    groups = config.get("bookmarks" if private else "public_bookmarks", [])
    return [{"title": item["title"], "url": item["url"]} for item in groups
            if item.get("title") and (item.get("url") == "/projects" or safe_external_url(item.get("url")))]


def summary(root: Path, modules, private: bool):
    result = {}
    for key in modules:
        if not private and key != "projects":
            continue
        try:
            result[key] = _project(root / "data", key, private)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
            result[key] = None
    return result


def _project(directory: Path, key: str, private: bool):
    if key == "projects":
        data = load_inventory(directory / "chatarch-projects.json")
        if not private:
            data = project_public_inventory(data)
        rows = sorted_repos(data, "recent")
        return dict(total=len(rows), stamp=data.get("generated_at"),
                    prs=sum(int(r.get("open_prs") or 0) for r in rows),
                    rows=[dict(name=r.get("full_name") or r["name"], url=safe_external_url(r.get("html_url")),
                               date=r.get("pushed_at") or r.get("updated_at")) for r in rows[:5]])
    if not private:
        raise PermissionError
    if key == "server":
        from chatserve.snapshot import load_servers
        data = load_servers(directory / "server-status.json")
        rows = data["servers"]
        online = [r for r in rows if r["status"] == "online"]
        return dict(stamp=data["generated_at"], total=len(rows), online=len(online),
                    rows=[dict(name=r["display_name"], online=r["status"] == "online",
                               cpu=r["cpu"].get("usage_percent"), ram=r["memory"].get("used_percent"))
                          for r in sorted(rows, key=lambda r: (r["status"] == "online",
                                             -(r["memory"].get("used_percent") or 0)))[:5]])
    if key == "sites":
        data = json.loads((directory / "site-services.json").read_text())
        rows = data["sites"]
        return dict(stamp=data.get("generated_at"), total=len(rows),
                    healthy=sum(r.get("status") == "healthy" for r in rows),
                    rows=[dict(name=r.get("title") or r["name"], url=safe_external_url(r.get("public_url")))
                          for r in rows[:8]])
    if key == "account-limits":
        from . import gemini, google_ai, kling, xmrth
        from .resource_subscriptions import AZURE_TYPE, OPENAI_TYPE, QINIU_TYPE, SOURCE_TYPE
        from .subscription_health import subscription_health
        from .workbench_pages import subscription_snapshot

        labels = {SOURCE_TYPE: "阿里云公网共享流量", QINIU_TYPE: "七牛云流量资源包", AZURE_TYPE: "Azure for Students",
                  OPENAI_TYPE: "ChatGPT Pro API 赠金", xmrth.TYPE: "XMRth",
                  gemini.TYPE: "Gemini API 免费额度", gemini.ULTRA_TYPE: "Gemini Ultra 开发者赠金"}
        data = subscription_snapshot(directory.parent)
        google = [row for row in data["resources"] if row.get("type") == google_ai.TYPE]
        personal = next((row for row in reversed(data["resources"]) if row.get("type") == kling.TYPE), None)
        names = [" · ".join(filter(None, (google_ai.label(row), row.get("plan", "Google AI")))) for row in google]
        if personal:
            names.append("可灵 AI")
        names.extend(labels.get(row.get("type"), row.get("title")) for row in data["resources"]
                     if row.get("type") not in (google_ai.TYPE, kling.TYPE))
        rows = data["codex"] + google
        health = subscription_health(data)
        personal_ok = personal is not None and not any(i["anchor"] == "kling" for i in health["issues"])
        return dict(stamp=data.get("generated_at"), total=len(rows) + int(personal is not None),
                    health=health,
                    ok=sum(r.get("status") == "ok" for r in rows) + int(personal_ok),
                    resources=[name.strip() for name in names if isinstance(name, str) and name.strip()])
    raise ValueError("Unknown module")
