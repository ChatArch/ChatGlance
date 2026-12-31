"""Package-owned collection and transactional dashboard publication."""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
import csv
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any, Sequence

import yaml
from chatenv import get_paths
from .glance_config import replace_projects_page
from .page_modules import MODULES, render_page
from .project_identity import repository_key
from .runtime import restart_user_service, validate_glance_config
from .workbench_mode import check_workbench_storage, validate_workbench_artifacts, workbench_config, workbench_enabled

PAGE_SPECS = {key: (module.name, module.snapshot, module.page_file) for key, module in MODULES.items()}
PAGE_KEYS = tuple(PAGE_SPECS)


class RefreshError(RuntimeError):
    """Safe operational failure; live snapshots remain available."""


@dataclass
class PageUpdate:
    key: str
    data: dict[str, Any]
    page: dict[str, Any]
    extra_files: dict[str, str] = field(default_factory=dict)
    state_files: dict[str, str] = field(default_factory=dict)
    partial: bool = False
    snapshot_only: bool = False


@dataclass(frozen=True)
class CollectionOptions:
    """Non-secret collector inputs; credentials stay with ChatEnv/providers."""

    projects_owner: str | None = None
    project_workers: int = 4
    uvx_bin: str = "uvx"
    cli_tree_timeout: int = 90
    server_inventory: Path | None = None
    sites_inventory: Path | None = None
    gatus_db: Path | None = None
    account_timeout: int = 60
    reset_timeout: int = 20
    no_public_reset: bool = False
    reset_base_url: str | None = None


def default_runtime_home() -> Path:
    return Path(get_paths().home_dir) / "glance"


def _json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise RefreshError("snapshot must be a JSON object")
    return value


@contextmanager
def _refresh_lock(root: Path):
    try:
        import fcntl
    except ImportError as exc:
        raise RefreshError("manual refresh requires POSIX file locking") from exc
    logs = root / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    if logs.is_symlink() or not logs.is_dir():
        raise RefreshError("refresh lock directory is unsafe")
    lock_path = logs / "refresh-live-pages.lock"
    flags = os.O_RDWR | os.O_CREAT
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(lock_path, flags, 0o600)
    except OSError as exc:
        raise RefreshError("refresh lock is unavailable or unsafe") from exc
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RefreshError("another refresh is running") from exc
        try:
            yield lock_path
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _glance_config(path: Path) -> tuple[str, dict[str, Any]]:
    if not path.is_file():
        raise RefreshError("runtime config is missing; configure Glance first")
    try:
        text = path.read_text(encoding="utf-8")
        config = yaml.safe_load(text)
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise RefreshError("runtime config is malformed") from exc
    if not isinstance(config, dict) or not isinstance(config.get("pages"), list):
        raise RefreshError("runtime config must contain pages")
    return text, config


def _workbench_pages(config: dict, root: Path, collection: CollectionOptions) -> list[str]:
    if "refresh_pages" in config:
        pages = config["refresh_pages"]
        if not isinstance(pages, list) or any(key not in PAGE_KEYS for key in pages):
            raise RefreshError("invalid workbench refresh_pages")
        return list(dict.fromkeys(pages))
    # A stale account snapshot must not opt a runtime into account collection.
    sources = {
        "projects": root / "data" / MODULES["projects"].snapshot,
        "servers": collection.server_inventory or root / "config/server-inventory.yml",
        "sites": collection.sites_inventory or root / "config/site-services.yml",
    }
    return [key for key, path in sources.items() if path.is_file()]


def _configured_pages(config: dict[str, Any], root: Path, collection: CollectionOptions) -> list[str]:
    identities = {key: {key, spec[0]} for key, spec in PAGE_SPECS.items()}
    inventory = collection.server_inventory or root / "config/server-inventory.yml"
    if inventory.exists():
        from .servers import load_server_inventory_config, page_options_from_inventory_config
        options = page_options_from_inventory_config(load_server_inventory_config(inventory))
        identities["servers"].update([options["page_name"], options["page_slug"]])
    selected = []
    for page in config.get("pages", []):
        for key, names in identities.items():
            if page.get("name") in names or page.get("slug") in names:
                if key not in selected:
                    selected.append(key)
    return selected


