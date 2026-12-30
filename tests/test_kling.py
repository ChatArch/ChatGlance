"""Kling observations must stay bound to one account without a browser or a login prompt."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import subprocess

import pytest

from chatglance import kling

NOW = datetime(2026, 6, 4, 12, 30, tzinfo=timezone.utc)
UID = "120123456789"
PIN = hashlib.sha256(f"kling-cn/{UID}".encode()).hexdigest()
BODY = {"membershipType": "SSVIP", "userId": UID, "availableRemainCredits": 2345,
        "membershipTypeDescription": "private", "freeCredits": 10}


@pytest.fixture
def account(tmp_path, monkeypatch):
    """Fake executables and isolated home, even if the host has an authenticated CLI."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", "/nonexistent")
    monkeypatch.setenv("SECRET", "private")
    monkeypatch.setenv("NODE_OPTIONS", "private")
    bin_dir = tmp_path / ".local/bin"
    bin_dir.mkdir(parents=True)
    for name in ("node", "kling"):
        (bin_dir / name).touch(mode=0o700)
    private = tmp_path / "private"
    folder = private / "kling"
    folder.mkdir(parents=True)
    (folder / "account.sha256").write_text(PIN + "\n", encoding="ascii")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unexpected CLI invocation"))
    return private


def mock_cli(monkeypatch, *, body=None, raw=None, code=0, error=b""):
    def run(args, **kwargs):
        home = Path.home()
        assert args == [str(home / ".local/bin/node"), str(home / ".local/bin/kling"), "account", "--quiet"]
        assert kwargs["cwd"] == home and kwargs["stdin"] == subprocess.DEVNULL and kwargs["timeout"] <= 25
        env = kwargs["env"]
        assert env["KLING_NONINTERACTIVE"] == "1" and env["KLING_TELEMETRY"] == "0"
        assert not ({"SECRET", "NODE_OPTIONS", "KLING_HOME"} & env.keys())
        payload = raw if raw is not None else json.dumps({"ok": True, "status": 200, "body": body or BODY}).encode()
        return subprocess.CompletedProcess(args, code, payload, error)

    monkeypatch.setattr(subprocess, "run", run)


def assert_safe(row):
    assert not any(x in str(row) for x in (UID, PIN, "private", "account_sha256", "freeCredits", "userId"))


@pytest.mark.parametrize("amount", [0, 2345, 12.25])
def test_cli_only_and_read_only_projection(account, monkeypatch, amount):
    mock_cli(monkeypatch, body=dict(BODY, availableRemainCredits=amount))
    row = kling.collect(account, {}, NOW.isoformat())
    assert row == {"type": "kling", "id": "kling", "status": "ok", "plan": "钻石会员",
                   "balance": amount, "checked_at": NOW.isoformat(), "last_successful_at": NOW.isoformat(),
                   "stale": False}
    snapshot = account / "kling/observation.json"
    assert snapshot.stat().st_mode & 0o077 == 0
    assert UID not in snapshot.read_text() and "freeCredits" not in snapshot.read_text()
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unexpected CLI invocation"))
    assert kling.visible(account, dict(row, balance=9, description="private"), NOW) == row
    assert kling.visible(account, row, NOW + timedelta(minutes=90)) == row
    late = kling.visible(account, row, NOW + timedelta(minutes=91))
    assert late == dict(row, status="overdue", stale=True)


def test_beijing_midnight(account, monkeypatch):
    mock_cli(monkeypatch)
    before = NOW.replace(hour=15, minute=59)
    row = kling.collect(account, {}, before.isoformat())
    late = kling.visible(account, row, before + timedelta(minutes=1))
    assert late["stale"] and late["status"] == "overdue"


