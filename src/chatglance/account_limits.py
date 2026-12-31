"""Build account/quota cards for the ChatArch Glance dashboard."""

from __future__ import annotations

from copy import deepcopy
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import html
import hashlib
import json
import calendar
import math
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import yaml

from .native_calendar import CALENDAR_HEAD, CALENDAR_STYLES

ACCOUNT_LIMITS_PAGE_NAME = "订阅详情"
LEGACY_ACCOUNT_LIMITS_PAGE_NAMES = {"Account Limits", "账号额度", "账号用量", "额度", "Codex 额度"}
DEFAULT_PAGE_SLUG = "account-limits"
DEFAULT_WIDGET_TITLE = "订阅详情"
BEIJING_TIMEZONE = timezone(timedelta(hours=8))

SECRET_KEYS = {
    "api_key",
    "access_token",
    "refresh_token",
    "id_token",
    "token",
    "cookie",
    "authorization",
    "password",
    "secret",
}
SECRET_ASSIGNMENT_PATTERN = re.compile(
    r"\b(access_token|refresh_token|id_token|token|authorization|cookie|api[_-]?key|proxy|password|secret)\s*[:=]\s*\S+",
    re.I,
)
BEARER_PATTERN = re.compile(r"Bearer\s+\S+", re.I)


def text_value(value: Any, fallback: str = "") -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text or fallback


def html_text(value: Any, fallback: str = "—") -> str:
    return html.escape(text_value(value, fallback), quote=True)


def _display_error(value: Any) -> str:
    text = text_value(value)
    text = BEARER_PATTERN.sub("Bearer [REDACTED]", text)
    text = SECRET_ASSIGNMENT_PATTERN.sub("[redacted secret]", text)
    return text[:220]


def _safe_number(value: Any) -> int | float | None:
    if isinstance(value, bool) or value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() else number


def _fmt_number(value: Any) -> str:
    number = _safe_number(value)
    if number is None:
        return "—"
    if isinstance(number, int):
        return f"{number:,}"
    return f"{number:,.1f}"


def _fmt_percent(value: Any) -> str:
    number = _safe_number(value)
    if number is None:
        return "—"
    return f"{float(number):.1f}%"


def _fmt_reset(value: Any) -> str:
    text = text_value(value)
    if not text:
        return "—"
    normalized = text.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return text
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    local = dt.astimezone(BEIJING_TIMEZONE)
    return local.strftime("%Y-%m-%d %H:%M").strip()


def _fmt_beijing_iso(value: Any) -> str:
    dt = _parse_datetime(value)
    if dt is None:
        return text_value(value)
    return dt.replace(microsecond=0).isoformat()


def _reset_date(value: Any) -> str:
    formatted = _fmt_reset(value)
    if formatted == "—":
        return "—"
    return formatted.split()[0] if " " in formatted else formatted


def _parse_datetime(value: Any) -> datetime | None:
    text = text_value(value)
    if not text:
        return None
    normalized = text.replace("Z", "+00:00")
    # The public Codex reset tracker keeps Beijing time as
    # ``YYYY-MM-DD HH:MM:SS +0800``. Python 3.10's ``fromisoformat`` is stricter
    # than newer versions, so normalize both the separator and timezone offset.
    if " " in normalized and "T" not in normalized:
        parts = normalized.split()
        if len(parts) == 1:
            normalized = parts[0]
        elif len(parts) == 2:
            normalized = "T".join(parts)
        else:
            normalized = f"{parts[0]}T{parts[1]}{''.join(parts[2:])}"
    if len(normalized) >= 5 and normalized[-5] in "+-" and normalized[-2] != ":":
        normalized = f"{normalized[:-2]}:{normalized[-2:]}"
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(BEIJING_TIMEZONE)


def _list_text(values: Any) -> str:
    if isinstance(values, list):
        return ", ".join(text_value(value) for value in values if text_value(value)) or "—"
    return text_value(values, "—")


def _usage_value(account: dict[str, Any], key: str) -> Any:
    usage = account.get("usage") if isinstance(account.get("usage"), dict) else {}
    if key in usage:
        return usage.get(key)
    if key == "total_requests":
        if "requests_total" in account:
            return account.get("requests_total")
        return (usage.get("total") or {}).get("requests") if isinstance(usage.get("total"), dict) else None
    if key == "daily_requests":
        if "requests_daily" in account:
            return account.get("requests_daily")
        return (usage.get("daily") or {}).get("requests") if isinstance(usage.get("daily"), dict) else None
    if key == "monthly_requests":
        if "requests_monthly" in account:
            return account.get("requests_monthly")
        return (usage.get("monthly") or {}).get("requests") if isinstance(usage.get("monthly"), dict) else None
    if key == "total_all_tokens":
        if "all_tokens_total" in account:
            return account.get("all_tokens_total")
        if "tokens_used" in account:
            return account.get("tokens_used")
        return (usage.get("total") or {}).get("allTokens") if isinstance(usage.get("total"), dict) else None
    return None


def _is_secret_key(key: Any) -> bool:
    lowered = str(key or "").strip().lower().replace("-", "_")
    return lowered in SECRET_KEYS or lowered.endswith("_token") or lowered.endswith("_key") or "cookie" in lowered


def _strip_secrets(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _strip_secrets(item) for key, item in value.items() if not _is_secret_key(key)}
    if isinstance(value, list):
        return [_strip_secrets(item) for item in value]
    return value


def _account_id(account: dict[str, Any]) -> str:
    return text_value(account.get("account_id") or account.get("id"))


def _account_name(account: dict[str, Any]) -> str:
    return text_value(account.get("account_name") or account.get("name"), "unknown")


def _normalize_text_list(value: Any, fallback_value: Any = None) -> list[str]:
    candidates = value if isinstance(value, list) else [fallback_value if value is None else value]
    return [text_value(item) for item in candidates if text_value(item)]


def _normalize_account_entry(account: dict[str, Any]) -> dict[str, Any]:
    usage = {
        "total_requests": _usage_value(account, "total_requests"),
        "daily_requests": _usage_value(account, "daily_requests"),
        "monthly_requests": _usage_value(account, "monthly_requests"),
        "total_all_tokens": _usage_value(account, "total_all_tokens"),
    }
    return {
        "account_id": _account_id(account),
        "account_name": _account_name(account),
        "profiles": _normalize_text_list(account.get("profiles"), account.get("profile")),
        "models": _normalize_text_list(account.get("models"), account.get("model")),
        "permissions": account.get("permissions") if isinstance(account.get("permissions"), list) else [],
        "rate_limit": account.get("rate_limit") if isinstance(account.get("rate_limit"), dict) else {},
        "usage": usage,
        "source": text_value(account.get("source"), "crs-key-info"),
    }


def _merge_unique_list(existing: list[str], values: list[str]) -> list[str]:
    merged = list(existing)
    for value in values:
        if value and value not in merged:
            merged.append(value)
    return merged


