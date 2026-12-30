"""Compact account rows for the private workbench."""

from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import math

from . import google_ai
from .account_limits import (
    BEIJING_TIMEZONE,
    _display_error,
    _parse_datetime,
    _profile_probe_status,
    _quota_rows,
    _render_policy_control,
    _render_reset_policy,
    _safe_number,
    _status_label,
    html_text,
    text_value,
)
from .subscription_refresh import local_time, timings


def _window(seconds: int, label: str, window: dict | None) -> tuple[str, bool]:
    window = window or {}
    used = _safe_number(window.get("used_percent"))
    reset = _parse_datetime(window.get("reset_at"))
    if seconds and seconds % 86400 == 0:
        short = f"{seconds // 86400} 天"
    elif seconds and seconds % 3600 == 0:
        short = f"{seconds // 3600} 小时"
    else:
        short = "额度"
    missing = used is None or not math.isfinite(used) or used < 0
    if missing:
        meter = '<span class="acct-bar is-unknown"></span><strong>—</strong>'
    else:
        tone = "is-critical" if used >= 95 else "is-high" if used >= 85 else "is-normal"
        meter = (
            f'<span class="acct-bar {tone}" style="--used:{min(used, 100):.1f}%"></span>'
            f'<strong class="{tone}">{used:.1f}%</strong>'
        )
    when = (
        f'<time datetime="{reset.isoformat()}" title="{reset:%Y-%m-%d %H:%M} 北京时间">'
        f'{reset:%m-%d %H:%M}</time>' if reset else "—"
    )
    return (
        f'<span class="acct-window" data-window-seconds="{seconds}">'
        f'<span title="{html_text(label)}">{short}</span>'
        f'<span class="acct-sr">已用额度</span>{meter}'
        f'<span class="acct-time"><span class="acct-sr">重置时间</span>{when}</span></span>',
        missing,
    )


def _warnings(profile: dict, credits: dict, missing: bool) -> str:
    auto = profile.get("auto_reset") if isinstance(profile.get("auto_reset"), dict) else {}
    warnings = []
    status = text_value(profile.get("status"), "ok")
    credential = _profile_probe_status(profile)
    if credential in {"invalid_or_expired", "missing", "probe_failed"}:
        warnings.append(_status_label(credential))
    elif status != "ok":
        warnings.append("部分失败" if status == "partial" else "查询失败")
    elif profile.get("error"):
        warnings.append("查询失败")
    elif missing:
        warnings.append("额度未知")
    if profile.get("using_last_known_values"):
        warnings.append("历史值")
    if credits.get("status") == "stale":
        warnings.append("重置卡为历史值")
    elif credits.get("status") == "count_only":
        warnings.append("重置卡详情不完整")
    elif (credits.get("status") != "ok" or type(credits.get("available_count")) is not int
          or credits["available_count"] < 0):
        warnings.append("重置卡未知")
    if auto.get("status") in {"uncertain", "blocked_pending", "pending", "state_error"}:
        warnings.append("用卡待核对")
    return " · ".join(warnings)


