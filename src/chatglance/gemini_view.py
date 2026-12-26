"""Signed-in Gemini API rate-limit card. All data comes from a local observation."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape

from .gemini import validate_grant, validate_quota
from .timestamps import parse_observation_time


_BEIJING = timezone(timedelta(hours=8))
_FEATURED = ("Gemini 4 Hydrogen", "Gemini 3.8 Flash", "Gemini 3.5 Flash Lite")
_METRICS = (("rpm", "每分钟请求数"), ("tpm", "每分钟输入 Token 数"), ("rpd", "每日请求数"))
_MESSAGES = {
    "pending": "等待首次采集免费额度",
    "overdue": "超过 36 小时未更新",
    "auth_required": "请在采集浏览器中登录 Google AI Studio",
    "permission_required": "当前账号无权查看项目额度",
    "account_mismatch": "采集账号或项目与配置不符",
    "availability_redirect": "AI Studio 跳转至地区可用性说明页，当前额度未知",
    "not_free": "当前项目不在免费层",
    "invalid_data": "无法核验免费层额度",
    "network_error": "网络异常，额度更新失败",
    "timeout": "额度页面加载超时",
    "browser_error": "浏览器采集失败",
}

_STYLE = """
<style>
#gemini-api-free { container-type:inline-size; font-variant-numeric:tabular-nums; overflow-wrap:anywhere; }
#gemini-api-free .codex-account-card-head { flex-wrap:wrap; align-items:baseline; gap:4px 12px; }
#gemini-api-free h3 { margin:0; }
#gemini-api-free a, #gemini-api-free summary { font-size:13px; color:var(--color-primary); }
#gemini-api-free summary { cursor:pointer; padding:7px 0; }
#gemini-api-free table { width:100%; border-collapse:collapse; table-layout:fixed; font-size:12px; }
#gemini-api-free :is(th,td) { padding:6px 0; text-align:right; }
#gemini-api-free th:first-child { width:37%; text-align:left; }
#gemini-api-free th:nth-child(3) { width:29%; }
#gemini-api-free tbody tr { border-top:1px solid var(--color-separator); }
#gemini-api-free :is(thead th,td span) { color:var(--color-text-subdue); font-weight:400; }
#gemini-api-free td span { display:none; }
#gemini-api-free .limit-status-line { border-left:3px solid currentColor; padding-left:8px; }
@container (max-width:440px) {
  #gemini-api-free :is(table,tbody) { display:block; }
  #gemini-api-free thead { display:none; }
  #gemini-api-free tbody tr { display:grid; grid-template-columns:1fr 1.7fr 1fr; gap:3px; padding:7px 0; }
  #gemini-api-free tbody th:first-child { grid-column:1/-1; width:auto; padding:0; }
  #gemini-api-free td { min-width:0; padding:0; text-align:left; }
  #gemini-api-free td span { display:block; }
}
</style>"""


def _time(value: object, now: datetime) -> datetime | None:
    if isinstance(value, str) and len(value) <= 40:
        try:
            stamp = parse_observation_time(value)
            if stamp.tzinfo and stamp <= now + timedelta(minutes=5):
                return stamp.astimezone(_BEIJING)
        except (ValueError, OverflowError):
            pass
    return None


def _table(rows: list[dict]) -> str:
    headings = "".join(f'<th scope="col" title="{label}">{key.upper()}</th>' for key, label in _METRICS)
    body = []
    for row in rows:
        cells = []
        for key, label in _METRICS:
            pair = row[key]
            value = "—"
            if pair is not None:
                peak, limit = pair
                cap = "不限" if limit is None else f"{limit:,}"
                value = f"<b>{peak:,}</b> / {cap}"
            cells.append(f'<td title="{label}"><span>{key.upper()}</span>{value}</td>')
        body.append(f'<tr><th scope="row">{escape(row["name"])}</th>{"".join(cells)}</tr>')
    return ('<table aria-label="过去 1 天峰值和上限"><thead><tr><th scope="col">模型</th>'
            f'{headings}</tr></thead><tbody>{"".join(body)}</tbody></table>')


def _models(rows: list[dict]) -> str:
    order = {name: index for index, name in enumerate(_FEATURED)}
    ranked = sorted(rows, key=lambda row: order.get(row["name"], len(order)))
    front, more = ranked[:3], ranked[3:]
    extra = (f'<details><summary>其他免费模型（{len(more)}）</summary>{_table(more)}</details>'
             if more else "")
    return ('<p class="limit-muted">项目共享 · 过去 1 天峰值 / 上限</p>'
            + _table(front) + extra + '<p class="limit-muted">RPD 每天于太平洋时间午夜重置</p>')


def render_gemini(resource: dict, *, now: datetime, compact: bool = False) -> str:
    """Display only verified free-tier peaks, with the date of the actual observation."""
    state = resource.get("status")
    if not isinstance(state, str) or state not in ("ok", *_MESSAGES):
        state = "invalid_data"
    checked = _time(resource.get("checked_at"), now)
    success = _time(resource.get("last_successful_at"), now)
    rows = []
    if resource.get("quota") is not None and state not in ("pending", "account_mismatch", "not_free"):
        try:
            if not success or not checked or success > checked:
                raise ValueError("inconsistent observation timestamps")
            rows = validate_quota(resource["quota"])["models"]
        except ValueError:
            state = "invalid_data"
    if state == "ok":
        if not rows:
            state = "invalid_data"
        elif resource.get("stale") or now - success > timedelta(hours=36):
            state = "overdue"

    warning = ""
    timing = []
    if state != "ok":
        note = " · 显示上次成功值" if rows else ""
        if rows and success and state == "availability_redirect":
            note = f" · 以下为 {success:%Y-%m-%d %H:%M} 的历史读数"
        color = "var(--color-text-subdue)" if state == "pending" else "var(--color-negative)"
        warning = f'<p class="limit-status-line" role="status" style="color:{color}">{_MESSAGES[state]}{note}</p>'
        if checked:
            timing.append(f"上次检查 {checked:%Y-%m-%d %H:%M}")
    if rows:
        timing.append(f"观测时间 {success:%Y-%m-%d %H:%M}")
    footer = f'<p class="limit-muted">{" · ".join(timing)}（北京时间）</p>' if timing else ""
    if compact:
        from .subscription_refresh import browser_action, timings

        activity = timings(checked, success if rows else None, failed=state != "ok")
        footer = f'<p class="limit-muted">ChatBrowser · {activity}（北京时间）</p>'
        if state != "ok":
            warning += f'<p class="limit-muted">{browser_action(state, gemini=True)}</p>'

    return f"""
