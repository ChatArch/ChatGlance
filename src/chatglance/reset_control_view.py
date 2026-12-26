"""Private quota, reset-credit status and one explicitly confirmed action."""
from __future__ import annotations

import base64
import hashlib
from html import escape
from datetime import datetime, timedelta, timezone

from .codex_resets import _epoch

# Only these fixed scripts are authorized by CSP hashes.
THEME_SCRIPT = """(() => {
  try {
    if (window.parent === window) return;
    const host = parent.document;
    const root = document.documentElement;
    const colors = ['--panel', '--ink', '--muted', '--accent', '--line', '--color-primary', '--color-positive', '--color-negative',
      '--color-background', '--color-widget-background', '--color-separator',
      '--color-text-base', '--color-text-highlight', '--color-text-subdue',
      '--color-text-base-muted', '--color-popover-border'];
    for (const original of host.querySelectorAll('link[rel="stylesheet"][href]')) {
      const url = new URL(original.href);
      if (url.origin !== location.origin || !url.pathname.startsWith('/static/')) continue;
      const link = document.createElement('link');
      link.rel = 'stylesheet'; link.href = url.href;
      document.head.prepend(link);
    }
    const sync = () => {
      const style = parent.getComputedStyle(host.documentElement);
      const body = parent.getComputedStyle(host.body);
      root.style.colorScheme = style.colorScheme;
      for (const key of colors) root.style.setProperty(key, style.getPropertyValue(key));
      document.body.style.fontFamily = body.fontFamily;
      document.body.style.fontSize = body.fontSize;
      document.body.style.lineHeight = body.lineHeight;
    };
    sync();
    const observer = new MutationObserver(sync);
    observer.observe(host.documentElement, {attributes:true, attributeFilter:['style','class','data-theme']});
    window.addEventListener('pagehide', () => observer.disconnect(), {once:true});
  } catch (_) { /* Standalone access uses the same restrained fallback theme. */ }
})();"""
MANUAL_SCRIPT = """(() => {
  const form=document.getElementById('manual-credit');
  const button=document.getElementById('force-credit');
  const refresh=document.getElementById('status-refresh-button');
  const status=document.getElementById('manual-status');
  const labels={
    reset_verified:'已确认使用一张卡，额度已重置。', no_credit:'没有可用重置卡。',
    no_exact_credit:'无法确认有效卡片，本次未用卡。', nothing_to_reset:'当前额度无需重置。',
    query_failed:'暂时无法读取额度或卡片，请先刷新状态。', query_failed_or_stale:'额度数据不完整，请先刷新状态。',
    credits_unknown:'暂时无法核实卡片数量。', conditions_expired:'额度窗口已变化，请刷新状态。',
    busy:'账号正在更新，本次未用卡。', invalid_request:'请求未获授权，请重新打开小窗。',
    blocked_pending:'上次用卡结果未确认，已阻止再次使用。', pending:'请求处理中，请勿重试。',
    state_error:'无法确认用卡记录，请勿重试。', uncertain:'用卡结果未确认，请勿重试。'
  };
  form.addEventListener('submit',event=>event.preventDefault());
  button.addEventListener('click',async()=>{
    if(button.disabled || refresh.disabled) return;
    if(!window.confirm('确定为「'+form.elements.profile.value+'」强制消耗一张重置卡？用卡后无法撤销。')) return;
    button.disabled=true;
    refresh.disabled=true;
    status.textContent='正在核对卡片和额度…';
    const controller=new AbortController();
    const timer=setTimeout(()=>controller.abort(),90000);
    try {
      const body=new URLSearchParams(new FormData(form));
      body.set('action', 'force');
      body.set('confirm', 'force-one-credit');
      const response=await fetch(form.action,{method:'POST',credentials:'same-origin',body,signal:controller.signal});
      const result=await response.json();
      const message=labels[result.reason] || '暂时无法确认用卡结果，请勿重试。';
      const count=Number.isInteger(result.available_count)?' 剩余 '+result.available_count+' 张。':'';
      status.textContent=message+count;
      if(result.state==='success' || result.state==='uncertain') {
        document.getElementById('quota-summary').hidden=true;
      }
    } catch (_) {
      status.textContent='请求结果未确认，请勿重试。请先刷新状态核对。';
      document.getElementById('quota-summary').hidden=true;
    } finally {
      clearTimeout(timer);
      refresh.disabled=false;
    }
  });
  button.disabled = false;
})();"""

