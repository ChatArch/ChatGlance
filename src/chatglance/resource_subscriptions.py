"""Read-only, runtime-scoped resource observations independent of CRS subscriptions."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
import hashlib
import json
import re
from typing import Any, Callable

import yaml

from . import gemini, google_ai, kling, xmrth
from .timestamps import parse_observation_time

SOURCE_TYPE = "aliyun-shared-traffic"
QINIU_TYPE = "qiniu-traffic"
AZURE_TYPE = "azure-student-credit"
OPENAI_TYPE = "openai-api-credit"
CREDIT_TYPES = (AZURE_TYPE, OPENAI_TYPE)
SOURCE_URL = "https://help.aliyun.com/zh/user-center/developer-reference/api-bssopenapi-2017-12-14-queryresourcepackageinstances"
QINIU_SOURCE_URL = "https://developer.qiniu.com/account/0-financial-external-api-documentation"
_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,47}\Z")
_PROFILE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,47}\Z")
_PACK_ID = re.compile(r"flowpack-[A-Za-z0-9_-]+\Z", re.I)
_UNITS = {"B", "KB", "MB", "GB", "TB", "KiB", "MiB", "GiB", "TiB"}
_MAX_ROWS = 300_000


class _StrictLoader(yaml.SafeLoader):
    pass


def _strict_bool(loader: _StrictLoader, node: yaml.Node) -> bool:
    if node.value not in {"true", "false"}:
        raise ValueError("resource booleans must be true or false")
    return node.value == "true"


def _unique_mapping(loader: _StrictLoader, node: yaml.Node) -> dict:
    return _unique_pairs(loader.construct_pairs(node, deep=True))


def _unique_pairs(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate resource config key")
        result[key] = value
    return result


_StrictLoader.add_constructor("tag:yaml.org,2002:bool", _strict_bool)
_StrictLoader.add_constructor("tag:yaml.org,2002:map", _unique_mapping)


class ResourceFetchError(Exception):
    """Only the fixed kind may be copied into public state; detail stays private."""

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(detail)
        self.kind = kind if kind in {"permission_denied", "auth_error", "network_error", "invalid_data"} else "network_error"


def load_resource_config(path: Path) -> list[dict[str, Any]]:
    """Validate the whole batch before any profile or network access."""
    if not path.exists():
        return []
    try:
        raw = yaml.load(path.read_text(encoding="utf-8"), Loader=_StrictLoader)
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise ValueError("resource subscription config is invalid") from exc
    if not isinstance(raw, dict) or set(raw) != {"sources"} or not isinstance(raw["sources"], list):
        raise ValueError("resource subscription config requires sources")
    result = []
    seen = set()
    for item in raw["sources"]:
        if (not isinstance(item, dict) or not isinstance(item.get("id"), str)
                or not _ID.fullmatch(item["id"]) or item["id"] in seen
                or type(item.get("enabled")) is not bool):
            raise ValueError("invalid resource subscription source")
        if item.get("type") == SOURCE_TYPE:
            if (set(item) != {"id", "type", "enabled", "profile"}
                    or not isinstance(item["profile"], str) or not _PROFILE.fullmatch(item["profile"])):
                raise ValueError("invalid shared traffic source")
        elif item.get("type") == QINIU_TYPE:
            if (set(item) != {"id", "type", "enabled", "profile"}
                    or item["id"] != QINIU_TYPE
                    or not isinstance(item["profile"], str) or not _PROFILE.fullmatch(item["profile"])):
                raise ValueError("invalid Qiniu traffic source")
        elif item.get("type") == kling.TYPE:
            if item["id"] != kling.TYPE or set(item) != {"id", "type", "enabled"}:
                raise ValueError("invalid Kling subscription source")
        elif item.get("type") == google_ai.TYPE:
            if not google_ai.valid_source(item):
                raise ValueError("invalid personal Google AI source")
        elif item.get("type") == gemini.ULTRA_TYPE:
            if item["id"] != "ultra" or set(item) != {"id", "type", "enabled"}:
                raise ValueError("invalid Ultra developer grant source")
        elif item.get("type") == gemini.TYPE:
            if item["id"] != "free" or set(item) != {"id", "type", "enabled"}:
                raise ValueError("invalid Gemini free-tier source")
        elif item.get("type") == xmrth.TYPE:
            if set(item) != {"id", "type", "enabled", "ssh_host"} or not xmrth.valid_host(item["ssh_host"]):
                raise ValueError("invalid ChatClash subscription source")
        elif item.get("type") == OPENAI_TYPE:
            if (set(item) - {"id", "type", "enabled", "monthly_usd"}
                    or ("monthly_usd" in item and credit_usd(item["monthly_usd"]) <= 0)):
                raise ValueError("invalid API credit source")
        elif item.get("type") != AZURE_TYPE or set(item) != {"id", "type", "enabled"}:
            raise ValueError("invalid resource subscription source")
        seen.add(item["id"])
        result.append(dict(item))
    active = [item["type"] for item in result if item["enabled"] and item["type"] != google_ai.TYPE]
    if len(set(active)) != len(active):
        raise ValueError("only one active resource per type is supported")
    return result


def credit_usd(value: Any) -> Decimal:
    if not isinstance(value, str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,2})?", value):
        raise ValueError("invalid USD amount")
    return Decimal(value)


def credit_fields(row: dict[str, Any]) -> dict[str, Any]:
    """Parse one provider grant. Usage totals can span multiple grants."""
    result = {key: credit_usd(row.get(key)) for key in ("total_usd", "remaining_usd")}
    result["used_usd"] = result["total_usd"] - result["remaining_usd"]
    if result["total_usd"] <= 0 or result["used_usd"] < 0:
        raise ValueError("invalid credit balance")
    for key in ("observed_on", "expires_on"):
        value = row.get(key)
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("invalid credit date")
        result[key] = date.fromisoformat(value)
    return result


# Retain the original parser name for existing Azure integrations.
azure_credit_fields = credit_fields

_CREDIT_KEYS = {"total_usd", "remaining_usd", "observed_on", "expires_on"}
_BROWSER_KEYS = {"schema", "status", "attempted_at", "last_success_at", "balance", "history"}
_BROWSER_ERRORS = {"auth_required", "account_mismatch", "invalid_data", "network_error", "timeout", "browser_error"}
_BEIJING = timezone(timedelta(hours=8))


def _private_json(path: Path, limit: int) -> dict:
    if (path.is_symlink() or not path.is_file() or path.stat().st_size > limit):
        raise ValueError("invalid credit snapshot file")
    raw = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_pairs)
    if not isinstance(raw, dict):
        raise ValueError("invalid credit snapshot")
    return raw


def google_snapshot(source: dict, private_root: Path | None, prior: dict, now: datetime, *,
                    collect: bool = False) -> dict:
    """Load membership metadata separately from the usage snapshot. Never fall back across accounts."""
    plan = {}
    browser = None
    web = source.get("usage_source") == "gemini-web"
    isolated = source.get("usage_source") == "antigravity-cli"
    filename = google_ai.row_id(source) + ".json" if web or isolated else "plan.json"
    if private_root is not None:
        folder = private_root / google_ai.TYPE
        try:
            if not private_root.is_symlink() and not folder.is_symlink():
                plan = _private_json(folder / filename, 4096)
                if web and plan.get("auto_update") is True:
                    path = folder / (google_ai.row_id(source) + ".browser.json")
                    if path.is_symlink() or path.exists():
                        browser = _private_json(path, 4096)
        except (OSError, ValueError, TypeError, RecursionError):
            # A broken browser file is an error, distinct from waiting for the first attempt.
            browser = {}
    if web:
        return google_ai.web_observation(source, plan, now, browser=browser)
    if isolated:
        return google_ai.observation(plan, prior, now, collect=collect, source=source)
    row = google_ai.observation(plan, prior, now, collect=collect)
    if google_ai.label(source):
        row["label"] = google_ai.label(source)
    return row


def gemini_snapshot(private_root: Path | None, *, now: datetime) -> dict:
    """Read only the local collector's latest validated, project-bound observation."""
    result = {"id": "free", "type": gemini.TYPE, "status": "pending",
              "checked_at": None, "last_successful_at": None, "quota": None}
    if private_root is None:
        return result
    folder = private_root / gemini.TYPE
    path = folder / "free.browser.json"
    try:
        if private_root.is_symlink() or folder.is_symlink() or path.is_symlink():
            raise ValueError("unsafe browser snapshot path")
        if not path.exists():
            return result
        raw = _private_json(path, 64 * 1024)
        if (raw.keys() != {"schema", "status", "attempted_at", "last_success_at", "quota"}
                or type(raw["schema"]) is not int or raw["schema"] != 1
                or raw["status"] not in _BROWSER_ERRORS | {"ok", "not_free", "permission_required", "availability_redirect"}):
            raise ValueError("invalid free-tier state")
        attempt = _timestamp(raw["attempted_at"], now)
        status = raw["status"]
        if raw["quota"] is None:
            if status == "ok" or raw["last_success_at"] is not None:
                raise ValueError("missing quota")
        else:
            success = _timestamp(raw["last_success_at"], now)
            if success > attempt or (status == "ok" and success != attempt):
                raise ValueError("inconsistent observation")
            quota = gemini.validate_quota(raw["quota"])
            if status not in {"account_mismatch", "not_free"}:
                result.update(quota=quota, last_successful_at=raw["last_success_at"])
            if status == "ok" and now - success > timedelta(hours=36):
                status = "overdue"
        result.update(status=status, checked_at=raw["attempted_at"])
    except (OSError, ValueError, TypeError, OverflowError, RecursionError):
        result["status"] = "invalid_data"
    return result


