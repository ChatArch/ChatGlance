"""Exercise rotation only inside synthetic runtimes. All fixtures are disposable."""

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path

from click.testing import CliRunner
import pytest

from chatglance.backup_rotation import rotate_backups
from chatglance.cli import main
from chatglance.refresh import RefreshError, _publish, _refresh_lock


NOW = datetime(2026, 12, 26, 8, tzinfo=timezone(timedelta(hours=8)))
CUTOFF = NOW.astimezone(timezone.utc) - timedelta(days=7)
OUTPUTS = (
    "config/glance.yml", "data/account-limits.json", "data/account-limits-page.yml",
    "data/server-status.json", "data/server-page.yml", "private/server-last-good.json",
    "data/chatarch-projects.json", "data/projects-page.yml", "data/project-cli-tree-report.tsv",
    "data/site-services.json", "data/site-services-page.yml",
)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    runtime = tmp_path.resolve() / "runtime"
    (runtime / "config/backups").mkdir(parents=True)
    return runtime


def legacy(root: Path, stamp: datetime = CUTOFF) -> Path:
    path = root / "config/backups" / stamp.strftime("glance.yml.%Y%m%dT%H%M%SZ.bak")
    path.write_bytes(b"legacy")
    path.chmod(0o600)
    return path


def publication(root: Path, stamp: datetime = CUTOFF, keys=OUTPUTS) -> Path:
    folder = root / "config/backups" / stamp.strftime("refresh-%Y%m%dT%H%M%S%fZ")
    folder.mkdir(mode=0o700)
    # A newly published file has no previous copy. Keep the index gap.
    manifest = {key: None if i == 1 else str(i) for i, key in enumerate(keys)}
    for name in manifest.values():
        if name is not None:
            (folder / name).write_bytes(b"sample")
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (folder / "manifest.json").chmod(0o644)
    return folder


def test_preview_exact_utc_boundary_copy2_mtime_apply_and_repeat(root: Path) -> None:
    old = publication(root)
    bak = legacy(root)
    later = publication(root, CUTOFF + timedelta(microseconds=1))
    future = legacy(root, CUTOFF + timedelta(days=8))
    previous_day = legacy(root, CUTOFF - timedelta(days=1))
    size = sum(p.stat().st_size for p in old.iterdir()) + bak.stat().st_size + previous_day.stat().st_size
    for path in (old, bak, *old.iterdir()):
        os.utime(path, (NOW.timestamp(), NOW.timestamp()))
    for path in (later, future, *later.iterdir()):
        os.utime(path, (1, 1))
    expected = dict(applied=False, retention_days=7, eligible=3, eligible_bytes=size, removed=0,
                    removed_bytes=0, kept=2, skipped=0)
    assert rotate_backups(root, now=NOW) == expected
    assert old.is_dir() and bak.exists() and previous_day.exists()
    assert rotate_backups(root, apply=True, now=NOW) == {
        **expected, "applied": True, "removed": 3, "removed_bytes": size,
    }
    assert set((root / "config/backups").iterdir()) == {later, future}
    assert rotate_backups(root, apply=True, now=NOW) == {
        **expected, "applied": True, "eligible": 0, "eligible_bytes": 0,
    }


@pytest.mark.parametrize("days", [0, -1, True, 1.5, "1"])
def test_invalid_retention_never_removes_backups(root, days):
    backup = legacy(root)
    with pytest.raises(ValueError):
        rotate_backups(root, retention_days=days, apply=True, now=NOW)
    assert backup.exists()


@pytest.mark.parametrize("name", [
    "glance.yml.20261015T042015Z.bak.keep", "Glance.yml.20261015T042015Z.bak",
    "glance.yml.20261015T04201Z.bak", "glance.yml.20260931T042015Z.bak",
    "other.yml.20261015T042015Z.bak", "refresh-20261015T042015000000Z",
])
def test_wrong_name_or_file_in_place_of_directory(root, name):
    entry = root / "config/backups" / name
    entry.write_bytes(b"keep")
    assert rotate_backups(root, apply=True, now=NOW)["skipped"] == 1
    assert entry.read_bytes() == b"keep"


@pytest.mark.parametrize("name", [
    "cloudreve-20261109-032956", "before-image-domain-20261015", "guanghua-20261015-023443-245857",
    "refresh-20261015T042015Z", "refresh-20261015T04201500000Z", "refresh-20261015T0420150000000Z",
    "refresh-20261015T042015000000z", "Refresh-20261015T042015000000Z",
    "refresh-20261315T042015000000Z", "glance.yml.20261015T042015Z.bak",
])
def test_other_directories_are_never_deleted_even_with_a_valid_manifest(root, name):
    folder = publication(root).rename(root / "config/backups" / name)
    assert rotate_backups(root, apply=True, now=NOW)["skipped"] == 1
    assert (folder / "0").read_bytes() == b"sample"


