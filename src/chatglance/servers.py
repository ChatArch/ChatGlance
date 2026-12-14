"""Build and collect ChatArch server-status pages for Glance."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import html
import ipaddress
import json
from pathlib import Path
import re
import shlex
import socket
import subprocess
from urllib.parse import quote
from typing import Any, Iterable, cast

import yaml

SERVER_PAGE_NAME = "服务器"
LEGACY_SERVER_PAGE_NAMES = {"Servers", "Server Status", "服务器状态"}

REMOTE_PROBE_SCRIPT = r'''
printf '@@chatglance:meta@@\n'
printf 'hostname=%s\n' "$(hostname 2>/dev/null || true)"
printf 'user=%s\n' "$(id -un 2>/dev/null || true)"
printf 'kernel=%s\n' "$(uname -srmo 2>/dev/null || uname -a 2>/dev/null || true)"
printf 'ips=%s\n' "$(hostname -I 2>/dev/null || true)"
printf 'collected_at=%s\n' "$(TZ=Asia/Shanghai date +%Y-%m-%dT%H:%M:%S+08:00 2>/dev/null || date +%Y-%m-%dT%H:%M:%S 2>/dev/null || true)"
boot_epoch="$(awk '$1=="btime" {print $2}' /proc/stat 2>/dev/null || true)"
if [ -n "$boot_epoch" ]; then
  boot_iso="$(TZ=Asia/Shanghai date -d "@$boot_epoch" +%Y-%m-%dT%H:%M:%S+08:00 2>/dev/null || true)"
  [ -n "$boot_iso" ] && printf 'last_reboot=%s\n' "$boot_iso"
fi
if [ -r /proc/uptime ]; then
  read uptime_seconds rest_uptime < /proc/uptime
  printf 'uptime_seconds=%s\n' "${uptime_seconds%%.*}"
fi

printf '@@chatglance:cpu@@\n'
printf 'cores=%s\n' "$(nproc 2>/dev/null || getconf _NPROCESSORS_ONLN 2>/dev/null || true)"
printf 'loadavg=%s\n' "$(cat /proc/loadavg 2>/dev/null || uptime 2>/dev/null || true)"
if [ -r /proc/stat ]; then
  read _ u1 n1 s1 i1 w1 irq1 sirq1 steal1 rest1 < /proc/stat
  sleep 0.20
  read _ u2 n2 s2 i2 w2 irq2 sirq2 steal2 rest2 < /proc/stat
  printf 'stat1=%s %s %s %s %s %s %s %s\n' "$u1" "$n1" "$s1" "$i1" "$w1" "$irq1" "$sirq1" "$steal1"
  printf 'stat2=%s %s %s %s %s %s %s %s\n' "$u2" "$n2" "$s2" "$i2" "$w2" "$irq2" "$sirq2" "$steal2"
fi

printf '@@chatglance:meminfo@@\n'
cat /proc/meminfo 2>/dev/null || true

printf '@@chatglance:df@@\n'
df -PT -B1 -x tmpfs -x devtmpfs -x overlay -x squashfs -x efivarfs -x cgroup2 -x proc -x sysfs -x securityfs -x debugfs -x tracefs 2>/dev/null || df -P -k 2>/dev/null || true

printf '@@chatglance:lsblk@@\n'
lsblk -b -P -o NAME,TYPE,SIZE,MOUNTPOINT,FSTYPE,MODEL,TRAN,ROTA,RM 2>/dev/null || true

printf '@@chatglance:readonly_devices@@\n'
for sysdev in /sys/block/*; do
  [ -e "$sysdev" ] || continue
  dev="${sysdev##*/}"
  case "$dev" in loop*|ram*) continue ;; esac
  rotational=""
  [ -r "$sysdev/queue/rotational" ] && rotational="$(cat "$sysdev/queue/rotational" 2>/dev/null || true)"
  size="$(lsblk -dn -o SIZE "/dev/$dev" 2>/dev/null || true)"
  mountpoints="$(lsblk -nr -o MOUNTPOINT "/dev/$dev" 2>/dev/null | tr '\n' ',' || true)"
  lvm="$(lsblk -nr -o NAME,TYPE "/dev/$dev" 2>/dev/null | while read name type; do [ "$type" = lvm ] && printf '%s,' "$name"; done || true)"
  printf 'device=%s rotational=%s size=%s lvm=%s mountpoints=%s\n' "$dev" "$rotational" "$size" "$lvm" "$mountpoints"
done

printf '@@chatglance:getdevices_script@@\n'
getdevices_script="$(find "$HOME" /opt /usr/local/bin -maxdepth 5 -type f -name getdevices.sh 2>/dev/null | head -n 1 || true)"
if [ -n "$getdevices_script" ]; then
  if command -v smartctl >/dev/null 2>&1; then
    timeout 25 bash "$getdevices_script" 2>/dev/null || true
  else
    printf 'SKIPPED smartctl unavailable\n'
  fi
else
  printf 'SKIPPED getdevices.sh unavailable\n'
fi

printf '@@chatglance:gpu@@\n'
if command -v nvidia-smi >/dev/null 2>&1; then
  nvidia-smi --query-gpu=name,memory.total,memory.used,utilization.gpu,temperature.gpu --format=csv,noheader,nounits 2>/dev/null || true
fi
printf '@@chatglance:lspci@@\n'
if command -v lspci >/dev/null 2>&1; then
  lspci 2>/dev/null || true
fi
'''

EXCLUDED_ALIASES = {
    "local",
    "localhost",
}

PUBLIC_ALIAS_MARKERS = ("tencent", "aliyun", "ctyun", "azure", "newazure", "newaliyun")


BEIJING_TZ = timezone(timedelta(hours=8))


def beijing_now() -> str:
    return datetime.now(BEIJING_TZ).strftime("%Y-%m-%dT%H:%M:%S+08:00")


def load_server_status(path: str | Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("server status JSON must be an object")
    if not isinstance(data.get("servers"), list):
        raise ValueError("server status JSON must contain a servers list")
    return data


def load_server_inventory_config(path: str | Path) -> dict[str, Any]:
    """Load the optional Infra/server inventory configuration YAML."""

    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError("server inventory config must be a YAML object")
    return cast(dict[str, Any], raw)


def _inventory_section(config: dict[str, Any]) -> dict[str, Any]:
    value = config.get("inventory", config.get("server_inventory", config))
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("inventory section must be an object")
    return cast(dict[str, Any], value)


def _as_alias_list(value: Any, *, field: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"{field} must be a list")
    aliases: list[str] = []
    for item in value:
        if isinstance(item, str):
            alias = item.strip()
        elif isinstance(item, dict):
            alias = str(item.get("alias", "")).strip()
        else:
            raise ValueError(f"{field} entries must be strings or objects with alias")
        if alias:
            aliases.append(alias)
    return aliases


def aliases_from_inventory_config(config: dict[str, Any], *, ssh_aliases: Iterable[str] | None = None) -> list[str]:
    """Return configured SSH aliases after exclusions, preserving order."""

    inventory = _inventory_section(config)
    aliases: list[str] = []
    if inventory.get("default_candidates"):
        aliases.extend(default_candidate_aliases(ssh_aliases))
    aliases.extend(_as_alias_list(inventory.get("aliases"), field="inventory.aliases"))
    aliases.extend(_as_alias_list(inventory.get("hosts"), field="inventory.hosts"))
    exclude = set(EXCLUDED_ALIASES)
    exclude.update(_as_alias_list(inventory.get("exclude"), field="inventory.exclude"))
    exclude.update(_as_alias_list(inventory.get("excludes"), field="inventory.excludes"))
    selected: list[str] = []
    for alias in aliases:
        if alias in exclude:
            continue
        if alias not in selected:
            selected.append(alias)
    return selected


def host_overrides_from_inventory_config(config: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Return per-host display overrides from the inventory config."""

    inventory = _inventory_section(config)
    hosts = inventory.get("hosts", [])
    if hosts is None:
        return {}
    if not isinstance(hosts, list):
        raise ValueError("inventory.hosts must be a list")
    overrides: dict[str, dict[str, str]] = {}
    for item in hosts:
        if not isinstance(item, dict):
            continue
        alias = str(item.get("alias", "")).strip()
        if not alias:
            continue
        values: dict[str, str] = {}
        for source, target in (
            ("display_name", "display_name"),
            ("label", "display_name"),
            ("name", "display_name"),
            ("group", "group"),
            ("connection_kind", "connection_kind"),
        ):
            value = str(item.get(source, "")).strip()
            if value and target not in values:
                values[target] = value
        if values:
            overrides[alias] = values
    return overrides