STATUS_REFRESH_SCRIPT = """(() => {
  const form=document.getElementById('status-refresh');
  const button=document.getElementById('status-refresh-button');
  const status=document.getElementById('status-refresh-result');
  form.addEventListener('submit',event=>event.preventDefault());
  button.addEventListener('click',async()=>{
    if(button.disabled) return;
    button.disabled=true;
    button.textContent='刷新中…';
    status.textContent='';
    const controller=new AbortController();
    const timer=setTimeout(()=>controller.abort(),35000);
    try {
      const response=await fetch(form.action,{method:'POST',credentials:'same-origin',
        body:new URLSearchParams(new FormData(form)),signal:controller.signal});
      const result=await response.json();
      if(result.csrf) form.elements.csrf.value=result.csrf;
      if(response.ok && result.state==='success') {
        location.reload();
        return;
      }
      status.textContent=result.error || '刷新失败，请重新打开小窗。';
    } catch (_) {
      status.textContent='刷新未完成，请重新打开小窗。';
    } finally {
      clearTimeout(timer);
      button.disabled=false;
      button.textContent='刷新状态';
    }
  });
  button.disabled=false;
})();"""

_SCRIPTS = (THEME_SCRIPT, MANUAL_SCRIPT, STATUS_REFRESH_SCRIPT)
_HASHES = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() + "'"
                   for s in _SCRIPTS)
CONTROL_CSP = (
    "default-src 'none'; style-src 'self' 'unsafe-inline'; font-src 'self'; "
    f"script-src {_HASHES}; connect-src 'self'; form-action 'self'; frame-ancestors 'self'; base-uri 'none'"
)

CONTROL_CSS = """
:root{color-scheme:light dark;--text:var(--ink,var(--color-text-highlight,CanvasText));--dim:var(--muted,var(--color-text-base,GrayText));--rule:var(--line,var(--color-separator,#8886));--highlight:var(--accent,var(--color-primary,#398b78))}
*{box-sizing:border-box}
body{margin:0;padding:14px 16px;background:var(--panel,var(--color-widget-background,Canvas));color:var(--text);font:14px/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
header,.row,.action{display:flex;align-items:center;justify-content:space-between;gap:8px}
h1,h2,p,form{margin:0}
h1{font-size:16px;font-weight:600;line-height:1.4}
h2,.muted,small{font-size:12px;color:var(--dim);font-weight:400}
button{font:inherit;font-size:13px;cursor:pointer;color:var(--highlight);background:transparent;border-radius:8px;border:1px solid var(--rule);white-space:nowrap;padding:6px 12px}
button:disabled{cursor:default;opacity:.55}
button:focus-visible,summary:focus-visible{outline:2px solid var(--highlight);outline-offset:2px}
button:enabled:hover{background:color-mix(in srgb,currentColor 8%,transparent)}
.row{padding:5px 0;font-size:13px}
.row strong{font-weight:600}
.row time{font-size:12px;color:var(--dim);text-align:right}
.row span{flex:1}
section,details,.action{margin-top:10px;padding-top:10px;border-top:1px solid var(--rule)}
summary{cursor:pointer;font-size:13px}
.history{max-height:120px;overflow:auto;padding-top:6px}
.history .row{font-size:12px}
#force-credit{border-color:currentColor;color:var(--color-negative,light-dark(#b33c22,#ff9e8c))}
[role=status]:not(:empty){font-size:13px;margin-top:8px}
@media(max-width:380px){body{padding:12px}.row{flex-wrap:wrap}.action{align-items:flex-start;flex-direction:column}}
"""


def _time(value):
    try:
        stamp = _epoch(value)
        if stamp is not None:
            return datetime.fromtimestamp(stamp, timezone(timedelta(hours=8))).strftime("%m-%d %H:%M")
    except (ValueError, OSError, OverflowError):
        pass
    return "未知"


