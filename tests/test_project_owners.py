"""Cross-organization identities, projections and scheduled refreshes."""
import json

import pytest
import yaml
from click.testing import CliRunner

from chatglance import project_inventory as inventory, refresh
from chatglance.cli import main
from chatglance.portable import portable_settings
from chatglance.projects import build_projects_page
from test_refresh import runtime


def row(owner, name="Tools", private=False, prs=1):
    return dict(name=name, full_name=f"{owner}/{name}", private=private, open_prs=prs,
                html_url=f"https://github.com/{owner}/{name}")


def fake_provider(monkeypatch, calls):
    def listing(owner, **kw):
        calls.append((owner, kw))
        return [row(owner)]
    monkeypatch.setattr(inventory, "run_chatgh_repo_list", listing)
    monkeypatch.setattr(inventory, "resolve_token", lambda *a: None)
    monkeypatch.setattr(inventory, "make_github_fetcher", lambda **kw: lambda *a: None)


def test_collect_multiple_owners(tmp_path, monkeypatch):
    calls = []
    fake_provider(monkeypatch, calls)
    out = tmp_path / "repos.json"
    result = CliRunner().invoke(main, ["projects", "collect", "--owner", "ChatArch, OmniCAS,chatarch",
                                       "--limit", "20", "--output", str(out)])
    assert result.exit_code == 0, result.output
    assert [(o, kw["limit"]) for o, kw in calls] == [("ChatArch", 20), ("OmniCAS", 20)]
    data = json.loads(out.read_text())
    assert data["source"]["owner"] == "ChatArch,OmniCAS"
    assert data["counts"]["visible_repos"] == data["counts"]["total_open_prs"] == 2
    assert [r["full_name"] for r in data["repositories"]] == ["ChatArch/Tools", "OmniCAS/Tools"]
    assert portable_settings(environ={"CHATGLANCE_PROJECTS_OWNER": "A,b,a"})["owner"] == "A,b"


@pytest.mark.parametrize("owner", ["A,,B", "A/B", "A,../B", "A, -x", "A,B\nX"])
def test_bad_owner_fails_before_collection(tmp_path, monkeypatch, owner):
    calls = []
    fake_provider(monkeypatch, calls)
    with pytest.raises(ValueError):
        inventory.refresh_project_inventory(output_path=tmp_path / "x", options=inventory.RefreshOptions(owner=owner))
    assert calls == []


def test_baseline_docs_and_tree_probes_are_owner_scoped():
    probes = []
    project = '[project]\nname="example"\n[project.scripts]\nexample="example:main"'
    data = inventory.build_project_inventory(
        [row("OmniCAS"), row("ChatArch"), row("ChatArch", "Second"), row("OmniCAS", "Second")],
        owner="ChatArch,OmniCAS", workers=1,
        baseline_inventory={"repositories": [
            {"name": "tools", "category": "service/app", "web": {"kind": "app", "url": "https://one.example.org"}},
            {"name": "Tools", "full_name": "omnicas/Tools", "category": "docs/site"},
        ]}, fetcher=lambda repo, path: project if repo.endswith("/Second") else None,
        pypi_fetcher=lambda *a: None, actual_cli_tree_fetcher=lambda *a: probes.append(a) or "example")
    other, original, first, second = data["repositories"]
    assert original["web"]["kind"] == "app" and "web" not in other
    assert original["docs"] and not other["docs"]
    assert original["category"] == "service/app" and other["category"] == "docs/site"
    assert len(probes) == 1 and "actual_tree" in first["cli"] and "actual_tree" not in second["cli"]


def test_cached_trees_and_reports_do_not_collide():
    previous, current = {"repositories": []}, {"repositories": []}
    for owner in ("ChatArch", "OmniCAS"):
        item = dict(row(owner), version={"value": "1"}, cli={"commands": ["tools"]})
        current["repositories"].append(item)
        previous["repositories"].append(dict(item, cli={**item["cli"], "actual_tree": {"status": "ok", "marker": owner}}))
    refresh._preserve_same_version_trees(current, previous)
    assert [r["cli"]["actual_tree"]["marker"] for r in current["repositories"]] == ["ChatArch", "OmniCAS"]
    report = refresh._cli_report(current)
    assert "ChatArch/Tools" in report and "OmniCAS/Tools" in report