def _merge_account(existing: dict[str, Any], incoming: dict[str, Any]) -> None:
    existing["profiles"] = _merge_unique_list(existing.get("profiles", []), incoming.get("profiles", []))
    existing["models"] = _merge_unique_list(existing.get("models", []), incoming.get("models", []))
    existing["permissions"] = _merge_unique_list(existing.get("permissions", []), incoming.get("permissions", []))
    existing_usage = existing.setdefault("usage", {})
    for key, value in incoming.get("usage", {}).items():
        current = _safe_number(existing_usage.get(key))
        candidate = _safe_number(value)
        if candidate is not None and (current is None or candidate > current):
            existing_usage[key] = candidate
    if not existing.get("rate_limit") and incoming.get("rate_limit"):
        existing["rate_limit"] = incoming.get("rate_limit")


def _normalize_public_reset_event(event: dict[str, Any]) -> dict[str, Any] | None:
    reset_at = event.get("time_bjt") or event.get("date_bjt") or event.get("time_utc") or event.get("reset_at")
    if not reset_at:
        return None
    return {
        "kind": "official",
        "label": text_value(event.get("scope"), "Official reset"),
        "reset_at": reset_at,
        "date_bjt": text_value(event.get("date_bjt")),
        "time_bjt": text_value(event.get("time_bjt")),
        "event_id": text_value(event.get("event_id")),
        "source_url": text_value(event.get("source_url")),
        "source": text_value(event.get("source"), "codexreset.org"),
    }


def _normalize_codex_reset(safe: dict[str, Any]) -> dict[str, Any]:
    raw_reset = safe.get("codex_reset") if isinstance(safe.get("codex_reset"), dict) else {}
    source = text_value(raw_reset.get("source"), "https://codexreset.org/")
    status = text_value(raw_reset.get("status"), "ok") if isinstance(raw_reset, dict) else "ok"
    raw_events = raw_reset.get("events") if isinstance(raw_reset, dict) and isinstance(raw_reset.get("events"), list) else []
    events: list[dict[str, Any]] = []
    for raw_event in raw_events:
        if not isinstance(raw_event, dict):
            continue
        event = _normalize_public_reset_event(raw_event)
        if event is not None:
            events.append(event)

    events.sort(key=lambda item: text_value(item.get("reset_at")), reverse=True)
    latest = events[0] if events else raw_reset.get("latest") if isinstance(raw_reset, dict) and isinstance(raw_reset.get("latest"), dict) else {}
    return {
        "source": source,
        "status": status,
        "latest": latest,
        "events": events,
        "used_fallback": False,
        "using_last_known_values": bool(raw_reset.get("using_last_known_values")),
        "last_successful_at": text_value(raw_reset.get("last_successful_at")),
        "confirmed_reset_count": raw_reset.get("confirmed_reset_count", len(events)) if isinstance(raw_reset, dict) else len(events),
    }


def _safe_http_url(value: Any) -> str:
    text = text_value(value)
    if text.startswith(("https://", "http://")):
        return text
    return ""


def _progress_percent(value: Any) -> float | None:
    number = _safe_number(value)
    if number is None:
        return None
    return max(0.0, min(100.0, float(number)))


def _profile_probe_status(profile: dict[str, Any]) -> str:
    status = text_value(profile.get("status"), "ok")
    if status == "ok":
        return "valid"
    explicit = text_value(profile.get("credential_status"))
    if explicit:
        return explicit
    error_text = text_value(profile.get("error")).lower()
    if "401" in error_text or "oauth refresh failed" in error_text or "unauthorized" in error_text:
        return "invalid_or_expired"
    if "credential" in error_text:
        return "missing"
    return "probe_failed"


def _status_label(value: str) -> str:
    labels = {
        "valid": "有效",
        "invalid_or_expired": "已失效 / 需重新登录",
        "expired": "已过期 / 需重新登录",
        "missing": "缺少凭据",
        "probe_failed": "请求失败",
        "ok": "正常",
        "partial": "部分失败",
        "error": "失败",
    }
    return labels.get(value, value or "未知")


def _refresh_status(safe: dict[str, Any], codex_profiles: list[dict[str, Any]]) -> dict[str, Any]:
    raw = safe.get("refresh_status") if isinstance(safe.get("refresh_status"), dict) else {}
    failed = raw.get("failed_profiles") if isinstance(raw.get("failed_profiles"), list) else []
    ok_profiles = raw.get("ok_profiles") if isinstance(raw.get("ok_profiles"), list) else []
    if not raw:
        failed = [text_value(item.get("profile")) for item in codex_profiles if text_value(item.get("status"), "ok") != "ok"]
        ok_profiles = [text_value(item.get("profile")) for item in codex_profiles if text_value(item.get("status"), "ok") == "ok"]
    failed = [text_value(item) for item in failed if text_value(item)]
    ok_profiles = [text_value(item) for item in ok_profiles if text_value(item)]
    total = int(raw.get("profiles_total") or len(codex_profiles) or len(failed) + len(ok_profiles))
    status = text_value(raw.get("status"), "")
    if not status:
        status = "ok" if not failed else "error" if not ok_profiles else "partial"
    failures: list[dict[str, str]] = []
    by_profile = {text_value(item.get("profile")): item for item in codex_profiles}
    for profile in failed:
        item = by_profile.get(profile, {})
        failures.append(
            {
                "profile": profile,
                "credential_status": _profile_probe_status(item),
                "error_type": text_value(item.get("error_type")),
                "error": _display_error(item.get("error")),
                "last_successful_at": text_value(item.get("last_successful_at")),
                "using_last_known_values": "yes" if item.get("using_last_known_values") else "",
            }
        )
    return {
        "status": status,
        "profiles_total": total,
        "ok_count": int(raw.get("ok_count") or len(ok_profiles)),
        "failed_count": int(raw.get("failed_count") or len(failed)),
        "ok_profiles": ok_profiles,
        "failed_profiles": failed,
        "failures": failures,
    }


def _reset_policy(profile: dict[str, Any]) -> dict[str, Any]:
    auto = profile.get("auto_reset") if isinstance(profile.get("auto_reset"), dict) else {}
    return auto.get("policy") if isinstance(auto.get("policy"), dict) else {}


def _quota_label(profile: dict[str, Any]) -> str:
    seconds = _safe_number(_reset_policy(profile).get("target_window_seconds"))
    if seconds is not None and seconds > 0:
        if seconds >= 86400:
            return f"总额度（{_fmt_number(seconds / 86400)}天窗口）"
        return f"指定额度（{_fmt_number(seconds / 3600)}小时窗口）"
    return "使用额度"