def _account(profile: dict, index: int, control_path: str) -> str:
    name = text_value(profile.get("account_name") or profile.get("profile"), "default")
    tag = text_value(profile.get("subscription_tag"))
    plan = f'<span class="acct-plan">{html_text(tag)}</span>' if tag else ""
    windows = [_window(*row) for row in _quota_rows(profile)]
    credits = profile.get("reset_credits") if isinstance(profile.get("reset_credits"), dict) else {}
    count = credits.get("available_count")
    available = f"{count} 张" if type(count) is int and count >= 0 else "未知"
    warnings = _warnings(profile, credits, any(missing for _, missing in windows))
    state = "attention" if warnings else "ok"
    warning = f'<span class="acct-warning">{html_text(warnings)}</span>' if warnings else ""
    checked = local_time(profile.get("observed_at"))
    success = local_time(profile.get("last_successful_at"))
    failed = profile.get("status", "ok") != "ok" or bool(profile.get("using_last_known_values"))
    if not failed and not success:
        success = checked
    observation = f"上次成功 {success:%m-%d %H:%M}" if success else "暂无成功时间"
    activity = timings(checked, success, failed=failed)
    card_time = local_time(credits.get("checked_at"))
    card_status = {"ok": "已核对", "count_only": "仅有数量，无法核对详情", "stale": "历史值"}.get(
        text_value(credits.get("status")), "未知"
    )
    if card_status == "已核对" and available == "未知":
        card_status = "未知"
    card_checked = f"{card_time:%Y-%m-%d %H:%M}" if card_time else "时间未知"
    notes = []
    if profile.get("error_type") or profile.get("error"):
        notes.append(" · ".join(
            _display_error(profile[key]) for key in ("error_type", "error") if profile.get(key)
        ))
    if _profile_probe_status(profile) in {"invalid_or_expired", "missing"}:
        notes.append("请核对该账号的登录授权，恢复后将按计划更新。")
    elif failed or card_status != "已核对":
        notes.append("下次定时采集会重新查询。若仍异常，请检查该账号的额度与重置卡查询权限。")
    errors = "".join(f'<p class="acct-note">{html_text(note)}</p>' for note in notes)
    key = hashlib.sha256(text_value(profile.get("profile"), name).encode()).hexdigest()[:20]
    return f"""
<article data-account-state="{state}" data-account-key="{key}">
  <details class="reset-card-panel">
    <summary class="acct-grid">
      <span class="acct-identity">
        <span class="badge b{index % 4}" aria-hidden="true">{html_text(name[0].upper())}</span>
        <span class="acct-info"><span class="acct-title"><strong>{html_text(name)}</strong>{plan}</span>
          <span class="sub-observation">{observation}</span>{warning}</span>
      </span>
      <span class="acct-windows">{''.join(row for row, _ in windows)}</span>
      <span class="acct-count"><span class="acct-sr">重置卡</span>{available}</span>
    </summary>
    <div class="acct-details">
      <p class="limit-muted">{activity}（北京时间）</p>
      <p class="limit-muted">重置卡检查 {card_checked} · {card_status}</p>
      {errors}
      {_render_reset_policy(profile)}
      {_render_policy_control(profile, control_path)}
    </div>
  </details>
</article>"""


