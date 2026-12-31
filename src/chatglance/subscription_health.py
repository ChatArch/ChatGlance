"""Status of each visible subscription, shared by the two signed-in views."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from math import isfinite

from . import gemini, google_ai, kling, xmrth
from .account_limits import BEIJING_TIMEZONE, _quota_rows, _safe_number, text_value
from .resource_subscriptions import AZURE_TYPE, OPENAI_TYPE, QINIU_TYPE, SOURCE_TYPE
from .subscription_accounts import _kling_balance, _warnings
from .subscription_refresh import local_time

# Keep titles and fragment identifiers independent of provider error messages.
_RESOURCES = {
    OPENAI_TYPE: ("OpenAI API 赠金", "openai-api-credit"),
    AZURE_TYPE: ("Azure for Students", "azure-for-students"),
    gemini.ULTRA_TYPE: ("Gemini Ultra 开发者赠金", "gemini-ultra-credit"),
    gemini.TYPE: ("Gemini API 免费额度", "gemini-api-free"),
    kling.TYPE: ("可灵 AI", "kling"),
    xmrth.TYPE: ("XMRth", "xmrth"),
    SOURCE_TYPE: ("阿里云公网共享流量", "aliyun-shared-traffic"),
    QINIU_TYPE: ("七牛云流量资源包", QINIU_TYPE),
}
_REASONS = {
    "pending": "等待首次采集", "overdue": "读数过期", "network_error": "网络异常",
    "timeout": "采集超时", "browser_error": "浏览器采集失败", "invalid_data": "数据无法核验",
    "permission_denied": "权限不足", "permission_required": "需要授权",
    "auth_required": "登录已失效", "auth_error": "授权失效", "account_mismatch": "账号或项目不符",
    "availability_redirect": "服务当前不可用", "not_free": "项目不在免费层",
}


def _day(value: object) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _resource_warning(row, now, success):
    kind, status = row.get("type"), text_value(row.get("status"))
    if status != "ok" and not (status == "empty" and kind in {SOURCE_TYPE, QINIU_TYPE}):
        return _REASONS.get(status, "采集失败")
    if row.get("stale"):
        return "读数过期"
    if kind in (OPENAI_TYPE, AZURE_TYPE, gemini.ULTRA_TYPE, xmrth.TYPE):
        info = row.get("grant") or row.get("account") or row
        expires = _day(info.get("expires_on")) if isinstance(info, dict) else None
        if expires and expires < now.date():
            return "已到期"
        observed = _day(row.get("observed_on"))
        if observed and (now.date() - observed).days >= 7:
            return "余额日期超过一周"
    # Daily browser observations can be one day apart. Hourly and server
    # observations should not look current when their scheduler has stopped.
    if kind == google_ai.TYPE and row.get("usage_source") == "gemini-web" and not row.get("auto_update"):
        return ""
    interval = timedelta(hours=36) if kind in (OPENAI_TYPE, AZURE_TYPE, gemini.ULTRA_TYPE) else timedelta(minutes=90)
    return "读数过期" if success and now - success > interval else ""


def subscription_health(data: dict, *, now: datetime | None = None, detail: bool = False) -> dict:
    """Count exactly the cards/rows shown, never the Codex group descriptor."""
    now = now or datetime.now(BEIJING_TIMEZONE)
    issues = []
    total = 0

    def record(label, anchor, warning, checked, success):
        nonlocal total
        total += 1
        if not warning:
            return
        times = []
        if checked and checked != success:
            times.append(f"尝试 {checked:%m-%d %H:%M}")
        times.append(f"上次成功 {success:%m-%d %H:%M}" if success else "暂无成功记录")
        issues.append(dict(label=label, anchor=anchor, reason=warning, timing=" · ".join(times)))

    resources = {}
    for row in data.get("resources", []):
        kind = row.get("type")
        if kind == google_ai.TYPE:
            resources[google_ai.row_id(row)] = row
        elif isinstance(kind, str) and kind in _RESOURCES:
            resources[kind] = row
    for key, row in resources.items():
        if row["type"] == google_ai.TYPE:
            label, anchor = "Google AI " + google_ai.label(row), key
        else:
            label, anchor = _RESOURCES[key]
        checked = local_time(row.get("checked_at"))
        success = local_time(row.get("last_successful_at"))
        if row["type"] == kling.TYPE:
            _, reason = _kling_balance(row, now)
            record(label, anchor, reason, checked, success)
            continue
        reason = _resource_warning(row, now, success)
        if reason and (row.get("stale") or row.get("remaining_usd") is not None or row.get("quota")
                       or row.get("grant") or row.get("account") or row.get("records") or row.get("windows")):
            reason += " · 历史值"
        record(label, anchor, reason, checked, success)

    for i, row in enumerate(data.get("codex", []), 1):
        checked = local_time(row.get("observed_at"))
        success = local_time(row.get("last_successful_at"))
        credits = row.get("reset_credits")
        used = [_safe_number((w or {}).get("used_percent")) for _, _, w in _quota_rows(row)]
        missing = any(v is None or not isfinite(v) or v < 0 for v in used)
        reason = _warnings(row, credits if isinstance(credits, dict) else {}, missing)
        if row.get("status", "ok") == "ok" and not row.get("using_last_known_values"):
            success = success or checked
            if success and now - success > timedelta(minutes=90):
                reason = " · ".join(filter(None, ["读数过期", "历史值", reason]))
        # Never include private Codex profile names in the home projection.
        name = text_value(row.get("account_name") or row.get("profile")) if detail else ""
        record("Codex " + (name or f"账号 {i}"), "subscription-accounts", reason, checked, success)

    return dict(total=total, ok=total - len(issues), issues=issues)
