"""Build Glance project-dashboard pages from GitHub repository inventory JSON."""

from __future__ import annotations

import html
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from .project_catalog import FILTERS, Annotation, labels
from .project_identity import repository_owner
from .urls import safe_external_url

PAGE_NAME = "项目"
PAGE_SLUG = "projects"
PROJECT_CONTROL = "/_chatglance/reset-policy/pages/?page=projects&view=icon"
LEGACY_PAGE_NAMES = {"Projects", "ChatArch Projects", "ChatArch Projects List"}

CATEGORY_LABELS = {
    "python-package": "Python 包",
    "python-early": "Python (early)",
    "node-package": "Node / npm 包",
    "service/app": "服务 / 应用",
    "docs/site": "文档 / 站点",
    "other": "其他项目",
}
CATEGORY_ORDER = ["python-package", "node-package", "service/app", "docs/site", "other", "python-early"]
CATEGORY_ALIASES = {
    "python-package": "python-package",
    "python-early": "python-early",
    "node/npm-package": "node-package",
    "node-package": "node-package",
    "docs-site": "docs/site",
    "docs/site": "docs/site",
    "service/app": "service/app",
    "project/unknown": "other",
    "other": "other",
}
EARLY_PYTHON_CATEGORY_ALIASES = {"python-package-template/early", "template/early", "python-early"}
WEB_KINDS = {"workbench", "observatory", "board", "file-gateway", "hub", "dashboard", "static-site", "app"}
Audience = Literal["private", "public"]


def load_inventory(path: str | Path) -> dict[str, Any]:
    """Load a ChatArch repository inventory JSON file."""

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("inventory JSON must be an object")
    repos = data.get("repositories")
    if not isinstance(repos, list):
        raise ValueError("inventory JSON must contain a repositories list")
    return data


def safe_date(value: Any) -> str:
    text = str(value or "").strip()
    if "T" in text:
        return text.split("T", 1)[0]
    return text or "—"


def text_value(value: Any, fallback: str = "—") -> str:
    text = str(value or "").strip()
    return text or fallback


def html_text(value: Any, fallback: str = "—") -> str:
    return html.escape(text_value(value, fallback), quote=True)


def _raw_category(value: Any) -> str:
    return text_value(value, "other").strip().lower()


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def normalize_web_metadata(value: Any) -> dict[str, str] | None:
    """Return allowlisted metadata for an explicit public HTTPS project link."""

    if not isinstance(value, dict):
        return None
    url = safe_external_url(value.get("url"))
    if url is None:
        return None

    kind = value.get("kind")
    if not isinstance(kind, str) or kind != kind.strip() or kind not in WEB_KINDS:
        return None
    return {"url": url, "kind": kind}


def _cli_commands(item: dict[str, Any]) -> list[str]:
    cli = _mapping(item.get("cli"))
    raw_commands = cli.get("commands")
    commands = raw_commands if isinstance(raw_commands, list) else []
    return [str(command).strip() for command in commands if str(command).strip()]


def _actual_cli_tree(item: dict[str, Any]) -> dict[str, Any]:
    cli = _mapping(item.get("cli"))
    return _mapping(cli.get("actual_tree"))


def _actual_business_command_count(item: dict[str, Any]) -> int | None:
    tree = _actual_cli_tree(item)
    if text_value(tree.get("status"), "") != "ok":
        return None
    try:
        return int(tree.get("business_command_count") or 0)
    except (TypeError, ValueError):
        return 0


def _actual_tree_status(item: dict[str, Any]) -> str:
    return text_value(_actual_cli_tree(item).get("status"), "")


def _description_is_placeholder(item: dict[str, Any]) -> bool:
    description = text_value(item.get("description"), "").lower()
    markers = [
        "placeholder package",
        "placeholder repository",
        "pypi name registration",
        "package scaffold",
        "lightweight package scaffold",
        "future chatarch",
        "future tooling",
    ]
    return any(marker in description for marker in markers)


def _is_python_package_like(item: dict[str, Any]) -> bool:
    category = _raw_category(item.get("category"))
    package = _mapping(item.get("package"))
    evidence = _mapping(item.get("evidence"))
    language = text_value(item.get("language"), "").lower()
    return (
        category in {"python-package", "python-package-template/early", "template/early", "python-early"}
        or bool(package.get("python_name"))
        or (language == "python" and bool(evidence.get("has_pyproject")))
    )


def _cli_surface_is_early(item: dict[str, Any]) -> bool:
    """Return True when the CLI exists but has no substantive command surface.

    ChatArch placeholder/early packages often expose only an entrypoint or global
    option flags such as `--help`/`--version`. Treat those as `Python (early)` so
    the project page does not overstate them as mature Python packages. A version
    tag alone is not a maturity signal; placeholder packages can be tagged.
    """

    cli = _mapping(item.get("cli"))
    commands = _cli_commands(item)
    if not commands:
        return False
    if commands and all(command.startswith("-") for command in commands):
        return True
    if text_value(cli.get("tree_status"), "") == "command-names-only":
        return True
    return False


def category_key(item: dict[str, Any]) -> str:
    raw = _raw_category(item.get("category"))
    mapped = CATEGORY_ALIASES.get(raw, raw)
    if _is_python_package_like(item):
        actual_business_count = _actual_business_command_count(item)
        if actual_business_count is not None and actual_business_count > 0:
            return "python-package"
        if actual_business_count == 0 and _cli_commands(item):
            return "python-early"
        if _actual_tree_status(item) == "no-entrypoint":
            return "python-early"
        if _description_is_placeholder(item):
            return "python-early"
        if raw in EARLY_PYTHON_CATEGORY_ALIASES or _cli_surface_is_early(item):
            return "python-early"
        if mapped == "python-package":
            return "python-package"
    if mapped in CATEGORY_LABELS:
        return mapped
    return "other"


def _public_integer(item: Mapping[str, Any], key: str) -> int:
    value = item.get(key, 0)
    if value in (None, ""):
        return 0
    if isinstance(value, bool):
        raise ValueError(f"repository `{key}` must be an integer")
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"repository `{key}` must be an integer") from exc
    if number < 0:
        raise ValueError(f"repository `{key}` must not be negative")
    return number