def _google_account(source: dict) -> str:
    """One personal subscription, using only the associated provider's observations."""
    key = html_text(google_ai.row_id(source))
    alias = google_ai.label(source)
    web = source.get("usage_source") == "gemini-web"
    automatic = web and source.get("auto_update") is True
    isolated = source.get("usage_source") == "antigravity-cli"
    provider = "Gemini 网页" if web else "Antigravity"
    plan = google_ai.plan_fields(source)
    title = html_text(plan.get("plan"), "Google AI")
    heading = (f'<strong>{html_text(alias)}</strong><span class="acct-plan">{title}</span>'
               if alias else f'<strong>{title}</strong>')
    facts = []
    if plan:
        facts.append(f'套餐核验于 {html_text(plan["plan_checked_on"])}')
        if plan.get("storage_tb"):
            facts.append(f'{html_text(plan["storage_tb"])} TB')
        if plan.get("monthly_usd"):
            facts.append(f'月费标价 US${html_text(plan["monthly_usd"])}')
        if plan.get("managed_by"):
            facts.append(f'由 {html_text(plan["managed_by"])} 管理')
        if plan.get("member_since"):
            facts.append(f'入会 {html_text(plan["member_since"])}')
    else:
        facts.append("套餐待核验")

    status = text_value(source.get("status"))
    stale = bool(source.get("stale")) and (not automatic or status == "overdue")
    windows = source.get("windows")
    if not isinstance(windows, dict) or status == "account_mismatch" or (status != "ok" and not stale):
        windows = {}
    rows = {}
    missing = False
    for group in ("gemini", "3p"):
        if group == "3p" and (web or not ("3p-5h" in windows or "3p-weekly" in windows)):
            continue
        rows[group] = ""
        for period, seconds, label in (("5h", 18000, "5 小时额度"), ("weekly", 604800, "每周额度")):
            window = windows.get(f"{group}-{period}")
            used = window.get("used_percent") if isinstance(window, dict) else None
            valid = type(used) in (int, float) and 0 <= used <= 100
            if valid and status == "overdue":
                window = {"used_percent": used}
            row, unknown = _window(seconds, label, window if valid else None)
            rows[group] += row
            missing |= unknown
    message = {
        "ok": "部分额度未知" if missing else "",
        "pending": "等待网页核验" if web and not automatic else "等待首次采集",
        "account_mismatch": f"请核对 {provider} 登录账号",
        "auth_error": "此账号的独立授权不可用" if isolated else f"请重新登录 {provider}",
        "network_error": "额度查询失败",
        "overdue": "额度读数过期",
    }.get(status, "无法核验额度")
    if stale and windows:
        message = " · ".join(filter(None, [message, "历史值"]))
    state = "attention" if message else "ok"
    warning = f'<span class="acct-warning">{message}</span>' if message else ""
    checked = local_time(source.get("checked_at"))
    success = local_time(source.get("last_successful_at"))
    activity = timings(checked, success, failed=status != "ok" or stale)
    if web:
        if automatic:
            origin = "Gemini 网页 · 自动采集 · 每 30 分钟"
            observation = f"最近自动检查 {checked:%m-%d %H:%M}" if checked else "暂无自动检查记录"
            activity = f"最近自动检查 {checked:%Y-%m-%d %H:%M}" if checked else "暂无自动检查记录"
            if success and status in ("ok", "overdue"):
                activity += f" · 用量观测 {success:%Y-%m-%d %H:%M}"
            else:
                activity += " · 暂无有效读数"
        else:
            origin = "Gemini 网页 · 单次核验"
            observation = f"网页核验 {success:%m-%d %H:%M}" if success else "暂无网页核验记录"
            if success and success == checked:
                activity = f"网页核验 {success:%Y-%m-%d %H:%M}"
        usage = ('<a href="https://gemini.google.com/usage" target="_blank" rel="noopener noreferrer">'
                 'Gemini 网页用量 ↗</a> · 请用对应账号查看')
    else:
        origin = "Antigravity · Gemini · 独立账号" if isolated else "Antigravity · Gemini"
        observation = f"上次成功 {success:%m-%d %H:%M}" if success else "暂无成功时间"
        usage = "Antigravity 额度"
    secondary = ""
    if "3p" in rows:
        secondary = ('<strong class="acct-group">Antigravity · Claude 和 GPT</strong>'
                     f'<span class="acct-windows">{rows["3p"]}</span>')
    return f"""
<article id="{key}" data-account-state="{state}" data-account-key="{key}">
  <details>
    <summary class="acct-grid">
      <span class="acct-identity">
        <span class="badge b1" aria-hidden="true">G</span>
        <span class="acct-info">
          <span class="acct-title">{heading}</span>
          <span class="sub-observation">{origin}</span>
          <span class="sub-observation">{observation}</span>{warning}
        </span>
      </span>
      <span class="acct-windows">{rows["gemini"]}</span>
      <span class="acct-count" aria-label="不适用重置卡">—</span>
    </summary>
    <div class="acct-grid acct-details">
      {secondary}
      <div class="acct-meta limit-muted">
        <p class="acct-plan-info"><a href="https://one.google.com/" target="_blank" rel="noopener noreferrer">Google One ↗</a>
          {"".join(f"<span>{item}</span>" for item in facts)}</p>
        <p>{usage} · {activity}（北京时间）</p>
      </div>
    </div>
  </details>
</article>"""