def _primary_window(profile: dict[str, Any]) -> dict[str, Any] | None:
    windows = profile.get("windows") if isinstance(profile.get("windows"), list) else []
    candidates = [window for window in windows if isinstance(window, dict)]
    configured = _reset_policy(profile).get("target_window_seconds")
    if configured is not None:
        target = _safe_number(configured)
        if target is None or target <= 0:
            return None
        matches = []
        for window in candidates:
            duration = _safe_number(window.get("window_seconds"))
            if duration is None:
                minutes = _safe_number(window.get("window_minutes"))
                duration = minutes * 60 if minutes is not None else None
            if duration == target:
                matches.append(window)
        return matches[0] if len(matches) == 1 else None
    for window in candidates:
        if text_value(window.get("label")).lower() == "primary":
            return window
    return candidates[0] if candidates else None


def _render_reset_calendar(
    reset_events: list[dict[str, Any]],
    reference_month: tuple[int, int] | None = None,
    current_date: date | None = None,
    show_empty: bool = False,
) -> str:
    parsed_events: list[tuple[datetime, dict[str, Any]]] = []
    for event in reset_events:
        dt = _parse_datetime(event.get("reset_at"))
        if dt is not None:
            parsed_events.append((dt, event))
    if not parsed_events and not show_empty:
        return '<div class="codex-calendar-card"><p class="limit-muted">暂无 reset 记录。</p></div>'

    events_by_month_day: dict[tuple[int, int], dict[int, list[tuple[datetime, dict[str, Any]]]]] = defaultdict(lambda: defaultdict(list))
    for dt, event in parsed_events:
        events_by_month_day[(dt.year, dt.month)][dt.day].append((dt, event))

    # Keep the UI as a real Calendar: one visible month at a time, with compact
    # month options for looking back through recent reset history. Always offer
    # the current month (by Beijing date) first so the switcher automatically
    # gains new months as the date advances, even before any reset event has
    # been confirmed in them yet.
    if current_date is None:
        current_date = datetime.now(BEIJING_TIMEZONE).date()
    if reference_month is None:
        reference_month = (current_date.year, current_date.month)
    month_keys = [reference_month] + [month for month in sorted(events_by_month_day.keys(), reverse=True) if month != reference_month]
    month_keys = month_keys[:4]
    radios: list[str] = []
    options: list[str] = []
    month_panels: list[str] = []
    switch_rules: list[str] = []
    for index, (year, month) in enumerate(month_keys):
        month_id = f"codex-reset-month-{index}"
        month_class = f"codex-reset-month-panel-{index}"
        active_attr = " checked" if index == 0 else ""
        label = f"{year} 年 {month:02d} 月"
        radios.append(
            f'<input class="codex-calendar-radio" type="radio" name="codex-reset-month" id="{month_id}"{active_attr}>'
        )
        options.append(f'<label class="codex-calendar-option" for="{month_id}">{html_text(label)}</label>')
        switch_rules.append(
            f"#{month_id}:checked ~ .codex-calendar-panels .codex-calendar-month {{ display: none; }}\n"
            f"#{month_id}:checked ~ .codex-calendar-panels .{month_class} {{ display: block; }}\n"
            f"#{month_id}:checked ~ .codex-calendar-month-switcher label {{ background: transparent; color: var(--color-text-subdue); border-color: var(--color-separator); }}\n"
            f"#{month_id}:checked ~ .codex-calendar-month-switcher label[for='{month_id}'] {{ background: var(--color-primary); color: var(--color-widget-background); border-color: var(--color-primary); }}"
        )
        days = events_by_month_day[(year, month)]
        cal = calendar.Calendar(firstweekday=0)
        cells: list[str] = []
        for day in cal.itermonthdays(year, month):
            if day == 0:
                cells.append('<div class="codex-reset-day is-empty"></div>')
                continue
            events = days.get(day, [])
            is_today = current_date == date(year, month, day)
            classes = ["codex-reset-day"]
            if events:
                classes.append("is-reset")
                if all(event.get("kind") == "forecast" for _, event in events):
                    classes.append("is-forecast")
            if is_today:
                classes.append("is-today")
            class_attr = " ".join(classes)
            if events:
                labels = ", ".join(
                    text_value(event.get("label") or event.get("source"), "Reset")
                    for _, event in events[:3]
                )
                title = f"今天 · {labels}" if is_today else labels
                cells.append(
                    f'<div class="{class_attr}" title="{html_text(title, "Reset")}"><span class="day-number">{day}</span></div>'
                )
            else:
                title_attr = ' title="今天"' if is_today else ""
                cells.append(f'<div class="{class_attr}"{title_attr}><span class="day-number">{day}</span></div>')
        month_panels.append(
            f"""
<article class="codex-calendar-month {month_class}">
  <div class="codex-calendar-heading"><h3>{html_text(label)}</h3><span>{sum(len(events) for events in days.values())} {'条重置标记' if show_empty else '次 reset'}</span></div>
  <div class="codex-reset-weekdays"><span>一</span><span>二</span><span>三</span><span>四</span><span>五</span><span>六</span><span>日</span></div>
  <div class="codex-reset-grid">{''.join(cells)}</div>
</article>"""
        )
    return f"""
<div class="codex-calendar-card">
  <style>{''.join(switch_rules)}</style>
  {''.join(radios)}
  <div class="codex-calendar-month-switcher" aria-label="选择 reset 月份">{''.join(options)}</div>
  <div class="codex-calendar-panels">{''.join(month_panels)}</div>
</div>"""


def normalize_account_limits_data(data: dict[str, Any]) -> dict[str, Any]:
    safe = _strip_secrets(deepcopy(data))
    generated_at = _fmt_beijing_iso(safe.get("generated_at"))
    accounts: list[dict[str, Any]] = []
    by_key: dict[str, dict[str, Any]] = {}
    raw_accounts: list[Any] = []
    for key in ("accounts", "rows"):
        values = safe.get(key)
        if isinstance(values, list):
            raw_accounts.extend(values)
    for raw in raw_accounts:
        if not isinstance(raw, dict):
            continue
        account = _normalize_account_entry(raw)
        key = account["account_id"] or account["account_name"]
        if key in by_key:
            _merge_account(by_key[key], account)
        else:
            by_key[key] = account
            accounts.append(account)
    codex_profiles = [item for item in safe.get("codex", []) if isinstance(item, dict)]
    codex_windows = sum(len(item.get("windows") or []) for item in codex_profiles if isinstance(item.get("windows"), list))
    codex_reset = _normalize_codex_reset(safe)
    codex_reset_events = len(codex_reset["events"])
    return {
        "generated_at": generated_at,
        "accounts": accounts,
        "codex": codex_profiles,
        "resources": [item for item in safe.get("resources", []) if isinstance(item, dict)],
        "codex_reset": codex_reset,
        "reset_control_path": _control_path(safe.get("reset_control_path")),
        "refresh_status": _refresh_status(safe, codex_profiles),
        "counts": {
            "accounts": len(accounts),
            "codex_profiles": len(codex_profiles),
            "codex_windows": codex_windows,
            "codex_reset_events": codex_reset_events,
        },
    }


