"""Release, documentation and workflow contracts."""

from pathlib import Path
import re

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib
import yaml
from click.testing import CliRunner

from chatglance.cli import main
from chatglance.project_catalog import load_catalog
from chatglance.resource_subscriptions import load_resource_config
from chatglance.workbench_mode import workbench_config


ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "docs" / "site"
URL = "https://arch.gh.wzhecnu.cn/ChatGlance/"


def test_release_metadata_and_changelog():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert project["urls"]["Documentation"] == URL
    assert project["requires-python"] == ">=3.10"
    extras = project["optional-dependencies"]
    assert "ChatServe>=0.2.2,<0.3" in extras["server"]
    assert "chatlogin[web]>=0.2.2,<0.3" in extras["web"]
    assert "httpx>=0.27,<1" in extras["dev"]
    docs_deps = extras["docs"]
    for requirement in ("mkdocs>=1.6,<2", "mkdocs-material>=9.5,<10", "mkdocs-static-i18n>=1.2,<2", "mike>=2,<3"):
        assert requirement in docs_deps
    changelog = (ROOT / "CHANGELOG.md").read_text()
    assert changelog.startswith("# Changelog\n\n## Unreleased\n")
    assert "## 0.5.10 - 2026-12-26\n" in changelog
    assert "## 0.5.9 - 2026-12-26\n" in changelog
    assert "## 0.5.8 - 2026-12-26\n" in changelog
    assert "## 0.5.7 - 2026-12-16\n" in changelog
    assert "## 0.5.6 - 2026-12-16\n" in changelog
    assert "## 0.5.5 - 2026-12-15\n" in changelog
    assert "## 0.2.0 - 2026-10-06\n" in changelog
    assert "## 0.1.20 - 2026-10-05\n" in changelog
    assert "## 0.1.19 - 2026-10-01\n" in changelog
    assert "\n## 0.1.18 - 2026-09-24\n" in changelog


def test_site_config_bilingual_and_matched_pages():
    assert "/site/" in (ROOT / ".gitignore").read_text().splitlines()

    class SymbolicLoader(yaml.SafeLoader):
        pass

    SymbolicLoader.add_multi_constructor("tag:yaml.org,2002:python/name:", lambda loader, suffix, node: suffix)
    SymbolicLoader.add_constructor("!ENV", lambda loader, node: loader.construct_sequence(node)[1])
    config = yaml.load((ROOT / "mkdocs.yml").read_text(), Loader=SymbolicLoader)
    assert config["site_url"] == URL
    assert config["docs_dir"] == "docs/site"
    assert config["theme"]["name"] == "material"
    plugins = config["plugins"]
    i18n = next(item["i18n"] for item in plugins if isinstance(item, dict) and "i18n" in item)
    assert i18n["docs_structure"] == "suffix"
    assert i18n["fallback_to_default"] is False
    assert [language["locale"] for language in i18n["languages"]] == ["zh", "en"]
    assert {"attr_list", "md_in_html"}.issubset({extension for extension in config["markdown_extensions"] if isinstance(extension, str)})
    assert any("emoji" in str(extension) for extension in config["markdown_extensions"])
    chinese = {page.name for page in SITE.glob("*.md") if not page.name.endswith(".en.md")}
    english = {page.name.removesuffix(".en.md") + ".md" for page in SITE.glob("*.en.md")}
    assert chinese == english and {"index.md", "quickstart.md", "cli.md", "projects.md", "operations.md", "architecture.md", "workbench.md"} <= chinese
    for page in SITE.glob("*.md"):
        text = page.read_text(encoding="utf-8")
        assert not re.search(r"/home/[^\s`]+|__PRIVATE_HOST_SENTINEL__", text)
    for page in ("index.md", "index.en.md", "projects.md", "projects.en.md"):
        content = (SITE / page).read_text(encoding="utf-8")
        assert "ChatArch/glance" in content or page.startswith("index")
    assert not (SITE / "CNAME").exists()


