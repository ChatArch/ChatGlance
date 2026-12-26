"""Account-specific Google One plans, Antigravity quotas and Gemini web readings."""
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


def row_id(row: dict) -> str:
    """Use one stable fragment per configured account, retaining the original URL."""
    value = row.get("id")
    return value if isinstance(value, str) and re.fullmatch(r"google-ai-[a-z][a-z0-9-]{0,31}", value) else TYPE


def label(row: dict) -> str:
    value = row.get("label")
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9一-鿿][A-Za-z0-9一-鿿 _-]{0,23}", value) else ""


def valid_source(source: dict) -> bool:
    if source["id"] != row_id(source) or ("label" in source and not label(source)):
        return False
    fields = {"id", "type", "enabled", "label"}
    if source["id"] == TYPE:
        return set(source) <= fields
    return (set(source) == fields | {"usage_source"} and source["usage_source"] == "gemini-web")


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


def _utc_second(value: str) -> datetime:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        raise ValueError
    return _time(value)


def _browser_reading(row: dict, account: str, browser: dict | None, now: datetime) -> dict | None:
    """Only a verified success may supply windows. No private fields enter the projection."""
    if not isinstance(account, str) or not re.fullmatch("[0-9a-f]{64}", account):
        return None
    if browser is None:
        row["status"] = "pending"
        return None
    keys = {"schema", "id", "account_sha256", "status", "attempted_at", "last_success_at", "gemini_usage"}
    if (not isinstance(browser, dict) or browser.keys() != keys or type(browser["schema"]) is not int
            or browser["schema"] != 1 or browser["status"] not in ("ok", *_ERRORS)):
        return None
    if browser["id"] != row["id"] or browser["account_sha256"] != account:
        row["status"] = "account_mismatch"
        return None
    attempt = _utc_second(browser["attempted_at"])
    if attempt > now + timedelta(minutes=5):
        return None
    row["checked_at"] = attempt.isoformat()
    usage = browser["gemini_usage"]
    if browser["status"] != "ok":
        if usage is None and browser["last_success_at"] is None:
            row["status"] = browser["status"]
        return None
    if (not isinstance(usage, dict) or usage.keys() != {"observed_at", "5h", "weekly"}
            or usage["observed_at"] != browser["last_success_at"] or _utc_second(usage["observed_at"]) > attempt):
        return None
    for period in ("5h", "weekly"):
        item = usage[period]
        if not isinstance(item, dict) or item.keys() != {"used_percent", "reset_at"}:
            return None
        if item["reset_at"] is not None:
            _utc_second(item["reset_at"])
    return usage


def web_observation(source: dict, plan: dict, now: datetime, *, browser: dict | None = None) -> dict:
    """Read a dated Gemini web observation without running or reusing the local CLI."""
    key = row_id(source)
    row = {"id": key, "type": TYPE, "usage_source": "gemini-web", "label": label(source),
           "status": "invalid_data", "windows": {}, "stale": False, "checked_at": None,
           "last_successful_at": None}
    fields = plan_fields(plan)
    if (key == TYPE or plan.get("id") != key or not fields or not row["label"]
            or _day(fields["plan_checked_on"]) > now.astimezone(timezone(timedelta(hours=8))).date()):
        return row
    row.update(fields)
    automatic = plan.get("auto_update", False)
    if type(automatic) is not bool:
        return row
    try:
        if automatic:
            row["auto_update"] = True
            reading = _browser_reading(row, plan.get("account_sha256"), browser, now)
            if reading is None:
                return row
        else:
            reading = plan.get("gemini_usage")
            if reading is None:
                return dict(row, status="pending")
        checked = _time(reading["observed_at"])
        if checked > now + timedelta(minutes=5):
            return row
        windows = {}
        for period, duration in (("5h", timedelta(hours=5)), ("weekly", timedelta(days=7))):
            item = reading[period]
            window = _window(item["used_percent"], item.get("reset_at"))
            if window["reset_at"]:
                reset = _time(window["reset_at"])
                if not checked < reset <= checked + duration + timedelta(minutes=2):
                    return row
                if reset <= now:
                    continue
            if now - checked < duration:
                windows["gemini-" + period] = window
        stale = len(windows) < 2 or now - checked > timedelta(minutes=90)
        return dict(row, windows=windows, status="overdue" if stale else "ok", stale=stale,
                    checked_at=row["checked_at"] or checked.isoformat(), last_successful_at=checked.isoformat())
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return row