def _replace_page(config: dict[str, Any], page: dict[str, Any], *, inventory: dict[str, Any] | None = None, account_data: dict[str, Any] | None = None) -> None:
    if page.get("slug") == "account-limits" and account_data is not None:
        from .account_limits import update_home_reset_calendar
        updated = update_home_reset_calendar(config, account_data)
        config["pages"] = updated["pages"]
        if "document" in updated:
            config["document"] = updated["document"]
    if page.get("name") == "项目":
        from .optional_login import optional_login_enabled
        if optional_login_enabled(config):
            if inventory is None:
                raise RefreshError("optional-login project refresh requires full inventory")
            config["pages"] = replace_projects_page(config, inventory)["pages"]
            return
    matches = [i for i, old in enumerate(config["pages"]) if old.get("name") == page.get("name") or (page.get("slug") and old.get("slug") == page["slug"])]
    if len(matches) > 1:
        raise RefreshError("duplicate page identity in runtime config")
    if matches:
        config["pages"][matches[0]] = page
    else:
        config["pages"].append(page)


def _preserve_same_version_trees(data: dict, previous: dict) -> None:
    """Reuse immutable released-version CLI evidence, never another version."""
    from .project_inventory import baseline_repositories
    old = baseline_repositories(previous)
    for item in data.get("repositories", []):
        prior = old.get(repository_key(item), {})
        version = (item.get("version") or {}).get("value")
        cli = item.get("cli") or {}
        prior_cli = prior.get("cli") or {}
        if (version and version == (prior.get("version") or {}).get("value")
                and item.get("package") == prior.get("package")
                and cli.get("commands") == prior_cli.get("commands")
                and isinstance(prior_cli.get("actual_tree"), dict)):
            cli["actual_tree"] = deepcopy(prior_cli["actual_tree"])
            cli["actual_tree"]["cached_from"] = previous.get("generated_at")
    trees = [(item.get("cli") or {}).get("actual_tree") or {} for item in data.get("repositories", [])]
    data.setdefault("counts", {})["with_actual_cli_tree"] = sum(tree.get("status") == "ok" for tree in trees)
    data["counts"]["with_actual_cli_business_commands"] = sum(int(tree.get("business_command_count") or 0) > 0 for tree in trees)


def _cli_report(data: dict) -> str:
    output = io.StringIO()
    fields = ["name", "full_name", "category_label", "category", "version", "version_source", "entrypoint_count", "entrypoints", "actual_tree_status", "actual_business_command_count", "actual_business_commands", "description"]
    writer = csv.DictWriter(output, fieldnames=fields, delimiter="\t")
    writer.writeheader()
    for item in sorted(data.get("repositories", []), key=lambda value: str(value.get("name", "")).lower()):
        cli, version = item.get("cli") or {}, item.get("version") or {}
        tree = cli.get("actual_tree") or {}
        commands = cli.get("commands") or []
        writer.writerow({"name": item.get("name", ""), "full_name": item.get("full_name", ""), "category_label": item.get("category_label", ""), "category": item.get("category", ""), "version": version.get("value", ""), "version_source": version.get("source", ""), "entrypoint_count": len(commands), "entrypoints": ",".join(commands), "actual_tree_status": tree.get("status", ""), "actual_business_command_count": tree.get("business_command_count", ""), "actual_business_commands": ",".join(tree.get("business_commands") or []), "description": " ".join(str(item.get("description", "")).split())})
    return output.getvalue()