def _public_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def _project_public_row(raw_item: Mapping[str, Any]) -> dict[str, Any] | None:
    """Project one explicitly public row into the complete public row schema."""

    if raw_item.get("private") is not False or raw_item.get("visibility", "public") != "public":
        return None
    name = _public_text(raw_item.get("name"))
    if name is None:
        return None

    item = dict(raw_item)
    projected: dict[str, Any] = {
        "name": name,
        "open_prs": _public_integer(raw_item, "open_prs"),
        "open_issues": _public_integer(raw_item, "open_issues"),
        "category": category_key(item),
        "docs": [],
    }
    repository_url = safe_external_url(raw_item.get("html_url"))
    if repository_url is not None:
        projected["html_url"] = repository_url
    for key in ("description", "pushed_at", "updated_at"):
        value = _public_text(raw_item.get(key))
        if value is not None:
            projected[key] = value

    raw_version = raw_item.get("version")
    if isinstance(raw_version, Mapping):
        version = {
            key: value
            for key in ("value", "source")
            if (value := _public_text(raw_version.get(key))) is not None
        }
        if version:
            projected["version"] = version

    raw_docs = raw_item.get("docs")
    if isinstance(raw_docs, list):
        for candidate in raw_docs:
            if not isinstance(candidate, Mapping):
                continue
            docs_url = safe_external_url(candidate.get("url"))
            if docs_url is not None:
                projected["docs"] = [{"url": docs_url}]
                break

    web = normalize_web_metadata(raw_item.get("web"))
    if web is not None:
        projected["web"] = web
    return projected


def _public_project_counts(repositories_value: list[dict[str, Any]]) -> dict[str, int]:
    """Recompute every exported aggregate solely from projected rows."""

    return {
        "visible_repos": len(repositories_value),
        "public": len(repositories_value),
        "with_open_prs": sum(1 for item in repositories_value if _public_integer(item, "open_prs") > 0),
        "with_open_issues": sum(1 for item in repositories_value if _public_integer(item, "open_issues") > 0),
        "total_open_prs": sum(_public_integer(item, "open_prs") for item in repositories_value),
        "total_open_issues": sum(_public_integer(item, "open_issues") for item in repositories_value),
        "with_detected_version": sum(
            1
            for item in repositories_value
            if isinstance(item.get("version"), dict) and bool(item["version"].get("value"))
        ),
        "with_docs_candidates": sum(1 for item in repositories_value if bool(item.get("docs"))),
    }


def project_public_inventory(inventory: Mapping[str, Any]) -> dict[str, Any]:
    """Return a detached public artifact containing only an explicit schema."""

    if not isinstance(inventory, Mapping):
        raise ValueError("inventory must be a mapping")
    raw_repositories = inventory.get("repositories")
    if not isinstance(raw_repositories, list):
        raise ValueError("inventory must contain a repositories list")
    if any(not isinstance(item, Mapping) for item in raw_repositories):
        raise ValueError("inventory repositories must contain mappings")

    repositories_value = [
        projected
        for raw_item in raw_repositories
        if (projected := _project_public_row(raw_item)) is not None
    ]
    categories: dict[str, int] = {}
    for item in repositories_value:
        key = category_key(item)
        categories[key] = categories.get(key, 0) + 1

    projected_inventory: dict[str, Any] = {
        "counts": _public_project_counts(repositories_value),
        "categories": categories,
        "repositories": repositories_value,
    }
    generated_at = _public_text(inventory.get("generated_at"))
    if generated_at is not None:
        projected_inventory = {"generated_at": generated_at, **projected_inventory}
    return projected_inventory


def display_category(item: dict[str, Any]) -> str:
    return CATEGORY_LABELS.get(category_key(item), "其他项目")


def version_display(version: dict[str, Any] | None) -> str:
    if not isinstance(version, dict):
        return "—"
    value = text_value(version.get("value"), "")
    if not value:
        return "—"
    source = text_value(version.get("source"), "")
    return f"{value} · {source}" if source else value