def test_bilingual_workbench_examples_load_without_credentials(tmp_path):
    config = tmp_path / "config"
    config.mkdir()
    for filename in ("workbench.md", "workbench.en.md"):
        doc = (SITE / filename).read_text(encoding="utf-8")
        settings, annotations = re.findall(r"```json\n(.*?)\n```", doc, re.S)
        (config / "workbench.json").write_text(settings, encoding="utf-8")
        (config / "project-catalog.json").write_text(annotations, encoding="utf-8")
        note = load_catalog(tmp_path, authenticated=False)["chatarch/example"]
        assert note.category == "模板与脚手架" and "占位" in note.tags
        workbench = workbench_config(tmp_path)
        assert workbench and "account-limits" in workbench["modules"]
        assert "account-limits" in workbench["refresh_pages"]
        [sources] = re.findall(r"```yaml\n(.*?)\n```", doc, re.S)
        inventory = config / "resource-subscriptions.yml"
        inventory.write_text(sources, encoding="utf-8")
        assert load_resource_config(inventory) == [
            {"id": "xmrth", "type": "chatclash-xmrth", "enabled": True, "ssh_host": "quota.example"}
        ]


def test_segmented_cli_pages_use_real_command_nodes():
    actual = CliRunner().invoke(main, ["--tree-brief"])
    assert actual.exit_code == 0
    for filename in ("cli.md", "cli.en.md"):
        sections = re.findall(r"```text\n(.*?)\n```", (SITE / filename).read_text(encoding="utf-8"), re.S)
        assert len(sections) == 3
        for section in sections:
            for line in section.splitlines()[1:]:
                command = line.split("── ", 1)[-1].strip()
                assert command in actual.output, command


def test_docs_workflows_build_and_preserve_preview():
    ci = (ROOT / ".github/workflows/ci.yml").read_text()
    assert ".[dev,docs,aliyun,web,server]" in ci and "mkdocs build --strict" in ci
    assert ci.index("--force-reinstall --no-deps dist/*.whl") < ci.index("from chatserve.integration import")
    assert ci.index("python -m build") < ci.index("--force-reinstall --no-deps dist/*.whl") < ci.index("chatglance --version")
    preview = (ROOT / ".github/workflows/preview-docs.yml").read_text()
    deploy = (ROOT / ".github/workflows/deploy-docs.yml").read_text()
    preview_event = yaml.load(preview, Loader=yaml.BaseLoader)["on"]
    deploy_event = yaml.load(deploy, Loader=yaml.BaseLoader)["on"]
    assert "pull_request" in preview_event and "workflow_run" in deploy_event
    assert deploy_event["workflow_run"]["workflows"] == ["CI"]
    for workflow in (preview, deploy):
        assert ".[docs]" in workflow
        assert "mkdocs build --strict" in workflow
        assert "permissions:" in workflow and "contents: write" in workflow
        assert "keep_files: true" in workflow
        assert "gh-pages" in workflow
        assert "group: chatglance-gh-pages" in workflow and "cancel-in-progress: false" in workflow
    assert "destination_dir: dev" in preview
    assert "pull-requests: write" in preview
    assert "github.event.pull_request.head.repo.full_name == github.repository" in preview
    assert URL + "dev/" in preview
    assert "CHATGLANCE_DOCS_SITE_URL" in preview
    assert "github.paginate(github.rest.issues.listComments" in preview
    assert "destination_dir: ." in deploy
    assert "branches: [main]" in deploy
    assert "github.event.workflow_run.conclusion == 'success'" in deploy
    assert "github.event.workflow_run.event == 'push'" in deploy
    assert "ref: ${{ github.event.workflow_run.head_sha }}" in deploy


def test_readmes_link_docs_without_claiming_publication():
    for filename in ("README.md", "README.en.md"):
        text = (ROOT / filename).read_text(encoding="utf-8")
        assert URL in text
        assert "0.1.10" not in text
