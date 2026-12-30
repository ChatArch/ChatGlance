"""Render workbench fragments from snapshots without a running Glance process."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from . import gemini, google_ai, kling, xmrth
from .page_modules import MODULES
from .project_catalog import load_catalog
from .project_identity import repository_owner
from .projects import _multi_owner_widget, load_inventory, project_public_inventory, repositories
from .resource_subscriptions import (
    CREDIT_TYPES, credit_snapshot, gemini_snapshot, google_snapshot, load_resource_config, ultra_snapshot,
)
from .sites import load_sites_data, render_sites_html
from .urls import safe_external_url


def _snapshot(root: Path, key: str) -> Path:
    path = root / "data" / MODULES[key].snapshot
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("unsafe snapshot path")
    return path


def _accounts(root: Path) -> dict:
    data = json.loads(_snapshot(root, "account-limits").read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("account-limits JSON must be an object")
    return data


def subscription_snapshot(root: Path) -> dict:
    """Read the configured resources for both signed-in views. No remote calls here."""
    from .instances import load_instance

    data = _accounts(root)
    existing = [r for r in data.get("resources", []) if isinstance(r, dict)]
    configured = (xmrth.TYPE, gemini.TYPE, gemini.ULTRA_TYPE, google_ai.TYPE, kling.TYPE, *CREDIT_TYPES)
    data["resources"] = [r for r in existing if r.get("type") not in configured]
    config = root / "config/resource-subscriptions.yml"
    try:
        if (config.is_symlink() or config.parent.is_symlink() or not config.is_file()
                or load_instance(root, required=False) is not None):
            return data
        sources = load_resource_config(config)
    except (OSError, ValueError, TypeError, RecursionError):
        # Do not revive a disabled source from a previous account snapshot.
        return data
    now = datetime.now(timezone.utc)
    for source in sources:
        if not source["enabled"]:
            continue
        previous = next((r for r in existing if r.get("id") == source["id"]), {})
        if source["type"] == xmrth.TYPE:
            row = xmrth.visible(source, previous, now)
            if row:
                data["resources"].append(row)
        elif source["type"] == kling.TYPE:
            data["resources"].append(kling.visible(root / "private", previous, now))
        elif source["type"] == google_ai.TYPE:
            data["resources"].append(google_snapshot(source, root / "private", previous, now))
        elif source["type"] == gemini.ULTRA_TYPE:
            data["resources"].append(ultra_snapshot(root / "private", now=now))
        elif source["type"] == gemini.TYPE:
            data["resources"].append(gemini_snapshot(root / "private", now=now))
        elif source["type"] in CREDIT_TYPES:
            data["resources"].append(credit_snapshot(source, root / "private", now.isoformat(), previous))
    return data


def content(root: Path, key: str, *, authenticated: bool) -> str:
    """Check access before opening snapshots. Guests only see projected projects."""
    if key == "projects":
        data = load_inventory(_snapshot(root, key))
        if not authenticated:
            data = project_public_inventory(data)
        # Use the HTML board even for a single owner. Its filters, counts and
        # popovers must all come from the same audience-specific rows.
        owners = dict.fromkeys(owner for row in repositories(data) if (owner := repository_owner(row)))
        return _multi_owner_widget(
            data, list(owners), "private" if authenticated else "public", allow_controls=authenticated,
            catalog=load_catalog(root, authenticated=authenticated),
        )["source"]

    if key not in {"sites", "account-limits"}:
        raise KeyError(key)
    if not authenticated:
        raise PermissionError("sign-in required")
    if key == "sites":
        data = load_sites_data(_snapshot(root, key))
        for site in data["sites"]:
            if not isinstance(site, dict):
                raise ValueError("site entries must be objects")
            # The original card renderer escapes attribute text but trusts URL schemes.
            site["public_url"] = safe_external_url(site.get("public_url")) or "#"
            for field in ("uptime_url", "cover_url"):
                site[field] = safe_external_url(site.get(field))
        return render_sites_html(data)

    from .subscription_dashboard import render_dashboard

    return render_dashboard(subscription_snapshot(root))
