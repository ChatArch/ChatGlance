"""Read the bound Kling CN account's total. The CLI does not itemize daily gifts."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from .timestamps import parse_observation_time

TYPE = "kling"
_PLANS = {"NORMAL": "非会员", "VIP": "黄金会员", "SVIP": "铂金会员",
          "SSVIP": "钻石会员", "SSSVIP": "黑钻会员"}
_SHANGHAI = timezone(timedelta(hours=8))
_TRANSIENT = ("cli_unavailable", "timeout", "network_error")
_ERRORS = (*_TRANSIENT, "invalid_data", "auth_error", "account_mismatch")


def _row(status: str, checked: str | None = None) -> dict:
    return {"id": TYPE, "type": TYPE, "checked_at": checked, "last_successful_at": None,
            "status": status, "stale": False}


def _time(value: str) -> datetime:
    if not isinstance(value, str) or len(value) > 48:
        raise ValueError
    parsed = parse_observation_time(value)
    if parsed.tzinfo is None:
        raise ValueError
    return parsed.astimezone(timezone.utc)


def _binding(private_dir: Path) -> str:
    folder = private_dir / TYPE
    pin = folder / "account.sha256"
    if private_dir.is_symlink() or folder.is_symlink() or pin.is_symlink():
        raise ValueError
    if not pin.exists():
        return ""
    if not pin.is_file() or pin.stat().st_size > 128:
        raise ValueError
    value = pin.read_text(encoding="ascii").strip()
    if not re.fullmatch("[a-f0-9]{64}", value):
        raise ValueError
    return value


def _balance(value):
    if type(value) not in (int, float) or not 0 <= value < 10**12:
        raise ValueError
    return value


def _query(pin: str, checked: str) -> dict:
    home = Path.home()
    cli = home / ".local/bin/kling"
    search = [p for p in os.get_exec_path() if os.path.isabs(p)]
    search.extend([str(cli.parent), "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"])
    node = shutil.which("node", path=os.pathsep.join(search))
    if not node or not cli.is_file():
        return _row("cli_unavailable", checked)
    env = dict(HOME=str(home), PATH="/usr/bin:/bin", LANG="zh_CN.UTF-8",
               KLING_NONINTERACTIVE="1", KLING_TELEMETRY="0", BROWSER="/usr/bin/false")
    try:
        result = subprocess.run([node, str(cli), "account", "--quiet"], cwd=home, env=env,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
    except subprocess.TimeoutExpired:
        return _row("timeout", checked)
    except OSError:
        return _row("cli_unavailable", checked)
    if len(result.stdout) > 64 * 1024:
        raise ValueError
    if result.returncode:
        message = (result.stdout[:4096] + result.stderr[:4096]).lower()
        if any(x in message for x in (b"kling login", b"unauthorized", b"auth_required", b"invalid_grant",
                                      b"not_logged_in", b"http 401", b"http 403", "未登录".encode())):
            return _row("auth_error", checked)
        if not result.stdout.strip():
            return _row("network_error", checked)
    response = json.loads(result.stdout)
    if not isinstance(response, dict):
        raise ValueError
    if response.get("status") in (401, 403):
        return _row("auth_error", checked)
    if result.returncode or response.get("ok") is False:
        return _row("network_error", checked)
    body = response.get("body")
    if response.get("status") != 200 or response.get("ok") is not True or not isinstance(body, dict):
        raise ValueError
    uid = body.get("userId")
    if not re.fullmatch("[1-9][0-9]{0,31}", str(uid)):
        raise ValueError
    if hashlib.sha256(f"kling-cn/{uid}".encode()).hexdigest() != pin:
        return _row("account_mismatch", checked)
    plan = _PLANS[body.get("membershipType")]
    return dict(_row("ok", checked), plan=plan, balance=_balance(body.get("availableRemainCredits")),
                last_successful_at=checked)


def _cached(path: Path, pin: str, now: datetime) -> dict:
    if path.is_symlink():
        raise ValueError
    if not path.exists():
        return _row("pending")
    if not path.is_file() or path.stat().st_size > 4096:
        raise ValueError
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict) or data.get("status") not in ("ok", *_ERRORS):
        raise ValueError
    if data.get("account_sha256") != pin:
        return _row("account_mismatch")
    checked = _time(data["checked_at"])
    if checked > now + timedelta(minutes=5):
        raise ValueError
    state = data["status"]
    row = _row(state, checked.isoformat())
    if state != "ok" and (state not in _TRANSIENT or "balance" not in data):
        return row
    success = _time(data["last_successful_at"])
    if success > checked or (state == "ok" and success != checked) or data["plan"] not in _PLANS.values():
        raise ValueError
    if state == "ok" and (now - success > timedelta(minutes=90)
                          or success.astimezone(_SHANGHAI).date() != now.astimezone(_SHANGHAI).date()):
        state = "overdue"
    return dict(row, status=state, stale=state != "ok", last_successful_at=success.isoformat(),
                balance=_balance(data["balance"]), plan=data["plan"])


def visible(private_dir: Path | None, previous: dict, now: datetime) -> dict:
    """Recheck the private binding on each read. Never trust an unbound public row."""
    if private_dir is None:
        return _row("pending")
    try:
        pin = _binding(private_dir)
        if not pin:
            return _row("pending")
        return _cached(private_dir / TYPE / "observation.json", pin, now)
    except (ValueError, TypeError, KeyError, OSError, RecursionError, OverflowError):
        return _row("invalid_data")


def collect(private_dir: Path | None, previous: dict, now: str) -> dict:
    """Run only from the existing refresh job. Never initiate login or follow a new account."""
    if private_dir is None:
        return _row("pending")
    try:
        instant = _time(now)
        checked = instant.isoformat()
        pin = _binding(private_dir)
        if not pin:
            return _row("pending", checked)
        try:
            row = _query(pin, checked)
        except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
            row = _row("invalid_data", checked)
        if row["status"] in _TRANSIENT:
            prior = visible(private_dir, previous, instant)
            if "balance" in prior and _time(prior["last_successful_at"]) <= instant:
                row.update(plan=prior["plan"], balance=prior["balance"], stale=True,
                           last_successful_at=prior["last_successful_at"])
        if pin != _binding(private_dir):
            return _row("account_mismatch", checked)
        folder = private_dir / TYPE
        with tempfile.NamedTemporaryFile(dir=folder, mode="w", encoding="utf-8", delete=False) as handle:
            json.dump(dict(row, account_sha256=pin), handle, ensure_ascii=False)
        try:
            os.replace(handle.name, folder / "observation.json")
        finally:
            Path(handle.name).unlink(missing_ok=True)
        return row
    except (OSError, ValueError, OverflowError):
        return _row("invalid_data")
