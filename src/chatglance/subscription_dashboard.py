"""Signed-in workbench sections. The standalone Glance widget has its own layout."""
from __future__ import annotations

from datetime import datetime
import math

from . import gemini, xmrth
from .account_limits import (
    BEIJING_TIMEZONE, _fmt_reset, _render_credit, _safe_number, html_text, normalize_account_limits_data,
)
from .gemini_view import render_gemini, render_ultra
from .resource_subscriptions import AZURE_TYPE, OPENAI_TYPE, SOURCE_TYPE, SOURCE_URL
from .subscription_accounts import render_accounts
from .xmrth_view import render_xmrth

_ICONS = {
    "all": "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
    "credits": "M3 8h18v13H3zM2 5h20v4H2zM12 5v16M12 5C11-2 3 0 6 4q1 1 6 1c1-7 9-5 6-1q-1 1-6 1",
    "accounts": "M8 12a4 4 0 1 0 0-8 4 4 0 1 0 0 8M1 21v-2a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v2M16 4q6 3 0 8M18 15q4 1 4 5",
    "models": "M12 3l8 5v8l-8 5-8-5V8zM4 8l8 5 8-5M12 13v8",
    "traffic": "M6 20V4m-4 4 4-4 4 4m8-4v16m-4-4 4 4 4-4",
    "search": "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
}


def _icon(name: str) -> str:
    return f'<svg class="glyph" viewBox="0 0 24 24" aria-hidden="true"><path d="{_ICONS[name]}"/></svg>'


def _traffic(resource: dict) -> str:
    statuses = {"ok": "已更新", "empty": "未查到有效流量包", "permission_denied": "权限不足",
                "auth_error": "凭据错误", "network_error": "网络错误", "invalid_data": "数据异常"}
    status = resource.get("status")
    state = statuses.get(status if isinstance(status, str) else "", "当前用量未知")
    if resource.get("stale"):
        state += " · 历史数据"
    active = []
    exhausted = 0
    records = resource.get("records")
    for record in records if isinstance(records, list) else ():
        if not isinstance(record, dict):
            continue
        values = [record.get(k) for k in ("total", "remaining", "used")]
        total, left, used = map(_safe_number, values)
        if any(v is None or not math.isfinite(v) or v < 0 for v in (total, left, used)) or left > total:
            continue
        if total > 0 and left == 0:
            exhausted += 1
            continue
        pct = _safe_number(record.get("progress_percent"))
        bar = ""
        if total > 0 and pct is not None and 0 <= pct <= 100:
            bar = (f'<div class="limit-progress" role="meter" aria-label="已用" aria-valuenow="{pct:.1f}" '
                   f'aria-valuemin="0" aria-valuemax="100"><span style="width:{pct:.1f}%"></span></div>')
        size, remaining, consumed = map(html_text, values)
        unit = html_text(record.get("unit"))
        active.append(
            '<div class="resource-package">'
            f'<div class="usage-row"><strong>{html_text(record.get("label"))}</strong>'
            f'<span>{size} {unit}</span></div>{bar}'
            f'<div class="usage-row"><span>剩余</span><strong>{remaining} {unit}</strong></div>'
            f'<div class="usage-row"><span>已用</span><strong>{consumed} {unit}</strong></div>'
            f'<details><summary>到期 {html_text(_fmt_reset(record.get("expires_at"))[:10])}</summary>'
            f'<p>{html_text(record.get("region"))} · {html_text(record.get("id"))}</p>'
            f'<p>生效 {html_text(_fmt_reset(record.get("effective_at")))}</p>'
            f'<p>到期 {html_text(_fmt_reset(record.get("expires_at")))}</p></details></div>'
        )
    note = f'<p class="limit-muted">另有 {exhausted} 个已耗尽资源包</p>' if exhausted else ""
    last = html_text(_fmt_reset(resource.get("last_successful_at")))
    checked = html_text(_fmt_reset(resource.get("checked_at")))
    notice = (f'<p class="limit-status-line" role="status">{state} · 上次检查 {checked}</p>'
              if status != "ok" or resource.get("stale") else "")
    return f"""
<article id="aliyun-shared-traffic" class="resource-card">
  <div class="codex-account-card-head"><h3>阿里云公网共享流量</h3>
    <a href="{SOURCE_URL}" target="_blank" rel="noopener noreferrer">资源包 API ↗</a></div>
  {notice}
  <div class="resource-pack-grid">{''.join(active)}</div>{note}
  <p class="limit-muted">上次成功 {last}（北京时间）</p>
</article>"""


