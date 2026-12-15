"""Optional operator-reviewed annotations for the snapshot-backed project board."""
from __future__ import annotations

from dataclasses import dataclass
from html import escape
import json
from pathlib import Path
import re


@dataclass(frozen=True)
class Annotation:
    category: str
    tags: tuple[str, ...] = ()
    summary: str = ""


def _text(value: object, limit: int) -> bool:
    return isinstance(value, str) and 0 < len(value) <= limit and value.strip() == value and value.isprintable()


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    # A renamed or duplicated record must not revive an older publication flag.
    fields: dict[str, object] = {}
    for key, value in pairs:
        key = key.lower()
        fields[key] = None if key in fields else value
    return fields


def load_catalog(root: Path, *, authenticated: bool) -> dict[str, Annotation]:
    """Ignore unreviewed, ambiguous or invalid entries. Never expand the set of visible rows."""
    path = root / "config/project-catalog.json"
    try:
        if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
            return {}
        records = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_fields)
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(records, dict):
        return {}
    result = {}
    for full_name, note in records.items():
        if not isinstance(note, dict) or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", full_name):
            continue
        if not authenticated and note.get("public") is not True:
            continue
        category, tags, summary = note.get("category"), note.get("tags", []), note.get("summary", "")
        if not _text(category, 32) or not isinstance(tags, list) or len(tags) > 8:
            continue
        if not all(_text(tag, 24) for tag in tags) or (summary != "" and not _text(summary, 240)):
            continue
        if not full_name.startswith("chatarch/"):
            tags = [tag for tag in tags if tag != "占位"]
        result[full_name] = Annotation(category, tuple(dict.fromkeys(tags)), summary)
    return result


def labels(note: Annotation | None, *, compact: bool = False) -> str:
    if not isinstance(note, Annotation):
        return ""
    parts = [f'<span class="catalog-category">{escape(note.category)}</span>']
    for tag in note.tags:
        style = ' class="catalog-placeholder"' if tag == "占位" else ""
        parts.append(f'<span data-tag{style}>{escape(tag)}</span>')
    intro = "" if compact or not note.summary else f'<span class="catalog-summary">{escape(note.summary)}</span>'
    return f'{intro}<span class="catalog-labels">{"".join(parts)}</span>'


FILTERS = """<div class="catalog-tools" data-catalog hidden>
<input type="search" placeholder="搜索仓库、用途或标签" aria-label="搜索仓库、用途或标签">
<select aria-label="按用途筛选"></select>
<select aria-label="按标签筛选"></select>
<button type="button" class="catalog-shortcut" aria-pressed="false" title="只有包骨架、设计方案或极简示例，尚无主要功能" hidden>占位</button>
<output aria-live="polite"></output>
<button type="button" class="catalog-clear" hidden>清除筛选</button>
</div>"""
