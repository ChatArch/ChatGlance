"""Opt-in personal Google One plan and read-only local Antigravity usage."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from .timestamps import parse_observation_time

TYPE = "google-ai"
_PLANS = ("Google AI Plus", "Google AI Pro", "Google AI Ultra", "Google AI Ultra 5×", "Google AI Ultra 20×")
_WINDOWS = ("gemini-5h", "gemini-weekly", "3p-5h", "3p-weekly")
_ERRORS = ("account_mismatch", "auth_error", "network_error", "invalid_data")


def _day(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError
    return date.fromisoformat(value)


def plan_fields(row: dict) -> dict:
    """Only display explicitly verified, dated plan fields, never the account binding."""
    try:
        if row.get("plan") not in _PLANS:
            return {}
        day = _day(row.get("plan_checked_on"))
        result = {"plan": row["plan"], "plan_checked_on": day.isoformat()}
        if "member_since" in row:
            start = _day(row["member_since"])
            if start > day:
                return {}
            result["member_since"] = start.isoformat()
        if "storage_tb" in row:
            size = row["storage_tb"]
            if type(size) is not int or not 1 <= size <= 1000:
                return {}
            result["storage_tb"] = size
        if "monthly_usd" in row:
            price = row["monthly_usd"]
            if not isinstance(price, str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,4})\.[0-9]{2}", price):
                return {}
            result["monthly_usd"] = price
        if "managed_by" in row:
            if row["managed_by"] not in ("Apple", "Google", "Google Play"):
                return {}
            result["managed_by"] = row["managed_by"]
        return result
    except ValueError:
        return {}


def _time(value):
    if not isinstance(value, str) or len(value) > 48:
        raise ValueError
    stamp = parse_observation_time(value)
    if not stamp.tzinfo:
        raise ValueError
    return stamp.astimezone(timezone.utc)


def _window(used, reset):
    if type(used) not in (int, float) or not 0 <= used <= 100:
        raise ValueError
    return {"used_percent": round(used, 6), "reset_at": _time(reset).isoformat() if reset is not None else None}


def parse_usage(raw: dict) -> dict:
    """Map by provider bucket IDs. Never infer a reset time for an idle bucket."""
    if raw["status"] != "SUCCESS" or raw["command"]["name"] != "usage":
        raise ValueError
    windows = {}
    for group in raw["command"]["data"]["groups"]:
        for bucket in group["buckets"]:
            key = bucket["id"]
            if key not in _WINDOWS:
                continue
            left = bucket["remaining_fraction"]
            if (key in windows or bucket["window"] != key.split("-")[1]
                    or type(left) not in (int, float) or not 0 <= left <= 1):
                raise ValueError
            windows[key] = _window(100 * (1 - left), bucket.get("reset_time"))
    if not {"gemini-5h", "gemini-weekly"} <= windows.keys():
        raise ValueError
    return windows


def _agy(*args):
    # Use the operator's installed CLI and existing session only, never a
    # command from the source file, a repository-local executable or a prompt.
    home = Path.home()
    env = {k: v for k, v in os.environ.items() if k.lower() in (
        "home", "user", "lang", "tmpdir", "all_proxy", "http_proxy", "https_proxy", "no_proxy",
    )}
    proc = subprocess.run([home / ".local/bin/agy", *args], cwd=home, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15, check=True)
    if len(proc.stdout) > 256_000:
        raise ValueError
    return proc.stdout.decode("utf-8").strip()


def signed_in_account() -> str:
    try:
        text = _agy("login", "--status")
    except subprocess.CalledProcessError:
        return ""
    match = re.fullmatch(r"Signed in as ([^@\s]+@[^@\s]+) \(Google OAuth\)\.", text)
    return hashlib.sha256(match[1].casefold().encode()).hexdigest() if match else ""


def _read_cache(prior: dict, now: datetime) -> dict:
    checked = _time(prior["checked_at"])
    state = prior["status"]
    if checked > now + timedelta(minutes=5) or state not in ("ok", *_ERRORS):
        raise ValueError
    cache = {"status": state, "checked_at": checked.isoformat()}
    if state in ("auth_error", "account_mismatch") or (state != "ok" and not prior.get("windows")):
        return cache
    success = _time(prior["last_successful_at"])
    if success > checked or (state == "ok" and success != checked):
        raise ValueError
    rows = prior["windows"]
    windows = {key: _window(rows[key]["used_percent"], rows[key].get("reset_at"))
               for key in _WINDOWS if key in rows}
    if not {"gemini-5h", "gemini-weekly"} <= windows.keys():
        raise ValueError
    if state == "ok" and now - success > timedelta(minutes=90):
        state = "overdue"
    return dict(cache, windows=windows, status=state, last_successful_at=success.isoformat(), stale=state != "ok")


def observation(plan: dict, prior: dict, now: datetime, *, collect: bool = False) -> dict:
    """Project an account-bound cache. Only refresh jobs may opt into CLI access."""
    result = {"id": TYPE, "type": TYPE, "status": "invalid_data", "checked_at": None,
              "last_successful_at": None, "stale": False, "windows": {}}
    fields, account = plan_fields(plan), plan.get("account_sha256")
    if (not fields or not isinstance(account, str) or not re.fullmatch("[0-9a-f]{64}", account)
            or _day(fields["plan_checked_on"]) > now.astimezone(timezone(timedelta(hours=8))).date()):
        return result
    selector = hashlib.sha256(f"{TYPE}:{account}".encode()).hexdigest()
    result.update(fields, selector=selector, status="pending")
    if prior.get("type") == TYPE and prior.get("selector") == selector:
        try:
            result.update(_read_cache(prior, now))
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
            result["status"] = "invalid_data"
    if not collect:
        return result
    result.update(checked_at=now.isoformat(), stale=bool(result["windows"]))
    try:
        current = signed_in_account()
        if current == account:
            raw = _agy("usage", "--json")
            current = signed_in_account()
            if current == account:
                windows = parse_usage(json.loads(raw))
                result.update(status="ok", last_successful_at=result["checked_at"], windows=windows, stale=False)
                return result
        result.update(status="account_mismatch" if current else "auth_error",
                      windows={}, last_successful_at=None, stale=False)
    except (OSError, subprocess.SubprocessError):
        result["status"] = "network_error"
    except (KeyError, TypeError, ValueError, RecursionError, OverflowError):
        result["status"] = "invalid_data"
    return result