def render_dashboard(data: dict) -> str:
    normalized = normalize_account_limits_data(data)
    resources = {r["type"]: r for r in normalized["resources"] if isinstance(r.get("type"), str)}
    now = datetime.now(BEIJING_TIMEZONE)
    nav = [f'<a href="#subscription-dashboard" data-sub-view="all" aria-current="page">{_icon("all")}全部</a>']
    sections = []

    def section(key, label, body, tools=""):
        anchor = "subscription-" + key
        short = {"credits": "赠金", "accounts": "账号", "models": "模型", "traffic": "流量"}[key]
        nav.append(f'<a href="#{anchor}" data-sub-view="{key}">{_icon(key)}'
                   f'<span class="sub-long">{label}</span><span class="sub-short">{short}</span></a>')
        sections.append(
            f'<section class="sub-section" data-sub-section="{key}" id="{anchor}" aria-labelledby="{anchor}-heading">'
            f'<header class="sub-head"><h2 id="{anchor}-heading">{label}</h2>{tools}</header>{body}</section>')

    credits = [_render_credit(resources[k], today=now.date(), compact=True)
               for k in (OPENAI_TYPE, AZURE_TYPE) if k in resources]
    if gemini.ULTRA_TYPE in resources:
        credits.append(render_ultra(resources[gemini.ULTRA_TYPE], now=now, compact=True))
    if credits:
        section("credits", "开发者赠金", '<div class="sub-grants">' + "".join(credits) + "</div>",
                '<span class="sub-note">美元 · USD</span>')

    count = len(normalized["codex"])
    if count:
        tools = (f'<div class="sub-account-tools"><span class="sub-note">{count} 个账号</span>'
                 '<button type="button" data-sub-attention hidden aria-pressed="false">只看异常</button></div>')
        section("accounts", "Codex 账号", render_accounts(normalized, allow_controls=True), tools)
    if gemini.TYPE in resources:
        models = render_gemini(resources[gemini.TYPE], now=now, compact=True)
        tools = (f'<label class="sub-search">{_icon("search")}<input type="search" data-sub-model '
                 'autocomplete="off" aria-label="查找模型" placeholder="查找模型"></label>')
        section("models", "模型限额", models, tools if "<tbody>" in models else "")
    traffic = []
    if xmrth.TYPE in resources:
        traffic.append(render_xmrth(resources[xmrth.TYPE], now=now))
    if SOURCE_TYPE in resources:
        traffic.append(_traffic(resources[SOURCE_TYPE]))
    if traffic:
        section("traffic", "网络流量", '<div class="sub-network">' + "".join(traffic) + "</div>")
    stamp = _fmt_reset(normalized["generated_at"])
    time_label = html_text(stamp[5:] if len(stamp) == 16 else stamp)
    empty = '<p class="sub-empty">暂无订阅数据</p>'
    return f"""
<div id="subscription-dashboard" class="work-subscriptions">
  <div class="sub-toolbar">
    <nav aria-label="订阅分类">{''.join(nav)}</nav>
    <div class="work-refresh"><span title="工作台数据观测时间（北京时间）">更新于 {time_label}</span>
      <iframe title="订阅详情手动刷新" src="/_chatglance/reset-policy/pages/?page=account-limits&amp;view=icon"></iframe>
    </div>
  </div>
  {''.join(sections) or empty}
</div>"""