def ultra_snapshot(private_root: Path | None, *, now: datetime) -> dict:
    """Read a minimal dated grant. A browser observation supersedes the manual seed."""
    result = {"id": "ultra", "type": gemini.ULTRA_TYPE, "status": "pending", "grant": None,
              "checked_at": None, "last_successful_at": None, "browser": False}
    if private_root is None:
        return result
    folder = private_root / gemini.ULTRA_TYPE
    browser = folder / "ultra.browser.json"
    try:
        if private_root.is_symlink() or folder.is_symlink() or browser.is_symlink():
            raise ValueError("unsafe grant directory")
        automated = browser.exists()
        path = browser if automated else folder / "ultra.json"
        if path.is_symlink():
            raise ValueError("unsafe grant path")
        if not path.exists():
            return result
        if path.stat().st_mode & 0o077:
            raise ValueError("grant must be private")
        raw = _private_json(path, 4096)
        if not automated:
            if raw.keys() != {"observed_at", "grant"}:
                raise ValueError("unexpected manual fields")
            raw = dict(schema=1, status="ok", grant=raw["grant"],
                       attempted_at=raw["observed_at"], last_success_at=raw["observed_at"])
        if (raw.keys() != {"schema", "status", "attempted_at", "last_success_at", "grant"}
                or type(raw["schema"]) is not int or raw["schema"] != 1
                or raw["status"] not in _BROWSER_ERRORS | {"ok"}):
            raise ValueError("invalid grant state")
        attempt = _timestamp(raw["attempted_at"], now)
        status = raw["status"]
        result.update(checked_at=raw["attempted_at"], browser=automated)
        if raw["grant"] is None:
            if status == "ok" or raw["last_success_at"] is not None:
                raise ValueError("missing grant")
        elif status not in {"account_mismatch", "invalid_data"}:
            success = _timestamp(raw["last_success_at"], now)
            if success > attempt or (status == "ok" and success != attempt):
                raise ValueError("inconsistent grant timestamps")
            grant = gemini.validate_grant(raw["grant"], observed_on=success.astimezone(_BEIJING).date())
            today = now.astimezone(_BEIJING).date().isoformat()
            if grant["month"] != today[:7] or grant["expires_on"] < today:
                status = "outdated"
            else:
                result.update(grant=grant, last_successful_at=raw["last_success_at"])
                if status == "ok" and now - success > timedelta(hours=36):
                    status = "overdue"
        result["status"] = status
    except (ValueError, OSError, TypeError, OverflowError, RecursionError):
        result["status"] = "invalid_data"
    return result


