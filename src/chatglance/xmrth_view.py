"""Render the private XMRth card from an already validated, read-only snapshot."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from html import escape
import re


_BEIJING = timezone(timedelta(hours=8))
_WARNINGS = {
    "network_error": "网络异常，流量更新失败",
    "auth_error": "登录失效，请检查服务商会话",
    "invalid_data": "订阅数据无法核验",
    "overdue": "订阅数据未按时更新",
}


def _day(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _time(value: str | None) -> str:
    if isinstance(value, str):
        try:
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if stamp.tzinfo:
                return stamp.astimezone(_BEIJING).strftime("%Y-%m-%d %H:%M")
        except (ValueError, OverflowError):
            pass
    return "暂无"


def _amount(value: str | None) -> tuple[str, float | None]:
    if not isinstance(value, str):
        return "—", None
    match = re.fullmatch(r"([0-9]{1,12}(?:\.[0-9]{1,6})?)\s*([KMGT]i?B|B)", value, re.I | re.ASCII)
    if not match:
        return "—", None
    number, unit = match.groups()
    return f"{number} {unit}", float(number) * 1024 ** "BKMGT".index(unit[0].upper())


def _quota(label: str, quota: dict) -> str:
    remaining, left = _amount(quota.get("remaining"))
    used, spent = _amount(quota.get("used"))
    progress = ""
    share = ""
    if left is not None and spent is not None and left + spent > 0:
        percent = f"{100 * spent / (left + spent):.1f}"
        share = f"已用约 {percent}%"
        progress = (
            f'<div class="limit-progress" role="progressbar" aria-label="{label}已用" '
            f'aria-valuenow="{percent}" aria-valuetext="约 {percent}%">'
            f'<span style="width: {percent}%"></span></div>'
        )
    return (
        '<section class="resource-package">'
        f'<div class="usage-row"><strong>{label}</strong><span>{share}</span></div>{progress}'
        f'<div class="usage-row"><span>剩余</span><strong style="color:var(--color-primary)">{remaining}</strong></div>'
        f'<div class="usage-row"><span>已用</span><strong>{used}</strong></div></section>'
    )


def _checkin(record: dict | None, today: date, *, stale: bool) -> str:
    if not record:
        return "签到未确认"
    day = _day(record.get("date"))
    if not day or day > today:
        return "签到未确认"
    when = "今日" if day == today and not stale else f"{day} "
    if record.get("status") not in ("checked_in", "already_checked_in"):
        return when + "签到未确认"
    reward, size = _amount(record.get("reward"))
    return when + "已签到" + (f" · 奖励 {reward}" if size is not None else "")


def render_xmrth(resource: dict, *, now: datetime, compact: bool = False) -> str:
    """Keep failures visible even when the collector retains a previous reading."""
    today = now.astimezone(_BEIJING).date()
    account = resource.get("account")
    state = resource.get("status")
    if state == "ok" and resource.get("stale"):
        state = "overdue"
    if not isinstance(state, str) or (state not in _WARNINGS and (state != "ok" or not account)):
        state = "invalid_data"

    plan = expiry = warning = ""
    timing = "上次成功 " + _time(resource.get("last_successful_at"))
    if state != "ok":
        notice = " · 显示上次成功值" if account else ""
        warning = ('<div class="limit-status-banner" role="status"><strong style="color:var(--color-negative)">'
                   f'{_WARNINGS[state]}{notice}</strong></div>')
        timing = f'上次检查 {_time(resource.get("checked_at"))} · {timing}'
    if compact:
        from .subscription_refresh import local_time, timings

        timing = timings(local_time(resource.get("checked_at")), local_time(resource.get("last_successful_at")),
                         failed=state != "ok")
        if state != "ok":
            action = {
                "network_error": "下次定时采集会重新查询。若持续失败，请检查采集主机连接。",
                "auth_error": "请在 ChatClash 恢复服务商登录，之后将按计划更新。",
                "invalid_data": "请核对 ChatClash 的订阅数据和采集配置。",
                "overdue": "超过 90 分钟未更新，请检查定时采集任务。",
            }[state]
            warning += f'<p class="limit-muted">{action}</p>'

    details = '<p class="limit-status-line">暂无订阅数据</p>'
    if account:
        plan = f'<span class="account-plan-tag">{escape(account["plan"])}</span>'
        expires = _day(account.get("expires_on"))
        if expires:
            days = (expires - today).days
            term = f"{expires} 到期 · 剩余 {days} 天" if days > 0 else f"{expires} 已到期"
            if days == 0:
                term = f"{expires} 今日到期"
            expiry = f'<span class="limit-muted">{term}</span>'
        reset = _day(account.get("reset_on"))
        reset_text = f"{reset} 重置" if reset else "重置日期未知"
        checkin = _checkin(account.get("checkin"), today, stale=state != "ok")
        details = (
            '<div class="resource-pack-grid">'
            f'{_quota("中继 + 专线", account["relay"])}{_quota("直连", account["direct"])}</div>'
            '<div class="usage-row" style="flex-wrap:wrap;gap:4px 12px;margin-top:10px">'
            f'<span>中继与专线 {reset_text}</span><strong>{checkin}</strong></div>'
        )

    return f"""
<article id="xmrth" data-sync="{state}" class="codex-account-card site-style-card resource-card xmrth-card">
  <div class="codex-account-card-body" style="font-variant-numeric:tabular-nums;overflow-wrap:anywhere">
    <div class="codex-account-card-head" style="flex-wrap:wrap"><h3>XMRth{plan}</h3>{expiry}</div>
    {warning}{details}
    <p class="limit-muted">{timing}（北京时间）</p>
  </div>
</article>"""
