"""CLI entrypoint for chatglance."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

import click
from chatstyle import add_tree_option

from chatglance import __version__
from chatglance.account_limits import (
    ACCOUNT_LIMITS_PAGE_NAME,
    DEFAULT_PAGE_SLUG as ACCOUNT_LIMITS_DEFAULT_PAGE_SLUG,
    DEFAULT_WIDGET_TITLE as ACCOUNT_LIMITS_DEFAULT_WIDGET_TITLE,
    build_account_limits_page,
    dump_json as dump_account_limits_json,
    dump_yaml as dump_account_limits_yaml,
    load_account_limits_data,
    replace_account_limits_page,
)
from chatglance.glance_config import load_yaml, patch_disks_from_files, remove_home_widget_types, update_projects_page_from_files, write_yaml
from chatglance.projects import PAGE_NAME, build_projects_page, dump_yaml, load_inventory
from chatglance.project_inventory import RefreshOptions, refresh_project_inventory
from chatglance.runtime import discover_meaningful_mountpoints, maintain_config, runtime_path
from chatglance.servers import (
    SERVER_PAGE_NAME,
    aliases_from_inventory_config,
    apply_server_inventory_config,
    build_servers_page,
    collection_options_from_inventory_config,
    collect_server_status,
    default_candidate_aliases,
    dump_json,
    host_connection_overrides_from_inventory_config,
    load_server_inventory_config,
    load_server_status,
    page_options_from_inventory_config,
    replace_servers_page,
    server_status_regressions,
)
from chatglance.sites import (
    DEFAULT_PAGE_SLUG as SITES_DEFAULT_PAGE_SLUG,
    DEFAULT_WIDGET_TITLE as SITES_DEFAULT_WIDGET_TITLE,
    SITES_PAGE_NAME,
    apply_gatus_status,
    build_sites_page,
    dump_json as dump_sites_json,
    dump_yaml as dump_sites_yaml,
    export_site_covers,
    load_sites_data,
    load_sites_inventory,
    replace_sites_page,
)
from chatglance.systemd import install_user_units, render_all_units, show_user_units, systemctl_user, write_units


def _resolve_chatglance_bin(explicit: Path | None) -> Path:
    """Resolve the executable path that systemd should call for maintenance."""

    if explicit is not None:
        return explicit.expanduser()
    found = shutil.which("chatglance")
    if found:
        return Path(found).expanduser()
    argv0 = Path(sys.argv[0]).expanduser()
    if argv0.name == "chatglance" and (argv0.is_absolute() or argv0.exists()):
        return argv0.resolve()
    raise click.ClickException("cannot resolve chatglance executable; pass --chatglance-bin explicitly")


def _raise_systemd_error(exc: subprocess.CalledProcessError) -> NoReturn:
    stderr = (exc.stderr or "").strip()
    stdout = (exc.stdout or "").strip()
    detail = stderr or stdout or f"exit status {exc.returncode}"
    raise click.ClickException(detail) from exc


@click.group(name="chatglance", invoke_without_command=True, no_args_is_help=True)
@click.version_option(__version__, prog_name="chatglance")
@add_tree_option(renderer_options={"root_name": "chatglance"})
def main() -> None:
    """Generate and maintain ChatArch Glance dashboard config."""


@main.group()
def access() -> None:
    """Render detached public dashboard candidates."""


@access.command("render-single-origin-optional-login")
@click.option("--config", "config_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Existing private Glance YAML input.")
@click.option("--inventory", "inventory_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Full project inventory input.")
@click.option("--output", "output_path", type=click.Path(path_type=Path, dir_okay=False), required=True, help="Explicit private candidate YAML destination in an existing safe directory.")
def render_single_origin_optional_login(config_path: Path, inventory_path: Path, output_path: Path) -> None:
    """Write a private single-instance optional-login candidate without publishing it."""

    from .optional_login import build_single_origin_optional_login_config, write_optional_login_candidate

    try:
        config = load_yaml(config_path)
        inventory = load_inventory(inventory_path)
        candidate = build_single_origin_optional_login_config(config, inventory)
        write_optional_login_candidate(output_path, dump_yaml(candidate), protected_paths=(config_path, inventory_path))
    except Exception:
        raise click.ClickException("optional-login candidate rejected; check input, shared content and output paths") from None
    click.echo("wrote private optional-login candidate")


@access.command("render-public")
@click.option("--config", "config_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Full private Glance YAML used only as transformation input.")
@click.option("--inventory", "inventory_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Full project inventory JSON to project.")
@click.option("--config-output", type=click.Path(path_type=Path, dir_okay=False), required=True, help="Explicit public Glance YAML candidate; both outputs must share an existing non-symlink directory.")
@click.option("--inventory-output", type=click.Path(path_type=Path, dir_okay=False), required=True, help="Explicit public inventory JSON candidate in the same safe directory.")
@click.option("--host", help="Optional explicit host for the public Glance server mapping; requires --port.")
@click.option("--port", type=click.IntRange(min=1, max=65535), help="Optional explicit port for the public Glance server mapping; requires --host.")
def render_public_access(
    config_path: Path,
    inventory_path: Path,
    config_output: Path,
    inventory_output: Path,
    host: str | None,
    port: int | None,
) -> None:
    """Write public config and inventory candidates without publishing them."""

    import yaml

    from chatglance.access import (
        CandidateWriteError,
        build_public_glance_config,
        preflight_public_candidate_paths,
        project_public_inventory,
        validate_public_server,
        write_public_candidates,
    )

    if (host is None) != (port is None):
        raise click.ClickException("--host and --port must be supplied together")

    try:
        preflight_public_candidate_paths(
            config_output,
            inventory_output,
            protected_paths=(config_path, inventory_path),
        )
        server = validate_public_server({"host": host, "port": port}) if host is not None and port is not None else None
        config = load_yaml(config_path)
        inventory = load_inventory(inventory_path)
        public_inventory = project_public_inventory(inventory)
        public_config = build_public_glance_config(config, inventory, server=server)
        write_public_candidates(
            config_output,
            dump_yaml(public_config),
            inventory_output,
            json.dumps(public_inventory, ensure_ascii=False, indent=2) + "\n",
            protected_paths=(config_path, inventory_path),
        )
    except CandidateWriteError as exc:
        raise click.ClickException(str(exc)) from None
    except json.JSONDecodeError:
        raise click.ClickException("invalid project inventory JSON") from None
    except yaml.YAMLError:
        raise click.ClickException("invalid Glance YAML") from None
    except ValueError as exc:
        raise click.ClickException(str(exc)) from None
    except (OSError, UnicodeError):
        raise click.ClickException("could not read candidate input") from None

    repo_count = public_inventory["counts"]["visible_repos"]
    click.echo(f"config={config_output} inventory={inventory_output} repos={repo_count} pages={len(public_config['pages'])}")


@main.command("refresh")
@click.argument("pages", nargs=-1, type=click.Choice(["projects", "servers", "sites", "account-limits"]))
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False), envvar="CHATGLANCE_RUNTIME_HOME", help="Runtime home; defaults to the effective ChatArch home/glance.")
@click.option("--glance-bin", type=click.Path(path_type=Path, dir_okay=False), envvar="GLANCE_BIN", help="Glance executable for mandatory candidate validation.")
@click.option("--service-name", default="chatarch-glance.service", envvar="CHATGLANCE_SERVICE_NAME", show_default=True, help="Existing systemd user service restarted at most once.")
@click.option("--no-restart", is_flag=True, help="Publish validated artifacts without restarting the service.")
@click.option("--scheduled", is_flag=True, help="Use scheduled collection defaults, including fresh CLI trees. Never spend reset cards.")
@click.option("--profiles", help="Explicit account profiles; otherwise use ChatEnv or the current snapshot.")
@click.option("--actual-cli-tree/--no-actual-cli-tree", default=None, help="Probe released CLI trees for the first owner; default on for scheduled, off for manual.")
@click.option("--allow-offline-regression/--no-allow-offline-regression", default=None, help="Publish truthful offline server probes with fenced last-good fields; default on for manual and scheduled refresh.")
@click.option("--projects-owner", envvar="CHATGLANCE_PROJECTS_OWNER", help="GitHub owner or comma-separated owners; otherwise use typed ChatEnv, snapshot owner or ChatArch.")
@click.option("--project-workers", type=click.IntRange(min=1), default=4, envvar="CHATGLANCE_PROJECTS_WORKERS", show_default=True, help="Concurrent project metadata workers.")
@click.option("--uvx-bin", default="uvx", envvar="CHATGLANCE_UVX_BIN", show_default=True, help="uvx executable for optional released-package CLI tree probes.")
@click.option("--cli-tree-timeout", type=click.IntRange(min=1), default=90, envvar="CHATGLANCE_CLI_TREE_TIMEOUT", show_default=True, help="Per-entrypoint CLI tree timeout in seconds.")
@click.option("--server-inventory", type=click.Path(path_type=Path, dir_okay=False), envvar="CHATGLANCE_INFRA_CONFIG", help="Reviewed inventory; defaults to runtime config/server-inventory.yml.")
@click.option("--sites-inventory", type=click.Path(path_type=Path, dir_okay=False), envvar="CHATGLANCE_SITES_CONFIG", help="Reviewed inventory; defaults to runtime config/site-services.yml.")
@click.option("--gatus-db", type=click.Path(path_type=Path, dir_okay=False), envvar="CHATGLANCE_GATUS_DB", help="Existing monitor database; defaults to sibling uptime-gatus/data/gatus.db if present.")
@click.option("--account-timeout", type=click.IntRange(min=1), default=60, envvar="CHATGLANCE_ACCOUNT_LIMITS_TIMEOUT", show_default=True, help="Per-account ChatCRS request timeout in seconds.")
@click.option("--reset-timeout", type=click.IntRange(min=1), default=20, show_default=True, help="Public calendar/forecast request timeout in seconds.")
@click.option("--no-public-reset", is_flag=True, help="Skip the public reset calendar and forecast; required forecast policies fail closed.")
@click.option("--reset-base-url", help="Explicit non-secret reset backend override; otherwise ChatEnv setting or the account's backend base.")
@click.option("--run-source", type=click.Choice(["native", "manual", "scheduled"]), hidden=True, help="Internal trusted entrypoint provenance; does not grant scheduled account actions.")
@click.option("--json-output", is_flag=True, help="Emit a structured refresh result; partial failures exit 1.")
def refresh(pages, runtime_home, glance_bin, service_name, no_restart, scheduled, profiles, actual_cli_tree, allow_offline_regression, run_source, json_output, **collection_options) -> None:
    """Refresh configured pages without spending reset cards."""
    from chatglance.codex_collector import parse_profiles
    from chatglance.refresh import CollectionOptions, RefreshError, refresh_runtime
    import yaml
    try:
        result = refresh_runtime(
            runtime_home, pages, glance_bin=glance_bin, restart=not no_restart,
            service_name=service_name, profiles=parse_profiles(profiles) if profiles else None,
            actual_cli_tree=actual_cli_tree, allow_offline_regression=allow_offline_regression,
            scheduled=scheduled, source=run_source, collection=CollectionOptions(**collection_options),
        )
    except RefreshError as exc:
        raise click.ClickException(str(exc)) from exc
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise click.ClickException(f"refresh failed ({type(exc).__name__}); check runtime configuration") from exc
    if json_output:
        click.echo(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for page in result["pages"]:
            click.echo(f"{page['page']}: {page['status']}" + (f" ({page['error_type']}; live artifacts unchanged)" if page.get("error_type") else ""))
        click.echo(f"changed={str(result['changed']).lower()} restarted={str(result['restarted']).lower()} reset_execution={str(result['reset_execution']).lower()}")
    if not result["ok"]:
        raise click.exceptions.Exit(1)


@main.group()
def projects() -> None:
    """Generate Glance project dashboard pages."""


@projects.command("collect")
@click.option("--owner", envvar="CHATGLANCE_PROJECTS_OWNER", help="GitHub owner or comma-separated owners; defaults to typed ChatEnv, then ChatArch.")
@click.option("--repo-list-json", type=click.Path(path_type=Path, dir_okay=False, exists=True), help="Existing ChatGH repo-list JSON to enrich instead of calling ChatGH.")
@click.option("--baseline-data", type=click.Path(path_type=Path, dir_okay=False, exists=True), help="Prior project inventory JSON whose reviewed categories should be preserved.")
@click.option("--output", "output_path", type=click.Path(path_type=Path, dir_okay=False), required=True, help="Inventory JSON path to write.")
@click.option("--uvx-bin", default="uvx", show_default=True, help="uvx executable used to install latest PyPI packages for actual CLI tree collection.")
@click.option("--limit", default=500, show_default=True, type=int, help="Maximum repositories per GitHub owner.")
@click.option("--workers", default=12, show_default=True, type=int, help="Parallel GitHub contents workers for manifest reads.")
@click.option("--timeout", default=12, show_default=True, type=int, help="Per-file GitHub contents timeout in seconds.")
@click.option("--actual-cli-tree/--no-actual-cli-tree", default=False, show_default=True, help="Probe the first owner’s released CLI trees with uvx.")
@click.option("--cli-tree-timeout", default=90, show_default=True, type=int, help="Per-entrypoint uvx/CLI tree timeout in seconds.")
def collect_projects(
    owner: str | None,
    repo_list_json: Path | None,
    baseline_data: Path | None,
    output_path: Path,
    uvx_bin: str,
    limit: int,
    workers: int,
    timeout: int,
    actual_cli_tree: bool,
    cli_tree_timeout: int,
) -> None:
    """Write refreshed project inventory JSON from read-only GitHub metadata."""

    from chatglance.portable import portable_settings
    from .project_identity import project_owners
    try:
        owner = ",".join(project_owners(owner or portable_settings()["owner"] or "ChatArch"))
    except ValueError as exc:
        raise click.BadParameter(str(exc), param_hint="--owner") from None

    inventory = refresh_project_inventory(
        output_path=output_path,
        repo_list_json=repo_list_json,
        baseline_data=baseline_data,
        options=RefreshOptions(
            owner=owner,
            limit=limit,
            workers=workers,
            timeout=timeout,
            uvx_bin=uvx_bin,
            collect_actual_cli_trees=actual_cli_tree,
            cli_tree_timeout=cli_tree_timeout,
        ),
    )
    counts_obj = inventory.get("counts")
    counts = counts_obj if isinstance(counts_obj, dict) else {}
    repo_count = counts.get("visible_repos", 0)
    open_prs = counts.get("total_open_prs", 0)
    open_issues = counts.get("total_open_issues", 0)
    actual_trees = counts.get("with_actual_cli_tree", 0)
    actual_business = counts.get("with_actual_cli_business_commands", 0)
    click.echo(
        " ".join(
            [
                f"wrote {output_path}",
                f"generated_at={inventory.get('generated_at')}",
                f"repos={repo_count}",
                f"open_prs={open_prs}",
                f"open_issues={open_issues}",
                f"actual_cli_trees={actual_trees}",
                f"actual_cli_business={actual_business}",
            ]
        )
    )


@projects.command("render-page")
@click.option("--data", "data_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Inventory JSON generated from repository metadata.")
@click.option("--output", "output_path", type=click.Path(path_type=Path, dir_okay=False), required=True, help="YAML file to write the generated Glance page object to.")
@click.option("--page-name", default=PAGE_NAME, show_default=True, help="Generated Glance page name.")
def render_projects_page(data_path: Path, output_path: Path, page_name: str) -> None:
    """Write the `项目` page YAML from inventory JSON."""

    data = load_inventory(data_path)
    page = build_projects_page(data, page_name=page_name)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(dump_yaml(page), encoding="utf-8")
    click.echo(f"wrote {output_path}")


@projects.command("update-config")
@click.option("--data", "data_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Inventory JSON generated from repository metadata.")
@click.option("--config", "config_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Existing Glance YAML config.")
@click.option("--output", "output_path", type=click.Path(path_type=Path, dir_okay=False), required=True, help="Output path for the updated Glance YAML config.")
@click.option("--page-name", default=PAGE_NAME, show_default=True, help="Generated Glance page name.")
def update_projects_config(data_path: Path, config_path: Path, output_path: Path, page_name: str) -> None:
    """Write a config copy with the generated project page replaced."""

    from .access import CandidateWriteError
    try:
        update_projects_page_from_files(config_path, data_path, output_path, page_name=page_name)
    except CandidateWriteError:
        raise click.ClickException("optional-login project candidate output rejected") from None
    click.echo(f"wrote {output_path}")


@main.group()
def disks() -> None:
    """Patch Glance server-stats disk display."""


@disks.command("root-only")
@click.option("--config", "config_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Existing Glance YAML config.")
@click.option("--output", "output_path", type=click.Path(path_type=Path, dir_okay=False), required=True, help="Output path for the patched Glance YAML config.")
@click.option("--mountpoint", default="/", show_default=True, help="Only mountpoint to display.")
@click.option("--name", "mount_name", default="根分区", show_default=True, help="Display name for the mountpoint.")
def root_only_disk(config_path: Path, output_path: Path, mountpoint: str, mount_name: str) -> None:
    """Write a config copy that hides default snap/loop mountpoints."""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    patch_disks_from_files(config_path, output_path, mountpoint=mountpoint, name=mount_name)
    click.echo(f"wrote {output_path}")


@main.group()
def home() -> None:
    """Patch ChatArch home-page widgets."""


@home.command("remove-widget")
@click.option("--config", "config_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Existing Glance YAML config.")
@click.option("--output", "output_path", type=click.Path(path_type=Path, dir_okay=False), required=True, help="Output path for the patched Glance YAML config.")
@click.option("--type", "widget_types", multiple=True, required=True, help="Glance widget type to remove from the ChatArch home page. Repeat for multiple types.")
@click.option("--home-page-name", default="ChatArch", show_default=True, help="Home page name to patch.")
def remove_home_widget(config_path: Path, output_path: Path, widget_types: tuple[str, ...], home_page_name: str) -> None:
    """Write a config copy with unavailable home-page widgets removed."""

    config = load_yaml(config_path)
    updated = remove_home_widget_types(config, set(widget_types), home_page_name=home_page_name)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    write_yaml(output_path, updated)
    click.echo(f"wrote {output_path} removed={','.join(widget_types)}")


@main.group()
def servers() -> None:
    """Collect and render the `服务器` Glance page."""


@servers.command("candidates")
@click.option("--config", "ssh_config", type=click.Path(path_type=Path, dir_okay=False), help="SSH config to scan. Defaults to ~/.ssh/config.")
@click.option("--inventory-config", type=click.Path(path_type=Path, dir_okay=False, exists=True), help="Infra/server inventory YAML. When set, print configured aliases.")
def server_candidates(ssh_config: Path | None, inventory_config: Path | None) -> None:
    """Print selected server aliases without probing hosts."""

    from chatglance.servers import dedupe_aliases_by_target, ssh_config_aliases

    ssh_aliases = ssh_config_aliases(ssh_config) if ssh_config else None
    if inventory_config:
        config = load_server_inventory_config(inventory_config)
        aliases = aliases_from_inventory_config(config, ssh_aliases=ssh_aliases)
    else:
        aliases = default_candidate_aliases(ssh_aliases)
    aliases = dedupe_aliases_by_target(aliases)
    for alias in aliases:
        click.echo(alias)


@servers.command("collect")
@click.option("--alias", "aliases", multiple=True, help="SSH alias to collect. Repeat for multiple servers.")
@click.option("--inventory-config", type=click.Path(path_type=Path, dir_okay=False, exists=True), help="Infra/server inventory YAML with aliases, exclusions, labels, timeout, and workers.")
@click.option("--default-candidates/--no-default-candidates", default=False, show_default=True, help="Use ChatGlance's default SSH-config candidate filter when --alias is omitted.")
@click.option("--output", "output_path", type=click.Path(path_type=Path, dir_okay=False), required=True, help="Output server-status JSON path.")
@click.option("--timeout", default=None, type=int, help="Per-host SSH probe timeout in seconds. Overrides inventory config.")
@click.option("--workers", default=None, type=int, help="Parallel read-only SSH workers. Overrides inventory config.")
def collect_servers(aliases: tuple[str, ...], inventory_config: Path | None, default_candidates: bool, output_path: Path, timeout: int | None, workers: int | None) -> None:
    """Write a server-status JSON snapshot from read-only SSH probes."""

    selected = list(aliases)
    config: dict | None = None
    if inventory_config:
        config = load_server_inventory_config(inventory_config)
        selected.extend(aliases_from_inventory_config(config))
    if not selected and default_candidates:
        selected = default_candidate_aliases()
    if not selected:
        raise click.ClickException("pass --alias, use --inventory-config, or use --default-candidates")
    options = collection_options_from_inventory_config(config or {})
    host_overrides = host_connection_overrides_from_inventory_config(config or {})
    data = collect_server_status(
        selected,
        timeout=timeout or options["timeout"],
        workers=workers or options["workers"],
        host_overrides=host_overrides,
    )
    if config:
        data = apply_server_inventory_config(data, config)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(dump_json(data), encoding="utf-8")
    click.echo(f"wrote {output_path} count={data.get('count', 0)} online={data.get('online', 0)}")


@servers.command("validate-refresh")
@click.option("--previous", "previous_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Existing server-status JSON snapshot.")
@click.option("--next", "next_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Newly collected server-status JSON snapshot.")
@click.option("--allow-offline-regression", is_flag=True, help="Allow replacing an online host with a non-online status.")
def validate_servers_refresh(previous_path: Path, next_path: Path, allow_offline_regression: bool) -> None:
    """Validate a refresh snapshot without modifying either input."""

    previous = load_server_status(previous_path)
    current = load_server_status(next_path)
    regressions = server_status_regressions(previous, current)
    if regressions and not allow_offline_regression:
        aliases = ",".join(regressions)
        raise click.ClickException(f"server refresh would mark previously online hosts non-online: {aliases}")
    click.echo(f"server-refresh-valid regressions={len(regressions)}")


@servers.command("render-page")
@click.option("--data", "data_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Server-status JSON snapshot.")
@click.option("--output", "output_path", type=click.Path(path_type=Path, dir_okay=False), required=True, help="YAML file to write the generated Glance page object to.")
@click.option("--inventory-config", type=click.Path(path_type=Path, dir_okay=False, exists=True), help="Infra/server inventory YAML. Supplies page name/slug/title when present.")
@click.option("--page-name", default=None, help=f"Generated Glance page name. Defaults to inventory config or {SERVER_PAGE_NAME}.")
@click.option("--page-slug", default=None, help="Generated Glance page slug. Defaults to inventory config or servers.")
@click.option("--widget-title", default=None, help="Generated Glance HTML widget title. Defaults to inventory config or 服务器状态.")
def render_servers_page(data_path: Path, output_path: Path, inventory_config: Path | None, page_name: str | None, page_slug: str | None, widget_title: str | None) -> None:
    """Write the `服务器` page YAML from server-status JSON."""

    config = load_server_inventory_config(inventory_config) if inventory_config else {}
    page_options = page_options_from_inventory_config(config)
    data = load_server_status(data_path)
    page = build_servers_page(
        data,
        page_name=page_name or page_options["page_name"],
        page_slug=page_slug or page_options["page_slug"],
        widget_title=widget_title or page_options["widget_title"],
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(dump_yaml(page), encoding="utf-8")
    click.echo(f"wrote {output_path}")


@servers.command("update-config")
@click.option("--data", "data_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Server-status JSON snapshot.")
@click.option("--config", "config_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Existing Glance YAML config.")
@click.option("--output", "output_path", type=click.Path(path_type=Path, dir_okay=False), required=True, help="Output path for the updated Glance YAML config.")
@click.option("--inventory-config", type=click.Path(path_type=Path, dir_okay=False, exists=True), help="Infra/server inventory YAML. Supplies page name/slug/title when present.")
@click.option("--page-name", default=None, help=f"Generated Glance page name. Defaults to inventory config or {SERVER_PAGE_NAME}.")
@click.option("--page-slug", default=None, help="Generated Glance page slug. Defaults to inventory config or servers.")
@click.option("--widget-title", default=None, help="Generated Glance HTML widget title. Defaults to inventory config or 服务器状态.")
def update_servers_config(data_path: Path, config_path: Path, output_path: Path, inventory_config: Path | None, page_name: str | None, page_slug: str | None, widget_title: str | None) -> None:
    """Write a config copy with the generated server page replaced."""

    inventory = load_server_inventory_config(inventory_config) if inventory_config else {}
    page_options = page_options_from_inventory_config(inventory)
    data = load_server_status(data_path)
    config = load_yaml(config_path)
    updated = replace_servers_page(
        config,
        data,
        page_name=page_name or page_options["page_name"],
        page_slug=page_slug or page_options["page_slug"],
        widget_title=widget_title or page_options["widget_title"],
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    write_yaml(output_path, updated)
    click.echo(f"wrote {output_path}")


@main.group()
def sites() -> None:
    """Collect and render the `网站服务` Glance page."""


@sites.command("collect")
@click.option("--inventory-config", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Reviewed website-service inventory YAML.")
@click.option("--output", "output_path", type=click.Path(path_type=Path, dir_okay=False), required=True, help="Output site-services JSON path.")
@click.option("--gatus-db", type=click.Path(path_type=Path, dir_okay=False), help="Optional Gatus sqlite DB used to attach latest local monitor status.")
def collect_sites(inventory_config: Path, output_path: Path, gatus_db: Path | None) -> None:
    """Write reviewed site cards and optional Uptime status to JSON."""

    data = load_sites_inventory(inventory_config)
    if gatus_db:
        data = apply_gatus_status(data, gatus_db)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(dump_sites_json(data), encoding="utf-8")
    counts = data.get("counts") if isinstance(data.get("counts"), dict) else {}
    click.echo(
        " ".join(
            [
                f"wrote {output_path}",
                f"generated_at={data.get('generated_at')}",
                f"sites={counts.get('sites', 0)}",
                f"healthy={counts.get('healthy', 0)}",
                f"monitored={counts.get('monitored', 0)}",
            ]
        )
    )


@sites.command("render-page")
@click.option("--data", "data_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Site-services JSON generated from reviewed inventory.")
@click.option("--output", "output_path", type=click.Path(path_type=Path, dir_okay=False), required=True, help="YAML file to write the generated Glance page object to.")
@click.option("--page-name", default=SITES_PAGE_NAME, show_default=True, help="Generated Glance page name.")
@click.option("--page-slug", default=SITES_DEFAULT_PAGE_SLUG, show_default=True, help="Generated Glance page slug.")
@click.option("--widget-title", default=SITES_DEFAULT_WIDGET_TITLE, show_default=True, help="Generated Glance HTML widget title.")
def render_sites_page(data_path: Path, output_path: Path, page_name: str, page_slug: str, widget_title: str) -> None:
    """Write the `网站服务` page YAML from site-services JSON."""

    data = load_sites_data(data_path)
    page = build_sites_page(data, page_name=page_name, page_slug=page_slug, widget_title=widget_title)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(dump_sites_yaml(page), encoding="utf-8")
    click.echo(f"wrote {output_path}")


@sites.command("export-covers")
@click.option("--data", "data_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Site-services JSON generated from reviewed inventory.")
@click.option("--output-dir", type=click.Path(path_type=Path, file_okay=False), required=True, help="Directory where generated SVG covers are written.")
@click.option("--public-base-url", help="Optional public base URL to attach as cover_url values in the updated JSON.")
@click.option("--updated-data", type=click.Path(path_type=Path, dir_okay=False), help="Optional output JSON path with cover_url values attached.")
def export_sites_covers(data_path: Path, output_dir: Path, public_base_url: str | None, updated_data: Path | None) -> None:
    """Write SVG covers and an optional updated inventory JSON."""

    data = load_sites_data(data_path)
    updated = export_site_covers(data, output_dir, public_base_url=public_base_url)
    if updated_data:
        updated_data.parent.mkdir(parents=True, exist_ok=True)
        updated_data.write_text(dump_sites_json(updated), encoding="utf-8")
    count = len([item for item in updated.get("sites", []) if isinstance(item, dict)])
    click.echo(f"wrote {count} covers to {output_dir}")


@sites.command("update-config")
@click.option("--data", "data_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Site-services JSON generated from reviewed inventory.")
@click.option("--config", "config_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Existing Glance YAML config.")
@click.option("--output", "output_path", type=click.Path(path_type=Path, dir_okay=False), required=True, help="Output path for the updated Glance YAML config.")
@click.option("--page-name", default=SITES_PAGE_NAME, show_default=True, help="Generated Glance page name.")
@click.option("--page-slug", default=SITES_DEFAULT_PAGE_SLUG, show_default=True, help="Generated Glance page slug.")
@click.option("--widget-title", default=SITES_DEFAULT_WIDGET_TITLE, show_default=True, help="Generated Glance HTML widget title.")
def update_sites_config(data_path: Path, config_path: Path, output_path: Path, page_name: str, page_slug: str, widget_title: str) -> None:
    """Write a config copy with the generated website-services page replaced."""

    data = load_sites_data(data_path)
    config = load_yaml(config_path)
    updated = replace_sites_page(config, data, page_name=page_name, page_slug=page_slug, widget_title=widget_title)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    write_yaml(output_path, updated)
    click.echo(f"wrote {output_path}")


@main.group("account-limits")
def account_limits() -> None:
    """Render the `订阅详情` Glance page."""


from .subscriptions_cli import register_subscriptions_cli
register_subscriptions_cli(account_limits)


@account_limits.command("control-serve")
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False), default=None)
@click.option("--public-origin", required=True, help="Exact HTTPS origin used for CSRF protection; no path.")
@click.option("--host", default="127.0.0.1", show_default=True, help="Explicit IPv4 loopback or private-interface bind.")
@click.option("--port", type=click.IntRange(1, 65535), default=5679, show_default=True)
def serve_reset_controls(runtime_home: Path | None, public_origin: str, host: str, port: int) -> None:
    """Serve the authenticated, confirmation-only reset-card panel."""
    from chatenv import get_paths
    from chatglance.reset_control import ControlError, serve_controls
    root = runtime_home.expanduser() if runtime_home is not None else get_paths().home_dir / "glance"
    try:
        serve_controls(runtime_home=root, public_origin=public_origin, host=host, port=port)
    except ControlError as exc:
        raise click.ClickException(str(exc)) from None
    except OSError:
        raise click.ClickException("Could not start the control service.") from None


@account_limits.command("collect")
@click.option("--profiles", default=None, help="Explicit enabled subscription subset; defaults to the tracking registry.")
@click.option("--output", "output_path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.option("--history", "history_path", type=click.Path(path_type=Path, dir_okay=False))
@click.option("--timeout", type=click.FloatRange(min=0.1), default=20.0, show_default=True)
@click.option("--reset-timeout", type=click.FloatRange(min=0.1), default=20.0, show_default=True)
@click.option("--no-public-reset", is_flag=True, help="Skip the public reset calendar source.")
@click.option("--reset-policies", default=None, help="Legacy window selection for read-only collection. Cannot authorize redemption.")
@click.option("--reset-base-url", default=None, help="Explicit HTTPS base for reset-card endpoints only.")
@click.option("--no-execute-resets", is_flag=True, hidden=True, expose_value=False)
@click.option("--fail-on-profile-error", is_flag=True)
def collect_account_limits(profiles, output_path, history_path, timeout, reset_timeout, no_public_reset, reset_policies, reset_base_url, fail_on_profile_error):
    """Read usage and reset cards without spending cards or requesting a model."""
    from chatglance.codex_collector import collect_account_limits as collect
    try:
        result = collect(profiles=profiles, output_path=output_path, history_path=history_path,
                         timeout=timeout, reset_timeout=reset_timeout, no_public_reset=no_public_reset,
                         reset_policies=reset_policies, reset_base_url=reset_base_url, execute_resets=False)
    except (ValueError, OSError):
        raise click.ClickException("Account scan failed; verify collector settings and output path.") from None
    click.echo(f"wrote {output_path} profiles={len(result['codex'])} version={__version__}")
    if fail_on_profile_error and result['refresh_status']['failed_count']:
        raise click.exceptions.Exit(1)


@account_limits.command("json")
@click.option("--data", "data_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Raw account-limits JSON to normalize and redact.")
@click.option("--output", "output_path", type=click.Path(path_type=Path, dir_okay=False), required=True, help="Output normalized account-limits JSON path.")
def normalize_account_limits_json(data_path: Path, output_path: Path) -> None:
    """Write normalized, redacted account/quota JSON."""

    data = load_account_limits_data(data_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(dump_account_limits_json(data), encoding="utf-8")
    counts = data.get("counts") if isinstance(data.get("counts"), dict) else {}
    click.echo(
        " ".join(
            [
                f"wrote {output_path}",
                f"generated_at={data.get('generated_at')}",
                f"accounts={counts.get('accounts', 0)}",
                f"codex_profiles={counts.get('codex_profiles', 0)}",
                f"codex_windows={counts.get('codex_windows', 0)}",
            ]
        )
    )


@account_limits.command("render-page")
@click.option("--data", "data_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Account-limits JSON generated from account/quota collectors.")
@click.option("--output", "output_path", type=click.Path(path_type=Path, dir_okay=False), required=True, help="YAML file to write the generated Glance page object to.")
@click.option("--page-name", default=ACCOUNT_LIMITS_PAGE_NAME, show_default=True, help="Generated Glance page name.")
@click.option("--page-slug", default=ACCOUNT_LIMITS_DEFAULT_PAGE_SLUG, show_default=True, help="Generated Glance page slug.")
@click.option("--widget-title", default=ACCOUNT_LIMITS_DEFAULT_WIDGET_TITLE, show_default=True, help="Generated Glance HTML widget title.")
def render_account_limits_page(data_path: Path, output_path: Path, page_name: str, page_slug: str, widget_title: str) -> None:
    """Write the `订阅详情` page YAML from account-limits JSON."""

    data = load_account_limits_data(data_path)
    page = build_account_limits_page(data, page_name=page_name, page_slug=page_slug, widget_title=widget_title)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(dump_account_limits_yaml(page), encoding="utf-8")
    click.echo(f"wrote {output_path}")


@account_limits.command("update-config")
@click.option("--data", "data_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Account-limits JSON generated from account/quota collectors.")
@click.option("--config", "config_path", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True, help="Existing Glance YAML config.")
@click.option("--output", "output_path", type=click.Path(path_type=Path, dir_okay=False), required=True, help="Output path for the updated Glance YAML config.")
@click.option("--page-name", default=ACCOUNT_LIMITS_PAGE_NAME, show_default=True, help="Generated Glance page name.")
@click.option("--page-slug", default=ACCOUNT_LIMITS_DEFAULT_PAGE_SLUG, show_default=True, help="Generated Glance page slug.")
@click.option("--widget-title", default=ACCOUNT_LIMITS_DEFAULT_WIDGET_TITLE, show_default=True, help="Generated Glance HTML widget title.")
def update_account_limits_config(data_path: Path, config_path: Path, output_path: Path, page_name: str, page_slug: str, widget_title: str) -> None:
    """Write a config copy with the generated account-limits page replaced."""

    data = load_account_limits_data(data_path)
    config = load_yaml(config_path)
    updated = replace_account_limits_page(config, data, page_name=page_name, page_slug=page_slug, widget_title=widget_title)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    write_yaml(output_path, updated)
    click.echo(f"wrote {output_path}")


@main.group()
def runtime() -> None:
    """Maintain a durable Glance service runtime."""


@runtime.group("backups")
def runtime_backups() -> None:
    """Rotate automatic configuration and snapshot backups."""


@runtime_backups.command("rotate")
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False), envvar="CHATGLANCE_RUNTIME_HOME")
@click.option("--retention-days", type=click.IntRange(1, 36500), default=7, show_default=True)
@click.option("--apply", is_flag=True, help="Remove expired automatic backups. Defaults to a preview.")
def rotate_runtime_backups(runtime_home: Path | None, retention_days: int, apply: bool) -> None:
    """Check dated backup files and refresh manifests before rotation."""
    from .backup_rotation import rotate_backups
    from .refresh import RefreshError
    try:
        result = rotate_backups(_history_home(runtime_home), retention_days=retention_days, apply=apply)
    except (OSError, ValueError, RefreshError) as exc:
        raise click.ClickException(str(exc)) from None
    click.echo(json.dumps(result, indent=2))


@runtime.group("history")
def runtime_history() -> None:
    """Inspect and prune package-owned refresh run history."""


def _history_home(runtime_home: Path | None) -> Path:
    if runtime_home is not None:
        return runtime_home.expanduser()
    from chatglance.refresh import default_runtime_home
    return default_runtime_home()


@runtime_history.command("list")
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False), envvar="CHATGLANCE_RUNTIME_HOME")
@click.option("--limit", type=click.IntRange(min=1, max=10000), default=100, show_default=True)
def list_runtime_history(runtime_home: Path | None, limit: int) -> None:
    """List newest refresh runs without changing journal state."""
    from chatglance.refresh_history import RefreshHistoryError, list_refresh_runs
    try:
        rows = list_refresh_runs(_history_home(runtime_home), limit=limit)
    except (OSError, ValueError, RefreshHistoryError) as exc:
        raise click.ClickException(str(exc)) from None
    click.echo(json.dumps(rows, ensure_ascii=False, indent=2))


@runtime_history.command("show")
@click.argument("run_id")
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False), envvar="CHATGLANCE_RUNTIME_HOME")
def show_runtime_history(run_id: str, runtime_home: Path | None) -> None:
    """Show one refresh run by its path-safe run ID, read-only."""
    from chatglance.refresh_history import RefreshHistoryError, show_refresh_run
    try:
        row = show_refresh_run(_history_home(runtime_home), run_id)
    except (OSError, ValueError, RefreshHistoryError) as exc:
        raise click.ClickException(str(exc)) from None
    click.echo(json.dumps(row, ensure_ascii=False, indent=2))


@runtime_history.command("prune")
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False), envvar="CHATGLANCE_RUNTIME_HOME")
@click.option("--retention-days", type=click.IntRange(min=1), help="Override typed retention for this operation.")
@click.option("--max-bytes", type=click.IntRange(min=1), help="Override typed aggregate byte limit for this operation.")
@click.option("--apply", is_flag=True, help="Delete confirmed-owned candidates; default is a preview.")
def prune_runtime_history(runtime_home: Path | None, retention_days: int | None, max_bytes: int | None, apply: bool) -> None:
    """Preview age/size pruning, or apply it explicitly."""
    from chatglance.refresh_history import RefreshHistoryError, prune_refresh_history
    try:
        result = prune_refresh_history(
            _history_home(runtime_home),
            retention_days=retention_days,
            max_bytes=max_bytes,
            apply=apply,
        )
    except (OSError, ValueError, RefreshHistoryError) as exc:
        raise click.ClickException(str(exc)) from None
    click.echo(json.dumps(result, ensure_ascii=False, indent=2))


@runtime.command("paths")
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False))
def portable_paths(runtime_home: Path | None) -> None:
    """Print effective portable runtime paths (never secret values)."""
    from chatglance.portable import runtime_home as resolve
    root = resolve(runtime_home)
    click.echo(json.dumps({"home": str(root), "config": str(root / "config/glance.yml"), "binary": str(root / "bin/glance")}))


@runtime.command("init")
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False))
@click.option("--with-auth", is_flag=True, help="Require typed login credentials and create environment-only auth references.")
def portable_init(runtime_home: Path | None, with_auth: bool) -> None:
    """Create a loopback runtime, empty snapshots and non-secret examples."""
    from chatglance.portable import initialize
    try:
        created = initialize(runtime_home, with_auth=with_auth)
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from None
    click.echo(f"created={len(created)} (existing files retained; no services activated)")


@runtime.command("install-binary")
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False))
@click.option("--archive", type=click.Path(path_type=Path, dir_okay=False, exists=True), required=True)
@click.option("--sha256", required=True, help="Expected SHA256 of a reviewed Go fork archive.")
@click.option("--binary-version", required=True, help="Reviewed Go fork version or immutable revision.")
def portable_binary(runtime_home: Path | None, archive: Path, sha256: str, binary_version: str) -> None:
    """Install a verified, reviewed local Go-fork tar archive without replacement."""
    from chatglance.portable import install_verified_binary
    try:
        path = install_verified_binary(archive, sha256, runtime_home, version=binary_version)
    except (ValueError, OSError, __import__("tarfile").TarError) as exc:
        raise click.ClickException(f"verified binary installation failed ({type(exc).__name__})") from None
    click.echo(f"installed {path}")


@runtime.command("serve")
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False))
def portable_serve(runtime_home: Path | None) -> None:
    """Start the configured workbench or legacy Glance server."""
    from chatglance.portable import serve
    try:
        serve(runtime_home)
    except (ValueError, OSError) as exc:
        raise click.ClickException(f"startup unavailable ({type(exc).__name__})") from None


@runtime.command("controls")
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False))
@click.option("--host", help="Override the reviewed typed controls bind for this process.")
def portable_controls(runtime_home: Path | None, host: str | None) -> None:
    """Run explicitly provisioned authenticated controls."""
    from chatglance.portable import runtime_home as resolve
    from chatglance.managed import runtime_environment, effective_home
    from chatglance.instances import load_instance
    from chatglance.reset_control import ControlError, serve_controls
    from urllib.parse import urlsplit
    try:
        if load_instance(resolve(runtime_home), required=False):
            raise ValueError("read-only instance controls are unavailable")
        from chatglance.workbench_mode import workbench_enabled
        if workbench_enabled(resolve(runtime_home)):
            from chatglance.managed import _home
            from chatglance.portable import bridge_environment
            environment = bridge_environment(home=_home(resolve(runtime_home)), environ={})
        else:
            environment = runtime_environment(resolve(runtime_home), auth=True)
        origin = environment.get("CHATGLANCE_PUBLIC_ORIGIN", "")
        parsed = urlsplit(origin)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
            raise ValueError("reviewed HTTPS public origin required")
        port = int(environment.get("CHATGLANCE_CONTROL_PORT", "5679"))
        if not 1 <= port <= 65535:
            raise ValueError("invalid control port")
        bind_host = host or environment.get("CHATGLANCE_CONTROL_HOST", "127.0.0.1")
        with effective_home(resolve(runtime_home)):
            serve_controls(runtime_home=resolve(runtime_home), public_origin=origin, host=bind_host, port=port)
    except (ControlError, ValueError, OSError) as exc:
        raise click.ClickException(f"controls unavailable ({type(exc).__name__})") from None


@runtime.command("render-portable")
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False))
@click.option("--python-bin", type=click.Path(path_type=Path, dir_okay=False), help="Installed Python interpreter; defaults to current interpreter.")
@click.option("--page", "pages", multiple=True, type=click.Choice(["projects", "servers", "sites"]))
@click.option("--interval", help="Explicit schedule; defaults to typed ChatEnv or 30min.")
@click.option("--controls", is_flag=True, help="Include optional authenticated controls unit.")
@click.option("--output-dir", type=click.Path(path_type=Path, file_okay=False), help="Review directory; never systemd registration by default.")
def portable_units(runtime_home: Path | None, python_bin: Path | None, pages: tuple[str, ...], interval: str | None, controls: bool, output_dir: Path | None) -> None:
    """Render review-only startup and optional refresh/control units."""
    from chatglance.portable import runtime_home as resolve
    from chatglance.systemd import render_portable_units, write_portable_units
    try:
        units = render_portable_units(runtime_home=resolve(runtime_home), python_bin=python_bin, pages=pages or None, interval=interval, controls=controls)
        if output_dir is None:
            for name, body in units.items():
                click.echo(f"# {name}\n{body}")
        else:
            for path in write_portable_units(output_dir, units):
                click.echo(f"wrote {path}")
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from None


@runtime.command("maintain")
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False), default=Path("~/.chatarch/glance"), show_default=True, help="Durable Glance service home.")
@click.option("--config", "config_path", type=click.Path(path_type=Path, dir_okay=False), default=Path("config/glance.yml"), show_default=True, help="Runtime-relative or absolute Glance YAML config.")
@click.option("--data", "data_path", type=click.Path(path_type=Path, dir_okay=False), default=Path("data/chatarch-projects.json"), show_default=True, help="Runtime-relative or absolute repository inventory JSON.")
@click.option("--backup-dir", type=click.Path(path_type=Path, file_okay=False), default=Path("config/backups"), show_default=True, help="Runtime-relative or absolute backup directory for in-place writes.")
@click.option("--page-name", default=PAGE_NAME, show_default=True, help="Generated Glance page name.")
@click.option("--validate/--no-validate", default=True, show_default=True, help="Validate the candidate config with the upstream Glance binary before replacing it.")
@click.option("--glance-bin", type=click.Path(path_type=Path, dir_okay=False), default=Path("bin/glance"), show_default=True, help="Runtime-relative or absolute Glance binary used for config validation.")
@click.option("--restart-service", default=None, help="Glance user service to restart only if the rendered config changed.")
def maintain_runtime(runtime_home: Path, config_path: Path, data_path: Path, backup_dir: Path, page_name: str, validate: bool, glance_bin: Path, restart_service: str | None) -> None:
    """Update runtime config atomically and optionally restart a service."""

    runtime_home = runtime_home.expanduser()
    from chatglance.instances import load_instance
    if load_instance(runtime_home, required=False):
        raise click.ClickException("runtime maintain is unavailable for read-only instances")
    config = runtime_path(runtime_home, config_path)
    data = runtime_path(runtime_home, data_path)
    backups = runtime_path(runtime_home, backup_dir) if backup_dir else None
    binary = runtime_path(runtime_home, glance_bin) if validate else None
    mountpoints = discover_meaningful_mountpoints()
    from chatglance.refresh import RefreshError, _refresh_lock
    try:
        with _refresh_lock(runtime_home):
            result = maintain_config(
                config_path=config,
                data_path=data,
                output_path=config,
                backup_dir=backups,
                validate_bin=binary,
                page_name=page_name,
                restart_service=restart_service,
                runtime_home=runtime_home,
                mountpoints=mountpoints,
            )
    except RefreshError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(
        " ".join(
            [
                f"output={result.output_path}",
                f"changed={str(result.changed).lower()}",
                f"validated={str(result.validated).lower()}",
                f"restarted={str(result.restarted).lower()}",
                f"mountpoints={','.join(mountpoints)}",
                f"backup={result.backup_path or '-'}",
            ]
        )
    )


@runtime.command("render-systemd")
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False), default=Path("~/.chatarch/glance"), show_default=True, help="Durable Glance service home.")
@click.option("--chatglance-bin", type=click.Path(path_type=Path, dir_okay=False), required=True, help="Absolute path to the chatglance executable used by the maintenance oneshot.")
@click.option("--service-name", default="chatarch-glance.service", show_default=True, help="Main Glance user service name.")
@click.option("--maintenance-service-name", default="chatarch-glance-maintenance.service", show_default=True, help="Generated oneshot maintenance service name.")
@click.option("--timer-name", default="chatarch-glance-maintenance.timer", show_default=True, help="Generated maintenance timer name.")
@click.option("--interval", default="30min", show_default=True, help="systemd OnUnitActiveSec interval for the maintenance timer.")
@click.option("--output-dir", type=click.Path(path_type=Path, file_okay=False), help="Directory to write unit files. Omit to print them.")
def render_systemd(runtime_home: Path, chatglance_bin: Path, service_name: str, maintenance_service_name: str, timer_name: str, interval: str, output_dir: Path | None) -> None:
    """Print user units or write them to an output directory."""

    units = render_all_units(
        runtime_home=runtime_home.expanduser(),
        chatglance_bin=chatglance_bin.expanduser(),
        service_name=service_name,
        maintenance_service_name=maintenance_service_name,
        timer_name=timer_name,
        interval=interval,
    )
    if output_dir:
        paths = write_units(output_dir.expanduser(), units)
        for path in paths:
            click.echo(f"wrote {path}")
        return
    click.echo(f"# {units.service_name}\n{units.service}")
    click.echo(f"# {units.maintenance_service_name}\n{units.maintenance_service}")
    click.echo(f"# {units.timer_name}\n{units.timer}")


@runtime.command("install-systemd")
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False), default=Path("~/.chatarch/glance"), show_default=True, help="Durable Glance service home.")
@click.option("--chatglance-bin", type=click.Path(path_type=Path, dir_okay=False), help="Absolute path to the chatglance executable used by the maintenance oneshot. Defaults to PATH lookup.")
@click.option("--output-dir", type=click.Path(path_type=Path, file_okay=False), default=Path("~/.config/systemd/user"), show_default=True, help="User systemd unit directory.")
@click.option("--service-name", default="chatarch-glance.service", show_default=True, help="Main Glance user service name.")
@click.option("--maintenance-service-name", default="chatarch-glance-maintenance.service", show_default=True, help="Generated oneshot maintenance service name.")
@click.option("--timer-name", default="chatarch-glance-maintenance.timer", show_default=True, help="Generated maintenance timer name.")
@click.option("--interval", default="30min", show_default=True, help="systemd OnUnitActiveSec interval for the maintenance timer.")
@click.option("--verify/--no-verify", default=True, show_default=True, help="Run systemd-analyze --user verify before daemon-reload.")
@click.option("--enable/--no-enable", default=True, show_default=True, help="Enable the Glance service and maintenance timer for user login.")
@click.option("--start/--no-start", default=False, show_default=True, help="Start the Glance service and maintenance timer after installation.")
def install_systemd(
    runtime_home: Path,
    chatglance_bin: Path | None,
    output_dir: Path,
    service_name: str,
    maintenance_service_name: str,
    timer_name: str,
    interval: str,
    verify: bool,
    enable: bool,
    start: bool,
) -> None:
    """Install, verify, enable, and optionally start user-level systemd units."""

    binary = _resolve_chatglance_bin(chatglance_bin)
    try:
        result = install_user_units(
            runtime_home=runtime_home.expanduser(),
            chatglance_bin=binary,
            output_dir=output_dir.expanduser(),
            service_name=service_name,
            maintenance_service_name=maintenance_service_name,
            timer_name=timer_name,
            interval=interval,
            verify=verify,
            enable=enable,
            start=start,
        )
    except subprocess.CalledProcessError as exc:
        _raise_systemd_error(exc)
    click.echo(
        " ".join(
            [
                f"wrote={','.join(str(path) for path in result.paths)}",
                f"verified={str(result.verified).lower()}",
                f"daemon_reloaded={str(result.daemon_reloaded).lower()}",
                f"enabled={','.join(result.enabled_units) or '-'}",
                f"started={','.join(result.started_units) or '-'}",
            ]
        )
    )


@runtime.command("start")
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False), help="Use manifest-owned lifecycle instead of legacy unit flags.")
@click.option("--apply", "--yes", is_flag=True, help="Apply the managed action; managed default is a plan.")
@click.option("--service-name", default="chatarch-glance.service", show_default=True, help="Main Glance user service name.")
@click.option("--timer-name", default="chatarch-glance-maintenance.timer", show_default=True, help="Maintenance timer name.")
@click.option("--timer/--no-timer", default=True, show_default=True, help="Start the maintenance timer together with the main service.")
def start_runtime(service_name: str, timer_name: str, timer: bool, runtime_home: Path | None, apply: bool) -> None:
    """Start the current Glance page through systemd user units."""

    if runtime_home is not None:
        from chatglance.managed import service_action
        from chatglance.managed_cli import _emit
        _emit(service_action, runtime_home, "start", apply=apply)
        return
    units = [service_name]
    if timer:
        units.append(timer_name)
    try:
        systemctl_user("start", *units)
    except subprocess.CalledProcessError as exc:
        _raise_systemd_error(exc)
    click.echo(f"started={','.join(units)}")


@runtime.command("status")
@click.option("--runtime-home", type=click.Path(path_type=Path, file_okay=False), help="Report manifest-owned package/binary/config/unit evidence.")
@click.option("--live", is_flag=True, help="Include owned unit states and PIDs in managed mode.")
@click.option("--validate", is_flag=True, help="Validate the selected web runtime.")
@click.option("--service-name", default="chatarch-glance.service", show_default=True, help="Main Glance user service name.")
@click.option("--timer-name", default="chatarch-glance-maintenance.timer", show_default=True, help="Maintenance timer name.")
def status_runtime(service_name: str, timer_name: str, runtime_home: Path | None, live: bool, validate: bool) -> None:
    """Show safe systemd user status for the Glance service and timer."""

    if runtime_home is not None:
        from chatglance.managed import runtime_status
        from chatglance.managed_cli import _emit
        _emit(runtime_status, runtime_home, live=live, validate=validate)
        return
    try:
        status = show_user_units(service_name, timer_name)
    except subprocess.CalledProcessError as exc:
        _raise_systemd_error(exc)
    click.echo(json.dumps(status, ensure_ascii=False, indent=2))


from chatglance.managed_cli import register as register_managed_runtime

register_managed_runtime(runtime)
from chatglance.instance_cli import register as register_instance_runtime

register_instance_runtime(runtime)


if __name__ == "__main__":
    main()
