"""Runtime-local opt-in shared by publication and maintenance."""
from __future__ import annotations

import json
from pathlib import Path
import stat


def workbench_config(root: str | Path) -> dict | None:
    """Only an explicit boolean enables this mode. Never guess from a missing Go binary."""
    path = Path(root).expanduser() / "config/workbench.json"
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or path.parent.is_symlink():
        raise ValueError("unsafe workbench configuration path")
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError("invalid workbench configuration") from exc
    if not isinstance(config, dict) or not isinstance(config.get("enabled"), bool):
        raise ValueError("workbench.enabled must be boolean")
    return config if config["enabled"] else None


def workbench_enabled(root: str | Path) -> bool:
    return workbench_config(root) is not None


def check_workbench_storage(root: Path) -> None:
    """Published pages can contain private data. Keep them in their own runtime."""
    from .page_modules import MODULES

    for folder in ("data", "private", "staging", "config/backups"):
        if (root / folder).is_symlink():
            raise ValueError("unsafe workbench storage path")
    for module in MODULES.values():
        if (root / "data" / module.snapshot).is_symlink():
            raise ValueError("unsafe workbench snapshot path")


def validate_workbench_artifacts(key: str, data: dict, page: dict | None) -> None:
    """Validate the snapshot consumed by the web app and optional rendered page."""
    field = {"projects": "repositories", "sites": "sites", "servers": "servers",
             "account-limits": "codex"}[key]
    rows = data.get(field)
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("invalid workbench snapshot")
    if page is None and key == "servers":  # page.publish=false
        return
    if not isinstance(page, dict) or not all(isinstance(page.get(k), str) and page[k].strip()
                                             for k in ("name", "slug")):
        raise ValueError("invalid workbench page identity")
    columns = page.get("columns")
    if not isinstance(columns, list) or not columns or not all(
        isinstance(column, dict) and isinstance(column.get("widgets"), list)
        and column["widgets"] and all(isinstance(widget, dict) and widget.get("type")
                                      for widget in column["widgets"])
        for column in columns
    ):
        raise ValueError("invalid workbench page columns")