<article id="gemini-api-free" data-sync="{state}" class="codex-account-card site-style-card resource-card">
  {"" if compact else _STYLE}
  <div class="codex-account-card-body">
    <div class="codex-account-card-head">
      <h3>Gemini API<span class="account-plan-tag">免费层</span></h3>
      <a href="https://aistudio.google.com/rate-limit?timeRange=last-1-day" target="_blank" rel="noopener noreferrer">Google AI Studio ↗</a>
    </div>
    {warning}{_models(rows) if rows else ""}
    {'<p data-sub-empty role="status" hidden>没有匹配的免费模型</p>' if compact and rows else ""}
    {footer}
  </div>
</article>"""


def render_ultra(resource: dict, *, now: datetime, compact: bool = False) -> str:
    """Show one dated offer, without inferring a credit balance or billed usage."""
    status = resource.get("status")
    messages = {
        "pending": "等待首次核验",
        "auth_required": "请登录 Google Developer Program",
        "account_mismatch": "开发者账号与绑定不符",
        "invalid_data": "无法核验本期权益",
        "overdue": "超过 36 小时未更新",
        "network_error": "网络异常",
        "timeout": "采集超时",
        "browser_error": "浏览器采集失败",
        "outdated": "等待核验新一期赠金",
    }
    if not isinstance(status, str) or status not in ("ok", *messages):
        status = "invalid_data"
    observed = _time(resource.get("last_successful_at"), now)
    checked = _time(resource.get("checked_at"), now)
    grant = None
    if status not in {"pending", "account_mismatch", "invalid_data", "outdated"}:
        try:
            if resource.get("grant") is not None or status == "ok":
                if not observed or not checked or observed > checked or (status == "ok" and observed != checked):
                    raise ValueError("Invalid grant observation")
                grant = validate_grant(resource.get("grant"), observed_on=observed.date())
                today = now.astimezone(_BEIJING).date().isoformat()
                if grant["month"] != today[:7] or grant["expires_on"] < today:
                    grant, status = None, "outdated"
                elif status == "ok" and now - observed > timedelta(hours=36):
                    status = "overdue"
        except ValueError:
            status = "invalid_data"

    body = ""
    badge = "待核验"
    if grant:
        applied = grant["applied"]
        badge = "已应用" if applied else "未应用"
        if status == "ok":
            status = "applied" if applied else "unapplied"
        else:
            badge = "上次" + badge
        reason = "已应用至结算账号" if applied else (
            "待选择结算账号" if grant["billing_available"] else "无可用结算账号")
        mode = "浏览器同步" if resource.get("browser") is True else "人工核验"
        body = (
            f'<p style="margin:8px 0;font-size:16px">每月 <strong style="font-size:24px">'
            f'${grant["monthly_usd"]}</strong> <span class="limit-muted">USD</span></p>'
            f'<p>{grant["month"]} 期 · {grant["expires_on"]} 到期</p>'
            f'<p>{reason} · 余额未知</p>'
            '<p class="limit-muted">赠金优先抵扣，用尽后可能产生自付费用。</p>'
            f'<p class="limit-muted">{mode} · 观测时间 {observed:%Y-%m-%d %H:%M}（北京时间）</p>'
        )
    warning = (f'<p class="credit-warning" role="status">{messages[status]}</p>'
               if status in messages else "")
    if compact:
        from .subscription_grants import grant_card
        from .subscription_refresh import browser_action, timings

        amount, caption = "—", messages.get(status, "等待核验")
        details = ""
        if grant:
            amount = f"${grant['monthly_usd']}"
            caption = reason
            details = (
                f'<p>{grant["month"]} 期 · {grant["expires_on"]} 到期</p>'
                '<p>余额未知 · 赠金用尽后可能产生自付费用。</p>'
            )
        if grant and resource.get("browser") is not True:
            observation = f"人工核验 {observed:%m-%d %H:%M}"
            details += f'<p class="limit-muted">人工核验 {observed:%Y-%m-%d %H:%M}（北京时间）</p>'
        else:
            success = observed if grant else None
            observation = f"上次成功 {success:%m-%d %H:%M}" if success else "尚无本期核验结果"
            activity = timings(checked, success, failed=status in messages)
            details += f'<p class="limit-muted">ChatBrowser · {activity}（北京时间）</p>'
        if status in messages:
            details += f'<p>{browser_action(status, gemini=True)}</p>'
        return grant_card(
            anchor="gemini-ultra-credit", title="Gemini Ultra 开发者赠金", state=status, badge=badge,
            amount=amount, label="每月赠金", observation=observation, caption=caption, details_html=warning + details,
            links=(("https://me.developers.google.com/benefits", "开发者福利"),
                   ("https://aistudio.google.com/docs/billing#buy-credits", "抵扣规则")),
        )
    return f"""
<article id="gemini-ultra-credit" data-sync="{status}" class="codex-account-card site-style-card resource-card credit-card">
  <div class="codex-account-card-body">
    <div class="codex-account-card-head" style="flex-wrap:wrap">
      <h3>Gemini Ultra 开发者赠金</h3><span class="account-plan-tag">{badge}</span>
    </div>
    {warning}{body}
    <div class="credit-links">
      <a href="https://me.developers.google.com/benefits" target="_blank" rel="noopener noreferrer">开发者福利 ↗</a>
      <a href="https://aistudio.google.com/docs/billing#buy-credits" target="_blank" rel="noopener noreferrer">抵扣规则 ↗</a>
    </div>
  </div>
</article>"""