def host_connection_overrides_from_inventory_config(config: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Return per-host SSH endpoint overrides from the inventory config.

    These overrides are intentionally separate from display metadata. They let a
    runtime inventory correct stale SSH-config HostName/DNS data while still
    using the named alias, so alias-scoped User/Port/IdentityFile settings keep
    working unless explicitly overridden.
    """

    inventory = _inventory_section(config)
    hosts = inventory.get("hosts", [])
    if hosts is None:
        return {}
    if not isinstance(hosts, list):
        raise ValueError("inventory.hosts must be a list")
    overrides: dict[str, dict[str, str]] = {}
    for item in hosts:
        if not isinstance(item, dict):
            continue
        alias = str(item.get("alias", "")).strip()
        if not alias:
            continue
        values: dict[str, str] = {}
        for source, target in (
            ("hostname", "hostname"),
            ("host", "hostname"),
            ("port", "port"),
            ("user", "user"),
            ("strict_host_key_checking", "strict_host_key_checking"),
            ("identities_only", "identities_only"),
        ):
            raw = item.get(source)
            value = str(raw).strip() if raw is not None else ""
            if value and target not in values:
                values[target] = value
        if values:
            overrides[alias] = values
    return overrides


def apply_server_inventory_config(data: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Apply configured display metadata to collected server-status data."""

    overrides = host_overrides_from_inventory_config(config)
    if not overrides:
        return data
    updated = deepcopy(data)
    for item in updated.get("servers", []):
        if not isinstance(item, dict):
            continue
        alias = str(item.get("alias", ""))
        for key, value in overrides.get(alias, {}).items():
            item[key] = value
    return updated


def collection_options_from_inventory_config(config: dict[str, Any]) -> dict[str, int]:
    """Return default collection options encoded in the Infra config."""

    inventory = _inventory_section(config)
    collection = config.get("collection", {})
    if collection is None:
        collection = {}
    if not isinstance(collection, dict):
        raise ValueError("collection section must be an object")
    timeout = collection.get("timeout", inventory.get("timeout", 18))
    workers = collection.get("workers", inventory.get("workers", 8))
    return {"timeout": int(timeout), "workers": int(workers)}


def publish_server_page(config: dict[str, Any]) -> bool:
    """Main-runtime presentation policy. Collection is always independent."""
    page = config.get("page")
    if page is None:
        return True
    if not isinstance(page, dict) or type(page.get("publish", True)) is not bool:
        raise ValueError("page.publish must be a boolean")
    return page.get("publish", True)


def page_options_from_inventory_config(config: dict[str, Any]) -> dict[str, str]:
    """Return server page display options from the Infra config."""

    page = config.get("page", {})
    if page is None:
        page = {}
    if not isinstance(page, dict):
        raise ValueError("page section must be an object")
    return {
        "page_name": str(page.get("name") or SERVER_PAGE_NAME),
        "page_slug": str(page.get("slug") or "servers"),
        "widget_title": str(page.get("widget_title") or page.get("title") or "服务器状态"),
    }


def dump_json(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=False) + "\n"


def server_status_regressions(previous: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """Return aliases that regressed from online to non-online status."""

    previous_online = {
        str(item.get("alias", ""))
        for item in previous.get("servers", [])
        if isinstance(item, dict) and item.get("status") == "online" and str(item.get("alias", ""))
    }
    current_status = {
        str(item.get("alias", "")): str(item.get("status", ""))
        for item in current.get("servers", [])
        if isinstance(item, dict) and str(item.get("alias", ""))
    }
    return sorted(alias for alias in previous_online if alias in current_status and current_status.get(alias) != "online")


def text_value(value: Any, fallback: str = "—") -> str:
    text = str(value or "").strip()
    return text or fallback


def html_text(value: Any, fallback: str = "—") -> str:
    return html.escape(text_value(value, fallback), quote=True)


def format_bytes(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if number < 0:
        return "—"
    units = ["B", "KiB", "MiB", "GiB", "TiB", "PiB"]
    unit = "B"
    for unit in units:
        if number < 1024 or unit == units[-1]:
            break
        number /= 1024
    if unit == "B":
        return f"{int(number)} {unit}"
    return f"{number:.1f} {unit}"


def format_percent(value: Any) -> str:
    try:
        return f"{float(value):.1f}%"
    except (TypeError, ValueError):
        return "—"


def parse_sections(output: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for raw_line in output.splitlines():
        line = raw_line.rstrip("\n")
        if line.startswith("@@chatglance:") and line.endswith("@@"):
            current = line.removeprefix("@@chatglance:").removesuffix("@@")
            sections.setdefault(current, [])
        elif current is not None:
            sections[current].append(line)
    return sections


def parse_key_values(lines: Iterable[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in lines:
        if "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def parse_meminfo(lines: Iterable[str]) -> dict[str, int]:
    values: dict[str, int] = {}
    for line in lines:
        if ":" not in line:
            continue
        key, rest = line.split(":", 1)
        match = re.search(r"\d+", rest)
        if match:
            values[key] = int(match.group(0)) * 1024
    return values


def parse_df(lines: Iterable[str]) -> list[dict[str, Any]]:
    disks: list[dict[str, Any]] = []
    skip_prefixes = ("/run", "/var/lib/docker", "/var/lib/containerd", "/snap")
    for line in lines:
        if not line.strip() or line.startswith("Filesystem"):
            continue
        parts = line.split(None, 6)
        if len(parts) < 7:
            continue
        filesystem, fs_type, size, used, available, used_percent, mountpoint = parts
        if mountpoint.startswith(skip_prefixes):
            continue
        try:
            size_bytes = int(size)
            used_bytes = int(used)
            available_bytes = int(available)
        except ValueError:
            continue
        try:
            percent: float | None = float(used_percent.rstrip("%"))
        except ValueError:
            percent = None
        disks.append(
            {
                "filesystem": filesystem,
                "type": fs_type,
                "mountpoint": mountpoint,
                "size_bytes": size_bytes,
                "used_bytes": used_bytes,
                "available_bytes": available_bytes,
                "used_percent": percent,
            }
        )
    return sorted(disks, key=lambda item: (item.get("mountpoint") != "/", str(item.get("mountpoint", ""))))


def parse_lsblk(lines: Iterable[str]) -> list[dict[str, Any]]:
    devices: list[dict[str, Any]] = []
    skipped_types = {"loop", "rom", "zram", "ram"}
    skipped_name_prefixes = ("loop", "ram", "zram", "fd", "sr")
    skipped_fstypes = {"squashfs", "tracefs", "debugfs", "cgroup", "cgroup2", "proc", "sysfs", "devtmpfs", "tmpfs"}
    skipped_mount_prefixes = ("/snap", "/var/lib/snapd", "/run", "/dev", "/proc", "/sys")
    for line in lines:
        if not line.strip():
            continue
        try:
            fields = dict(part.split("=", 1) for part in shlex.split(line) if "=" in part)
        except ValueError:
            continue
        name = fields.get("NAME", "").strip()
        device_type = fields.get("TYPE", "").strip()
        fstype = fields.get("FSTYPE", "").strip()
        mountpoint = fields.get("MOUNTPOINT", "").strip()
        if device_type in skipped_types or name.startswith(skipped_name_prefixes):
            continue
        if fstype in skipped_fstypes:
            continue
        if any(mountpoint.startswith(prefix) for prefix in skipped_mount_prefixes):
            continue
        item: dict[str, Any] = {}
        for key, mapped in {
            "NAME": "name",
            "TYPE": "type",
            "MOUNTPOINT": "mountpoint",
            "FSTYPE": "fstype",
            "MODEL": "model",
            "TRAN": "tran",
            "ROTA": "rotational",
            "RM": "removable",
        }.items():
            value = fields.get(key, "").strip()
            if value:
                item[mapped] = value
        size = fields.get("SIZE", "")
        if size.isdigit():
            item["size_bytes"] = int(size)
        if item:
            devices.append(item)
    return devices


def parse_getdevices_script(lines: Iterable[str]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("| /dev/"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) < 6:
            continue
        rows.append(
            {
                "device": cells[0],
                "drive_type": cells[1],
                "size": cells[2],
                "power_on": cells[3],
                "logical_volume": cells[4] or "None",
                "mountpoints": cells[5] or "None",
            }
        )
    return rows


def parse_shell_key_values(line: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for token in shlex.split(line):
        if "=" not in token:
            continue
        key, value = token.split("=", 1)
        values[key] = value
    return values


def parse_readonly_devices(lines: Iterable[str]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for line in lines:
        if not line.strip():
            continue
        values = parse_shell_key_values(line)
        name = values.get("device", "")
        if not name:
            continue
        rotational = values.get("rotational", "")
        drive_type = "机械" if rotational == "1" else "固态" if rotational == "0" else "未知"
        rows.append(
            {
                "device": f"/dev/{name}",
                "drive_type": drive_type,
                "size": values.get("size", ""),
                "power_on": "—",
                "logical_volume": values.get("lvm", "").strip(",") or "None",
                "mountpoints": values.get("mountpoints", "").strip(",") or "None",
            }
        )
    return rows


def _first_float(value: str) -> float | None:
    match = re.search(r"[-+]?\d+(?:\.\d+)?", value)
    return float(match.group(0)) if match else None


def parse_gpus(gpu_lines: Iterable[str], lspci_lines: Iterable[str]) -> list[dict[str, Any]]:
    gpus: list[dict[str, Any]] = []
    for line in gpu_lines:
        if not line.strip():
            continue
        parts = [part.strip() for part in line.split(",")]
        if len(parts) >= 5:
            gpus.append(
                {
                    "name": parts[0],
                    "memory_total_mib": _first_float(parts[1]),
                    "memory_used_mib": _first_float(parts[2]),
                    "utilization_percent": _first_float(parts[3]),
                    "temperature_c": _first_float(parts[4]),
                }
            )
    if gpus:
        return gpus
    ignored_display_adapters = ("aspeed", "cirrus", "microsoft", "qxl", "virtio", "vmware", "bochs", "matrox")
    real_gpu_markers = ("nvidia", "radeon", "amd/ati", "advanced micro devices")
    for line in lspci_lines:
        lowered = line.lower()
        if any(marker in lowered for marker in ignored_display_adapters):
            continue
        if not any(kind in lowered for kind in ("vga compatible controller", "3d controller", "display controller")):
            continue
        if any(marker in lowered for marker in real_gpu_markers):
            gpus.append({"name": line.strip()})
    return gpus


def split_ips(value: str) -> list[str]:
    return [part for part in re.split(r"[\s,]+", value.strip()) if part]


def is_private_ip(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    return ip.is_private or ip.is_link_local or ip.is_loopback


def primary_ip(ips: Iterable[str], *, prefer_private: bool) -> str:
    values = list(ips)
    if prefer_private:
        for ip in values:
            if is_private_ip(ip):
                return ip
    for ip in values:
        try:
            parsed = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if parsed.is_global:
            return ip
    return values[0] if values else ""


def connection_ip(target: dict[str, str]) -> str:
    host = target.get("hostname", "").strip()
    if not host:
        return ""
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    try:
        rows = socket.getaddrinfo(host, None, family=socket.AF_INET, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return ""
    seen: list[str] = []
    for row in rows:
        ip = cast(str, row[4][0])
        if ip not in seen:
            seen.append(ip)
    for prefix in ("172.", "10.", "192.168."):
        for ip in seen:
            if ip.startswith(prefix):
                return ip
    return seen[0] if seen else ""


def ssh_target(alias: str, override: dict[str, str] | None = None) -> dict[str, str]:
    completed = subprocess.run(
        ["ssh", "-G", alias],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        check=True,
        timeout=8,
    )
    target: dict[str, str] = {"alias": alias}
    for line in completed.stdout.splitlines():
        if line.startswith(("hostname ", "user ", "port ")):
            key, value = line.split(None, 1)
            if key in {"hostname", "user", "port"}:
                target[key] = value.strip()
    if override:
        ssh_options: dict[str, str] = {}
        for key in ("hostname", "port", "user", "strict_host_key_checking", "identities_only"):
            value = str(override.get(key, "")).strip()
            if not value:
                continue
            if key in {"hostname", "port", "user"}:
                target[key] = value
            ssh_options[key] = value
        if ssh_options:
            target["_ssh_options"] = json.dumps(ssh_options, ensure_ascii=False)
    return target


def _ssh_option_args(target: dict[str, str]) -> list[str]:
    raw = target.get("_ssh_options", "")
    options: dict[str, Any] = {}
    if raw:
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = {}
        if isinstance(parsed, dict):
            options = cast(dict[str, Any], parsed)
    args: list[str] = []
    if "identities_only" not in {str(key) for key in options.keys()}:
        args.extend(["-o", "IdentitiesOnly=yes"])
    mapping = {
        "hostname": "HostName",
        "port": "Port",
        "user": "User",
        "strict_host_key_checking": "StrictHostKeyChecking",
        "identities_only": "IdentitiesOnly",
    }
    for key, option_name in mapping.items():
        value = str(options.get(key, "")).strip()
        if value:
            args.extend(["-o", f"{option_name}={value}"])
    return args


def resolve_global_ip(hostname: str) -> str:
    try:
        rows = socket.getaddrinfo(hostname, None, family=socket.AF_INET, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return ""
    seen: list[str] = []
    for row in rows:
        ip = cast(str, row[4][0])
        if ip not in seen:
            seen.append(ip)
    for ip in seen:
        try:
            if ipaddress.ip_address(ip).is_global:
                return ip
        except ValueError:
            continue
    return seen[0] if seen else ""


def alias_group(alias: str) -> str:
    if any(marker in alias for marker in PUBLIC_ALIAS_MARKERS):
        return "public"
    return "other"


def connection_kind(alias: str, target: dict[str, str]) -> str:
    host = target.get("hostname", "")
    if is_private_ip(host):
        return "内网连接"
    return "公网连接"


def ssh_config_aliases(path: str | Path | None = None) -> list[str]:
    config_path = Path(path).expanduser() if path else Path.home() / ".ssh/config"
    if not config_path.exists():
        return []
    aliases: list[str] = []
    for line in config_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or not stripped.lower().startswith("host "):
            continue
        for alias in stripped.split()[1:]:
            if not any(char in alias for char in "*?"):
                aliases.append(alias)
    return aliases


def default_candidate_aliases(aliases: Iterable[str] | None = None) -> list[str]:
    values = list(aliases or ssh_config_aliases())
    selected: list[str] = []
    for alias in values:
        if alias in EXCLUDED_ALIASES or any(char in alias for char in "*?"):
            continue
        if alias.endswith(tuple("." + marker for marker in PUBLIC_ALIAS_MARKERS)):
            selected.append(alias)
    return selected


def _alias_preference(alias: str, target: dict[str, str]) -> tuple[int, str]:
    if alias.startswith("root."):
        score = 4
    else:
        score = 2
    if target.get("user") == "root":
        score += 2
    return (score, alias)


def dedupe_aliases_by_target(aliases: Iterable[str], *, host_overrides: dict[str, dict[str, str]] | None = None) -> list[str]:
    by_target: dict[tuple[str, str], tuple[str, dict[str, str]]] = {}
    for alias in aliases:
        try:
            target = ssh_target(alias, (host_overrides or {}).get(alias))
        except Exception:
            target = {"alias": alias, "hostname": alias, "port": "22", "user": ""}
        key = (target.get("hostname", alias), target.get("port", "22"))
        current = by_target.get(key)
        if current is None or _alias_preference(alias, target) < _alias_preference(current[0], current[1]):
            by_target[key] = (alias, target)
    return [alias for alias, _target in sorted(by_target.values(), key=lambda row: _alias_preference(row[0], row[1]))]


def _cpu_from_sections(sections: dict[str, list[str]]) -> dict[str, Any]:
    values = parse_key_values(sections.get("cpu", []))
    cpu: dict[str, Any] = {}
    if values.get("cores", "").isdigit():
        cpu["cores"] = int(values["cores"])
    load = values.get("loadavg", "").split()
    for name, index in (("load1", 0), ("load5", 1), ("load15", 2)):
        if len(load) > index:
            cpu[name] = _first_float(load[index])
    stat1 = [float(x) for x in values.get("stat1", "").split() if re.fullmatch(r"\d+(?:\.\d+)?", x)]
    stat2 = [float(x) for x in values.get("stat2", "").split() if re.fullmatch(r"\d+(?:\.\d+)?", x)]
    if len(stat1) >= 8 and len(stat2) >= 8:
        total1 = sum(stat1)
        total2 = sum(stat2)
        idle_delta = (stat2[3] + stat2[4]) - (stat1[3] + stat1[4])
        total_delta = total2 - total1
        if total_delta > 0:
            cpu["usage_percent"] = (total_delta - idle_delta) * 100 / total_delta
    return cpu


def _memory_from_sections(sections: dict[str, list[str]]) -> dict[str, Any]:
    mem = parse_meminfo(sections.get("meminfo", []))
    total = mem.get("MemTotal", 0)
    available = mem.get("MemAvailable") or (mem.get("MemFree", 0) + mem.get("Buffers", 0) + mem.get("Cached", 0))
    swap_total = mem.get("SwapTotal", 0)
    swap_free = mem.get("SwapFree", 0)
    return {
        "total_bytes": total,
        "available_bytes": available,
        "used_percent": ((total - available) / total * 100) if total else None,
        "swap_total_bytes": swap_total,
        "swap_used_bytes": max(swap_total - swap_free, 0),
    }


def parse_probe_output(alias: str, output: str, target: dict[str, str]) -> dict[str, Any]:
    sections = parse_sections(output)
    meta = parse_key_values(sections.get("meta", []))
    group = alias_group(alias)
    kind = connection_kind(alias, target)
    ips = split_ips(meta.get("ips", ""))
    display_ip = connection_ip(target)
    if not display_ip:
        display_ip = primary_ip(ips, prefer_private=(kind == "内网连接"))
    prefer_private = kind == "内网连接"
    if not display_ip and kind == "公网连接":
        display_ip = resolve_global_ip(target.get("hostname", alias))
    getdevices_script = parse_getdevices_script(sections.get("getdevices_script", []))
    getdevices = getdevices_script or parse_readonly_devices(sections.get("readonly_devices", []))
    return {
        "alias": alias,
        "display_name": meta.get("hostname") or alias,
        "group": group,
        "connection_kind": kind,
        "ip": display_ip,
        "status": "online",
        "hostname": meta.get("hostname", ""),
        "user": meta.get("user", ""),
        "kernel": meta.get("kernel", ""),
        "collected_at": meta.get("collected_at") or beijing_now(),
        "last_reboot": meta.get("last_reboot", ""),
        "uptime_seconds": meta.get("uptime_seconds", ""),
        "cpu": _cpu_from_sections(sections),
        "memory": _memory_from_sections(sections),
        "disks": parse_df(sections.get("df", [])),
        "devices": parse_lsblk(sections.get("lsblk", [])),
        "getdevices": getdevices,
        "gpus": parse_gpus(sections.get("gpu", []), sections.get("lspci", [])),
    }


def probe_alias(alias: str, *, timeout: int = 18, target_override: dict[str, str] | None = None) -> dict[str, Any]:
    try:
        target = ssh_target(alias, target_override)
    except Exception:
        target = {"alias": alias, "hostname": alias, "port": "22", "user": ""}
    kind = connection_kind(alias, target)
    fallback_ip = connection_ip(target) or (resolve_global_ip(target.get("hostname", alias)) if kind == "公网连接" else target.get("hostname", ""))
    try:
        completed = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", *_ssh_option_args(target), alias, "bash -s"],
            input=REMOTE_PROBE_SCRIPT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {
            "alias": alias,
            "display_name": alias,
            "group": alias_group(alias),
            "connection_kind": kind,
            "ip": fallback_ip,
            "status": "unreachable",
            "error": "timeout",
            "collected_at": beijing_now(),
        }
    if completed.returncode != 0:
        message = " | ".join((completed.stderr or completed.stdout).strip().splitlines()[:2])
        return {
            "alias": alias,
            "display_name": alias,
            "group": alias_group(alias),
            "connection_kind": kind,
            "ip": fallback_ip,
            "status": "unreachable",
            "error": message or f"ssh exit {completed.returncode}",
            "collected_at": beijing_now(),
        }
    return parse_probe_output(alias, completed.stdout, target)


def collect_server_status(aliases: Iterable[str], *, timeout: int = 18, workers: int = 8, host_overrides: dict[str, dict[str, str]] | None = None) -> dict[str, Any]:
    selected = dedupe_aliases_by_target(aliases, host_overrides=host_overrides)
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        future_map = {pool.submit(probe_alias, alias, timeout=timeout, target_override=(host_overrides or {}).get(alias)): alias for alias in selected}
        for future in as_completed(future_map):
            results.append(future.result())
    order = {"cube": 0, "public": 1, "other": 2}
    results.sort(key=lambda item: (order.get(text_value(item.get("group"), "other"), 9), text_value(item.get("display_name") or item.get("alias"), "")))
    online = sum(1 for item in results if item.get("status") == "online")
    return {"generated_at": beijing_now(), "count": len(results), "online": online, "servers": results}


def _status_label(status: str) -> str:
    return {"online": "在线", "unreachable": "不可达", "error": "错误"}.get(status, status or "未知")


def _gpu_table(gpus: list[dict[str, Any]]) -> str:
    rows = []
    for gpu in gpus:
        total = gpu.get("memory_total_mib")
        used = gpu.get("memory_used_mib")
        memory = f"{used or 0:.0f}/{total:.0f} MiB" if total is not None else "—"
        rows.append(
            "<tr>"
            f"<td>{html_text(gpu.get('name'), 'GPU')}</td>"
            f"<td>{html_text(memory)}</td>"
            f"<td>{html_text(format_percent(gpu.get('utilization_percent')))}</td>"
            f"<td>{html_text(gpu.get('temperature_c'))}</td>"
            "</tr>"
        )
    body = "".join(rows) or '<tr><td colspan="4">GPU: NULL</td></tr>'
    return "<table><thead><tr><th>GPU</th><th>显存</th><th>利用率</th><th>温度 °C</th></tr></thead><tbody>" + body + "</tbody></table>"


def _disk_table(disks: list[dict[str, Any]]) -> str:
    rows = []
    for disk in disks:
        rows.append(
            "<tr>"
            f"<td>{html_text(disk.get('mountpoint'))}</td>"
            f"<td>{html_text(disk.get('filesystem'))}</td>"
            f"<td>{html_text(disk.get('type'))}</td>"
            f"<td>{html_text(format_bytes(disk.get('size_bytes')))}</td>"
            f"<td>{html_text(format_bytes(disk.get('used_bytes')))}</td>"
            f"<td>{html_text(format_bytes(disk.get('available_bytes')))}</td>"
            f"<td>{html_text(format_percent(disk.get('used_percent')))}</td>"
            "</tr>"
        )
    body = "".join(rows) or '<tr><td colspan="7">暂无挂载目录数据</td></tr>'
    return "<table><thead><tr><th>挂载点</th><th>设备</th><th>类型</th><th>总量</th><th>已用</th><th>可用</th><th>占用</th></tr></thead><tbody>" + body + "</tbody></table>"


def _device_table(devices: list[dict[str, Any]]) -> str:
    rows = []
    for device in devices:
        rows.append(
            "<tr>"
            f"<td>{html_text(device.get('name'))}</td>"
            f"<td>{html_text(device.get('type'))}</td>"
            f"<td>{html_text(format_bytes(device.get('size_bytes')))}</td>"
            f"<td>{html_text(device.get('mountpoint'))}</td>"
            f"<td>{html_text(device.get('fstype'))}</td>"
            f"<td>{html_text(device.get('model'))}</td>"
            f"<td>{html_text(device.get('tran'))}</td>"
            "</tr>"
        )
    body = "".join(rows) or '<tr><td colspan="7">暂无 devices 数据</td></tr>'
    return "<table><thead><tr><th>名称</th><th>类型</th><th>大小</th><th>挂载点</th><th>文件系统</th><th>型号</th><th>总线</th></tr></thead><tbody>" + body + "</tbody></table>"


def _getdevices_table(rows_data: list[dict[str, str]]) -> str:
    rows = []
    for item in rows_data:
        rows.append(
            "<tr>"
            f"<td>{html_text(item.get('device'))}</td>"
            f"<td>{html_text(item.get('drive_type'))}</td>"
            f"<td>{html_text(item.get('size'))}</td>"
            f"<td>{html_text(item.get('power_on'))}</td>"
            f"<td>{html_text(item.get('logical_volume'))}</td>"
            f"<td>{html_text(item.get('mountpoints'))}</td>"
            "</tr>"
        )
    body = "".join(rows) or '<tr><td colspan="6">暂无 getdevices 摘要</td></tr>'
    return "<table><thead><tr><th>硬盘设备</th><th>类型</th><th>容量</th><th>使用时间</th><th>逻辑卷</th><th>挂载目录</th></tr></thead><tbody>" + body + "</tbody></table>"


def _history_time(label: str, value: Any) -> str:
    raw = str(value or "").strip()
    escaped = html.escape(raw or "—", quote=True)
    try:
        parsed = datetime.fromisoformat(raw[:-1] + "+00:00" if raw.endswith("Z") else raw)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError
        offset = parsed.strftime("%z")
        zone = f"UTC{offset[:3]}:{offset[3:]}"
        readable = html.escape(f"{parsed.strftime('%Y-%m-%d %H:%M:%S')} {zone}", quote=True)
        timestamp = f'<time datetime="{escaped}" title="{escaped}">{readable}</time>'
    except ValueError:
        timestamp = f'<span title="{escaped}">{escaped}</span>'
    return f'<span class="server-history-time"><span>{html.escape(label)}：</span>{timestamp}</span>'


def _server_card(server: dict[str, Any], index: int = 0, *, allow_controls: bool = True) -> str:
    cpu = cast(dict[str, Any], server.get("cpu")) if isinstance(server.get("cpu"), dict) else {}
    memory = cast(dict[str, Any], server.get("memory")) if isinstance(server.get("memory"), dict) else {}
    disks = cast(list[dict[str, Any]], server.get("disks")) if isinstance(server.get("disks"), list) else []
    devices = cast(list[dict[str, Any]], server.get("devices")) if isinstance(server.get("devices"), list) else []
    getdevices = cast(list[dict[str, str]], server.get("getdevices")) if isinstance(server.get("getdevices"), list) else []
    gpus = cast(list[dict[str, Any]], server.get("gpus")) if isinstance(server.get("gpus"), list) else []
    primary_disk = next((disk for disk in disks if disk.get("mountpoint") == "/"), disks[0] if disks else {})
    error_html = f'<div class="server-error">{html_text(server.get("error"))}</div>' if server.get("error") else ""
    note_html = f'<div class="server-note">备注：{html_text(server.get("note"))}</div>' if server.get("note") else ""
    data_state = text_value(server.get("data_state"), "fresh" if server.get("status") == "online" else "unavailable")
    attempt = server.get("last_attempt_at") or server.get("collected_at")
    observed = server.get("last_observed_at") or server.get("last_success_at") or (server.get("collected_at") if server.get("status") == "online" else None)
    if data_state == "last-good":
        freshness = (f'<div class="server-freshness stale"><span class="server-history-badge">历史数据</span>'
                     f'{_history_time("最后成功", observed)}{_history_time("本次尝试", attempt)}</div>')
    elif data_state == "unavailable":
        freshness = (f'<div class="server-freshness unavailable"><span class="server-history-badge">无历史数据</span>'
                     f'{_history_time("本次尝试", attempt)}</div>')
    else:
        freshness = (f'<div class="server-freshness fresh">{_history_time("本次观测", observed)}'
                     f'{_history_time("本次尝试", attempt)}</div>')
    alias = str(server.get("alias") or "")
    popover_id = f"server-note-{index}"
    title = html_text(server.get('display_name') or alias)
    note_control = (f'<button type="button" class="server-title" popovertarget="{popover_id}" aria-label="编辑 {title} 的备注">{title}</button>'
                    if alias and allow_controls else f'<div class="server-title">{title}</div>')
    note_popover = (f'<div id="{popover_id}" class="server-note-popover" popover>'
                    f'<div class="server-note-popover-head"><strong>{title} · 备注</strong>'
                    f'<button type="button" popovertarget="{popover_id}" popovertargetaction="hide">关闭</button></div>'
                    f'<iframe title="编辑 {title} 的备注" loading="lazy" src="/_chatglance/reset-policy/pages/?page=servers&amp;view=note&amp;alias={html.escape(quote(alias, safe=""), quote=True)}"></iframe></div>'
                    if alias and allow_controls else "")
    return f"""
<div class="server-card status-{html_text(server.get('status'), 'unknown')}">
  <div class="server-card-head">
    <div>
      {note_control}
      <div class="server-subtitle">{html_text(server.get('alias'))} · {html_text(server.get('connection_kind'))}</div>
    </div>
    <span class="server-pill">{html_text(_status_label(text_value(server.get('status'), 'unknown')))}</span>
  </div>
  {error_html}
  {freshness}
  {note_html}
  <div class="metric-grid">
    <div><span>IP</span><strong>{html_text(server.get('ip'))}</strong></div>
    <div><span>CPU</span><strong>{html_text(format_percent(cpu.get('usage_percent')))} · {html_text(cpu.get('cores'))} cores · load {html_text(cpu.get('load1'))}</strong></div>
    <div><span>内存</span><strong>{html_text(format_percent(memory.get('used_percent')))} · {html_text(format_bytes(memory.get('available_bytes')))} 可用 / {html_text(format_bytes(memory.get('total_bytes')))}</strong></div>
    <div><span>硬盘</span><strong>{html_text(primary_disk.get('mountpoint'))} {html_text(format_percent(primary_disk.get('used_percent')))} · {html_text(format_bytes(primary_disk.get('available_bytes')))} 可用</strong></div>
  </div>
  <details>
    <summary>展开详情</summary>
    <div class="detail-section"><h4>GPU 详情</h4>{_gpu_table(gpus)}</div>
    <div class="detail-section"><h4>挂载目录容量</h4>{_disk_table(disks)}</div>
    <div class="detail-section"><h4>getdevices 摘要</h4>{_getdevices_table(getdevices)}</div>
    <div class="detail-section"><h4>lsblk devices</h4>{_device_table(devices)}</div>
    <div class="detail-section"><h4>系统</h4><p>hostname={html_text(server.get('hostname'))} · user={html_text(server.get('user'))} · kernel={html_text(server.get('kernel'))}<br>Last Reboot={html_text(server.get('last_reboot'))} · uptime_seconds={html_text(server.get('uptime_seconds'))}</p></div>
  </details>
  {note_popover}
</div>
"""


def render_servers_html(data: dict[str, Any], *, allow_controls: bool = True) -> str:
    servers = [item for item in data.get("servers", []) if isinstance(item, dict)]
    generated_at = html_text(data.get("generated_at"))
    online = sum(1 for item in servers if item.get("status") == "online")
    cards = "\n".join(_server_card(item, index, allow_controls=allow_controls) for index, item in enumerate(servers))
    return f"""
<style>
.server-summary {{ margin-bottom: 0.8rem; color: var(--color-text-subdue); display: flex; align-items: center; flex-wrap: wrap; gap: 0.5rem; }}
.server-summary > span:first-child {{ flex: 1 1 18rem; min-width: 0; }}
.server-refresh-control {{ display: inline-flex; align-items: center; gap: 0.45rem; flex: 0 0 auto; min-height: 28px; }}
.server-refresh-control iframe {{ width: 88px; height: 28px; flex: 0 0 88px; border: 0; background: transparent; }}
.server-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 0.75rem; }}
.server-card {{ border: 1px solid var(--color-separator); border-radius: 14px; padding: 0.8rem; background: var(--color-widget-background); }}
.server-card-head {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 0.75rem; margin-bottom: 0.65rem; }}
.server-title {{ font-weight: 700; font-size: 1.08rem; }}
button.server-title {{ appearance: none; border: 0; padding: 0; background: none; color: inherit; font-family: inherit; font-weight: 700; font-size: 1.08rem; cursor: pointer; text-align: left; }}
button.server-title:hover, button.server-title:focus-visible {{ color: var(--color-primary); text-decoration: underline; }}
.server-note-popover {{ width: min(32rem, calc(100vw - 1rem)); max-height: min(80vh, 26rem); overflow: auto; margin: auto; padding: 1rem; border: 1px solid var(--color-separator); border-radius: 1rem; background: var(--color-widget-background); color: var(--color-text); box-shadow: 0 24px 80px rgba(0,0,0,.45); }}
.server-note-popover::backdrop {{ background: rgba(0,0,0,.58); }}
.server-note-popover-head {{ display: flex; align-items: center; justify-content: space-between; gap: 1rem; margin-bottom: 0.5rem; }}
.server-note-popover-head button {{ border: 1px solid var(--color-separator); border-radius: 0.4rem; background: transparent; color: inherit; padding: 0.35rem 0.65rem; cursor: pointer; }}
.server-note-popover iframe {{ display: block; width: 100%; height: 180px; border: 0; }}
.server-subtitle {{ color: var(--color-text-subdue); font-size: 0.78rem; margin-top: 0.15rem; }}
.server-pill {{ border: 1px solid var(--color-separator); border-radius: 999px; padding: 0.12rem 0.5rem; font-size: 0.78rem; white-space: nowrap; }}
.status-online .server-pill {{ color: var(--color-positive); }}
.status-unreachable .server-pill, .status-error .server-pill {{ color: var(--color-negative); }}
.server-error {{ color: var(--color-negative); margin-bottom: 0.55rem; }}
.server-freshness {{ color: var(--color-text-subdue); font-size: max(12px, 0.9rem); margin-bottom: 0.55rem; display: flex; flex-wrap: wrap; align-items: center; gap: 0.25rem 0.65rem; }}
.server-history-badge {{ font-weight: 700; white-space: nowrap; }}
.server-history-time {{ display: inline-flex; flex-wrap: wrap; gap: 0.2rem; }}
.server-freshness.stale .server-history-badge {{ color: var(--color-warning, #d5a647); }}
.server-freshness.unavailable .server-history-badge {{ color: var(--color-negative); }}
.server-note {{ white-space: pre-wrap; overflow-wrap: anywhere; margin-bottom: 0.55rem; }}
.metric-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 0.55rem; }}
.metric-grid div {{ border: 1px solid var(--color-separator); border-radius: 10px; padding: 0.5rem; min-width: 0; }}
.metric-grid span {{ display: block; color: var(--color-text-subdue); font-size: 0.75rem; margin-bottom: 0.25rem; }}
.metric-grid strong {{ font-size: 0.88rem; overflow-wrap: anywhere; }}
.server-card details {{ margin-top: 0.7rem; }}
.server-card summary {{ cursor: pointer; color: var(--color-primary); }}
.detail-section {{ margin-top: 0.65rem; overflow-x: auto; }}
.detail-section h4 {{ margin: 0.2rem 0 0.35rem; }}
.detail-section table {{ width: 100%; border-collapse: collapse; font-size: 0.82rem; }}
.detail-section th, .detail-section td {{ border-bottom: 1px solid var(--color-separator); padding: 0.28rem 0.35rem; text-align: left; vertical-align: top; }}
</style>
<div class="server-summary"><span>最新采集：{generated_at} · 服务器 {len(servers)} 台 · 在线 {online} 台 · 数据来自静态 JSON 快照</span>{'<span class="server-refresh-control"><iframe title="服务器手动刷新" loading="lazy" src="/_chatglance/reset-policy/pages/?page=servers&amp;view=icon"></iframe></span>' if allow_controls else ''}</div>
<div class="server-grid">
{cards or '<p>暂无服务器状态数据。</p>'}
</div>
"""


def build_servers_page(
    data: dict[str, Any],
    *,
    page_name: str = SERVER_PAGE_NAME,
    page_slug: str = "servers",
    widget_title: str = "服务器状态",
    allow_controls: bool = True,
) -> dict[str, Any]:
    return {
        "name": page_name,
        "slug": page_slug,
        "width": "wide",
        "columns": [
            {
                "size": "full",
                "widgets": [
                    {
                        "type": "html",
                        "title": widget_title,
                        "source": render_servers_html(data, allow_controls=allow_controls),
                    }
                ],
            }
        ],
    }


def replace_servers_page(
    config: dict[str, Any],
    data: dict[str, Any],
    *,
    page_name: str = SERVER_PAGE_NAME,
    page_slug: str = "servers",
    widget_title: str = "服务器状态",
) -> dict[str, Any]:
    updated = deepcopy(config)
    pages = updated.setdefault("pages", [])
    if not isinstance(pages, list):
        raise ValueError("Glance config `pages` must be a list")
    legacy_names = set(LEGACY_SERVER_PAGE_NAMES) | {page_name}
    pages[:] = [
        page
        for page in pages
        if not (isinstance(page, dict) and (page.get("name") in legacy_names or page.get("slug") == page_slug))
    ]
    pages.append(build_servers_page(data, page_name=page_name, page_slug=page_slug, widget_title=widget_title))
    return updated
