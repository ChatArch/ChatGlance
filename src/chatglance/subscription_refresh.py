"""Observation times and recovery hints for signed-in subscription sources."""

from __future__ import annotations

from datetime import datetime

from .account_limits import BEIJING_TIMEZONE
from .timestamps import parse_observation_time


def local_time(value: object) -> datetime | None:
    """Never echo raw snapshot text in a time label."""
    if not isinstance(value, str) or len(value) > 48:
        return None
    try:
        stamp = parse_observation_time(value)
        return stamp.astimezone(BEIJING_TIMEZONE) if stamp.tzinfo else None
    except (OverflowError, ValueError):
        return None


def timings(checked: datetime | None, success: datetime | None, *, failed: bool) -> str:
    """Show a single timestamp on success and distinguish attempts after failure."""
    if checked and success and success > checked:
        success = None
    parts = []
    if failed or checked != success:
        parts.append(f"上次尝试 {checked:%Y-%m-%d %H:%M}" if checked else "上次尝试时间未知")
    parts.append(f"上次成功 {success:%Y-%m-%d %H:%M}" if success else "暂无成功记录")
    return " · ".join(parts)


def browser_action(state: str, *, gemini: bool = False) -> str:
    """Describe the retry policy without claiming an extension alarm is pending."""
    if state in {"network_error", "timeout", "browser_error", "invalid_data"}:
        hint = {
            "network_error": "若持续异常，请检查网络连接。",
            "timeout": "若持续超时，请确认官方页面能正常加载。",
            "browser_error": "若持续异常，请检查扩展和站点授权。",
            "invalid_data": "若仍无法核验，请检查官方页面的数据。",
        }[state]
        retry = "临时错误由 ChatBrowser 自动重试，首次失败后第 5 和第 30 分钟各一次。"
        if gemini:
            retry += "补采仍失败时，0.2.3 及以上版本会每小时复查。"
        return retry + hint
    if gemini and state == "pending":
        return "请确认已在 Chrome 中授权此来源，并查看 ChatBrowser 的采集计划。"
    return {
        "auth_required": "请在采集用的 Chrome 中重新登录官方页面。",
        "account_mismatch": "请核对官方页面的登录账号和所选订阅或项目。",
        "permission_required": "请核对项目访问权限和扩展的站点授权。",
        "availability_redirect": (
            "请核对 Google AI Studio 的访问条件。ChatBrowser 0.2.3 起在首次失败后第 5 和第 30 分钟补采，"
            "之后每小时复查。旧版本按每日计划检查。恢复访问后也可手动刷新。"
        ),
        "not_free": "请在 AI Studio 核对绑定项目的免费层级。",
        "overdue": "请确认采集用的 Chrome 正在运行，ChatBrowser 已启用并获授权。",
    }.get(state, "ChatBrowser 每天北京时间 09:00 自动采集。")
