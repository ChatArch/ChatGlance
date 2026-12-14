"""Validated Google AI Studio limits and Developer Program offers."""

from __future__ import annotations

from datetime import date
import re

TYPE = "gemini-api-free"
_DIMENSIONS = ("rpm", "tpm", "rpd")
_NAME = re.compile(
    r"(?:Gemini|Gemma|Lyria|Antigravity|Genie|Nano Banana|Deep Research|Computer Use)"
    r"(?: [a-zA-Z0-9 .()/+-]+)?"
)


def _count(value: object) -> bool:
    return type(value) is int and 0 <= value <= 10**12


def validate_quota(raw: object) -> dict:
    """Retain only free models with at least one positive or unlimited dimension."""
    if (not isinstance(raw, dict) or raw.keys() != {"tier", "window_days", "models"}
            or raw["tier"] != "free" or type(raw["window_days"]) is not int
            or raw["window_days"] != 1 or not isinstance(raw["models"], list)
            or len(raw["models"]) > 100):
        raise ValueError("Invalid free-tier observation")
    models = []
    seen = set()
    for model in raw["models"]:
        if not isinstance(model, dict) or model.keys() != {"name", *_DIMENSIONS}:
            raise ValueError("Invalid model observation")
        name = model["name"]
        if (not isinstance(name, str) or len(name) > 80 or not _NAME.fullmatch(name)
                or " ".join(name.split()) != name
                or re.search(r"[A-Za-z0-9_-]{24,}|\d{9,}|\bprojects?(?:id)?\b", name, re.I)
                or name.casefold() in seen):
            raise ValueError("Invalid or duplicate model")
        seen.add(name.casefold())
        available = False
        for key in _DIMENSIONS:
            pair = model[key]
            if pair is None:
                continue
            if (not isinstance(pair, list) or len(pair) != 2 or not _count(pair[0])
                    or (pair[1] is not None and not _count(pair[1]))):
                raise ValueError("Invalid peak or limit")
            if pair[1] is None or pair[1] > 0:
                available = True
        if available:
            models.append(model)
    if not models:
        raise ValueError("Missing free-tier limits")
    return {"tier": "free", "window_days": 1, "models": models}


ULTRA_TYPE = "gemini-ultra-credit"


def validate_grant(raw: object, *, observed_on: date) -> dict:
    """A Developer Program grant documents an offer, never a billing balance."""
    if (not isinstance(raw, dict)
            or raw.keys() != {"month", "monthly_usd", "expires_on", "billing_available", "applied"}
            or raw["month"] != observed_on.isoformat()[:7]
            or type(raw["monthly_usd"]) is not int or raw["monthly_usd"] not in {40, 100}
            or type(raw["billing_available"]) is not bool or type(raw["applied"]) is not bool
            or (raw["applied"] and not raw["billing_available"])
            or not isinstance(raw["expires_on"], str)):
        raise ValueError("Invalid monthly grant")
    expires = date.fromisoformat(raw["expires_on"])
    if (expires.isoformat() != raw["expires_on"] or expires < observed_on
            or (expires - observed_on).days > 370):
        raise ValueError("Invalid grant expiry")
    return raw