def _collect_page(key: str, root: Path, stage: Path, *, profiles: Sequence[str] | None, actual_cli_tree: bool, allow_offline_regression: bool, scheduled: bool = False, collection: CollectionOptions | None = None, run_id: str | None = None, instance=None) -> PageUpdate:
    collection = collection or CollectionOptions()
    previous_path = root / "data" / PAGE_SPECS[key][1]
    previous = _json(previous_path)
    if key == "account-limits":
        from .codex_collector import collect_account_limits, parse_profiles
        from .config import collection_settings
        from .account_limits import build_account_limits_page
        from .subscriptions import parse_subscriptions, selected_profiles
        from .instances import instance_home
        from . import gemini, google_ai, kling, xmrth
        from .resource_subscriptions import (
            CREDIT_TYPES, SOURCE_TYPE, QINIU_TYPE, load_resource_config, collect_resources,
            fetch_aliyun_shared_traffic, fetch_qiniu_traffic,
        )
        # This file belongs to one runtime. Named instances never inherit the
        # main runtime's cloud source or any default ChatGlance profile flag.
        resource_sources = [] if instance else load_resource_config(root / "config/resource-subscriptions.yml")
        workbench = instance is None and workbench_enabled(root)
        if any(s["enabled"] and s["type"] == xmrth.TYPE for s in resource_sources) and not workbench:
            raise RefreshError("ChatClash subscription requires the signed-in workbench")
        if any(s["enabled"] and s["type"] in (gemini.TYPE, gemini.ULTRA_TYPE) for s in resource_sources) and not workbench:
            raise RefreshError("Gemini requires the signed-in workbench")
        if any(s["enabled"] and s["type"] == google_ai.TYPE for s in resource_sources) and not workbench:
            raise RefreshError("Google AI requires the signed-in workbench")
        if any(s["enabled"] and s["type"] == kling.TYPE for s in resource_sources) and not workbench:
            raise RefreshError("Kling requires the signed-in workbench")
        bound_home = instance_home(root) if instance else None
        settings = collection_settings(home=bound_home, env_profile=instance.env_profile if instance else None)
        selected = selected_profiles(settings, explicit=instance.accounts if instance else profiles,
                                     fallback=[] if instance else [item["profile"] for item in previous.get("codex", []) if item.get("profile")])
        if not selected and parse_subscriptions(settings.get("subscriptions")) is None and not any(s["enabled"] for s in resource_sources):
            raise RefreshError("no configured account profiles")
        if selected or not any(s["enabled"] for s in resource_sources):
            data = collect_account_limits(
                profiles=selected, output_path=stage / "account-limits.json",
                history_path=previous_path if previous_path.exists() else None,
                timeout=collection.account_timeout, reset_timeout=collection.reset_timeout,
                no_public_reset=workbench or collection.no_public_reset, reset_base_url=collection.reset_base_url,
                execute_resets=False,
                require_subscriptions=instance is not None,
                **({"home": bound_home} if instance else {}),
                **({"env_profile": instance.env_profile} if instance else {}),
            )
        else:
            data = {"generated_at": datetime.now(timezone.utc).isoformat(), "accounts": [], "codex": [],
                    "codex_reset": {"status": "skipped", "events": []}}
        if instance:
            from .instances import scope_account_data
            data = scope_account_data(data, instance.accounts)
        else:
            legacy = [row for row in data.get("resources", previous.get("resources", []))
                      if isinstance(row, dict) and row.get("kind") == "codex"]
            def fetch_resource(source):
                return fetch_qiniu_traffic(source) if source["type"] == QINIU_TYPE else fetch_aliyun_shared_traffic(source)
            cloud = collect_resources(resource_sources, previous.get("resources", []),
                                      fetch_resource,
                                      now=datetime.now(timezone.utc).isoformat(), private_dir=root / "private")
            data["resources"] = legacy + cloud
        partial = bool(data.get("refresh_status", {}).get("failed_count")) or data.get("codex_reset", {}).get("status") not in {"ok", "skipped"}
        monitored = (SOURCE_TYPE, QINIU_TYPE, xmrth.TYPE, gemini.TYPE, gemini.ULTRA_TYPE, google_ai.TYPE, kling.TYPE, *CREDIT_TYPES)
        partial = partial or any(row.get("status") not in {"ok", "empty"}
                                 for row in data.get("resources", []) if row.get("type") in monitored)
        return PageUpdate(key, data, render_page(key, data, allow_controls=instance is None), partial=partial)
    if key == "sites":
        from .sites import load_sites_inventory, apply_gatus_status, build_sites_page
        inventory_path = collection.sites_inventory or root / "config/site-services.yml"
        from .instances import instance_home
        data = (load_sites_inventory(inventory_path, env_profile=instance.env_profile, home=instance_home(root))
                if instance else load_sites_inventory(inventory_path))
        database = collection.gatus_db if instance else collection.gatus_db or root.parent / "uptime-gatus/data/gatus.db"
        monitor = (workbench_config(root) or {}).get("uptime_origin") if not instance else None
        if monitor and collection.gatus_db is None:
            from .sites import apply_remote_status
            data = apply_remote_status(data, monitor)
        elif database is not None and database.exists():
            data = apply_gatus_status(data, database)
        return PageUpdate(key, data, render_page(key, data, allow_controls=instance is None))
    if key == "servers":
        from .servers import (
            load_server_inventory_config, aliases_from_inventory_config, collection_options_from_inventory_config,
            host_connection_overrides_from_inventory_config, collect_server_status, apply_server_inventory_config,
            page_options_from_inventory_config, build_servers_page, server_status_regressions, publish_server_page,
        )
        from .server_cache import LAST_GOOD_RELATIVE, dump_last_good, prepare_server_refresh
        inventory = load_server_inventory_config(collection.server_inventory or root / "config/server-inventory.yml")
        display = page_options_from_inventory_config(inventory)
        snapshot_only = instance is None and not publish_server_page(inventory)
        aliases = aliases_from_inventory_config(inventory)
        if not aliases:
            raise RefreshError("no configured servers")
        options = collection_options_from_inventory_config(inventory)
        data = collect_server_status(aliases, timeout=options["timeout"], workers=options["workers"], host_overrides=host_connection_overrides_from_inventory_config(inventory))
        data = apply_server_inventory_config(data, inventory)
        if previous and server_status_regressions(previous, data) and not allow_offline_regression:
            raise RefreshError("server offline regression; previous snapshot retained")
        cache_plan = prepare_server_refresh(root, data, inventory, run_id=run_id)
        data = cache_plan.snapshot
        from .page_control import overlay_notes
        partial = bool(data.get("count")) and int(data.get("online", 0)) < int(data.get("count", 0))
        if snapshot_only:
            # Keep only the identity needed to withdraw an existing page.
            page = {"name": display["page_name"], "slug": display["page_slug"]}
        else:
            page = build_servers_page(overlay_notes(root, data), allow_controls=instance is None, **display)
        return PageUpdate(
            key, data, page,
            state_files={str(LAST_GOOD_RELATIVE): dump_last_good(cache_plan.last_good)},
            partial=partial, snapshot_only=snapshot_only,
        )
    from .project_inventory import RefreshOptions, refresh_project_inventory
    from .projects import build_projects_page
    from .portable import portable_settings
    if instance:
        from .instances import _profile, instance_home
        profile_values = _profile(instance, home=instance_home(root))
        owner = collection.projects_owner or profile_values.get("CHATGLANCE_PROJECTS_OWNER") or (previous.get("source") or {}).get("owner")
        if not owner:
            raise RefreshError("instance projects require an explicit owner")
        github_token = str(profile_values.get("CHATGLANCE_GITHUB_TOKEN") or "").strip() or None
    else:
        owner = collection.projects_owner or portable_settings()["owner"] or (previous.get("source") or {}).get("owner") or "ChatArch"
    overrides = root / "config/project-category-overrides.json"
    baseline = overrides if overrides.exists() else previous_path if previous_path.exists() else None
    data = refresh_project_inventory(output_path=stage / "projects.json", baseline_data=baseline,
                                     options=RefreshOptions(owner=owner, workers=collection.project_workers,
                                                            collect_actual_cli_trees=actual_cli_tree,
                                                            uvx_bin=collection.uvx_bin,
                                                            cli_tree_timeout=collection.cli_tree_timeout,
                                                            strict_token=instance is not None,
                                                            github_token=github_token if instance else None))
    if not actual_cli_tree:
        _preserve_same_version_trees(data, previous)
    return PageUpdate(key, data, build_projects_page(data, allow_controls=instance is None), {"project-cli-tree-report.tsv": _cli_report(data)})


