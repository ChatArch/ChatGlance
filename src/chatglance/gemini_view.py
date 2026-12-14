"""Signed-in Gemini API rate-limit card. All data comes from a local observation."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape

from .gemini import validate_quota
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


def render_gemini(resource: dict, *, now: datetime) -> str:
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
        color = "var(--color-text-subdue)" if state == "pending" else "var(--color-negative)"
        warning = f'<p class="limit-status-line" role="status" style="color:{color}">{_MESSAGES[state]}{note}</p>'
        if checked:
            timing.append(f"上次检查 {checked:%Y-%m-%d %H:%M}")
    if rows:
        timing.append(f"观测时间 {success:%Y-%m-%d %H:%M}")
    footer = f'<p class="limit-muted">{" · ".join(timing)}（北京时间）</p>' if timing else ""

    return f"""
<article id="gemini-api-free" data-sync="{state}" class="codex-account-card site-style-card resource-card">
  {_STYLE}
  <div class="codex-account-card-body">
    <div class="codex-account-card-head">
      <h3>Gemini API<span class="account-plan-tag">免费层</span></h3>
      <a href="https://aistudio.google.com/rate-limit?timeRange=last-1-day" target="_blank" rel="noopener noreferrer">Google AI Studio ↗</a>
    </div>
    {warning}{_models(rows) if rows else ""}{footer}
  </div>
</article>"""