def test_guest_filters_are_derived_after_projection():
    data = {"source": {"owner": "ChatArch,OmniCAS,Hidden"}, "repositories": [
        row("ChatArch"), row("OmniCAS", prs=0), row("OmniCAS", "Secret", True, 93),
        row("Hidden", "Unclear", None), row("Hidden", "Private", True),
    ]}
    public = yaml.safe_dump(build_projects_page(data, audience="public"), allow_unicode=True)
    private = yaml.safe_dump(build_projects_page(data), allow_unicode=True)
    for text in (public, private):
        assert "projects-owner" in text
        assert "ChatArch/Tools" in text and "OmniCAS/Tools" in text
        assert all(title in text for title in ("最近提交", "PR-issue", "分类", "一览表"))
    for marker in ("Hidden", "Secret", "Unclear", "项目手动刷新", "projects-visibility-badge"):
        assert marker in private and marker not in public


def test_scheduled_refresh_uses_snapshot_and_keeps_last_good_on_partial_failure(runtime, monkeypatch):
    calls = []
    fake_provider(monkeypatch, calls)
    monkeypatch.setattr("chatglance.portable.portable_settings", lambda: {"owner": ""})
    monkeypatch.setattr(refresh, "validate_glance_config", lambda *a: None)
    path = runtime / "data/chatarch-projects.json"
    path.write_text(json.dumps({"source": {"owner": "ChatArch,OmniCAS"}, "repositories": []}))
    result = refresh.refresh_runtime(runtime, ["projects"], scheduled=True, restart=False)
    assert result["ok"] and result["published"] and not result["reset_execution"]
    assert [o for o, _ in calls] == ["ChatArch", "OmniCAS"]
    saved = path.read_bytes()
    monkeypatch.setattr(inventory, "run_chatgh_repo_list", lambda owner, **kw: [row(owner)] if owner == "ChatArch" else [])
    failed = refresh.refresh_runtime(runtime, ["projects"], scheduled=True, restart=False)
    assert not failed["published"] and not failed["ok"] and path.read_bytes() == saved


def test_private_only_owner_omitted_and_one_visible_organization_keeps_legacy_layout():
    data = {"repositories": [row("ChatArch", private=True), row("OmniCAS"),
                             dict(row("Elsewhere"), visibility="internal")]}
    page = build_projects_page(data, audience="public")
    assert len(page["columns"]) == 2
    assert page["columns"][0]["widgets"][0]["groups"][0]["links"][0]["url"] == "https://github.com/OmniCAS"
    assert "ChatArch" not in str(page) and "Elsewhere" not in str(page)


def test_instance_multi_owner_never_resolves_a_different_token(tmp_path, monkeypatch):
    calls = []
    fake_provider(monkeypatch, calls)
    monkeypatch.setattr(inventory, "resolve_token", lambda *a: pytest.fail("instance token scope escaped"))
    inventory.refresh_project_inventory(output_path=tmp_path / "out", options=inventory.RefreshOptions(
        owner="Example,Another", strict_token=True, github_token="synthetic"))
    assert [kw["token"] for _, kw in calls] == ["synthetic", "synthetic"]


@pytest.mark.parametrize("rows", [[row("A"), row("a")], [{"name": "Ambiguous"}], [row("Outside")]])
def test_invalid_or_duplicate_identity_rejected_before_enrichment(rows):
    with pytest.raises(ValueError):
        inventory.build_project_inventory(rows, owner="A,B", fetcher=lambda *a: pytest.fail("unexpected read"))

def test_multi_owner_refresh_is_in_html_only_when_authenticated_controls_allowed():
    data = {"repositories": [row("ChatArch"), row("OmniCAS")]}
    widget = build_projects_page(data)["columns"][0]["widgets"][0]
    assert widget["type"] == "html"
    assert widget["source"].count('src="/_chatglance/reset-policy/pages/?page=projects&amp;view=icon"') == 1
    assert 'title="项目手动刷新"' in widget["source"]
    assert "header-controls-url" not in widget
    for kwargs in ({"audience": "public"}, {"allow_controls": False}):
        page = build_projects_page(data, **kwargs)
        assert "<iframe" not in str(page) and "reset-policy" not in str(page)
