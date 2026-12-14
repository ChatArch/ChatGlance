"""Timestamp compatibility for external observations."""
from __future__ import annotations

from datetime import datetime
import re


def parse_observation_time(value: str) -> datetime:
    # Python 3.10 accepts only three or six fractional digits. Gatus can
    # include nanoseconds, while browser timestamps can omit trailing zeros.
    normalized = re.sub(
        r"\.([0-9]+)(?=Z|[+-])",
        lambda match: "." + match[1][:6].ljust(6, "0"),
        value,
    )
    return datetime.fromisoformat(normalized.replace("Z", "+00:00"))