def _restart(service: str, runtime_home: Path) -> None:
    restart_user_service(service, runtime_home)


def _publish(root: Path, stage: Path, payloads: dict[Path, str], *, instance: bool = False,
             workbench: bool = False) -> str | None:
    if workbench:
        check_workbench_storage(root)
        if any(path.is_symlink() or path.parent not in (root / "data", root / "private")
               for path in payloads):
            raise RefreshError("unsafe workbench publication path")
    changed = {}
    for path, text in payloads.items():
        private_state = workbench or path == root / "private" or root / "private" in path.parents
        unsafe_private_mode = path.exists() and private_state and path.stat().st_mode & 0o777 != 0o600
        if not path.exists() or path.read_text(encoding="utf-8") != text or unsafe_private_mode:
            changed[path] = text
    if not changed:
        return None
    if instance:
        from .instances import load_instance
        load_instance(root)  # Recheck backup ancestry immediately before creation.
    backup = root / "config/backups" / ("refresh-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    backup.mkdir(parents=True, mode=0o700)
    saved, prepared, replaced = {}, {}, []
    for index, (path, text) in enumerate(changed.items()):
        if path.exists():
            saved[path] = backup / str(index)
            shutil.copy2(path, saved[path])
            if workbench or path == root / "config/glance.yml":
                saved[path].chmod(0o600)
        temporary = stage / f"publish-{index}"
        temporary.write_text(text, encoding="utf-8")
        private_state = workbench or path == root / "private" or root / "private" in path.parents
        temporary.chmod(0o600 if path == root / "config/glance.yml" or private_state else path.stat().st_mode & 0o777 if path.exists() else 0o600)
        prepared[path] = temporary
    (backup / "manifest.json").write_text(json.dumps({str(path.relative_to(root)): saved[path].name if path in saved else None for path in changed}, indent=2), encoding="utf-8")
    try:
        for path, temporary in prepared.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            os.replace(temporary, path)
            replaced.append(path)
    except OSError as exc:
        for path in reversed(replaced):
            if path in saved:
                restore = stage / "restore"
                shutil.copy2(saved[path], restore)
                os.replace(restore, path)
            else:
                path.unlink(missing_ok=True)
        raise RefreshError("publication failed; restored previous artifacts") from exc
    return str(backup)


def refresh_runtime(runtime_home: str | Path | None = None, pages: Sequence[str] = (), *, glance_bin: str | Path | None = None, restart: bool = True, service_name: str = "chatarch-glance.service", profiles: Sequence[str] | None = None, actual_cli_tree: bool | None = None, allow_offline_regression: bool | None = None, scheduled: bool = False, collection: CollectionOptions | None = None, source: str | None = None, run_id: str | None = None) -> dict[str, Any]:
    """Collect configured pages without redeeming reset credits, including scheduled runs.

    Failed pages retain their previous snapshots; successful and cached partial
    pages are validated and published together. Partial results return ok=False.
    """
    selected = list(dict.fromkeys(pages))
    if any(key not in PAGE_SPECS for key in selected):
        raise RefreshError("unknown refresh page")
    if type(scheduled) is not bool:
        raise RefreshError("scheduled must be boolean")
    source = source or ("scheduled" if scheduled else "manual")
    if source not in {"native", "manual", "scheduled", "browser"}:
        raise RefreshError("unknown refresh source")
    if scheduled and source != "scheduled":
        raise RefreshError("scheduled refresh requires a scheduled source")
    collection = collection or CollectionOptions()
    actual_cli_tree = scheduled if actual_cli_tree is None else actual_cli_tree
    # Identity-fenced last-good rows make an offline observation safe to publish:
    # the current status stays offline while only proven historical hardware is
    # retained.  The explicit negative option remains available for operators
    # who still want the legacy regression gate.
    allow_offline_regression = True if allow_offline_regression is None else allow_offline_regression
    requested_root = Path(runtime_home).expanduser().absolute() if runtime_home is not None else default_runtime_home()
    from .instances import load_instance, verify_config_pages, instance_environment, instance_binary
    instance = load_instance(requested_root, required=False)
    root = requested_root.resolve()
    config_path = root / "config/glance.yml"
    if instance:
        expected_binary = instance_binary(root, instance)
        if glance_bin is not None and Path(glance_bin).expanduser().absolute() != expected_binary:
            raise RefreshError("instance validator must be its owned Go binary")
        if selected and not set(selected) <= set(instance.pages):
            raise RefreshError("requested pages exceed instance allowlist")
        if profiles is not None and tuple(profiles) != instance.accounts:
            raise RefreshError("requested accounts do not match instance allowlist")
        if service_name not in ("chatarch-glance.service", instance.web_label):
            raise RefreshError("restart target is not owned by this instance")
        if collection.reset_base_url is not None:
            raise RefreshError("instance account backend cannot be overridden")
        for candidate in (collection.server_inventory, collection.sites_inventory, collection.gatus_db):
            if candidate is not None:
                candidate = Path(candidate).expanduser()
                if (not candidate.is_absolute() or ".." in candidate.parts or root not in candidate.parents
                        or any(part.is_symlink() for part in (candidate, *candidate.parents))):
                    raise RefreshError("instance inventory path must stay inside its runtime")
        service_name = instance.web_label
        if not selected:
            selected = list(instance.pages)
        verify_config_pages(root, instance)
        instance_environment(root, auth=True)

    from .refresh_history import RefreshHistory, RefreshHistoryError

    history = RefreshHistory(root)
    try:
        journal_id = history.start(source, selected, run_id=run_id)
    except RefreshHistoryError as exc:
        raise RefreshError("refresh history is unavailable") from exc

    validator = (expected_binary if instance else Path(glance_bin).expanduser() if glance_bin is not None
                 else root / "bin/glance")
    rows: list[dict[str, Any]] = []
    result = {
        "ok": False,
        "runtime_home": str(root),
        "run_id": journal_id,
        "source": source,
        "pages": rows,
        "changed": False,
        "published": False,
        "restarted": False,
        "reset_execution": False,
        "backup_dir": None,
    }
    journal_finished = False
    phase = "configuration"
    validation_status = "skipped"
    publication_status = "skipped"
    restart_status = "disabled" if not restart else "skipped"

    def finish_journal(status: str, *, error_type: str | None = None) -> None:
        nonlocal journal_finished
        history.finish(
            journal_id,
            status=status,
            pages=rows,
            error_type=error_type,
            validation=validation_status,
            publication=publication_status,
            restart=restart_status,
            changed=bool(result["changed"]),
            published=bool(result["published"]),
            restarted=bool(result["restarted"]),
            backup_id=Path(result["backup_dir"]).name if result["backup_dir"] else None,
        )
        journal_finished = True

    try:
        workbench = workbench_config(root) if instance is None else None
        if workbench is not None:
            check_workbench_storage(root)
            restart = False
            restart_status = "disabled"
            if not selected:
                selected = _workbench_pages(workbench, root, collection)
        else:
            _, initial = _glance_config(config_path)
            if instance:
                verify_config_pages(root, instance)
            if not selected:
                try:
                    selected = _configured_pages(initial, root, collection)
                except Exception as exc:
                    raise RefreshError("configured page discovery failed") from exc
        if not selected:
            raise RefreshError("no configured generated pages to refresh")
        history.checkpoint(journal_id, requested_pages=selected)
        from .config import history_settings
        from .instances import instance_home
        history_settings(home=instance_home(root) if instance else None,
                         env_profile=instance.env_profile if instance else None)
        if workbench is None and not validator.is_file():
            raise RefreshError("Glance validator is missing; pass --glance-bin")
        phase = "lock"
        with _refresh_lock(root) as lock_path:
            history.acquired(journal_id, lock_path)
            if instance is None and workbench_config(root) != workbench:
                phase = "config_changed"
                raise RefreshError("runtime config changed before collection; retry refresh")
            phase = "collection"
            staging = root / "staging"
            staging.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="refresh-", dir=staging) as temporary:
                stage = Path(temporary)
                updates = []
                for key in selected:
                    try:
                        update = _collect_page(
                            key,
                            root,
                            stage,
                            profiles=profiles,
                            actual_cli_tree=actual_cli_tree,
                            allow_offline_regression=allow_offline_regression,
                            scheduled=scheduled,
                            collection=collection,
                            run_id=journal_id,
                            instance=instance,
                        )
                        counts = update.data.get("counts", {})
                        details = {}
                        if key == "servers":
                            counts = {"servers": update.data.get("count", 0), "online": update.data.get("online", 0)}
                        elif key == "account-limits":
                            status = update.data.get("refresh_status", {})
                            counts = {"profiles": len(update.data.get("codex", [])), "ok": status.get("ok_count", 0), "failed": status.get("failed_count", 0)}
                            details = {"failed_profiles": status.get("failed_profiles", [])}
                            if workbench is None:
                                calendar = update.data.get("codex_reset", {})
                                details.update(calendar_status=calendar.get("status"),
                                               calendar_cached=bool(calendar.get("using_last_known_values")))
                        rows.append({"page": key, "status": "partial" if update.partial else "ok", "generated_at": update.data.get("generated_at"), "counts": counts, **details})
                        updates.append(update)
                    except Exception as exc:
                        # Raw upstream exceptions can contain tokens, headers or URLs.
                        rows.append({"page": key, "status": "error", "error_type": type(exc).__name__, "message": "collection failed; live artifacts unchanged"})
                result["ok"] = all(row["status"] == "ok" for row in rows)
                history.checkpoint(journal_id, pages=rows, collection="completed")
                if not updates:
                    finish_journal("failed", error_type="collection_error")
                    return result

                # Rebase onto the latest config so unrelated edits made during
                # collection are retained, then reject a validation race.
                before, config = _glance_config(config_path) if workbench is None else (None, None)
                if instance:
                    verify_config_pages(root, instance)
                payloads = {}
                snapshot_only = True
                for update in updates:
                    _, data_name, page_name = PAGE_SPECS[update.key]
                    payloads[root / "data" / data_name] = json.dumps(
                        update.data, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=workbench is None,
                    ) + "\n"
                    if update.snapshot_only and config is not None:
                        previous_count = len(config["pages"])
                        config["pages"] = [
                            old for old in config["pages"]
                            if old.get("slug") != update.page["slug"]
                            and (old.get("slug") or old.get("name") != update.page["name"])
                        ]
                        if len(config["pages"]) != previous_count:
                            snapshot_only = False
                    elif not update.snapshot_only:
                        snapshot_only = False
                        if config is not None:
                            _replace_page(config, update.page,
                                          inventory=update.data if update.key == "projects" else None,
                                          account_data=update.data if update.key == "account-limits" else None)
                        payloads[root / "data" / page_name] = yaml.safe_dump(update.page, allow_unicode=True, sort_keys=False)
                    for name, text in update.extra_files.items():
                        payloads[root / "data" / name] = text
                    for relative, text in update.state_files.items():
                        relative_path = Path(relative)
                        if relative_path.is_absolute() or ".." in relative_path.parts:
                            raise RefreshError("state payload path escaped runtime home")
                        payloads[root / relative_path] = text
                phase = "validation"
                validation_status = "failed"
                history.checkpoint(journal_id, pages=rows, collection="completed", validation="running")
                try:
                    if config is None:
                        for update in updates:
                            validate_workbench_artifacts(
                                update.key, update.data, None if update.snapshot_only else update.page,
                            )
                    else:
                        payloads[config_path] = before if snapshot_only else yaml.safe_dump(config, allow_unicode=True, sort_keys=False)
                        candidate = stage / "glance.yml"
                        candidate.write_text(payloads[config_path], encoding="utf-8")
                        candidate.chmod(0o600)
                        validate_glance_config(validator, candidate)
                except Exception as exc:
                    raise RefreshError("candidate validation failed; live artifacts unchanged") from exc
                validation_status = "passed"
                history.checkpoint(journal_id, pages=rows, collection="completed", validation="passed")
                if ((instance is None and workbench_enabled(root) != (workbench is not None))
                        or (before is not None and config_path.read_text(encoding="utf-8") != before)):
                    phase = "config_changed"
                    raise RefreshError("runtime config changed during validation; retry refresh")
                phase = "publication"
                publication_status = "failed"
                history.checkpoint(
                    journal_id, pages=rows, collection="completed", validation="passed",
                    publication="running", changed=None, published=None,
                )
                options = {"instance": True} if instance is not None else {}
                if workbench is not None:
                    options["workbench"] = True
                result["backup_dir"] = _publish(root, stage, payloads, **options)
                result["changed"] = result["backup_dir"] is not None
                result["published"] = result["changed"]
                publication_status = "published" if result["changed"] else "unchanged"
                history.checkpoint(
                    journal_id, pages=rows, collection="completed", validation="passed",
                    publication=publication_status, changed=bool(result["changed"]),
                    published=bool(result["published"]),
                    backup_id=Path(result["backup_dir"]).name if result["backup_dir"] else None,
                )
                if result["changed"] and restart and not snapshot_only:
                    phase = "restart"
                    restart_status = "failed"
                    history.checkpoint(
                        journal_id, pages=rows, collection="completed", validation="passed",
                        publication=publication_status, restart="running", changed=True,
                        published=True, restarted=None,
                        backup_id=Path(result["backup_dir"]).name,
                    )
                    try:
                        _restart(service_name, root)
                    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
                        raise RefreshError("artifacts published, but service restart failed") from exc
                    result["restarted"] = True
                    restart_status = "completed"
                    history.checkpoint(
                        journal_id, pages=rows, collection="completed", validation="passed",
                        publication=publication_status, restart="completed", changed=True,
                        published=True, restarted=True,
                        backup_id=Path(result["backup_dir"]).name,
                    )
                terminal = "success" if result["ok"] else "partial"
                finish_journal(terminal)
                return result
    except Exception as exc:
        if not journal_finished:
            if phase == "lock" and isinstance(exc, RefreshError) and "another refresh is running" in str(exc):
                status, error_type = "busy", "busy"
                validation_status = "not_started"
                publication_status = "not_started"
                restart_status = "not_started"
            elif phase == "validation":
                status, error_type = "failed", "validation_error"
            elif phase == "config_changed":
                status, error_type = "failed", "config_changed"
            elif phase == "publication":
                status, error_type = "failed", "publication_error"
            elif phase == "restart":
                status, error_type = "failed", "restart_error"
            elif phase == "configuration":
                status, error_type = "failed", "configuration_error"
                validation_status = "not_started"
                publication_status = "not_started"
                restart_status = "not_started"
            else:
                status, error_type = "failed", "collection_error"
            finish_journal(status, error_type=error_type)
        raise