def _percent(value):
    return f"{value:.1f}%" if type(value) in (int, float) and 0 <= value <= 100 else "—"


def _windows(account):
    result = []
    windows = account.get("windows")
    for window in windows[:2] if isinstance(windows, list) else []:
        if not isinstance(window, dict):
            continue
        seconds = window.get("window_seconds")
        label = "5 小时" if seconds == 18000 else "7 天" if seconds == 604800 else "额度"
        result.append(
            f'<div class="row"><span>{label}</span><strong>已用 {_percent(window.get("used_percent"))}</strong>'
            f'<time>重置 {_time(window.get("reset_at"))}</time></div>'
        )
    return "".join(result) or '<p class="muted">暂无额度读数</p>'


def _history(account):
    # Window samples do not establish whether a credit was redeemed.
    items = []
    history = account.get("reset_history")
    for event in history[:120] if isinstance(history, list) else []:
        if not isinstance(event, dict) or event.get("profile") != account["profile"]:
            continue
        if _epoch(event.get("reset_at")) is None:
            continue
        items.append(f'<div class="row"><span>观测 {_time(event.get("observed_at"))}</span>'
                     f'<strong>{_percent(event.get("used_percent"))}</strong>'
                     f'<time>重置 {_time(event["reset_at"])}</time></div>')
    return ('<details><summary>额度窗口记录</summary><div class="history">'
            + ("".join(items) or '<p class="muted">暂无记录</p>') + '</div></details>')


def render_control_page(account, token, refresh_token):
    """Render a single account. Only a confirmed script action can submit force fields."""
    profile = escape(account["profile"])
    credits = account.get("reset_credits")
    credits = credits if isinstance(credits, dict) else {}
    count = credits.get("available_count")
    value = f"{count} 张" if type(count) is int and count >= 0 else "未知"
    if credits.get("status") in ("stale", "count_only"):
        value += "（历史值）" if credits["status"] == "stale" else "（仅数量）"
    elif credits.get("status") != "ok":
        value = "未知"
    expiry = _time(credits.get("next_expires_at"))
    checked = _time(account.get("observed_at"))
    timestamp = f"状态检查 {checked}（北京时间）"
    if account.get("using_last_known_values") or account.get("status") != "ok":
        success = account.get("last_successful_at")
        timestamp = f"上次成功 {_time(success)}（历史值）" if success else "暂无有效读数"
    last = account.get("auto_reset")
    last = last.get("last_action") if isinstance(last, dict) else None
    recent = ""
    if isinstance(last, dict) and isinstance(last.get("status"), str):
        outcome = {"reset_verified": "已确认重置", "pending": "处理中，请勿重试", "uncertain": "结果未确认，请勿重试",
                   "nothing_to_reset": "无需重置", "no_credit": "无卡可用"}.get(last.get("status"), "状态待核对")
        recent = f'<p class="muted">上次用卡请求 {_time(last.get("at"))} · {outcome}</p>'
    fields = f'<input type="hidden" name="profile" value="{profile}">'
    scripts = "".join(f"<script>{script}</script>" for script in _SCRIPTS)
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>重置卡</title>
<style>{CONTROL_CSS}</style></head><body>
<header><div><h1>{profile}</h1><p class="muted" id="status-updated">{timestamp}</p></div>
<form id="status-refresh" action="refresh-status" method="post">{fields}
<input type="hidden" name="csrf" value="{escape(refresh_token)}">
<button type="button" id="status-refresh-button" disabled>刷新状态</button></form></header>
<p id="status-refresh-result" role="status"></p>
<section id="quota-summary" aria-label="额度和重置卡">
<div class="row"><span>可用重置卡</span><strong>{value}</strong><time>最近到期 {expiry}</time></div>
{_windows(account)}{recent}</section>
{_history(account)}
<div class="action"><small>确认后将尝试使用一张卡，无法撤销。</small>
<form id="manual-credit" method="post" action="use-credit">{fields}
<input type="hidden" name="csrf" value="{escape(token)}">
<button id="force-credit" type="button" disabled>强制用一张卡</button></form></div>
<p id="manual-status" role="status" aria-live="polite"></p>
{scripts}</body></html>'''