def _validate_balance(row: dict, today: date, *, openai: bool = False) -> dict:
    # A verified empty list is a dated observation, not a grant with invented terms.
    if (openai and isinstance(row, dict) and set(row) == {"observed_on", "no_grants"}
            and row["no_grants"] is True and isinstance(row["observed_on"], str)):
        day = date.fromisoformat(row["observed_on"])
        if day > today or day.isoformat() != row["observed_on"]:
            raise ValueError("invalid empty grant observation")
        return {"observed_on": day, "no_grants": True}
    if not isinstance(row, dict) or set(row) != _CREDIT_KEYS:
        raise ValueError("unexpected credit fields")
    fields = credit_fields(row)
    if fields["observed_on"] > min(today, fields["expires_on"]):
        raise ValueError("invalid credit observation date")
    return fields


def _timestamp(value: str, now: datetime) -> datetime:
    if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", value):
        raise ValueError("invalid browser timestamp")
    timestamp = parse_observation_time(value)
    if timestamp > now + timedelta(minutes=5):
        raise ValueError("future browser timestamp")
    return timestamp


def _browser_credit(raw: dict, now: datetime, *, openai: bool = False) -> dict:
    """Project fixed fields only. Never publish arbitrary native-host messages or full history."""
    if (set(raw) != _BROWSER_KEYS or type(raw["schema"]) is not int or raw["schema"] != 1
            or not isinstance(raw["status"], str)
            or raw["status"] not in _BROWSER_ERRORS | {"ok"}):
        raise ValueError("invalid browser credit state")
    attempt = _timestamp(raw["attempted_at"], now)
    history = raw["history"]
    if not isinstance(history, list) or len(history) > 90:
        raise ValueError("invalid credit history")
    result = {"browser": True, "status": raw["status"], "checked_at": attempt.isoformat().replace("+00:00", "Z")}
    if raw["balance"] is None:
        if raw["status"] == "ok" or raw["last_success_at"] is not None or history:
            raise ValueError("missing browser balance")
        return result

    success = _timestamp(raw["last_success_at"], now)
    if success > attempt:
        raise ValueError("inconsistent browser timestamp")
    today = success.astimezone(_BEIJING).date()
    latest = _validate_balance(raw["balance"], today, openai=openai)
    if latest.get("no_grants") and latest["observed_on"] != today:
        raise ValueError("stale empty grant list")
    rows = [_validate_balance(row, today, openai=openai) for row in history]
    if (not rows or rows[-1] != latest or
            any(a["observed_on"] >= b["observed_on"] for a, b in zip(rows, rows[1:]))):
        raise ValueError("inconsistent credit history")
    # Stop at a renewal, upward adjustment or different total. A calendar
    # interval is useful even with gaps, but never infer a daily rate.
    for earlier, later in reversed(list(zip(rows, rows[1:]))):
        if earlier.get("no_grants") or later.get("no_grants"):
            break
        if (earlier["expires_on"] != latest["expires_on"] or earlier["total_usd"] != latest["total_usd"]
                or earlier["remaining_usd"] < later["remaining_usd"]
                or (latest["observed_on"] - earlier["observed_on"]).days > 7):
            break
        result["comparison"] = {"observed_on": earlier["observed_on"].isoformat(),
                                "remaining_usd": str(earlier["remaining_usd"])}
    if raw["status"] == "ok" and now - success > timedelta(hours=36):
        result["status"] = "overdue"
    return {**result, **raw["balance"], "last_successful_at": success.isoformat().replace("+00:00", "Z")}


