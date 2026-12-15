"""A reviewed repository catalog may only annotate rows already visible to this viewer."""

import json

import pytest

from chatglance.workbench_pages import content


def render(root, entries, *, signed=False):
    (root / "config").mkdir(exist_ok=True)
    (root / "data").mkdir(exist_ok=True)
    rows = [
        dict(name="Demo", full_name=f"{org}/Demo", private=secret,
             html_url=f"https://github.com/{org}/Demo", description="original")
        for org, secret in [("ChatArch", False), ("Lab", False), ("Hidden", True)]
    ]
    (root / "data/chatarch-projects.json").write_text(json.dumps({"repositories": rows}))
    path = root / "config/project-catalog.json"
    if not path.is_symlink():
        path.write_text(entries if isinstance(entries, str) else json.dumps(entries))
    return content(root, "projects", authenticated=signed)


def note(group="开发工具", **changes):
    return dict(dict(category=group, tags=["工具"], summary="说明", public=True), **changes)


def test_same_name_and_guest_scope(tmp_path):
    entries = {
        "chatarch/Demo": note("模板与脚手架", tags=["模板", "占位"], summary="仅预留命令入口"),
        "Lab/Demo": note("数学研究", tags=["代数"]),
        "Hidden/Demo": note("PrivateTopic", tags=["PrivateTag"]),
        "Unlisted/Other": note("UnlistedGroup"),
    }
    guest = render(tmp_path, entries)
    assert "占位" in guest and "仅预留命令入口" in guest and "代数" in guest
    assert "模板与脚手架 · 1" in guest and "数学研究 · 1" in guest
    assert "Private" not in guest and "UnlistedGroup" not in guest
    assert 'data-catalog' in guest
    signed = render(tmp_path, entries, signed=True)
    assert "PrivateTopic" in signed and "PrivateTag" in signed
    assert "UnlistedGroup" not in signed
    assert signed.count('title="项目手动刷新"') == 1


def test_publication_requires_separate_explicit_approval(tmp_path):
    entries = {"Lab/Demo": note("owner-only", public=False), "ChatArch/Demo": note("internal", public="yes")}
    guest = render(tmp_path, entries)
    assert "owner-only" not in guest and "internal" not in guest
    assert "owner-only" in render(tmp_path, entries, signed=True)


def test_escape_annotations_keep_new_repositories_and_refresh_classification(tmp_path):
    entries = {"Lab/Demo": note("<b>代数</b>", tags=['a"b', "工具"], summary="<img src=x>")}
    guest = render(tmp_path, entries)
    assert "&lt;b&gt;代数&lt;/b&gt;" in guest and "a&quot;b" in guest
    assert "&lt;img src=x&gt;" in guest and "<img src=x>" not in guest
    assert "待归类" in guest and "ChatArch/Demo" in guest
    assert "新分类" in render(tmp_path, {"Lab/Demo": note("新分类")})


@pytest.mark.parametrize("entries", ["{", [], {"Demo": note()}, {"ChatArch/Demo": note(tags="bad")}])
def test_invalid_or_unscoped_catalog_preserves_default_board(tmp_path, entries):
    page = render(tmp_path, entries)
    assert 'data-catalog' not in page and "ChatArch/Demo" in page


def test_no_catalog_symlinks(tmp_path):
    render(tmp_path, {})
    target = tmp_path / "metadata"
    target.write_text(json.dumps({"ChatArch/Demo": note("unsafe")}))
    link = tmp_path / "config/project-catalog.json"
    link.unlink()
    link.symlink_to(target)
    assert "unsafe" not in render(tmp_path, {}, signed=True)


def test_ambiguous_publication_and_too_deep_json(tmp_path):
    records = {"ChatArch/Demo": note("stale"), "chatarch/DEMO": note("secret", public=False)}
    for signed in (False, True):
        assert 'data-catalog' not in render(tmp_path, records, signed=signed)
    duplicate = '{"ChatArch/Demo":{"category":"hidden","public":false,"public":true}}'
    assert 'data-catalog' not in render(tmp_path, duplicate)
    assert 'data-catalog' not in render(tmp_path, "[" * 10000 + "]" * 10000)


def test_placeholder_only_on_chatarch_and_descriptions_labelled(tmp_path):
    page = render(tmp_path, {"Lab/Demo": note(tags=["模板", "占位", "模板"])})
    assert 'data-tag>占位' not in page and 'class="catalog-placeholder"' not in page
    assert 'data-tag>模板' in page and 'GitHub 原描述 · original' in page