@pytest.mark.parametrize("content", [
    b'{"data/server-status.json":"0","data/server-status.json":"0"}',
    b'{"data/server-status.json":"0","data/projects-page.yml":"0"}',
    b'{"data/server-status.json":0}', b'{"data/server-status.json":"00"}',
    b'{"data/server-status.json":"../0"}', b'{"data/server-status.json":"1"}',
    b'{"../data/server-status.json":"0"}', b'{', b'{}', b'[]', b'\xff',
])
def test_malformed_or_ambiguous_manifest_skips_entire_directory(root, content):
    folder = publication(root, keys=["data/server-status.json"])
    (folder / "manifest.json").write_bytes(content)
    result = rotate_backups(root, apply=True, now=NOW)
    assert result["skipped"] == 1 and result["removed"] == 0
    assert (folder / "0").read_bytes() == b"sample"
    assert (folder / "manifest.json").read_bytes() == content


@pytest.mark.parametrize("protected", [
    "config/server-inventory.yml", "config/resource-subscriptions.yml",
    "private/server-notes.json", "private/unknown.json",
])
def test_special_deployment_restore_points_and_unrelated_runtime_files_survive(root, protected):
    folder = publication(root, keys=[protected, "data/projects-page.yml", "config/glance.yml"])
    originals = [root / name for name in ("config/glance.yml", "private/managed-backups/f/rollback.json",
                                         "private/refresh-history/latest.json", "private/server-last-good.json")]
    for original in originals:
        original.parent.mkdir(parents=True, exist_ok=True)
        original.write_bytes(b"keep")
    legacy(root)
    result = rotate_backups(root, apply=True, now=NOW)
    assert result["removed"] == result["skipped"] == 1
    assert (folder / "2").read_bytes() == b"sample"
    assert all(p.read_bytes() == b"keep" for p in originals)


@pytest.mark.parametrize("change", ["missing", "extra", "nested", "fifo", "copy-link", "manifest-link",
                                     "copy-hardlink", "manifest-hardlink", "folder-link", "bak-link", "bak-hardlink"])
def test_links_incomplete_groups_and_extra_members_are_not_followed_or_partially_deleted(root, change):
    sentinel = root.parent / "outside"
    sentinel.write_bytes(b"keep")
    if change.startswith("bak"):
        target = legacy(root)
    else:
        folder = publication(root)
        target = folder / ("manifest.json" if change.startswith("manifest") else "0")
    if change == "folder-link":
        folder.symlink_to(folder.rename(root.parent / "elsewhere"), target_is_directory=True)
    elif change == "nested":
        (folder / "1").mkdir()
    elif change == "extra":
        (folder / "1").write_bytes(b"extra")
    elif change == "missing":
        (folder / "manifest.json").unlink()
    elif change == "fifo":
        target.unlink()
        os.mkfifo(target)
    else:
        saved = target.rename(root.parent / "saved")
        if change.endswith("-hardlink"):
            os.link(saved, target)
        else:
            target.symlink_to(saved)
    result = rotate_backups(root, apply=True, now=NOW)
    assert result["removed"] == 0 and result["skipped"] == 1 and result["eligible_bytes"] == 0
    assert sentinel.read_bytes() == b"keep" and target.exists()
    if not change.startswith("bak"):
        assert (folder / "2").read_bytes() == b"sample"


@pytest.mark.parametrize("part", [".", "config", "config/backups"])
def test_refuse_symlinked_backup_ancestry(root, part):
    legacy(root)
    parent = root / part
    parent.symlink_to(parent.rename(root.parent / "elsewhere"), target_is_directory=True)
    with pytest.raises(ValueError):
        rotate_backups(root, apply=True, now=NOW)
    assert len(list((root / "config/backups").iterdir())) == 1


