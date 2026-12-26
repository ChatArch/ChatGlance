"""Rotate automatic refresh backups, separate from history and deployment rollback."""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import stat

from .refresh import _refresh_lock

# Only the normal publication set. Configuration migrations and manual notes
# also use _publish and must survive even if they share the timestamp format.
_AUTOMATIC = {
    "config/glance.yml", "private/server-last-good.json",
    "data/account-limits.json", "data/account-limits-page.yml",
    "data/server-status.json", "data/server-page.yml",
    "data/chatarch-projects.json", "data/projects-page.yml",
    "data/project-cli-tree-report.tsv", "data/site-services.json", "data/site-services-page.yml",
}
_REFRESH = re.compile(r"refresh-([0-9]{8}T[0-9]{12}Z)")
_LEGACY = re.compile(r"glance[.]yml[.]([0-9]{8}T[0-9]{6}Z)[.]bak")
_MANIFEST = "manifest.json"


def _timestamp(name: str) -> tuple[datetime, bool]:
    match = _REFRESH.fullmatch(name)
    if match:
        fmt = "%Y%m%dT%H%M%S%fZ"
    else:
        match = _LEGACY.fullmatch(name)
        if not match:
            raise ValueError("unmanaged backup")
        fmt = "%Y%m%dT%H%M%SZ"
    stamp = datetime.strptime(match[1], fmt).replace(tzinfo=timezone.utc)
    if stamp.strftime(fmt) != match[1]:
        raise ValueError("invalid timestamp")
    return stamp, name.startswith("refresh-")


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate backup manifest key")
    return result


@contextmanager
def _open_dir(name, parent=None):
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


def _file(parent: int, name: str) -> os.stat_result:
    info = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
        raise ValueError("unexpected backup file")
    return info


def _same(a: os.stat_result, b: os.stat_result) -> bool:
    # Reading the manifest and listing the directory can change access times.
    return (os.path.samestat(a, b) and a.st_mode == b.st_mode and a.st_uid == b.st_uid
            and a.st_nlink == b.st_nlink and a.st_size == b.st_size
            and a.st_mtime_ns == b.st_mtime_ns and a.st_ctime_ns == b.st_ctime_ns)


def _members(directory: int) -> dict[str, os.stat_result]:
    info = _file(directory, _MANIFEST)
    if not 0 < info.st_size <= 16384:
        raise ValueError("invalid backup manifest size")
    fd = os.open(_MANIFEST, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, "rb") as stream:
        if not _same(os.fstat(fd), info):
            raise ValueError("backup manifest changed")
        entries = json.loads(stream.read(16385).decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(entries, dict) or not entries or not entries.keys() <= _AUTOMATIC:
        raise ValueError("non-automatic backup")
    indexes = [i for i in entries.values() if i is not None]
    expected = {str(i) for i in range(len(entries))}
    if (not all(isinstance(i, str) and i in expected for i in indexes)
            or len(set(indexes)) != len(indexes) or set(os.listdir(directory)) != {_MANIFEST, *indexes}):
        raise ValueError("backup and manifest differ")
    return {**{i: _file(directory, i) for i in indexes}, _MANIFEST: info}


def _rotate_one(parent: int, name: str, bundle: bool, apply: bool) -> int:
    if not bundle:
        old = _file(parent, name)
        if apply:
            if not _same(_file(parent, name), old):
                raise ValueError("backup changed")
            os.unlink(name, dir_fd=parent)
        return old.st_size

    initial = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if not stat.S_ISDIR(initial.st_mode):
        raise ValueError("not a backup directory")
    with _open_dir(name, parent) as fd:
        info = os.fstat(fd)
        if not _same(initial, info) or info.st_uid != os.getuid() or info.st_dev != os.fstat(parent).st_dev:
            raise ValueError("foreign backup")
        members = _members(fd)
        if apply:
            if (not _same(os.stat(name, dir_fd=parent, follow_symlinks=False), info)
                    or set(os.listdir(fd)) != members.keys()
                    or any(not _same(_file(fd, item), previous) for item, previous in members.items())):
                raise ValueError("backup changed")
            # Never recursively remove unknown content or follow a manifest path.
            for item in members:
                os.unlink(item, dir_fd=fd)
            if not os.path.samestat(info, os.stat(name, dir_fd=parent, follow_symlinks=False)):
                raise OSError("backup directory changed")
            os.rmdir(name, dir_fd=parent)
        return sum(entry.st_size for entry in members.values())


def rotate_backups(root: Path, *, retention_days: int = 7, apply: bool = False,
                   now: datetime | None = None) -> dict:
    """Preview or remove expired, recognized automatic backups by UTC creation name."""
    if type(retention_days) is not int or not 1 <= retention_days <= 36500 or type(apply) is not bool:
        raise ValueError("invalid rotation parameters")
    now = now or datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise ValueError("rotation requires an aware timestamp")
    cutoff = now.astimezone(timezone.utc) - timedelta(days=retention_days)
    result = dict(applied=apply, retention_days=retention_days, eligible=0, removed=0,
                  kept=0, skipped=0, eligible_bytes=0, removed_bytes=0)
    root = Path(root).expanduser().absolute()
    directory = root / "config/backups"
    if ".." in root.parts or any(p.is_symlink() for p in [directory, *directory.parents]):
        raise ValueError("unsafe backup path")
    if not directory.exists():
        return result
    if not directory.is_dir() or directory.stat().st_uid != os.getuid():
        raise ValueError("unsafe backup directory")
    with (_refresh_lock(root) if apply else nullcontext()), _open_dir(directory) as parent:
        for name in os.listdir(parent):
            try:
                stamp, bundle = _timestamp(name)
                size = _rotate_one(parent, name, bundle, apply and stamp <= cutoff)
                if stamp > cutoff:
                    result["kept"] += 1
                    continue
            except (ValueError, FileNotFoundError, NotADirectoryError, RecursionError):
                result["skipped"] += 1
                continue
            result["eligible"] += 1
            result["eligible_bytes"] += size
            if apply:
                result["removed"] += 1
                result["removed_bytes"] += size
    return result