def credit_snapshot(source: dict, private_dir: Path | None, now: str, prior: dict) -> dict:
    """Read the latest ChatBrowser result or fall back to a dated manual balance."""
    kind = source["type"]
    result = {"id": source["id"], "type": kind, "status": "invalid_data"}
    if private_dir is None or kind not in CREDIT_TYPES or not _ID.fullmatch(source["id"]):
        return result
    if kind == OPENAI_TYPE:
        result["browser"] = True
        if "monthly_usd" in source:
            result["monthly_usd"] = source["monthly_usd"]
    folder = private_dir / kind
    if private_dir.is_symlink() or folder.is_symlink():
        return result
    checked = parse_observation_time(now)
    if checked.tzinfo is None:
        return result
    today = checked.astimezone(_BEIJING).date()
    state = folder / (source["id"] + ".browser.json")
    cached = (prior.get("type") == kind and prior.get("id") == source["id"]
              and prior.get("browser") is True and prior.get("status") != "pending")
    if cached or state.is_symlink() or state.exists():
        result["browser"] = True
        try:
            result.update(_browser_credit(_private_json(state, 64 * 1024), checked, openai=kind == OPENAI_TYPE))
            if "remaining_usd" in result or result.get("no_grants"):
                return result
        except (OSError, ValueError, RecursionError, OverflowError):
            # If the sidecar is missing or corrupt, revalidate the same
            # source's previous successful observation before reusing it.
            if cached and prior.get("last_successful_at"):
                try:
                    success = _timestamp(prior["last_successful_at"], checked)
                    keys = _CREDIT_KEYS
                    if kind == OPENAI_TYPE and prior.get("no_grants") is True and not (
                            {"total_usd", "remaining_usd", "expires_on"} & prior.keys()):
                        keys = {"observed_on", "no_grants"}
                    balance = {key: prior.get(key) for key in keys}
                    _validate_balance(balance, success.astimezone(_BEIJING).date(), openai=kind == OPENAI_TYPE)
                    return {**result, **balance, "last_successful_at": success.isoformat().replace("+00:00", "Z")}
                except (ValueError, OverflowError):
                    pass
    elif kind == OPENAI_TYPE:
        result["status"] = "pending"
    if kind == OPENAI_TYPE:
        # A configured plan allowance isn't proof that a grant was issued.
        return result
    try:
        manual = _private_json(folder / (source["id"] + ".json"), 2048)
        _validate_balance(manual, today)
        if not result.get("browser"):
            result["status"] = "ok"
        return {**result, **manual}
    except (OSError, ValueError, RecursionError):
        return result


