"""Personal layouts contain data only. Module access is a separate server-side policy."""
from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
import re
import sqlite3

from .urls import safe_external_url

MODULES = ("server", "projects", "sites", "account-limits")
WIDGETS = (*MODULES, "bookmarks", "note", "link")
DEFAULT = {"revision": 0, "hidden": [], "pages": [
    {"id": "home", "title": "工作台", "widgets": [
        {"kind": kind, "wide": False} for kind in
        ("server", "projects", "bookmarks", "sites", "account-limits")
    ]},
]}


class Conflict(Exception):
    pass


def _expect(condition):
    if not condition:
        raise ValueError("Invalid personal layout")


def _label(value, limit=36):
    _expect(isinstance(value, str) and value.strip() and len(value) <= limit and "\x00" not in value)
    value.encode("utf-8")


def validate(value, *, stored=False):
    # Accept the retired widget only when reading a pre-upgrade layout.
    kinds = (*WIDGETS, "calendar") if stored else WIDGETS
    _expect(isinstance(value, dict) and set(value) == {"revision", "hidden", "pages"})
    _expect(type(value["revision"]) is int and 0 <= value["revision"] < 2**62)
    hidden, pages = value["hidden"], value["pages"]
    _expect(isinstance(hidden, list) and all(item in MODULES for item in hidden)
            and len(set(hidden)) == len(hidden))
    _expect(isinstance(pages, list) and 1 <= len(pages) <= 24)
    ids = set()
    for i, page in enumerate(pages):
        _expect(isinstance(page, dict) and set(page) == {"id", "title", "widgets"})
        key, widgets = page["id"], page["widgets"]
        _expect(isinstance(key, str) and re.fullmatch("[a-z][a-z0-9-]{0,31}", key)
                and key not in ids and (key == "home") == (i == 0))
        ids.add(key)
        _label(page["title"])
        _expect(isinstance(widgets, list) and len(widgets) <= 24)
        for w in widgets:
            _expect(isinstance(w, dict) and w.get("kind") in kinds and type(w.get("wide")) is bool)
            fields = {"kind", "wide"}
            if w["kind"] in ("note", "link"):
                _label(w.get("title"))
                fields.add("title")
                if w["kind"] == "note":
                    _label(w.get("text"), 1600)
                    fields.add("text")
                else:
                    _expect(safe_external_url(w.get("url")))
                    fields.add("url")
            _expect(set(w) == fields)
        fixed = [w["kind"] for w in widgets if w["kind"] not in ("note", "link")]
        _expect(len(set(fixed)) == len(fixed))
        if stored:
            page["widgets"] = [w for w in widgets if w["kind"] != "calendar"]
    return value


class LayoutStore:
    def __init__(self, root: Path):
        directory = root / "private"
        directory.mkdir(mode=0o700, exist_ok=True, parents=True)
        self.path = directory / "layouts.sqlite3"
        if directory.is_symlink() or self.path.is_symlink():
            raise ValueError("Unsafe layout storage")
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS layouts (owner TEXT PRIMARY KEY, body TEXT NOT NULL)")
        self.path.chmod(0o600)

    @staticmethod
    def _read(db, owner):
        row = db.execute("SELECT body FROM layouts WHERE owner=?", (owner,)).fetchone()
        return validate(json.loads(row[0]), stored=True) if row else json.loads(json.dumps(DEFAULT))

    def read(self, owner):
        with closing(sqlite3.connect(self.path)) as db:
            return self._read(db, owner)

    def write(self, owner, data):
        validate(data)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if self._read(db, owner)["revision"] != data["revision"]:
                raise Conflict()
            result = {**data, "revision": data["revision"] + 1}
            db.execute("INSERT OR REPLACE INTO layouts VALUES (?,?)", (owner, json.dumps(result)))
            return result