def repositories(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [item for item in data.get("repositories", []) if isinstance(item, dict)]


def sorted_repos(data: dict[str, Any], sort_key: str, limit: int | None = None) -> list[dict[str, Any]]:
    repos = repositories(data)
    if sort_key == "recent":
        rows = sorted(repos, key=lambda item: text_value(item.get("pushed_at") or item.get("updated_at"), ""), reverse=True)
    elif sort_key == "triage":
        rows = [item for item in repos if int(item.get("open_prs") or 0) > 0 or int(item.get("open_issues") or 0) > 0]
        rows = sorted(
            rows,
            key=lambda item: (
                int(item.get("open_prs") or 0),
                int(item.get("open_issues") or 0),
                text_value(item.get("pushed_at") or item.get("updated_at"), ""),
            ),
            reverse=True,
        )
    elif sort_key == "category":
        order = {name: index for index, name in enumerate(CATEGORY_ORDER)}
        rows = sorted(repos, key=lambda item: (order.get(category_key(item), 999), text_value(item.get("name"), "")))
    else:
        rows = sorted(repos, key=lambda item: text_value(item.get("name"), "").lower())
    return rows[:limit] if limit else rows


def bookmark_link(item: dict[str, Any], *, url_kind: str = "repo") -> dict[str, str] | None:
    url = safe_external_url(item.get("html_url"))
    if url_kind == "docs":
        docs = item.get("docs") if isinstance(item.get("docs"), list) else []
        if docs and isinstance(docs[0], dict):
            url = safe_external_url(docs[0].get("url"))
    if url is None:
        return None
    desc_parts = [
        f"PR {int(item.get('open_prs') or 0)}",
        f"Issue {int(item.get('open_issues') or 0)}",
        f"提交 {safe_date(item.get('pushed_at') or item.get('updated_at'))}",
    ]
    version = version_display(item.get("version") if isinstance(item.get("version"), dict) else None)
    if version != "—":
        desc_parts.append(version)
    return {
        "title": text_value(item.get("name"), "unknown"),
        "url": url,
        "description": " · ".join(desc_parts),
        "icon": "si:github",
    }


def make_overview_groups(data: dict[str, Any]) -> list[dict[str, Any]]:
    counts = data.get("counts") if isinstance(data.get("counts"), dict) else {}
    triage_count = int(counts.get("with_open_prs") or 0) + int(counts.get("with_open_issues") or 0)
    login = next((repository_owner(row) for row in repositories(data) if repository_owner(row)), "")
    destination = safe_external_url(f"https://github.com/{login}") if login else "https://github.com"
    generated_at = text_value(data.get("generated_at"), "—")
    return [
        {
            "title": "概览",
            "links": [
                {"title": "可见仓库", "url": destination, "description": str(counts.get("visible_repos", len(repositories(data)))), "icon": "si:github"},
                {"title": "PR-issue", "url": destination, "description": str(triage_count), "icon": "mdi:source-pull"},
                {"title": "数据观测时间", "url": destination, "description": generated_at, "icon": "mdi:clock-outline"},
                {"title": "生成数据", "url": destination, "description": "本地生成快照 · 不含凭据", "icon": "mdi:code-json"},
            ],
        }
    ]


def make_sort_widget(data: dict[str, Any], title: str, sort_key: str) -> dict[str, Any]:
    rows = sorted_repos(data, sort_key)
    links = [link for item in rows if (link := bookmark_link(item)) is not None]
    return {
        "type": "bookmarks",
        "title": title,
        "groups": [{"title": f"{title} ({len(rows)})", "links": links}],
    }


def make_category_groups(data: dict[str, Any]) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    for category in CATEGORY_ORDER:
        rows = [item for item in sorted_repos(data, "category") if category_key(item) == category]
        if rows:
            label = CATEGORY_LABELS.get(category, category)
            links = [link for item in rows if (link := bookmark_link(item)) is not None]
            groups.append({"title": f"{label} ({len(rows)})", "links": links})
    remainder = [item for item in sorted_repos(data, "category") if category_key(item) not in CATEGORY_ORDER]
    if remainder:
        links = [link for item in remainder if (link := bookmark_link(item)) is not None]
        groups.append({"title": f"其他项目 ({len(remainder)})", "links": links})
    return groups


def make_categories_widget(data: dict[str, Any]) -> dict[str, Any]:
    return {"type": "bookmarks", "title": "分类", "collapse-after": 12, "groups": make_category_groups(data)}


def _cli_tree_lines(item: dict[str, Any], command: str) -> list[str]:
    cli = _mapping(item.get("cli"))
    tree = _mapping(cli.get("actual_tree"))
    compact_trees = _mapping(tree.get("compact_trees"))
    compact = text_value(compact_trees.get(command), "")
    if not compact:
        entrypoints = _mapping(tree.get("entrypoints"))
        entry = _mapping(entrypoints.get(command))
        compact = text_value(entry.get("compact_tree"), "")
        if not compact:
            commands = entry.get("business_commands") if isinstance(entry.get("business_commands"), list) else tree.get("business_commands")
            placeholders = entry.get("placeholder_commands") if isinstance(entry.get("placeholder_commands"), list) else tree.get("placeholder_commands")
            nodes = [str(value).strip() for value in (commands or []) if str(value).strip() and not str(value).strip().lstrip("([{<").startswith("-")]
            nodes.extend(str(value).strip() for value in (placeholders or []) if str(value).strip() and not str(value).strip().lstrip("([{<").startswith("-"))
            compact = "\n".join([command, *(f"└── {node}" if index == len(nodes) - 1 else f"├── {node}" for index, node in enumerate(nodes))]) if nodes else command
    lines: list[str] = []
    for raw_line in compact.splitlines():
        line = raw_line.rstrip()
        token = line.split("#", 1)[0].strip().split()
        if token and token[-1].lstrip("([{<").startswith("-"):
            continue
        if line.strip():
            lines.append(line)
    return lines[:24]


def cli_cell(item: dict[str, Any]) -> str:
    commands = [command for command in _cli_commands(item) if not command.lstrip("([{<").startswith("-")]
    if not commands:
        return "—"
    chips: list[str] = []
    for command in commands[:3]:
        tree_lines = _cli_tree_lines(item, command)
        tree_html = html.escape("\n".join(tree_lines), quote=True)
        chips.append(
            '<span class="projects-cli-hover" tabindex="0">'
            f'<code>{html_text(command)}</code>'
            f'<pre class="projects-cli-tree">{tree_html}</pre>'
            '</span>'
        )
    if len(commands) > 3:
        chips.append(f'<span class="projects-cli-extra">+{len(commands) - 3}</span>')
    return " ".join(chips)


def _actual_cli_tree(item: dict[str, Any]) -> dict[str, Any]:
    return _mapping(_mapping(item.get("cli")).get("actual_tree"))


def _brief_tree_for_command(item: dict[str, Any], command: str) -> str:
    tree = _actual_cli_tree(item)
    entrypoints = _mapping(tree.get("entrypoints"))
    entry = _mapping(entrypoints.get(command))
    for source in (entry, tree):
        text = text_value(source.get("brief_tree") or source.get("tree_brief") or source.get("compact_tree"), "").strip()
        if text:
            return text
    for key in ("brief_trees", "tree_briefs", "compact_trees"):
        values = _mapping(tree.get(key))
        text = text_value(values.get(command), "").strip()
        if text:
            return text
    return ""


def _cli_brief_tree_html(item: dict[str, Any]) -> str:
    commands = [command for command in _cli_commands(item) if not command.lstrip("([{<").startswith("-")]
    blocks: list[str] = []
    for command in commands:
        tree_text = _brief_tree_for_command(item, command)
        if not tree_text:
            continue
        label = f'<div class="projects-detail-cli-tree-label"><code>{html_text(command)}</code> brief tree</div>' if len(commands) > 1 else '<div class="projects-detail-cli-tree-label">Brief tree</div>'
        blocks.append(
            '<div class="projects-detail-cli-tree-block">'
            f'{label}'
            f'<pre><code>{html.escape(tree_text, quote=True)}</code></pre>'
            '</div>'
        )
    if not blocks:
        return ""
    return f'<div class="projects-detail-cli-tree">{"".join(blocks)}</div>'


def _chatenv_meta(item: dict[str, Any]) -> dict[str, Any]:
    return _mapping(item.get("chatenv"))


def _chatenv_schemas(item: dict[str, Any]) -> list[dict[str, Any]]:
    schemas = _chatenv_meta(item).get("schemas")
    return [schema for schema in schemas if isinstance(schema, dict)] if isinstance(schemas, list) else []


def _chatenv_fields(item: dict[str, Any]) -> list[dict[str, Any]]:
    fields: list[dict[str, Any]] = []
    for schema in _chatenv_schemas(item):
        schema_label = text_value(schema.get("title") or schema.get("class_name"), "Env")
        class_name = text_value(schema.get("class_name"), schema_label)
        storage_dir = text_value(schema.get("storage_dir"), "")
        aliases = schema.get("aliases") if isinstance(schema.get("aliases"), list) else []
        schema_fields = schema.get("fields") if isinstance(schema.get("fields"), list) else []
        for field in schema_fields:
            if not isinstance(field, dict):
                continue
            env_key = text_value(field.get("env_key"), "")
            if not env_key:
                continue
            fields.append(
                {
                    "schema": schema_label,
                    "class_name": class_name,
                    "storage_dir": storage_dir,
                    "aliases": [str(alias) for alias in aliases],
                    "env_key": env_key,
                    "desc": text_value(field.get("desc"), "—"),
                    "sensitive": bool(field.get("sensitive")),
                    "has_default": bool(field.get("has_default")),
                }
            )
    return fields


def chatenv_cell(item: dict[str, Any]) -> str:
    fields = _chatenv_fields(item)
    if fields:
        return f'<span class="projects-env-pill">Env {len(fields)}</span>'
    meta = _chatenv_meta(item)
    if meta.get("entry_points") or _chatenv_schemas(item):
        return '<span class="projects-env-muted">Entry point</span>'
    return "—"


def _detail_metric(label: str, value: Any) -> str:
    return f'<div><span>{html_text(label)}</span><strong>{html_text(value)}</strong></div>'


def _visibility_badge(item: dict[str, Any]) -> str:
    if item.get("private") is True:
        visibility = "Private"
    elif item.get("private") is False:
        visibility = "Public"
    else:
        visibility = "Unknown"
    css_class = visibility.lower()
    return f'<span class="projects-visibility-badge {css_class}">{visibility}</span>'


def _visibility_metric(item: dict[str, Any]) -> str:
    return f'<div><span>可见性</span><strong>{_visibility_badge(item)}</strong></div>'


def _entry_points_text(meta: dict[str, Any]) -> str:
    entry_points = meta.get("entry_points") if isinstance(meta.get("entry_points"), dict) else {}
    parts = [f"{key} -> {value}" for key, value in sorted(entry_points.items())]
    return ", ".join(parts)


def _chatenv_detail_html(item: dict[str, Any]) -> str:
    meta = _chatenv_meta(item)
    fields = _chatenv_fields(item)
    entry_points = _entry_points_text(meta)
    if fields:
        rows = []
        for field in fields:
            flags = []
            if field["sensitive"]:
                flags.append('<span class="projects-env-flag sensitive">敏感</span>')
            if field["has_default"]:
                flags.append('<span class="projects-env-flag">默认</span>')
            schema_bits = [field["schema"]]
            if field["storage_dir"]:
                schema_bits.append(field["storage_dir"])
            if field["aliases"]:
                schema_bits.append("/".join(field["aliases"]))
            rows.append(
                "<tr>"
                f'<td>{html_text(" · ".join(schema_bits))}</td>'
                f'<td><code>{html_text(field["env_key"])}</code></td>'
                f'<td>{html_text(field["desc"])}</td>'
                f'<td>{" ".join(flags) or "—"}</td>'
                "</tr>"
            )
        entry_html = f'<p class="projects-detail-note">Entry point: {html_text(entry_points)}</p>' if entry_points else ""
        return (
            '<section class="projects-detail-section">'
            '<h4>ChatEnv / ENV</h4>'
            f'{entry_html}'
            '<div class="projects-env-table-wrap"><table class="projects-env-table">'
            '<thead><tr><th>Schema</th><th>ENV</th><th>含义</th><th>标记</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody>'
            '</table></div>'
            '</section>'
        )
    if entry_points or _chatenv_schemas(item):
        reason = "已注册 chatenv.configs，但没有提取到 EnvField。" if entry_points else "发现 ChatEnv schema，但没有提取到 EnvField。"
        if entry_points:
            reason += f" Entry point: {entry_points}"
        return (
            '<section class="projects-detail-section">'
            '<h4>ChatEnv / ENV</h4>'
            f'<p class="projects-detail-empty">{html_text(reason)}</p>'
            '</section>'
        )
    return ""


def _cli_detail_html(item: dict[str, Any]) -> str:
    cli_commands = [command for command in _cli_commands(item) if not command.lstrip("([{<").startswith("-")]
    cli_html = " ".join(f'<code>{html_text(command)}</code>' for command in cli_commands) if cli_commands else "—"
    cli_tree_html = _cli_brief_tree_html(item)
    return (
        '<section class="projects-detail-section projects-detail-cli-section">'
        '<h4>CLI</h4>'
        f'<div class="projects-detail-cli">{cli_html}</div>'
        f'{cli_tree_html}'
        '</section>'
    )


def _detail_tabbed_sections(cli_html: str, chatenv_html: str, detail_id: str) -> str:
    if not chatenv_html:
        return cli_html
    group = html_text(f"{detail_id}-detail-tab")
    cli_id = html_text(f"{detail_id}-tab-cli")
    env_id = html_text(f"{detail_id}-tab-env")
    return (
        '<div class="projects-detail-tabset">'
        f'<input class="projects-detail-tab-radio projects-detail-tab-cli-radio" type="radio" id="{cli_id}" name="{group}" checked>'
        f'<input class="projects-detail-tab-radio projects-detail-tab-env-radio" type="radio" id="{env_id}" name="{group}">'
        '<div class="projects-detail-tab-nav" aria-label="详情模块切换">'
        f'<label class="projects-detail-tab-label projects-detail-tab-cli-label" for="{cli_id}">CLI</label>'
        f'<label class="projects-detail-tab-label projects-detail-tab-env-label" for="{env_id}">ENV</label>'
        '</div>'
        '<div class="projects-detail-tab-content">'
        f'<div class="projects-detail-tab-panel projects-detail-tab-cli-panel">{cli_html}</div>'
        f'<div class="projects-detail-tab-panel projects-detail-tab-env-panel">{chatenv_html}</div>'
        '</div>'
        '</div>'
    )


def _repo_detail_panel(item: dict[str, Any], detail_id: str, *, audience: Audience) -> str:
    name = text_value(item.get("name"), "unknown")
    docs = item.get("docs") if isinstance(item.get("docs"), list) else []
    docs_url = safe_external_url(docs[0].get("url")) if docs and isinstance(docs[0], dict) else None
    repository_url = safe_external_url(item.get("html_url"))
    web = normalize_web_metadata(item.get("web"))
    web_url = web["url"] if web else ""
    version = version_display(item.get("version") if isinstance(item.get("version"), dict) else None)
    metric_items = [
        _detail_metric("PR", int(item.get("open_prs") or 0)),
        _detail_metric("Issue", int(item.get("open_issues") or 0)),
        _detail_metric("版本", version),
        _detail_metric("类型", display_category(item)),
    ]
    if audience == "private":
        metric_items.append(_visibility_metric(item))
    metric_items.append(_detail_metric("最近提交", safe_date(item.get("pushed_at") or item.get("updated_at"))))
    metrics = "".join(metric_items)
    detail_sections = _detail_tabbed_sections(_cli_detail_html(item), _chatenv_detail_html(item), detail_id)
    links = []
    if repository_url:
        links.append(f'<a href="{html_text(repository_url)}" target="_blank" rel="noreferrer">GitHub</a>')
    if docs_url:
        links.append(f'<a href="{html_text(docs_url)}" target="_blank" rel="noreferrer">Docs</a>')
    if web_url:
        links.append(f'<a href="{html_text(web_url)}" target="_blank" rel="noreferrer">Web</a>')
    links_html = f'<div class="projects-detail-links">{" · ".join(links)}</div>' if links else ""
    description = text_value(item.get("description"), "—")
    if item.get("_annotation") and description != "—":
        description = f"GitHub 原描述 · {description}"
    return f"""
<article class="projects-detail-panel" aria-label="{html_text(name)} 详情">
  <header class="projects-detail-head">
    <div>
      <p class="projects-detail-kicker">Repository detail</p>
      <h3>{html_text(name)}</h3>
    </div>
  </header>
  {links_html}
  {labels(item.get("_annotation"))}
  <p class="projects-detail-description">{html_text(description)}</p>
  <div class="projects-detail-metrics">{metrics}</div>
  {detail_sections}
</article>"""


def _repo_detail_popover_button(detail_id: str) -> str:
    return f'<button type="button" class="projects-detail-button" popovertarget="{html_text(detail_id)}">详情</button>'


def _repo_detail_popover(item: dict[str, Any], detail_id: str, *, audience: Audience) -> str:
    return (
        f'<div id="{html_text(detail_id)}" class="projects-detail-popover" popover>'
        f'<button type="button" class="projects-detail-close" popovertarget="{html_text(detail_id)}" popovertargetaction="hide">关闭</button>'
        f'{_repo_detail_panel(item, detail_id, audience=audience)}'
        '</div>'
    )

TABLE_CATEGORY_ORDER = {
    "python-package": 0,
    "node-package": 1,
    "service/app": 2,
    "docs/site": 3,
    "other": 4,
    "python-early": 5,
}


def _sorted_repos_for_table(data: dict[str, Any]) -> list[dict[str, Any]]:
    return sorted(
        sorted_repos(data, "name"),
        key=lambda item: (TABLE_CATEGORY_ORDER.get(category_key(item), TABLE_CATEGORY_ORDER["other"]), text_value(item.get("name"), "").lower()),
    )


def make_table_widget(data: dict[str, Any], *, audience: Audience = "private", grouped: bool = False) -> dict[str, Any]:
    rows: list[str] = []
    popovers: list[str] = []
    for index, item in enumerate(_sorted_repos_for_table(data)):
        detail_id = f"projects-detail-{index}"
        popovers.append(_repo_detail_popover(item, detail_id, audience=audience))
        cli = cli_cell(item)
        docs = item.get("docs") if isinstance(item.get("docs"), list) else []
        docs_url = safe_external_url(docs[0].get("url")) if docs and isinstance(docs[0], dict) else None
        docs_cell = f'<a href="{html_text(docs_url)}" target="_blank" rel="noreferrer">文档</a>' if docs_url else "—"
        repository_url = safe_external_url(item.get("html_url"))
        repository_cell = (
            f'<a href="{html_text(repository_url)}" target="_blank" rel="noreferrer">{html_text(item.get("name"))}</a>'
            if repository_url
            else html_text(item.get("name"))
        )
        web = normalize_web_metadata(item.get("web"))
        web_url = web["url"] if web else ""
        web_cell = f'<a href="{html_text(web_url)}" target="_blank" rel="noreferrer">网页</a>' if web_url else "—"
        visibility_cell = f'<td>{_visibility_badge(item)}</td>' if audience == "private" else ""
        row_tag = f'<tr data-org="{int(item["_org"])}">' if grouped else "<tr>"
        rows.append(
            f'{row_tag}<td>{repository_cell}{labels(item.get("_annotation"), compact=True)}</td>'
            f'<td>{_repo_detail_popover_button(detail_id)}</td>'
            f'<td class="num">{int(item.get("open_prs") or 0)}</td>'
            f'<td class="num">{int(item.get("open_issues") or 0)}</td>'
            f'<td>{html_text(version_display(item.get("version") if isinstance(item.get("version"), dict) else None))}</td>'
            f'<td>{html_text(display_category(item))}</td>'
            f'{visibility_cell}'
            f'<td>{chatenv_cell(item)}</td>'
            f'<td class="projects-cli-cell">{cli}</td>'
            f'<td>{docs_cell}</td>'
            f'<td>{web_cell}</td>'
            f'<td>{html_text(safe_date(item.get("pushed_at") or item.get("updated_at")))}</td>'
            "</tr>"
        )
    visibility_style = """
.projects-visibility-badge { display: inline-block; border: 1px solid var(--color-separator); border-radius: 999px; padding: 0.08rem 0.45rem; font-size: 0.82em; font-weight: 600; white-space: nowrap; }
.projects-visibility-badge.public { color: var(--color-positive); }
.projects-visibility-badge.private { color: var(--color-negative); }
.projects-visibility-badge.unknown { color: var(--color-text-subdued); }
""" if audience == "private" else ""
    visibility_header = "<th>可见性</th>" if audience == "private" else ""
    source = """
<style>
.projects-table-wrap { overflow-x: auto; }
.projects-table { width: 100%; border-collapse: collapse; font-size: 0.9em; }
.projects-table th, .projects-table td { padding: 0.38rem 0.5rem; border-bottom: 1px solid var(--color-separator); vertical-align: top; }
.projects-table th { text-align: left; position: sticky; top: 0; background: var(--color-widget-background); z-index: 1; }
.projects-table td.num { text-align: right; font-variant-numeric: tabular-nums; }
.projects-table a { color: inherit; text-decoration: none; }
.projects-table a:hover { text-decoration: underline; }
.projects-detail-button { appearance: none; cursor: pointer; border: 1px solid var(--color-separator); border-radius: 999px; padding: 0.18rem 0.62rem; background: var(--color-background); color: var(--color-text); font: inherit; font-size: 0.82em; }
.projects-detail-button:hover { border-color: var(--color-primary); }
.projects-detail-popover { width: min(72rem, calc(100vw - 2rem)); max-height: min(82vh, 50rem); overflow: auto; margin: auto; padding: 0; border: 1px solid var(--color-separator); border-radius: 1rem; background: var(--color-widget-background); color: var(--color-text); box-shadow: 0 24px 80px rgba(0,0,0,0.45); }
.projects-detail-popover::backdrop { background: rgba(0,0,0,0.58); backdrop-filter: blur(2px); }
.projects-env-pill, .projects-env-muted, .projects-env-flag { display: inline-block; border-radius: 999px; padding: 0.08rem 0.42rem; border: 1px solid var(--color-separator); background: var(--color-background); font-size: 0.82em; white-space: nowrap; }
.projects-env-pill { color: var(--color-positive); }
.projects-env-muted { color: var(--color-text-subdued); }
.projects-env-flag { color: var(--color-text-subdued); }
.projects-env-flag.sensitive { color: var(--color-negative); }
.projects-cli-cell { min-width: 8rem; }
.projects-cli-hover { position: relative; display: inline-block; margin: 0 0.25rem 0.25rem 0; }
.projects-cli-hover code { border: 1px solid var(--color-separator); border-radius: 999px; padding: 0.08rem 0.42rem; background: var(--color-background); font-size: 0.82em; cursor: help; }
.projects-cli-tree { display: none; position: absolute; z-index: 20; left: 0; top: 1.65rem; min-width: 14rem; max-width: min(34rem, 70vw); max-height: 18rem; overflow: auto; white-space: pre; margin: 0; padding: 0.65rem 0.75rem; border: 1px solid var(--color-separator); border-radius: 0.75rem; background: var(--color-widget-background); color: var(--color-text); box-shadow: 0 18px 42px rgba(0,0,0,0.34); font-size: 0.82em; line-height: 1.45; }
.projects-cli-hover:hover .projects-cli-tree, .projects-cli-hover:focus-within .projects-cli-tree { display: block; }
.projects-cli-extra { color: var(--color-text-subdued); font-size: 0.85em; }
.projects-detail-head { display: flex; align-items: start; justify-content: space-between; gap: 1rem; margin-bottom: 0.5rem; }
.projects-detail-head h3 { margin: 0; font-size: 1.35rem; }
.projects-detail-kicker, .projects-detail-note, .projects-detail-empty { margin: 0; color: var(--color-text-subdued); font-size: 0.86em; }
.projects-detail-close { position: sticky; top: 0.7rem; float: right; z-index: 2; margin: 0.7rem 0.7rem 0 0; border: 1px solid var(--color-separator); border-radius: 999px; padding: 0.22rem 0.65rem; background: var(--color-background); color: inherit; font: inherit; cursor: pointer; }
.projects-detail-panel { padding: 1rem; }
.projects-detail-links, .projects-detail-description { margin: 0.45rem 0; }
.projects-detail-metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(7rem, 1fr)); gap: 0.5rem; margin: 0.8rem 0; }
.projects-detail-metrics div { border: 1px solid var(--color-separator); border-radius: 0.75rem; padding: 0.5rem; background: var(--color-background); }
.projects-detail-metrics span { display: block; color: var(--color-text-subdued); font-size: 0.78em; }
.projects-detail-metrics strong { display: block; margin-top: 0.15rem; }
.projects-detail-section { margin-top: 1rem; }
.projects-detail-section h4 { margin: 0 0 0.45rem 0; }
.projects-detail-tabset { display: grid; grid-template-columns: minmax(8rem, 11rem) minmax(0, 1fr); gap: 0.8rem; align-items: start; margin-top: 1rem; }
.projects-detail-tab-radio { position: absolute; opacity: 0; pointer-events: none; }
.projects-detail-tab-nav { display: flex; flex-direction: column; gap: 0.45rem; position: sticky; top: 3rem; }
.projects-detail-tab-label { display: flex; align-items: center; justify-content: space-between; cursor: pointer; border: 1px solid var(--color-separator); border-radius: 0.8rem; padding: 0.55rem 0.7rem; background: var(--color-background); color: var(--color-text-subdued); font-weight: 600; }
.projects-detail-tab-label:hover { border-color: var(--color-primary); color: var(--color-text); }
.projects-detail-tab-panel { display: none; }
.projects-detail-tab-cli-radio:checked ~ .projects-detail-tab-nav .projects-detail-tab-cli-label, .projects-detail-tab-env-radio:checked ~ .projects-detail-tab-nav .projects-detail-tab-env-label { border-color: var(--color-primary); color: var(--color-text); box-shadow: inset 3px 0 0 var(--color-primary); }
.projects-detail-tab-cli-radio:checked ~ .projects-detail-tab-content .projects-detail-tab-cli-panel, .projects-detail-tab-env-radio:checked ~ .projects-detail-tab-content .projects-detail-tab-env-panel { display: block; }
.projects-detail-tab-content .projects-detail-section { margin-top: 0; }
.projects-detail-cli code { display: inline-block; margin: 0 0.25rem 0.25rem 0; border: 1px solid var(--color-separator); border-radius: 999px; padding: 0.08rem 0.42rem; background: var(--color-background); }
.projects-detail-cli-tree { margin-top: 0.65rem; }
.projects-detail-cli-tree-block { margin-top: 0.55rem; }
.projects-detail-cli-tree-label { margin: 0 0 0.25rem 0; color: var(--color-text-subdued); font-size: 0.82em; }
.projects-detail-cli-tree-label code { border: 1px solid var(--color-separator); border-radius: 999px; padding: 0.04rem 0.34rem; background: var(--color-background); color: var(--color-text); }
.projects-detail-cli-tree pre { margin: 0; max-height: 32rem; overflow: auto; white-space: pre; border: 1px solid var(--color-separator); border-radius: 0.8rem; padding: 0.75rem 0.85rem; background: var(--color-background); color: var(--color-text); font-size: 0.84em; line-height: 1.45; }
.projects-env-table-wrap { overflow-x: auto; }
.projects-env-table { width: 100%; border-collapse: collapse; font-size: 0.88em; }
.projects-env-table th, .projects-env-table td { padding: 0.34rem 0.45rem; border-bottom: 1px solid var(--color-separator); text-align: left; vertical-align: top; }
.projects-env-table code { white-space: nowrap; }
@media (max-width: 720px) { .projects-detail-popover { width: calc(100vw - 1rem); max-height: 92vh; } .projects-detail-tabset { grid-template-columns: 1fr; } .projects-detail-tab-nav { position: static; flex-direction: row; } .projects-detail-tab-label { flex: 1; justify-content: center; } }
""" + visibility_style + """
</style>
<div id="projects-table-root" class="projects-table-wrap">
<table class="projects-table">
<thead><tr><th>仓库</th><th>详情</th><th>PR</th><th>Issue</th><th>版本</th><th>类型</th>""" + visibility_header + """<th>Env</th><th>CLI</th><th>文档</th><th>网页</th><th>最近提交</th></tr></thead>
<tbody>
""" + "\n".join(rows) + """
</tbody>
</table>
</div>
""" + "\n".join(popovers)
    return {"type": "html", "title": "一览表", "source": source}


_BOARD_STYLE = """
.projects-board { font-variant-numeric: tabular-nums; }
.projects-board > input { position: absolute; clip-path: inset(50%); width: 1px; height: 1px; }
.projects-owner, .projects-views, .projects-stats { display: flex; flex-wrap: wrap; align-items: center; gap: .8rem; }
.projects-owner label, .projects-views label { cursor: pointer; padding: .65rem 1.1rem; }
.projects-owner label { border: 1px solid var(--color-separator); border-radius: 2rem; }
.projects-owner label:hover, .projects-views label:hover { color: var(--color-primary); }
.projects-owner small { padding-left: .6rem; font-size: .9em; }
.projects-refresh { display: flex; align-items: center; max-width: 100%; }
.projects-refresh iframe { width: 28px; height: 28px; border: 0; }
.projects-stats { margin-left: auto; gap: 1.4rem; }
.projects-stats strong { margin-left: .35rem; color: var(--color-primary); }
.projects-stats time, .projects-repo small, .projects-repo time { color: var(--color-text-subdue); font-size: .9em; }
.projects-views { margin: 1.6rem 0 1rem; border-bottom: 1px solid var(--color-separator); }
.projects-views label { border-bottom: 2px solid transparent; }
.projects-board .projects-section, .projects-board .projects-table-wrap { display: none; }
.projects-grid { display: grid; grid-template-columns: repeat(auto-fill,minmax(min(100%,34rem),1fr)); column-gap: 2.8rem; }
.projects-repo { display: grid; grid-template-columns: minmax(0,1fr) auto; align-items: center; gap: .3rem 1rem; padding: 1rem 0; border-bottom: 1px solid var(--color-separator); }
.projects-repo a, .projects-repo small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.projects-repo a { color: var(--color-text-highlight); }
.projects-repo a:hover, .projects-repo b { color: var(--color-primary); }
.projects-repo time { text-align: right; }
.projects-section h3 { color: var(--color-primary); padding: 1.5rem 0 .5rem; }
.projects-board .projects-table td:first-child { overflow-wrap: anywhere; min-width: 15rem; }
.projects-board .projects-table td:not(:first-child) { white-space: nowrap; }
.projects-board .projects-detail-head h3 { overflow-wrap: anywhere; }
@media (max-width: 720px) {
  .projects-owner, .projects-views { gap: .4rem; }
  .projects-owner label, .projects-views label { padding: .55rem .8rem; }
  .projects-stats { width: 100%; margin-top: .9rem; gap: 1rem; }
  .projects-stats time { margin-left: auto; }
}
"""


def _multi_owner_widget(
    data: dict[str, Any], owners: list[str], audience: Audience, *, allow_controls: bool,
    catalog: dict[str, Annotation] | None = None,
) -> dict[str, Any]:
    """Render one audience's rows once per view, sharing filters and detail popovers."""
    rows = []
    positions = {name: i for i, name in enumerate(owners, 1)}
    for item in repositories(data):
        login = repository_owner(item)
        name = f"{login}/{item['name']}" if login else item["name"]
        annotation = catalog.get(name.lower()) if login and catalog else None
        rows.append({**item, "name": name, "_annotation": annotation, "_org": positions.get(login, 0)})
    reviewed = any(row["_annotation"] for row in rows)
    if reviewed:
        for row in rows:
            if not row["_annotation"]:
                row["_annotation"] = Annotation("待归类")
    board = {"repositories": rows}
    for i, item in enumerate(_sorted_repos_for_table(board)):
        item["_detail"] = f"projects-detail-{i}"

    # Only generated numeric IDs appear in the stylesheet. Labels and values
    # come exclusively from the already projected rows, never source.owners.
    rules = [_BOARD_STYLE]
    radios, filters, tabs, stats = [], [], [], []
    observed = text_value(data.get("generated_at"), "")[:16].replace("T", " ")
    for i, name in enumerate(["全部", *owners]):
        subset = [item for item in rows if not i or item["_org"] == i]
        counts = _public_project_counts(subset)
        key = f"projects-owner-{i}"
        radios.append(f'<input type="radio" name="projects-owner" id="{key}"{" checked" if not i else ""}>')
        filters.append(f'<label for="{key}">{html_text(name)}<small>{len(subset)}</small></label>')
        stats.append(
            f'<div class="projects-stats" data-summary="{i}">'
            f'<span>PR <strong>{counts["total_open_prs"]}</strong></span>'
            f'<span>Issue <strong>{counts["total_open_issues"]}</strong></span>'
            f'<time title="数据观测时间">{html_text(observed)}</time></div>'
        )
        rules.extend([
            f'#{key}:checked ~ .projects-owner [for="{key}"] {{ color: var(--color-primary); border-color: currentColor; background: var(--color-background); }}',
            f'#{key}:focus-visible ~ .projects-owner [for="{key}"] {{ outline: 2px solid currentColor; }}',
            f'#{key}:checked ~ * [data-summary]:not([data-summary="{i}"]) {{ display: none; }}',
        ])
        if i:
            rules.append(f'#{key}:checked ~ * [data-org]:not([data-org="{i}"]) {{ display: none; }}')

    # Go's HTML widget has no native bookmark header. Mount the same protected
    # control exactly once in the toolbar, outside the switchable summaries.
    if audience == "private" and allow_controls:
        filters.append(
            '<span class="projects-refresh"><iframe title="项目手动刷新" '
            f'src="{html_text(PROJECT_CONTROL)}"></iframe></span>'
        )

    for i, title in enumerate(("最近提交", "PR-issue", "分类", "一览表")):
        key = f"projects-view-{i}"
        target = ".projects-table-wrap" if i == 3 else f".projects-section-{i}"
        radios.append(f'<input type="radio" name="projects-view" id="{key}"{" checked" if not i else ""}>')
        tabs.append(f'<label for="{key}">{title}</label>')
        rules.extend([
            f'#{key}:checked ~ .projects-views [for="{key}"] {{ color: var(--color-primary); border-color: currentColor; }}',
            f'#{key}:focus-visible ~ .projects-views [for="{key}"] {{ outline: 2px solid currentColor; }}',
            f'#{key}:checked ~ {target} {{ display: block; }}',
        ])

    def listing(items: list[dict[str, Any]], heading: str = "") -> str:
        parts = []
        for i in range(len(owners) + 1):
            n = sum(1 for item in items if not i or item["_org"] == i)
            if heading and n:
                parts.append(f'<h3 data-summary="{i}">{html_text(heading)} · {n}</h3>')
            elif not heading and not n:
                parts.append(f'<p data-summary="{i}">暂无待处理的 PR 或 Issue</p>')
        parts.append('<div class="projects-grid">')
        for item in items:
            name = html_text(item["name"])
            url = safe_external_url(item.get("html_url"))
            link = f'<a href="{html_text(url)}" title="{name}" target="_blank" rel="noreferrer">{name}</a>' if url else name
            version = version_display(item.get("version"))
            metrics = []
            for label, field in (("PR", "open_prs"), ("Issue", "open_issues")):
                count = int(item.get(field) or 0)
                metrics.append(f"<b>{label} {count}</b>" if count else f"{label} 0")
            if version != "—":
                metrics.append(html_text(version))
            pushed = safe_date(item.get("pushed_at") or item.get("updated_at"))
            parts.append(
                f'<div class="projects-repo" data-org="{item["_org"]}">{link}'
                f'{_repo_detail_popover_button(item["_detail"])}'
                f'{labels(item["_annotation"])}'
                f'<small>{" · ".join(metrics)}</small><time>{html_text(pushed)}</time></div>'
            )
        return "".join(parts) + "</div>"

    grouped_rows: dict[str, list] = {}
    for item in sorted_repos(board, "name"):
        heading = item["_annotation"].category if reviewed else display_category(item)
        grouped_rows.setdefault(heading, []).append(item)
    if reviewed:
        order = sorted(grouped_rows, key=lambda h: (h == "待归类", -len(grouped_rows[h]), h))
        categories = "".join(
            f'<div data-group="{html_text(h)}">{listing(grouped_rows[h], h)}</div>' for h in order
        )
    else:
        original = [CATEGORY_LABELS[key] for key in CATEGORY_ORDER]
        categories = "".join(listing(grouped_rows[h], h) for h in original if h in grouped_rows)
    source = (
        f'<style>{"".join(rules)}</style><div class="projects-board">{"".join(radios)}'
        f'<div class="projects-owner" role="group" aria-label="GitHub 组织">{"".join(filters + stats)}</div>'
        f'{FILTERS if reviewed else ""}'
        f'<div class="projects-views" role="group" aria-label="项目视图">{"".join(tabs)}</div>'
        f'<div class="projects-section projects-section-0">{listing(sorted_repos(board, "recent"))}</div>'
        f'<div class="projects-section projects-section-1">{listing(sorted_repos(board, "triage"))}</div>'
        f'<div class="projects-section projects-section-2">{categories}</div>'
        f'{make_table_widget(board, audience=audience, grouped=True)["source"]}</div>'
    )
    return {"type": "html", "title": "项目概览", "source": source}


def build_projects_page(
    data: dict[str, Any],
    *,
    page_name: str = PAGE_NAME,
    audience: Audience = "private",
    allow_controls: bool = True,
) -> dict[str, Any]:
    """Build a private page, or project full data at the public trust boundary."""

    if audience not in {"private", "public"}:
        raise ValueError("audience must be `private` or `public`")
    render_data = project_public_inventory(data) if audience == "public" else data

    owners = list(dict.fromkeys(owner for item in repositories(render_data) if (owner := repository_owner(item))))
    if len(owners) > 1:
        widget = _multi_owner_widget(render_data, owners, audience, allow_controls=allow_controls)
        return {"name": page_name, "slug": PAGE_SLUG, "columns": [{"size": "full", "widgets": [widget]}]}

    page = {
        "name": page_name,
        "slug": PAGE_SLUG,
        "columns": [
            {"size": "small", "widgets": [{"type": "bookmarks", "title": "概览", "groups": make_overview_groups(render_data)}]},
            {
                "size": "full",
                "widgets": [
                    {
                        "type": "group",
                        "widgets": [
                            make_sort_widget(render_data, "最近提交", "recent"),
                            make_sort_widget(render_data, "PR-issue", "triage"),
                            make_categories_widget(render_data),
                            make_table_widget(render_data, audience=audience),
                        ],
                    }
                ],
            },
        ],
    }
    if audience == "private" and allow_controls:
        page["columns"][0]["widgets"][0]["header-controls-url"] = PROJECT_CONTROL
    return page


def dump_yaml(value: Any) -> str:
    import yaml

    return yaml.safe_dump(value, sort_keys=False, allow_unicode=True, width=120)
