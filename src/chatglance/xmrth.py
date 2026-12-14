"""Read-only ChatClash bridge. The same file runs standalone on the session host."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

TYPE = "chatclash-xmrth"
_BEIJING = timezone(timedelta(hours=8))
_AMOUNT = r"[0-9]{1,12}(?:\.[0-9]{1,6})? (?:[KMGT]i?B|B)"
_PLAN = r"V[0-9]{1,3}(?:[-－][\u4e00-\u9fff]{1,12})?"
_DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_REMOTE = ('exec "$HOME/.chatarch/venvs/chatclash-checkin/bin/python" -I -B '
           '"$HOME/.chatarch/chatclash/checkin/xmrth/glance.py"')
_ERRORS = ("network_error", "auth_error", "invalid_data")


def valid_host(value: object) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", value))


def _match(pattern, value):
    match = re.fullmatch(pattern, value) if isinstance(value, str) else None
    if not match:
        raise ValueError("invalid subscription field")
    return match


def _day(value):
    return date.fromisoformat(_match(_DATE, value)[0]).isoformat()


def _receipt(raw):
    if not isinstance(raw, dict) or raw.get("status") not in ("checked_in", "already_checked_in", "unconfirmed"):
        return None
    try:
        result = {"date": _day(raw.get("date")), "status": raw["status"]}
        if raw.get("reward") is not None:
            result["reward"] = _match(_AMOUNT, raw["reward"])[0]
        return result
    except ValueError:
        return None


def _validated(raw):
    """Rebuild from an allowlist on both sides of SSH and on cache reads."""
    if not isinstance(raw, dict):
        raise ValueError("invalid subscription")
    result = {
        "plan": _match(_PLAN, raw.get("plan"))[0], "expires_on": _day(raw.get("expires_on")),
        "reset_on": _day(raw["reset_on"]) if raw.get("reset_on") is not None else None,
        "checkin": _receipt(raw.get("checkin")),
    }
    for kind in ("relay", "direct"):
        quota = raw.get(kind)
        if not isinstance(quota, dict):
            raise ValueError("missing traffic quota")
        result[kind] = {k: _match(_AMOUNT, quota.get(k))[0] for k in ("remaining", "used")}
    return result


def summary(raw: dict, receipt: dict | None, now: datetime) -> dict:
    if not isinstance(raw, dict) or raw.get("authenticated") is not True:
        raise ValueError("unverified account")
    plan, expiry = _match(rf"(?:[0-9]{{1,6}} 天；)?({_PLAN})；({_DATE}) 过期", raw.get("membership")).groups()
    result = {"plan": plan, "expires_on": expiry, "checkin": receipt, "reset_on": None}
    for kind in ("relay", "direct"):
        pattern = rf"({_AMOUNT})；已消耗 ({_AMOUNT})"
        if kind == "relay":
            pattern += r"(?:；(本月|下月)([0-9]{1,2})号重置)?"
        quota = _match(pattern, raw.get(kind + "_traffic"))
        result[kind] = {"remaining": quota[1], "used": quota[2]}
        if kind == "relay" and quota[3]:
            month = now.astimezone(_BEIJING).date().replace(day=1)
            if quota[3] == "下月":
                month = (month + timedelta(days=31)).replace(day=1)
            result["reset_on"] = month.replace(day=int(quota[4])).isoformat()
    return _validated(result)


def _export() -> int:
    from chatclash.provider import AuthenticationError
    from chatclash.provider_store import ProviderAccount
    from chatclash.proxy import get_proxy_env

    proxy = get_proxy_env(no_mask=True)
    endpoint = urlsplit(proxy.get("https_proxy", ""))
    if endpoint.hostname not in ("localhost", "127.0.0.1") or endpoint.port != 7890:
        return 2
    os.environ.update(proxy)
    try:
        account = ProviderAccount("xmrth", base_url="https://xmrth.lol", timeout=12)
        # ChatClash 0.1.12's high-level account() writes refreshed cookies.
        # Leave all session writes to the daily check-in owner.
        client, _ = account._client()
        raw = client.account()
    except AuthenticationError:
        return 3
    receipt = None
    try:
        with Path(__file__).with_name("latest.json").open("rb") as stream:
            receipt = json.loads(stream.read(4096))
    except (OSError, ValueError, RecursionError):
        pass
    try:
        safe = summary(raw, receipt, datetime.now(_BEIJING))
    except ValueError:
        return 4
    print(json.dumps(safe))
    return 0


def _identity(source):
    if source.get("type") != TYPE or not valid_host(source.get("ssh_host")):
        raise ValueError("invalid subscription source")
    selector = hashlib.sha256(f"{TYPE}:{source['ssh_host']}".encode()).hexdigest()
    return {"id": source["id"], "type": TYPE, "selector": selector}


def _time(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("invalid time")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not stamp.tzinfo:
        raise ValueError("missing time zone")
    return stamp.astimezone(timezone.utc)


def visible(source: dict, prior: dict, now: datetime) -> dict | None:
    """Read only this source's cached summary. A disabled source disappears immediately."""
    identity = _identity(source)
    if not source["enabled"] or any(prior.get(k) != v for k, v in identity.items()):
        return None
    try:
        checked = _time(prior.get("checked_at"))
        if checked > now + timedelta(minutes=5):
            return None
        state = prior.get("status")
        if state not in ("ok", *_ERRORS):
            return None
        account = success = None
        if state == "ok" or prior.get("account") is not None:
            account = _validated(prior.get("account"))
            success = _time(prior.get("last_successful_at"))
            if success > checked or (state == "ok" and success != checked):
                return None
            if state == "ok" and now - success > timedelta(minutes=90):
                state = "overdue"
        return {**identity, "status": state, "account": account, "checked_at": checked.isoformat(),
                "last_successful_at": success.isoformat() if success else None,
                "stale": account is not None and state != "ok"}
    except (ValueError, OverflowError):
        return None


def collect(source: dict, prior: dict, now: str) -> dict:
    result = {**_identity(source), "checked_at": now, "last_successful_at": None,
              "account": None, "stale": False, "status": "network_error"}
    try:
        proc = subprocess.run(
            ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
             "-o", "ClearAllForwardings=yes", "-o", "ConnectTimeout=5", "--", source["ssh_host"], _REMOTE],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=24,
        )
        if proc.returncode == 0:
            if len(proc.stdout) > 8192:
                raise ValueError("oversized response")
            result.update(status="ok", account=_validated(json.loads(proc.stdout)), last_successful_at=now)
            return result
        result["status"] = {3: "auth_error", 4: "invalid_data"}.get(proc.returncode, "network_error")
    except (ValueError, RecursionError):
        result["status"] = "invalid_data"
    except (OSError, subprocess.SubprocessError):
        pass
    previous = visible(source, prior, _time(now))
    if previous and previous["account"] and _time(previous["last_successful_at"]) <= _time(now):
        result.update(account=previous["account"], last_successful_at=previous["last_successful_at"], stale=True)
    return result


if __name__ == "__main__":
    try:
        raise SystemExit(_export())
    except Exception:
        raise SystemExit(2) from None
