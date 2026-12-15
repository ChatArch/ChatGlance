"""Compact, read-only grants in the signed-in workbench."""
from __future__ import annotations

from datetime import date
from html import escape

# Decorative marks are local. No third-party image or font requests on private pages.
_MARKS = {
    "openai-api-credit": (
        '<path fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round" '
        'd="M12 1.8 21 7v10l-9 5.2L3 17V7zM3 7l9 5 9-5m-9 5v10M7.5 4.4l9 5v10M7.5 9.5v10"/>'
    ),
    "azure-for-students": (
        '<path fill="#1684df" d="M8 2h7L8 22H1z"/>'
        '<path fill="#1161bd" d="m8 15 8 7h7l-4-7z"/>'
        '<path fill="#31b5f3" d="M9 2h7l7 20h-7z"/>'
    ),
    "gemini-ultra-credit": (
        '<defs><linearGradient id="ultra-mark" x1="0" y1="1" x2="1" y2="0">'
        '<stop stop-color="#25aad9"/><stop offset=".47" stop-color="#547cf2"/>'
        '<stop offset="1" stop-color="#ec70a5"/></linearGradient></defs>'
        '<path fill="url(#ultra-mark)" d="M12 0C13.7 7.5 16.5 10.3 24 12 16.5 13.7 13.7 16.5 12 24'
        ' 10.3 16.5 7.5 13.7 0 12 7.5 10.3 10.3 7.5 12 0Z"/>'
    ),
}


def grant_card(*, anchor: str, title: str, state: str, badge: str, amount: str,
               label: str, caption: str, details_html: str, links: tuple, meter_html: str = "") -> str:
    """Only the pre-rendered details and meter contain markup."""
    actions = "".join(
        f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">{escape(text)} ↗</a>'
        for url, text in links
    )
    short = {"openai-api-credit": "ChatGPT Pro", "gemini-ultra-credit": "Gemini Ultra"}.get(anchor, title)
    suffix = f'<span class="sub-product">{escape(title[len(short):])}</span>' if short != title else ""
    return f"""
<article id="{anchor}" class="sub-grant" data-sync="{escape(state)}">
  <div class="sub-grant-head">
    <svg viewBox="0 0 24 24" aria-hidden="true">{_MARKS[anchor]}</svg>
    <h3 aria-label="{escape(title)}">{escape(short)}{suffix}</h3><span class="sub-badge">{escape(badge)}</span>
  </div>
  <div class="sub-value"><strong>{escape(amount)}</strong><span>{escape(label)}</span></div>
  {meter_html}
  <details>
    <summary>{escape(caption)}</summary>
    <div class="sub-breakdown">{details_html}<div class="credit-links">{actions}</div></div>
  </details>
</article>"""


def balance_card(*, anchor: str, title: str, state: str, credit: dict | None, today: date,
                 message: str, details_html: str, links: tuple) -> str:
    badge = {"manual": "人工核对", "ok": "已同步", "pending": "待同步"}.get(state, "待核对")
    value, label, meter = "—", message, ""
    caption = "同步详情"
    if credit:
        left, total = credit["remaining_usd"], credit["total_usd"]
        observed, expires = credit["observed_on"], credit["expires_on"]
        days = (expires - today).days
        if (today - observed).days >= 7:
            badge = "待核对"
        if days < 0:
            badge, label = "已到期", "到期前余额"
        else:
            portion = f"{left * 100 / total:.2f}".rstrip("0").rstrip(".")
            label = f"剩余 {portion}%" if left else "已用尽"
            meter = (
                f'<div class="limit-progress" role="meter" aria-label="剩余赠金" aria-valuenow="{portion}" '
                f'aria-valuemin="0" aria-valuemax="100"><span style="width:{portion}%"></span></div>'
            )
        value = f"${left:,.2f}"
        countdown = f"还剩 {days} 天" if days > 0 else "今天到期" if days == 0 else "已到期"
        caption = f"{expires} 到期 · {countdown}" if days >= 0 else f"{expires} 已到期"
        details_html = (
            f'<p>已用 ${credit["used_usd"]:,.2f} · 总额 ${total:,.2f}</p>'
            f'<p>数据截至 {observed}</p>' + details_html
        )
    return grant_card(anchor=anchor, title=title, state=state, badge=badge, amount=value, label=label,
                      caption=caption, details_html=details_html, links=links, meter_html=meter)