def test_no_pin_or_missing_configuration_never_calls_cli(account):
    (account / "kling/account.sha256").unlink()
    assert kling.collect(account, {}, NOW.isoformat())["status"] == "pending"
    assert kling.visible(account, {"balance": 10}, NOW)["status"] == "pending"
    assert kling.visible(None, {}, NOW)["status"] == "pending"
    assert kling.collect(None, {}, NOW.isoformat())["status"] == "pending"
    (account / "kling/account.sha256").write_text("private")
    assert kling.collect(account, {}, NOW.isoformat())["status"] == "invalid_data"


def test_new_user_and_changed_binding_hide_old_balance(account, monkeypatch):
    mock_cli(monkeypatch)
    old = kling.collect(account, {}, NOW.isoformat())
    pin = account / "kling/account.sha256"
    pin.write_text("f" * 64)
    switched = kling.visible(account, old, NOW)
    assert switched["status"] == "account_mismatch" and "balance" not in switched
    pin.write_text(PIN)
    mock_cli(monkeypatch, body=dict(BODY, userId=123))
    wrong = kling.collect(account, old, NOW.isoformat())
    assert wrong["status"] == "account_mismatch" and "balance" not in wrong and "plan" not in wrong
    assert kling.visible(account, old, NOW) == wrong
    assert_safe(wrong)


@pytest.mark.parametrize("body", [
    {"userId": False}, {"userId": "00"}, {"availableRemainCredits": None}, {"availableRemainCredits": True},
    {"availableRemainCredits": -1}, {"availableRemainCredits": 10**12}, {"availableRemainCredits": "2345"},
    {"availableRemainCredits": float("nan")}, {"membershipType": "private"}, {"membershipType": ["SSVIP"]},
])
def test_bad_fields_cannot_reach_the_page(account, monkeypatch, body):
    mock_cli(monkeypatch, body=dict(BODY, **body))
    row = kling.collect(account, {}, NOW.isoformat())
    assert row["status"] == "invalid_data" and "balance" not in row
    assert_safe(row)


@pytest.mark.parametrize("raw,code,error,status", [
    (b'{"ok":false,"status":403}', 1, b"private", "auth_error"),
    (b"", 1, b"private run kling login", "auth_error"),
    (b"", 1, b"private", "network_error"),
    (b'{"ok":false,"status":500}', 1, b"private", "network_error"),
    (b"private", 0, b"", "invalid_data"),
    (b"x"*65537, 0, b"", "invalid_data"),
])
def test_errors_do_not_leak_or_reuse_invalid_results(account, monkeypatch, raw, code, error, status):
    mock_cli(monkeypatch)
    prior = kling.collect(account, {}, NOW.isoformat())
    mock_cli(monkeypatch, raw=raw, code=code, error=error)
    then = NOW + timedelta(minutes=1)
    row = kling.collect(account, prior, then.isoformat())
    assert row["status"] == status and ("balance" in row) == (status == "network_error")
    assert kling.visible(account, prior, then) == row
    assert_safe(row)


def test_timeout_and_unavailable_cli_show_only_dated_last_success(account, monkeypatch):
    mock_cli(monkeypatch)
    prior = kling.collect(account, {}, NOW.isoformat())

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("private", 20)

    monkeypatch.setattr(subprocess, "run", timeout)
    then = NOW + timedelta(minutes=5)
    row = kling.collect(account, dict(prior, balance=7), then.isoformat())
    assert row == dict(prior, checked_at=then.isoformat(), stale=True, status="timeout")
    (Path.home() / ".local/bin/kling").unlink()
    assert kling.collect(account, row, then.isoformat()) == dict(row, status="cli_unavailable")


def test_invalid_snapshot_never_uses_unbound_previous(account):
    target = account / "kling/observation.json"
    target.write_text(json.dumps({"account_sha256": PIN, "status": "ok", "checked_at": NOW.isoformat(),
                                  "last_successful_at": NOW.isoformat(), "plan": "private", "balance": 12}))
    row = kling.visible(account, {"type": "kling", "id": "kling", "balance": 12}, NOW)
    assert row["status"] == "invalid_data" and "balance" not in row
    assert_safe(row)