@pytest.mark.parametrize("target", ["legacy", "0", "manifest.json"])
def test_foreign_file_owner_skips_whole_entry(root, monkeypatch, target):
    entry = legacy(root) if target == "legacy" else publication(root)
    member = entry if target == "legacy" else entry / target
    stat = os.stat

    def simulate_foreign_file(path, *args, **kwargs):
        info = stat(path, *args, **kwargs)
        if path == member.name and kwargs.get("dir_fd") is not None:
            fields = list(info)
            fields[4] = info.st_uid + 1
            return os.stat_result(fields)
        return info

    with monkeypatch.context() as patch:
        patch.setattr(os, "stat", simulate_foreign_file)
        result = rotate_backups(root, apply=True, now=NOW)
    assert result["skipped"] == 1 and not result["removed"] and member.exists()
    if entry.is_dir():
        assert (entry / "2").read_bytes() == b"sample"


def test_real_publisher_and_aging_manifest_access_times(root):
    stage = root / "stage"
    stage.mkdir()
    current = root / "config/glance.yml"
    current.write_text("before", encoding="utf-8")
    new_file = root / "data/account-limits.json"
    backup = Path(_publish(root, stage, {current: "after", new_file: "{}"}))
    # Listing this directory or reading the manifest may update atime on Linux.
    for path in (backup, backup / "manifest.json"):
        os.utime(path, (1, 1))
    later = datetime.now(timezone.utc) + timedelta(days=8)
    result = rotate_backups(root, apply=True, now=later)
    assert result["removed"] == 1 and not backup.exists()
    assert current.read_text(encoding="utf-8") == "after"
    assert new_file.read_text(encoding="utf-8") == "{}"


def test_missing_backup_directory_is_not_created_and_invalid_directory_is_refused(tmp_path):
    base = tmp_path.resolve() / "unused"
    assert rotate_backups(base, now=NOW)["eligible"] == 0
    assert not base.exists()
    backups = base / "config/backups"
    backups.parent.mkdir(parents=True)
    backups.write_bytes(b"keep")
    with pytest.raises(ValueError):
        rotate_backups(base, apply=True, now=NOW)
    assert backups.read_bytes() == b"keep"


def test_oversized_manifest_never_deleted_even_when_json_is_valid(root):
    bundle = publication(root)
    manifest = bundle / "manifest.json"
    manifest.write_bytes(manifest.read_bytes() + b" " * 65536)
    result = rotate_backups(root, apply=True, now=NOW)
    assert result["skipped"] == 1 and result["removed"] == 0
    assert (bundle / "0").read_bytes() == b"sample"


def test_empty_directory_and_invalid_options_are_non_destructive(root):
    assert rotate_backups(root, apply=True, now=NOW)["removed"] == 0
    bak = legacy(root)
    with pytest.raises(ValueError):
        rotate_backups(root, apply=True, now=NOW.replace(tzinfo=None))
    with pytest.raises(ValueError):
        rotate_backups(root, apply="false", now=NOW)
    assert bak.exists()


def test_cannot_rotate_during_refresh(root):
    old = legacy(root)
    with _refresh_lock(root), pytest.raises(RefreshError):
        rotate_backups(root, apply=True, now=NOW)
    assert old.exists()


def test_cli_uses_runtime_root_and_requires_explicit_apply(root):
    backup = legacy(root, datetime.now(timezone.utc) - timedelta(days=3))
    runner = CliRunner()
    base = ["runtime", "backups", "rotate", "--runtime-home", str(root)]
    initial = runner.invoke(main, base)
    assert initial.exit_code == 0, initial.output
    assert json.loads(initial.output)["kept"] == 1
    args = [*base, "--retention-days", "2"]
    preview = runner.invoke(main, args)
    assert preview.exit_code == 0, preview.output
    assert not json.loads(preview.output)["applied"] and json.loads(preview.output)["eligible"] == 1
    assert backup.exists()
    execute = runner.invoke(main, [*args, "--apply"])
    assert execute.exit_code == 0, execute.output
    assert json.loads(execute.output)["applied"] and json.loads(execute.output)["removed"] == 1
    assert not backup.exists()


def test_recent_and_future_entries_still_require_safe_structure(root):
    new = CUTOFF + timedelta(seconds=1)
    future = CUTOFF + timedelta(days=14)
    recent = publication(root, new)
    (recent / "0").unlink()
    invalid = legacy(root, future)
    invalid.symlink_to(invalid.rename(root.parent / "keep"))
    special = publication(root, future, keys=["private/server-notes.json"])
    valid = legacy(root, new)
    for apply in (False, True):
        result = rotate_backups(root, now=NOW, apply=apply)
        assert result["kept"] == 1 and result["skipped"] == 3
        assert result["eligible"] == result["removed"] == 0
        assert invalid.is_symlink() and recent.is_dir() and special.is_dir() and valid.is_file()
