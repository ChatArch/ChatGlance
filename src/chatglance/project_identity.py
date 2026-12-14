"""GitHub owner lists and repository identity shared by refresh and rendering."""
from __future__ import annotations

import re
from typing import Any, Mapping

_OWNER = r"[A-Za-z0-9][A-Za-z0-9-]{0,38}"
_GITHUB_URL = re.compile(rf"https://github\.com/({_OWNER})/([\w.-]+)/?", re.ASCII | re.I)


def project_owners(value: str) -> tuple[str, ...]:
    """Accept the legacy single login or an ordered, comma-separated list."""
    owners = {}
    for raw in value.split(","):
        login = raw.strip()
        if not re.fullmatch(_OWNER, login):
            raise ValueError("invalid configured project owner")
        owners.setdefault(login.lower(), login)
    return tuple(owners.values())


def repository_owner(row: Mapping[str, Any]) -> str:
    """A public projection retains its validated repository URL, never source metadata."""
    full = str(row.get("full_name") or "")
    if "/" in full:
        return full.split("/", 1)[0]
    url = _GITHUB_URL.fullmatch(str(row.get("html_url") or ""))
    if url and url[2].lower() == str(row.get("name")).lower():
        return url[1]
    return ""


def repository_key(row: Mapping[str, Any], default: str = "ChatArch") -> str:
    """Legacy unqualified rows belong only to their original owner."""
    owner = repository_owner(row) or default
    return f"{owner}/{str(row.get('name') or '').strip()}".lower()