def _kling_balance(source: dict, now: datetime) -> tuple[str, str]:
    """Share one freshness decision across the row, alert list and overview."""
    status = text_value(source.get("status"))
    success = local_time(source.get("last_successful_at"))
    amount = source.get("balance")
    valid = type(amount) in (int, float) and 0 <= amount < 10**12 and success is not None and success <= now
    reason = {
        "ok": "" if valid else "数据无法核验",
        "pending": "等待首次采集",
        "account_mismatch": "可灵账号与绑定不符",
        "auth_error": "可灵授权失效",
        "network_error": "网络异常",
        "overdue": "读数过期",
        "timeout": "采集超时",
        "cli_unavailable": "可灵 CLI 不可用",
    }.get(status, "数据无法核验")
    cached = status in {"timeout", "network_error", "cli_unavailable"} and source.get("stale") is True
    if not valid or (status not in {"ok", "overdue"} and not cached):
        return "—", reason
    if not reason and (source.get("stale") or now - success > timedelta(minutes=90)
                       or success.date() != now.astimezone(BEIJING_TIMEZONE).date()):
        reason = "读数过期"
    if reason:
        reason += " · 历史值"
    number = int(amount) if int(amount) == amount else amount
    return f"{number:,} 点", reason


def _kling_account(source: dict, now: datetime) -> str:
    balance, message = _kling_balance(source, now)
    state = "attention" if message else "ok"
    warning = f'<span class="acct-warning">{message}</span>' if message else ""
    plan = html_text(source.get("plan"), "个人空间")
    checked = local_time(source.get("checked_at"))
    success = local_time(source.get("last_successful_at"))
    observation = f"上次成功 {success:%m-%d %H:%M}" if success else "暂无成功时间"
    activity = timings(checked, success, failed=bool(message))
    return f"""
<article id="kling" data-account-state="{state}" data-account-key="kling">
  <details>
    <summary class="acct-grid">
      <span class="acct-identity">
        <span class="badge b2" aria-hidden="true">K</span>
        <span class="acct-info">
          <span class="acct-title"><strong>可灵 AI</strong><span class="acct-plan">{plan}</span></span>
          <span class="sub-observation">{observation}</span>{warning}
        </span>
      </span>
      <span class="acct-windows"><span class="acct-window">
        <span class="acct-balance">灵感值余额<strong>{balance}</strong></span>
        <span class="acct-time" aria-label="不适用重置时间">—</span>
      </span></span>
      <span class="acct-count" aria-label="不适用重置卡">—</span>
    </summary>
    <div class="acct-grid acct-details">
      <div class="acct-meta limit-muted">
        <p class="acct-plan-info"><a href="https://klingai.com/app/membership/membership-plan"
          target="_blank" rel="noopener noreferrer">可灵会员中心 ↗</a></p>
        <p>可灵官方 CLI · {activity}（北京时间）</p>
      </div>
    </div>
  </details>
</article>"""


def render_accounts(normalized: dict, *, allow_controls: bool, google: dict | list[dict] | None = None,
                    kling_account: dict | None = None, now: datetime | None = None) -> str:
    """Render already normalized profiles, preserving their configured order."""
    path = normalized["reset_control_path"] if allow_controls else ""
    rows = "".join(_account(profile, index, path) for index, profile in enumerate(normalized["codex"]))
    if kling_account:
        rows = _kling_account(kling_account, now or datetime.now(BEIJING_TIMEZONE)) + rows
    if google:
        sources = [google] if isinstance(google, dict) else google
        rows = "".join(_google_account(source) for source in sources) + rows
    if not rows:
        return '<p class="acct-empty">暂无 Codex 账号数据。</p>'
    return f"""
<div class="acct-table">
  <div class="acct-grid acct-head" aria-hidden="true">
    <span>账号</span><span>{"额度" if kling_account else "已用额度"}</span><span>重置时间</span><span>重置卡</span>
  </div>
  {rows}
</div>"""