def load_account_limits_data(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("account-limits JSON must be an object")
    return normalize_account_limits_data(payload)


def dump_json(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def dump_yaml(data: dict[str, Any]) -> str:
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


RESET_ACTION_LABELS = {
    "disabled": "未开启", "dry_run": "预演（未消费）", "conditions_not_met": "条件未达",
    "conditions_expired": "条件已变化（未消费）",
    "query_failed": "查询失败（不执行）", "reset_verified": "已重置（读回已验证）",
    "uncertain": "结果未确认（已阻止重复用卡）", "blocked_pending": "结果未确认（已阻止重复用卡）",
    "pending": "正在处理（已阻止重复用卡）", "cooldown": "冷却中（不重复消费）",
    "already_processed": "本窗口已处理", "nothing_to_reset": "无可重置额度",
    "no_credit": "无可用重置卡", "state_error": "状态存储异常（不执行）",
}


def _render_reset_policy(profile: dict[str, Any]) -> str:
    credits = profile.get("reset_credits") if isinstance(profile.get("reset_credits"), dict) else {}
    auto = profile.get("auto_reset") if isinstance(profile.get("auto_reset"), dict) else {}
    count = credits.get("available_count")
    count_label = f"{count} 张" if type(count) is int and count >= 0 else "未知"
    if credits.get("status") == "count_only":
        count_label += "（详情不完整，不执行）"
    elif credits.get("status") == "stale":
        count_label += "（上次已知）"
    expiry = _fmt_reset(credits.get("next_expires_at")) if credits.get("next_expires_at") else "未知"
    history = ""
    quota_warning = {
        "target_window_missing": "总额度窗口未知（不用卡）",
        "target_window_ambiguous": "总额度窗口不明确（不用卡）",
    }.get(auto.get("reason"))
    if quota_warning:
        history += f'<p class="limit-status-line">{html_text(quota_warning)}</p>'
    if auto.get("status") in {"uncertain", "blocked_pending", "pending", "state_error"}:
        history += f'<p class="limit-status-line">最近检查：{html_text(RESET_ACTION_LABELS[auto["status"]])}</p>'
    last = auto.get("last_action")
    if isinstance(last, dict):
        label = RESET_ACTION_LABELS.get(last.get("status"), "未知")
        history += f'<p class="limit-muted">最近动作：{html_text(label)} · {html_text(_fmt_reset(last.get("at")))}</p>'
    return (
        f'<div class="reset-credit-details"><div class="reset-row"><span>可用重置卡</span><strong>{html_text(count_label)}</strong></div>'
        f'<div class="reset-row"><span>最近到期</span><strong>{html_text(expiry)}</strong></div>{history}</div>'
    )


def _control_path(value: Any) -> str:
    return value if isinstance(value, str) and re.fullmatch(r"/[A-Za-z0-9_/-]+/", value) and not value.startswith("//") else ""


def _render_policy_control(profile: dict[str, Any], path: str) -> str:
    if not path:
        return ""
    name = text_value(profile.get("profile"))
    identifier = "reset-policy-" + hashlib.sha256(name.encode()).hexdigest()[:12]
    url = path + "?" + urlencode({"profile": name})
    return (
        f'<button type="button" class="reset-policy-trigger" popovertarget="{identifier}">强制用卡…</button>'
        f'<div id="{identifier}" popover class="reset-policy-popover">'
        f'<div class="reset-policy-heading"><strong>重置卡</strong><button type="button" aria-label="关闭小窗" popovertarget="{identifier}" popovertargetaction="hide">×</button></div>'
        f'<iframe loading="lazy" title="{html_text(name)} 的重置卡与强制用卡确认" src="{html_text(url)}"></iframe></div>'
    )


def _quota_rows(profile: dict[str, Any]) -> list[tuple[int, str, dict | None]]:
    """Show each known main quota; display never selects the reset policy."""
    def duration(window):
        seconds = _safe_number(window.get("window_seconds"))
        if seconds is None:
            minutes = _safe_number(window.get("window_minutes"))
            seconds = minutes * 60 if minutes is not None else None
        return seconds

    raw = profile.get("windows")
    windows = [w for w in raw if isinstance(w, dict) and w.get("name") in
               ("primary_window", "secondary_window")] if isinstance(raw, list) else []
    target = _safe_number(_reset_policy(profile).get("target_window_seconds"))
    selected = _primary_window(profile)
    rows = []
    for seconds, label in ((18000, "5小时额度"), (604800, "总额度（7天窗口）")):
        matches = [w for w in windows if duration(w) == seconds]
        if matches or target == seconds:
            window = matches[0] if len(matches) == 1 else None
            if target == seconds:
                window = selected
            rows.append((seconds, label, window))
    if not rows or (target is not None and target not in (18000, 604800)):
        seconds = duration(selected) if selected else target
        rows.append((int(seconds) if seconds is not None and seconds > 0 else 0,
                     _quota_label(profile), selected))
    return rows


def _render_quota_windows(profile: dict[str, Any]) -> str:
    rendered = []
    for seconds, label, window in _quota_rows(profile):
        used = _fmt_percent(window.get("used_percent")) if window else "—"
        reset = _fmt_reset(window.get("reset_at")) if window else "—"
        value = _progress_percent(window.get("used_percent")) if window else None
        width = f"{value:.1f}%" if value is not None else "0%"
        rendered.append(
            f'<section class="quota-window" data-window-seconds="{seconds}">'
            f'<div class="usage-row"><span>{html_text(label)}</span><strong>{html_text(used)}</strong></div>'
            f'<div class="limit-progress" aria-label="{html_text(label)} {html_text(used)}"><span style="width: {width}"></span></div>'
            f'<div class="reset-row"><span>重置时间</span><strong>{html_text(reset)}</strong></div></section>'
        )
    return "".join(rendered)


_CREDIT_WARNINGS = {
    "auth_required": "登录已失效，请在采集用的 Chrome 中打开官方余额页重新登录。",
    "account_mismatch": "账号或订阅不匹配，请在 Chrome 中核对登录账号。",
    "invalid_data": "无法核验余额数据，请检查官方余额页和采集扩展。",
    "network_error": "暂时无法访问余额页，请检查网络。",
    "timeout": "加载余额页超时，请稍后重试。",
    "browser_error": "浏览器采集失败，请检查 Chrome 和采集扩展。",
    "overdue": "超过 36 小时未成功采集，请检查 Chrome 和采集扩展。",
}


def _render_credit(resource: dict[str, Any], *, today: date, compact: bool = False) -> str:
    from .resource_subscriptions import OPENAI_TYPE, credit_fields, credit_usd

    pro = resource.get("type") == OPENAI_TYPE
    if pro:
        anchor = "openai-api-credit"
        title = "ChatGPT Pro · API 赠金"
        balance_url = "https://platform.openai.com/settings/organization/billing/credit-grants"
        usage_url = "https://platform.openai.com/usage"
    else:
        anchor = "azure-for-students"
        title = "Azure for Students"
        balance_url = "https://www.microsoftazuresponsorships.com/Balance"
        usage_url = "https://www.microsoftazuresponsorships.com/Usage"
    plan = ""
    if pro and "monthly_usd" in resource:
        try:
            expected = credit_usd(resource["monthly_usd"])
            if expected > 0:
                amount = f"{expected:,.2f}".rstrip("0").rstrip(".")
                plan = f'<p class="limit-muted">每月赠金 ${amount}（Pro）· 计划额度</p>'
        except ValueError:
            pass

    try:
        credit = credit_fields(resource)
        if credit["observed_on"] > today:
            credit = None
    except ValueError:
        credit = None
    browser = pro or resource.get("browser") is True
    state = text_value(resource.get("status")) if browser else "manual"
    empty = False
    if pro and resource.get("no_grants") is True and not ({"total_usd", "remaining_usd", "expires_on"} & resource.keys()):
        from .subscription_refresh import local_time

        success_at = local_time(resource.get("last_successful_at"))
        observed = resource.get("observed_on")
        empty = bool(success_at and isinstance(observed, str) and len(observed) == 10
                     and observed == success_at.date().isoformat() and success_at.date() <= today)
    if browser and (state not in (*_CREDIT_WARNINGS, "ok", "pending") or (state == "ok" and not (credit or empty))):
        state = "invalid_data"
    status = ""
    if browser and not compact:
        success = resource.get("last_successful_at")
        checked = resource.get("checked_at")
        timings = ["Chrome 自动采集"]
        if state == "pending":
            timings.append("尚未同步")
        elif state not in {"ok", "overdue"} and checked:
            timings.append("上次尝试 " + _fmt_reset(checked))
        if success:
            timings.append("上次成功 " + _fmt_reset(success))
        status = f'<p class="limit-muted">{html_text(" · ".join(timings))}</p>'
        if state in _CREDIT_WARNINGS:
            retained = (" 显示上次成功值。" if success else " 显示人工核对值。") if credit else ""
            status += f'<p class="credit-warning" role="status">{_CREDIT_WARNINGS[state]}{retained}</p>'
    message = "当前余额未知" if pro else "暂无有效余额快照"
    if empty:
        message = "暂无赠金记录" if state == "ok" else "上次核对时无赠金记录"
    if compact:
        from .subscription_grants import balance_card

        change = _credit_change(credit, resource.get("comparison")) if credit else ""
        return balance_card(anchor=anchor, title=title, state=state, credit=credit, today=today,
                            message=message, details_html=plan + change, resource=resource, empty=empty,
                            links=((balance_url, "官方余额"), (usage_url, "费用明细")))
    if empty and state == "ok":
        summary = '<p class="limit-status-line">$0.00 · 暂无赠金记录</p>'
    elif credit:
        summary = _credit_summary(credit, today, browser=browser, comparison=resource.get("comparison"))
    else:
        summary = f'<p class="limit-status-line">{message}</p>'

    return f"""
<article id="{anchor}" data-sync="{state}" class="codex-account-card site-style-card resource-card credit-card {'openai-credit-card' if pro else 'azure-credit-card'}">
  <div class="codex-account-card-body">
    <div class="codex-account-card-head"><h3>{title}</h3></div>
    {plan}{status}{summary}
    <div class="credit-links">
      <a href="{balance_url}" target="_blank" rel="noopener noreferrer">官方余额</a>
      <a href="{usage_url}" target="_blank" rel="noopener noreferrer">费用明细</a>
    </div>
  </div>
</article>"""


def _credit_change(credit: dict, comparison: Any) -> str:
    from .resource_subscriptions import credit_usd

    if not isinstance(comparison, dict):
        return ""
    try:
        start = date.fromisoformat(comparison["observed_on"])
        previous = credit_usd(comparison["remaining_usd"])
    except (KeyError, TypeError, ValueError):
        return ""
    end = credit["observed_on"]
    if not (0 < (end - start).days <= 7 and credit["remaining_usd"] <= previous <= credit["total_usd"]):
        return ""
    change = previous - credit["remaining_usd"]
    label = f"余额减少 ${change:,.2f}" if change else "余额未变"
    return f'<p class="limit-muted">{start.isoformat()} 至 {end.isoformat()} · {label}</p>'


def _credit_summary(credit: dict[str, Any], today: date, *, browser: bool, comparison: Any) -> str:
    observed, expires = credit["observed_on"], credit["expires_on"]
    total, remaining = credit["total_usd"], credit["remaining_usd"]
    days = (expires - today).days
    countdown = f"还剩 {days} 天" if days > 0 else "今天到期" if days == 0 else "已到期"
    balance_label = "到期前余额"
    origin = "" if browser else "人工核对 · "
    review = " · 待核对" if (today - observed).days >= 7 else ""
    progress = ""
    if days >= 0:
        percent = f"{remaining * 100 / total:.2f}".rstrip("0").rstrip(".")
        label = f"剩余 {percent}%" if remaining else "已用尽"
        progress = (
            f'<div class="limit-progress" role="meter" aria-label="{label}" aria-valuenow="{percent}" '
            f'aria-valuemin="0" aria-valuemax="100"><span style="width: {percent}%"></span></div>'
        )
        balance_label = f"剩余赠金 · {percent}%" if remaining else "已用尽"

    return f"""
    <p class="limit-muted">{origin}数据截至 {observed.isoformat()}{review}</p>
    <div class="resource-pack-grid">
      <div class="resource-package">
        <div class="usage-row"><span>{balance_label}</span><strong>${remaining:,.2f}</strong></div>
        {progress}
        <div class="usage-row"><span>已用</span><strong>${credit['used_usd']:,.2f}</strong></div>
        <div class="usage-row"><span>总额（美元）</span><strong>${total:,.2f}</strong></div>
      </div>
      <div class="resource-package">
        <div class="reset-row"><span>到期日</span><strong>{expires.isoformat()}</strong></div>
        <div class="reset-row"><span>赠金有效期</span><strong>{countdown}</strong></div>
        {_credit_change(credit, comparison)}
      </div>
    </div>"""


def render_account_limits_html(data: dict[str, Any], *, allow_controls: bool = True) -> str:
    from .resource_subscriptions import CREDIT_TYPES, SOURCE_URL
    from .gemini import TYPE as GEMINI_TYPE
    from .gemini import ULTRA_TYPE
    from .gemini_view import render_gemini, render_ultra
    from .xmrth import TYPE as XMRTH_TYPE
    from .xmrth_view import render_xmrth
    normalized = normalize_account_limits_data(data)
    counts = normalized["counts"]

    codex_cards = []
    for profile in normalized["codex"]:

        status = text_value(profile.get("status"))
        credential = _profile_probe_status(profile)
        error_bits = []
        if status and status != "ok":
            error_bits.append(status)
        if profile.get("error_type"):
            error_bits.append(text_value(profile.get("error_type")))
        error_label = " · ".join(bit for bit in error_bits if bit)
        error_html = ""
        if credential != "valid":
            error_html += f'<p class="limit-status-line">凭据状态：{html_text(_status_label(credential))}</p>'
        if profile.get("using_last_known_values"):
            last_success = _fmt_beijing_iso(profile.get("last_successful_at")) or text_value(profile.get("last_successful_at"))
            if last_success:
                error_html += f'<p class="limit-status-line">保留上次成功值：{html_text(last_success)}</p>'
        if error_label:
            error_html += f'<p class="limit-muted">状态：{html_text(error_label)}</p>'
        if profile.get("error"):
            error_html += f'<p class="limit-muted">{html_text(_display_error(profile.get("error")))}</p>'
        tag = text_value(profile.get("subscription_tag"))
        tag_html = f' <span class="account-plan-tag">{html_text(tag)}</span>' if tag else ""
        codex_cards.append(
            f"""
<article class="codex-account-card site-style-card">
  <div class="codex-account-card-body">
    <div class="codex-account-card-head"><h3>{html_text(profile.get('account_name') or profile.get('profile'), 'default')}{tag_html}</h3></div>
    {_render_quota_windows(profile)}
    <details class="reset-card-panel"><summary>重置卡 <span>展开 / 收起</span></summary>
    {_render_reset_policy(profile)}
    {_render_policy_control(profile, normalized['reset_control_path']) if allow_controls else ''}
    </details>
    {error_html}
  </div>
</article>"""
        )

    resource_cards = []
    resource_status = {
        "ok": "已更新", "empty": "未查询到有效共享流量包（不代表未购买）",
        "permission_denied": "权限不足，当前用量未知", "auth_error": "凭据错误，当前用量未知",
        "network_error": "网络错误，当前用量未知", "invalid_data": "数据异常，当前用量未知",
    }
    for resource in normalized["resources"]:
        if resource.get("type") == ULTRA_TYPE:
            resource_cards.append(render_ultra(resource, now=datetime.now(BEIJING_TIMEZONE)))
            continue
        if resource.get("type") == GEMINI_TYPE:
            resource_cards.append(render_gemini(resource, now=datetime.now(BEIJING_TIMEZONE)))
            continue
        if resource.get("type") == XMRTH_TYPE:
            resource_cards.append(render_xmrth(resource, now=datetime.now(BEIJING_TIMEZONE)))
            continue
        if resource.get("type") in CREDIT_TYPES:
            resource_cards.append(_render_credit(resource, today=datetime.now(BEIJING_TIMEZONE).date()))
            continue
        if resource.get("type") not in {"aliyun-shared-traffic", "qiniu-traffic"}:
            continue
        qiniu = resource.get("type") == "qiniu-traffic"
        traffic_title = "七牛云流量资源包" if qiniu else "阿里云公网共享流量"
        traffic_url = (resource.get("source_url") or
                       ("https://developer.qiniu.com/account/0-financial-external-api-documentation" if qiniu
                        else "https://help.aliyun.com/zh/user-center/developer-reference/api-bssopenapi-2017-12-14-queryresourcepackageinstances"))
        status = text_value(resource.get("status"))
        checked = html_text(_fmt_beijing_iso(resource.get("checked_at")))
        success = html_text(_fmt_beijing_iso(resource.get("last_successful_at")))
        stale = bool(resource.get("stale"))
        metrics = []
        exhausted = 0
        for record in resource.get("records", []):
            if not isinstance(record, dict):
                continue
            total, remaining, used, progress = (record.get(key) for key in ("total", "remaining", "used", "progress_percent"))
            numbers = [_safe_number(value) for value in (total, remaining, used)]
            if (any(value is None or not math.isfinite(value) or value < 0 for value in numbers)
                    or numbers[1] > numbers[0]):
                continue
            if numbers[0] > 0 and numbers[1] == 0:
                exhausted += 1
                continue
            percent = _safe_number(progress) if progress is not None else None
            progress_html = (
                f'<div class="limit-progress" aria-label="已用 {percent:.1f}%"><span style="width: {percent:.1f}%"></span></div>'
                if percent is not None and math.isfinite(percent) and 0 <= percent <= 100 and numbers[0] > 0 else ''
            )
            unit = html_text(record.get("unit"))
            metrics.append(
                f'<div class="resource-package"><p class="limit-muted">{html_text(record.get("label"))} · {html_text(record.get("id"))}</p>'
                f'<div class="usage-row"><span>总量</span><strong>{html_text(total)} {unit}</strong></div>'
                f'<div class="usage-row"><span>已用</span><strong>{html_text(used)} {unit}</strong></div>'
                f'<div class="usage-row"><span>剩余</span><strong>{html_text(remaining)} {unit}</strong></div>'
                f'{progress_html}'
                f'<p class="limit-muted">覆盖区域：{html_text(record.get("region"))} · 生效：{html_text(_fmt_reset(record.get("effective_at")))}'
                f' · 到期：{html_text(_fmt_reset(record.get("expires_at")))}</p></div>'
            )
        exhausted_note = (f'<p class="limit-muted">另有 {exhausted} 个已耗尽资源包（不计入上方进度）</p>'
                          if exhausted else '')
        resource_cards.append(
            '<article class="codex-account-card site-style-card resource-card"><div class="codex-account-card-body">'
            f'<div class="codex-account-card-head"><h3>{html_text(traffic_title)}</h3></div>'
            f'<p class="limit-muted">账号级 · 有余额资源包 · <a href="{html_text(traffic_url)}">资源包 API</a></p>'
            f'<p class="limit-status-line">{resource_status.get(status, "当前用量未知")}{" · 显示过期缓存" if stale else ""}</p>'
            f'<div class="resource-pack-grid">{"".join(metrics)}</div>'
            f'{exhausted_note}'
            f'<p class="limit-muted">上次检查：{checked}</p><p class="limit-muted">上次成功：{success}</p>'
            '</div></article>'
        )

    refresh_status = normalized["refresh_status"]
    status_class = text_value(refresh_status.get("status"), "ok")
    failure_lines = []
    for failure in refresh_status.get("failures", []):
        if not isinstance(failure, dict):
            continue
        label_bits = [text_value(failure.get("profile")), _status_label(text_value(failure.get("credential_status")))]
        if failure.get("error_type"):
            label_bits.append(text_value(failure.get("error_type")))
        if failure.get("using_last_known_values"):
            last_success = _fmt_beijing_iso(failure.get("last_successful_at")) or text_value(failure.get("last_successful_at"))
            if last_success:
                label_bits.append(f"保留上次成功值 {last_success}")
        if failure.get("error"):
            label_bits.append(text_value(failure.get("error")))
        failure_lines.append(" · ".join(bit for bit in label_bits if bit))
    status_summary = (
        f"采集状态：{_status_label(status_class)} · 成功 {refresh_status.get('ok_count')}/{refresh_status.get('profiles_total')}"
        f" · 失败 {refresh_status.get('failed_count')}"
    )
    status_details = "；".join(failure_lines)
    status_banner = ""
    if status_class != "ok" or status_details:
        status_banner = (
            f'<div class="limit-status-banner is-{html_text(status_class)}">'
            f'<strong>{html_text(status_summary)}</strong>'
            f'{f"<span>{html_text(status_details)}</span>" if status_details else ""}'
            '</div>'
        )

    return f"""
<style>
.reset-card-panel {{ border-top:1px solid var(--color-separator); margin-top:0.7rem; padding-top:0.45rem; }}
.reset-card-panel summary {{ cursor:pointer; color:var(--color-primary); font-size:0.8rem; padding:0.25rem 0; }}
.reset-card-panel summary span {{ color:var(--color-text-subdue); font-size:0.7rem; margin-left:0.3rem; }}
.reset-card-panel[open] summary {{ margin-bottom:0.45rem; }}
.reset-policy-trigger {{ margin-top:0.65rem; padding:0.4rem 0.65rem; border:1px solid var(--color-separator); border-radius:8px; color:var(--color-primary); background:transparent; cursor:pointer; font:inherit; font-size:0.8rem; text-align:left; }}
.reset-policy-popover {{ position:fixed; inset:0; margin:auto; width:min(500px,calc(100vw - 24px)); max-height:90vh; padding:0; border:1px solid var(--color-separator); border-radius:14px; background:var(--color-widget-background); color:var(--color-text-base); box-shadow:0 14px 70px #0008; }}
.reset-policy-popover::backdrop {{ background:#0007; }}
.reset-policy-heading {{ display:flex; align-items:center; justify-content:space-between; padding:10px 14px; border-bottom:1px solid var(--color-separator); }}
.reset-policy-heading button {{ cursor:pointer; border:0; background:transparent; color:var(--color-text-subdue); padding:0 6px; font-size:24px; }}
.reset-policy-popover iframe {{ display:block; width:100%; height:min(340px,78vh); border:0; }}
.codex-account-card :is(h3,.usage-row span,.reset-row span,.usage-row strong,.reset-row strong,.reset-card-panel summary,.reset-policy-trigger), .reset-policy-heading {{ font-size:var(--font-size-base,13px); line-height:1.6; }}
.codex-account-card :is(.limit-muted,.limit-status-line), .reset-card-panel summary span {{ font-size:12px; }}
.codex-account-card-body {{ padding:14px; }}
.quota-window + .quota-window {{ margin-top:12px; padding-top:12px; border-top:1px solid var(--color-separator); }}
.account-limits-resource-layout :is(.codex-accounts-panel h2) {{ font-size:var(--font-size-base,13px); color:var(--color-text-highlight); }}

.limit-summary {{ margin-bottom:0.8rem; color:var(--color-text-subdue); }}
.limit-muted {{ color: var(--color-text-subdue); font-size: 0.76rem; margin-top: 0.18rem; }}
.limit-status-banner {{ display: flex; flex-direction: column; gap: 0.25rem; border: 1px solid var(--color-separator); border-radius: 14px; padding: 0.62rem 0.75rem; margin-bottom: 0.8rem; background: color-mix(in srgb, var(--color-negative) 9%, var(--color-widget-background)); }}
.limit-status-banner strong {{ font-size: 0.86rem; }}
.limit-status-banner span, .limit-status-line {{ color: var(--color-text-subdue); font-size: 0.76rem; }}
.limit-status-line {{ margin-top: 0.18rem; }}
.account-limits-resource-layout {{ display: block; }}
.codex-accounts-panel {{ border: 1px solid var(--color-separator); border-radius: 18px; padding: 0.85rem; background: var(--color-widget-background); box-shadow: 0 8px 28px rgba(15,23,42,0.08); }}
.codex-accounts-panel h2 {{ margin: 0 0 0.65rem; font-size: 1rem; }}
.codex-account-card-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(235px, 1fr)); gap: 0.85rem; }}
.codex-account-card.site-style-card {{ border: 1px solid var(--color-separator); border-radius: 18px; overflow: hidden; background: var(--color-widget-background); box-shadow: 0 8px 28px rgba(15,23,42,0.08); display: flex; flex-direction: column; }}
.codex-account-card-body {{ padding: 0.82rem; display: flex; flex-direction: column; flex: 1; }}
.codex-account-card-head {{ display: flex; justify-content: space-between; gap: 0.6rem; align-items: flex-start; }}
.codex-account-card h3 {{ margin: 0 0 0.7rem; font-size: 1.05rem; }}
.account-plan-tag {{ display:inline-block; margin-left:0.35rem; padding:0.08rem 0.38rem; border:1px solid var(--color-separator); border-radius:999px; color:var(--color-text-subdue); font-size:0.68rem; font-weight:500; vertical-align:middle; }}
.resource-card {{ grid-column:span 2; }}
.resource-pack-grid {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; margin-top:12px; }}
.resource-package {{ min-width:0; padding:12px; border:1px solid var(--color-separator); border-radius:12px; }}
.resource-card .limit-muted {{ overflow-wrap:anywhere; }}
.credit-card {{ scroll-margin-top:70px; }}
.credit-card .credit-warning {{ color:var(--color-negative); font-size:13px; border-left:3px solid currentColor; padding:6px 10px; line-height:1.5; background:color-mix(in srgb,currentColor 8%,transparent); }}
.credit-card .resource-package:first-child .usage-row:first-child strong {{ color:var(--color-primary); font-variant-numeric:tabular-nums; }}
.resource-card .credit-links {{ display:flex; flex-wrap:wrap; gap:6px 14px; margin-top:10px; font-size:13px; color:var(--color-primary); }}
.resource-card .credit-links a:hover {{ text-decoration:underline; }}
.usage-row, .reset-row {{ display: flex; justify-content: space-between; gap: 0.8rem; align-items: baseline; }}
.usage-row span, .reset-row span {{ color: var(--color-text-subdue); font-size: 0.78rem; }}
.limit-progress {{ height: 0.56rem; border-radius: 999px; overflow: hidden; margin: 0.5rem 0 0.65rem; background: color-mix(in srgb, var(--color-text-subdue) 18%, transparent); }}
.limit-progress span {{ display: block; height: 100%; border-radius: inherit; background: var(--color-primary); }}
@media (max-width: 720px) {{ .account-limits-resource-layout {{ grid-template-columns: 1fr; }} .resource-card {{ grid-column:auto; }} .resource-pack-grid {{ grid-template-columns:1fr; }} }}
</style>
<div class="limit-summary">订阅详情 · 数据观测：{html_text(normalized.get('generated_at'))} · Codex 账号 {counts['codex_profiles']} 个</div>
{status_banner}
<div class="account-limits-resource-layout">
  <section class="codex-accounts-panel"><h2>账号使用额度</h2><div class="codex-account-card-grid">{''.join(codex_cards + resource_cards) or '<p>暂无 Codex 账号数据。</p>'}</div></section>
</div>
"""


def build_account_limits_page(
    data: dict[str, Any],
    *,
    page_name: str = ACCOUNT_LIMITS_PAGE_NAME,
    page_slug: str = DEFAULT_PAGE_SLUG,
    widget_title: str = DEFAULT_WIDGET_TITLE,
    allow_controls: bool = True,
) -> dict[str, Any]:
    return {
        "name": page_name,
        "slug": page_slug,
        "width": "wide",
        "columns": [
            {
                "size": "full",
                "widgets": [
                    {"type": "html", "title": widget_title, "source": render_account_limits_html(data, allow_controls=allow_controls)}
                ],
            }
        ],
    }


def _home_reset_calendar_html(data: dict[str, Any]) -> str:
    reset = _normalize_codex_reset(_strip_secrets(data))
    days: dict[str, dict[str, list[str]]] = defaultdict(lambda: {"official": [], "forecast": []})
    for event in reset["events"]:
        dt = _parse_datetime(event.get("reset_at"))
        if dt is not None:
            days[dt.date().isoformat()]["official"].append(text_value(event.get("label"), "Reset")[:100])
    seen: set[tuple[str, str]] = set()
    now = datetime.now(BEIJING_TIMEZONE)
    for account in data.get("codex", []):
        if not isinstance(account, dict):
            continue
        name = text_value(account.get("profile"))
        if not name:
            continue
        for window in account.get("windows", []):
            if not isinstance(window, dict) or window.get("window_seconds") != 604800:
                continue
            dt = _parse_datetime(window.get("reset_at"))
            if dt is None or dt <= now:
                continue
            key = (name, dt.isoformat())
            if key in seen:
                continue
            seen.add(key)
            days[dt.date().isoformat()]["forecast"].append(name[:80] + " · 7天窗口")
    projected = any(row["forecast"] for row in days.values())
    status = ("账号窗口预计重置（非官方确认）" if projected and not reset["events"]
              else "已确认记录与账号预计重置" if projected else
              "已确认重置记录" if reset["status"] == "ok" and reset["events"] else "官方重置记录暂不可用")
    if reset["using_last_known_values"] and reset["events"]:
        status = "官方记录为缓存 · " + _fmt_reset(reset["last_successful_at"]) + ("；账号窗口为预计" if projected else "")
    payload = html.escape(json.dumps(days, ensure_ascii=True, separators=(",", ":")), quote=True)
    legend = []
    if reset["events"]:
        legend.append("实线：官方记录" + ("（缓存）" if reset["using_last_known_values"] else ""))
    if projected:
        legend.append("虚线：预计自然重置（非官方确认）")
    if not reset["events"] and not projected:
        legend.append("官方重置记录暂不可用")
    return (f'<div class="codex-reset-markers" hidden data-days="{payload}" '
            f'data-status="{html_text(status)}"></div>{CALENDAR_STYLES}'
            f'<p class="codex-reset-legend">{html_text(" · ".join(legend))}</p>')


def update_home_reset_calendar(config: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """Replace the existing private calendar slot; remove our redundant bookmark."""
    updated = deepcopy(config)
    for page in updated.get("pages", []):
        if not isinstance(page, dict) or page.get("name") != "ChatArch":
            continue
        def owned_bookmark(widget):
            return (isinstance(widget, dict) and widget.get("type") == "bookmarks"
                    and widget.get("title") == "订阅概览"
                    and any(isinstance(link, dict) and link.get("url") == "/account-limits"
                            for group in widget.get("groups", []) if isinstance(group, dict)
                            for link in group.get("links", []) if isinstance(group.get("links"), list)))
        for key in ("columns", "authenticated-columns"):
            for column in page.get(key, []):
                if isinstance(column, dict) and isinstance(column.get("widgets"), list):
                    column["widgets"] = [widget for widget in column["widgets"] if not owned_bookmark(widget)]
        columns = (page.get("authenticated-columns") if page.get("public") is True
                   else page.get("columns"))
        if not isinstance(columns, list):
            return updated
        for column in columns:
            widgets = column.get("widgets") if isinstance(column, dict) else None
            if not isinstance(widgets, list):
                continue
            for index, widget in enumerate(widgets):
                owned_calendar = (isinstance(widget, dict) and widget.get("type") == "html"
                                  and widget.get("title") == "Codex 重置日历"
                                  and str(widget.get("source", "")).startswith('<div class="home-reset-calendar">'))
                native_calendar = isinstance(widget, dict) and widget.get("type") == "calendar"
                if not (native_calendar or owned_calendar):
                    continue
                head = updated.get("document", {}).get("head") if isinstance(updated.get("document"), dict) else None
                if head not in (None, "", CALENDAR_HEAD):
                    raise ValueError("cannot replace unreviewed shared document head")
                updated["document"] = {"head": CALENDAR_HEAD}
                if owned_calendar:
                    widgets[index] = {"type": "calendar", "first-day-of-week": "monday"}
                css_classes = str(widgets[index].get("css-class", "")).split()
                if "codex-reset-native-calendar" not in css_classes:
                    css_classes.append("codex-reset-native-calendar")
                widgets[index]["css-class"] = " ".join(css_classes)
                marker_index = index + 1
                existing = (widgets[marker_index] if marker_index < len(widgets) and
                            isinstance(widgets[marker_index], dict) and
                            widgets[marker_index].get("type") == "html" and
                            str(widgets[marker_index].get("source", "")).startswith('<div class="codex-reset-markers"')
                            else None)
                if data.get("codex_reset", {}).get("status") == "skipped" and existing:
                    return updated
                marker = {"type": "html", "source": _home_reset_calendar_html(data)}
                if existing:
                    widgets[marker_index] = marker
                else:
                    widgets.insert(marker_index, marker)
                return updated
        return updated
    return updated


def replace_account_limits_page(
    config: dict[str, Any],
    data: dict[str, Any],
    *,
    page_name: str = ACCOUNT_LIMITS_PAGE_NAME,
    page_slug: str = DEFAULT_PAGE_SLUG,
    widget_title: str = DEFAULT_WIDGET_TITLE,
) -> dict[str, Any]:
    updated = deepcopy(config)
    pages = updated.setdefault("pages", [])
    if not isinstance(pages, list):
        raise ValueError("Glance config `pages` must be a list")
    legacy = set(LEGACY_ACCOUNT_LIMITS_PAGE_NAMES) | {page_name}
    pages[:] = [page for page in pages if not (isinstance(page, dict) and (page.get("name") in legacy or page.get("slug") == page_slug))]
    new_page = build_account_limits_page(data, page_name=page_name, page_slug=page_slug, widget_title=widget_title)
    insert_after = None
    for index, page in enumerate(pages):
        if isinstance(page, dict) and (page.get("slug") == "sites" or page.get("name") == "网站服务"):
            insert_after = index
    if insert_after is None:
        for index, page in enumerate(pages):
            if isinstance(page, dict) and (page.get("slug") == "servers" or page.get("name") == "服务器"):
                insert_after = index
    if insert_after is None:
        pages.append(new_page)
    else:
        pages.insert(insert_after + 1, new_page)
    return update_home_reset_calendar(updated, data)