def _utc_time(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("resource time is missing")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("resource time is invalid") from exc
    if parsed.tzinfo is None:
        raise ValueError("resource time needs timezone")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _amount(value: Any) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError("resource amount is invalid")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("resource amount is invalid") from exc
    if not number.is_finite() or number < 0 or number > Decimal("1e24"):
        raise ValueError("resource amount is invalid")
    return number


def _number(value: Decimal) -> int | str:
    return int(value) if value == value.to_integral_value() else format(value, "f")


def normalize_package(raw: dict[str, Any]) -> dict[str, Any]:
    """One package is one record; periods, units and coverage never get summed."""
    if not isinstance(raw, dict) or not isinstance(raw.get("InstanceId"), str) or not _PACK_ID.fullmatch(raw["InstanceId"]):
        raise ValueError("invalid shared traffic package ID")
    unit = raw.get("TotalAmountUnit")
    total, remaining = _amount(raw.get("TotalAmount")), _amount(raw.get("RemainingAmount"))
    remaining_unit = raw.get("RemainingAmountUnit")
    # BSS reports an exhausted GB pack as 0 Byte. Zero is unit-independent;
    # nonzero mixed units remain untrusted and are never subtracted.
    if (not isinstance(unit, str) or unit not in _UNITS
            or (remaining_unit != unit and not (remaining == 0 and remaining_unit == "Byte"))):
        raise ValueError("resource units are unknown or mixed")
    if remaining > total:
        raise ValueError("remaining exceeds total")
    used = total - remaining
    # Remark is account-controlled free text; keep it out of durable snapshots.
    region = raw.get("Region")
    region = region if isinstance(region, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,40}", region) else "未知区域"
    return {"id": raw["InstanceId"], "label": "公网共享流量包", "total": _number(total),
            "remaining": _number(remaining), "used": _number(used), "unit": unit,
            "progress_percent": float(used / total * 100) if total else None,
            "effective_at": _utc_time(raw.get("EffectiveTime")),
            "expires_at": _utc_time(raw.get("ExpiryTime")),
            "region": region, "deduct_type": "Absolute" if raw.get("DeductType") == "Absolute" else "未知"}


def normalize_qiniu_package(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize one Qiniu monthly resource-pack overview row."""
    if not isinstance(raw, dict):
        raise ValueError("invalid Qiniu resource package")
    item = raw.get("item_name")
    zone = raw.get("zone_name")
    window = raw.get("available_time")
    unit = raw.get("respack_unit")
    if (not isinstance(item, str) or not 1 <= len(item) <= 120
            or not isinstance(zone, str) or not 1 <= len(zone) <= 80
            or not isinstance(window, str) or not 1 <= len(window) <= 40
            or not isinstance(unit, str) or not re.fullmatch(r"[A-Za-z0-9/._-]{1,24}", unit)):
        raise ValueError("invalid Qiniu resource package labels")
    total = _amount(raw.get("total_surplus"))
    used = _amount(raw.get("month_used"))
    remaining = _amount(raw.get("month_remain"))
    if total < 0 or used < 0 or remaining < 0 or remaining > total or used > total:
        raise ValueError("invalid Qiniu resource package quantities")
    identity = hashlib.sha256(f"{item}\0{zone}\0{window}\0{unit}".encode()).hexdigest()[:24]
    result = {"id": f"qiniu-{identity}", "label": item, "total": _number(total),
              "remaining": _number(remaining), "used": _number(used), "unit": unit,
              "progress_percent": float(used / total * 100) if total else None,
              "region": zone, "available_time": window}
    if raw.get("effective_start") is not None and raw.get("effective_end") is not None:
        result["effective_at"] = _utc_time(raw["effective_start"])
        result["expires_at"] = _utc_time(raw["effective_end"])
    return result


def query_aliyun_packages(fetch_page: Callable[[int, int], dict], *, page_size: int = 300) -> list[dict]:
    if type(page_size) is not int or not 1 <= page_size <= 300:
        raise ValueError("invalid page size")
    found: list[dict] = []
    seen: set[str] = set()
    expected_total = None
    page = 1
    while True:
        body = fetch_page(page, page_size)
        if not isinstance(body, dict):
            raise ResourceFetchError("invalid_data")
        code = body.get("Code")
        success = body.get("Success")
        if (code is not None and not isinstance(code, str)) or (success is not None and type(success) is not bool):
            raise ResourceFetchError("invalid_data")
        if code != "Success":
            raise ResourceFetchError(_business_error_kind(code))
        if success is not True:
            raise ResourceFetchError("invalid_data")
        data = body.get("Data")
        if not isinstance(data, dict):
            raise ResourceFetchError("invalid_data")
        count = _canonical_uint(data.get("TotalCount"), _MAX_ROWS)
        if count is None or (expected_total is not None and count != expected_total):
            raise ResourceFetchError("invalid_data")
        expected_total = count
        if _canonical_uint(data.get("PageNum"), 1000) != page:
            raise ResourceFetchError("invalid_data")
        if _canonical_uint(data.get("PageSize"), 300) != page_size:
            raise ResourceFetchError("invalid_data")
        instances = data.get("Instances")
        rows = [] if count == 0 and instances is None else instances.get("Instance") if isinstance(instances, dict) else None
        expected_rows = min(page_size, count - (page - 1) * page_size)
        if not isinstance(rows, list) or len(rows) != expected_rows:
            raise ResourceFetchError("invalid_data")
        for row in rows:
            if not isinstance(row, dict):
                raise ResourceFetchError("invalid_data")
            pack_id = row.get("InstanceId")
            if not isinstance(pack_id, str) or not 1 <= len(pack_id) <= 256 or pack_id in seen:
                raise ResourceFetchError("invalid_data")
            seen.add(pack_id)
            # Official resource-pack IDs observed for shared traffic start flowpack-.
            # Never infer traffic use from unrelated storage or CDN commodity codes.
            if _PACK_ID.fullmatch(pack_id) and row.get("Status") == "Available":
                found.append(row)
        if page * page_size >= count:
            break
        if page >= 1000:
            raise ResourceFetchError("invalid_data")
        page += 1
    if len(seen) != expected_total:
        raise ResourceFetchError("invalid_data")
    return found


def _canonical_uint(value: Any, maximum: int) -> int | None:
    if type(value) is int:
        return value if 0 <= value <= maximum else None
    if isinstance(value, str) and re.fullmatch(r"0|[1-9][0-9]*", value) and len(value) <= 6:
        parsed = int(value)
        return parsed if parsed <= maximum else None
    return None


def _business_error_kind(code: str | None) -> str:
    if code and ("NotAuthorized" in code or code in {"Forbidden", "AccessDenied", "NoPermission"}):
        return "permission_denied"
    if code and any(token in code for token in ("AccessKey", "Signature", "SecurityToken")):
        return "auth_error"
    return "invalid_data"


def _aliyun_profile(profile: str) -> tuple[str, str]:
    result = None
    try:
        from chatenv import BaseEnvConfig, EnvStore, get_paths, load_config_providers
        load_config_providers()
        matches = [cls for cls in BaseEnvConfig._registry if cls.get_storage_name().lower() == "aliyun"]
        if len(matches) == 1:
            schema = matches[0]
            store = EnvStore(get_paths().envs_dir)
            path = store.profile_path(schema, profile)
            if path.is_file() and not any(part.is_symlink() for part in (path, *path.parents)):
                values = store.load_path(path, interpolate=False)
                fields = {field.env_key for field in schema.get_fields().values()}
                ids = [key for key in fields if key.endswith("ACCESS_KEY_ID")]
                secrets = [key for key in fields if key.endswith("ACCESS_KEY_SECRET")]
                if len(ids) == len(secrets) == 1 and values.get(ids[0]) and values.get(secrets[0]):
                    result = values[ids[0]], values[secrets[0]]
    except Exception:
        pass
    if result is None:
        raise ResourceFetchError("auth_error")
    return result


def fetch_aliyun_shared_traffic(source: dict[str, Any]) -> list[dict]:
    """Official BssOpenApi read only query. No SDK response or exception is logged."""
    kind = None
    try:
        access_id, access_secret = _aliyun_profile(source["profile"])
        from alibabacloud_tea_openapi.client import Client
        from alibabacloud_tea_openapi.models import Config, Params, OpenApiRequest
        from alibabacloud_tea_util.models import RuntimeOptions
        client = Client(Config(access_key_id=access_id, access_key_secret=access_secret,
                               endpoint="business.aliyuncs.com", protocol="HTTPS",
                               connect_timeout=5000, read_timeout=15000))
        params = Params(action="QueryResourcePackageInstances", version="2017-12-14",
                        protocol="HTTPS", pathname="/", method="GET", auth_type="AK",
                        body_type="json", req_body_type="json", style="RPC")
        runtime = RuntimeOptions(connect_timeout=5000, read_timeout=15000)
        def page(number: int, size: int) -> dict:
            response = client.call_api(params, OpenApiRequest(query={"PageNum": str(number), "PageSize": str(size)}), runtime)
            return response.get("body", response)
        return query_aliyun_packages(page)
    except ResourceFetchError as exc:
        kind = exc.kind
    except Exception as exc:
        code = str(getattr(exc, "code", ""))
        kind = _business_error_kind(code) if code else "network_error"
    raise ResourceFetchError(kind or "network_error")


def fetch_qiniu_traffic(source: dict[str, Any]) -> list[dict]:
    """Read Qiniu's current monthly resource-pack summary through Chatqiniu."""
    try:
        from chatqiniu.client import QiniuApiError, QiniuClient
        from chatqiniu.config import load_settings
        client = QiniuClient(load_settings(source["profile"]))
        payload = client.billing_resource_pack_month_overview()
        listing = client.billing_resource_pack_list()
        if (not isinstance(payload, dict) or payload.get("code") != 0 or not isinstance(payload.get("data"), list)
                or not isinstance(listing, dict) or listing.get("code") != 0 or not isinstance(listing.get("data"), list)):
            raise ResourceFetchError("invalid_data")
        active = [row for row in listing["data"] if isinstance(row, dict) and row.get("status") == 2]
        for row in payload["data"]:
            if not isinstance(row, dict):
                continue
            item = str(row.get("item_name", ""))
            candidates = []
            for package in active:
                name = str(package.get("respack_name", ""))
                if "回源" in item and "回源" in name:
                    candidates.append(package)
                elif "CDN加速" in item and "回源" not in name and "加速" in name:
                    candidates.append(package)
                elif "AI推理" in item and "推理" in name:
                    candidates.append(package)
            if len(candidates) == 1:
                row["effective_start"] = candidates[0].get("effective_start")
                row["effective_end"] = candidates[0].get("effective_end")
            elif candidates:
                ends = [x.get("effective_end") for x in candidates if isinstance(x.get("effective_end"), str)]
                starts = [x.get("effective_start") for x in candidates if isinstance(x.get("effective_start"), str)]
                if ends: row["effective_end"] = min(ends)
                if starts: row["effective_start"] = min(starts)
        return payload["data"]
    except ResourceFetchError:
        raise
    except Exception as exc:
        code = str(getattr(exc, "status_code", ""))
        if code in {"401", "403"}:
            raise ResourceFetchError("permission_denied") from exc
        if exc.__class__.__name__ == "QiniuApiError":
            raise ResourceFetchError("network_error") from exc
        raise ResourceFetchError("auth_error" if "credential" in str(exc).lower() else "network_error") from exc


def _selector(source: dict[str, Any]) -> str:
    """Stable nonsecret binding; profile labels never enter public snapshots."""
    identity = f'{source["type"]}\0{source["profile"]}'.encode("utf-8")
    return hashlib.sha256(identity).hexdigest()


def _safe_cached(prior: dict, selector: str, source_type: str) -> tuple[list[dict], str] | None:
    if (prior.get("selector") != selector or prior.get("type") != source_type
            or not (prior.get("status") in {"ok", "empty"} or prior.get("stale") is True)):
        return None
    try:
        observed = prior["last_successful_at"]
        _utc_time(observed)
        rows = prior["records"]
        if not isinstance(rows, list) or len(rows) > _MAX_ROWS:
            return None
        if prior.get("status") == "ok" and not rows:
            return None
        if prior.get("status") == "empty" and rows:
            return None
        safe = []
        seen = set()
        for row in rows:
            if not isinstance(row, dict):
                return None
            if source_type == QINIU_TYPE:
                normalized = dict(row)
                if (not isinstance(normalized.get("id"), str) or not normalized["id"].startswith("qiniu-")
                        or not isinstance(normalized.get("label"), str)
                        or not isinstance(normalized.get("unit"), str)):
                    return None
                normalized = normalize_qiniu_package({
                    "item_name": normalized["label"], "zone_name": normalized.get("region", "未知区域"),
                    "available_time": normalized.get("available_time", "全时段"),
                    "total_surplus": normalized["total"], "month_used": normalized["used"],
                    "month_remain": normalized["remaining"], "respack_unit": normalized["unit"],
                })
            else:
                normalized = normalize_package({
                    "InstanceId": row["id"], "TotalAmount": row["total"],
                    "RemainingAmount": row["remaining"], "TotalAmountUnit": row["unit"],
                    "RemainingAmountUnit": row["unit"], "EffectiveTime": row["effective_at"],
                    "ExpiryTime": row["expires_at"], "Region": row.get("region"),
                    "DeductType": row.get("deduct_type"),
                })
            if normalized["id"] in seen or _amount(row["used"]) != _amount(normalized["used"]):
                return None
            if normalized["progress_percent"] is None:
                if row.get("progress_percent") is not None:
                    return None
            elif (abs(_amount(row["progress_percent"]) - Decimal(str(normalized["progress_percent"])))
                  > Decimal("0.000001")):
                return None
            seen.add(normalized["id"])
            safe.append(normalized)
        return safe, observed
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return None


def collect_resources(sources: list[dict], previous: list[dict], fetch_source: Callable[[dict], list[dict]], *,
                      now: str, private_dir: Path | None = None) -> list[dict]:
    old = {row.get("id"): row for row in previous if isinstance(row, dict)}
    output = []
    for source in sources:
        if not source["enabled"]:
            continue
        if source["type"] == kling.TYPE:
            if private_dir is None:
                raise ValueError("Kling requires private runtime storage")
            output.append(kling.collect(private_dir, old.get(kling.TYPE, {}), now))
            continue
        if source["type"] == google_ai.TYPE:
            output.append(google_snapshot(source, private_dir, old.get(source["id"], {}),
                                          parse_observation_time(now), collect=True))
            continue
        if source["type"] == gemini.ULTRA_TYPE:
            output.append(ultra_snapshot(private_dir, now=parse_observation_time(now)))
            continue
        if source["type"] == gemini.TYPE:
            output.append(gemini_snapshot(private_dir, now=parse_observation_time(now)))
            continue
        if source["type"] == xmrth.TYPE:
            output.append(xmrth.collect(source, old.get(source["id"], {}), now))
            continue
        if source["type"] in CREDIT_TYPES:
            output.append(credit_snapshot(source, private_dir, now, old.get(source["id"], {})))
            continue
        prior = old.get(source["id"], {})
        selector = _selector(source)
        label = "七牛云流量资源包" if source["type"] == QINIU_TYPE else "阿里云公网共享流量"
        source_url = QINIU_SOURCE_URL if source["type"] == QINIU_TYPE else SOURCE_URL
        normalizer = normalize_qiniu_package if source["type"] == QINIU_TYPE else normalize_package
        result = {"id": source["id"], "type": source["type"], "label": label,
                  "scope": "账号级", "source_url": source_url, "selector": selector, "checked_at": now,
                  "last_successful_at": None, "stale": False, "records": []}
        try:
            rows = fetch_source(source)
            result["records"] = [normalizer(row) for row in rows]
            result["status"] = "ok" if result["records"] else "empty"
            result["last_successful_at"] = now
        except ResourceFetchError as exc:
            result["status"] = exc.kind
        except (ValueError, TypeError, KeyError):
            result["status"] = "invalid_data"
        except Exception:
            result["status"] = "network_error"
        if result.get("status") not in {"ok", "empty"}:
            cache = _safe_cached(prior, selector, source["type"])
            if cache is not None:
                result["records"], result["last_successful_at"] = cache
                result["stale"] = True
        output.append(result)
    return output
