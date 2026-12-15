"""Compact Codex account rows for the private workbench."""

from __future__ import annotations

import hashlib
import math

from .account_limits import (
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


def render_accounts(normalized: dict, *, allow_controls: bool) -> str:
    """Render already normalized profiles, preserving their configured order."""
    path = normalized["reset_control_path"] if allow_controls else ""
    rows = "".join(_account(profile, index, path) for index, profile in enumerate(normalized["codex"]))
    if not rows:
        return '<p class="acct-empty">暂无 Codex 账号数据。</p>'
    return f"""
<div class="acct-table">
  <div class="acct-grid acct-head" aria-hidden="true">
    <span>账号</span><span>已用额度</span><span>重置时间</span><span>重置卡</span>
  </div>
  {rows}
</div>"""
