from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from mac_reborn.redaction import redact_text_content

DEFAULT_HOSTS_NAMES = {"localhost", "broadcasthost", "ip6-localhost", "ip6-loopback"}


def _parse_ssh_hosts(ssh_config_text: str) -> list[str]:
    hosts: list[str] = []
    for line in ssh_config_text.splitlines():
        m = re.match(r"^\s*Host\s+(.+)$", line, re.IGNORECASE)
        if not m:
            continue
        for token in m.group(1).split():
            if token != "*" and "*" not in token and token not in hosts:
                hosts.append(token)
    return hosts


def _scan_etc_hosts(hosts_path: Path = Path("/etc/hosts")) -> list[str]:
    if not hosts_path.is_file():
        return []
    custom: list[str] = []
    try:
        for line in hosts_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            parts = stripped.split()
            if len(parts) < 2:
                continue
            ip = parts[0]
            names = [n.lower() for n in parts[1:] if not n.startswith("#")]
            if ip in {"127.0.0.1", "255.255.255.255", "::1", "fe80::1%lo0"} and all(
                n in DEFAULT_HOSTS_NAMES for n in names
            ):
                continue
            custom.append(stripped)
    except OSError:
        pass
    return custom


def _scan_user_fonts(home: Path) -> list[str]:
    fonts_dir = home / "Library" / "Fonts"
    if not fonts_dir.is_dir():
        return []
    families: set[str] = set()
    try:
        for p in fonts_dir.iterdir():
            if not p.is_file() or p.suffix.lower() not in {".ttf", ".otf", ".ttc", ".woff2"}:
                continue
            # Collapse weight variants like JetBrainsMonoNLNerdFont-Bold.ttf -> JetBrainsMonoNLNerdFont
            family = p.stem.split("-")[0].strip()
            if family:
                families.add(family)
    except OSError:
        pass
    return sorted(families)


def scan_network_and_fonts(
    home: Path | None = None,
    *,
    export_configs: bool = True,
    hosts_path: Path = Path("/etc/hosts"),
) -> dict[str, Any]:
    """Scan SSH host aliases (~/.ssh/config structure only, never private keys), custom /etc/hosts, and user fonts."""
    raw_home = (home or Path.home()).expanduser()
    home_dir = raw_home.resolve()

    ssh_hosts: list[str] = []
    exported_configs: list[dict[str, Any]] = []

    ssh_config = home_dir / ".ssh" / "config"
    if ssh_config.is_file() and not ssh_config.is_symlink() and ssh_config.stat().st_size <= 128 * 1024:
        try:
            raw = ssh_config.read_text(encoding="utf-8")
            ssh_hosts = _parse_ssh_hosts(raw)
            if export_configs:
                clean, rcount = redact_text_content(raw, home=raw_home)
                exported_configs.append(
                    {
                        "category": "ssh_config",
                        "source_path": "~/.ssh/config",
                        "export_relpath": "ssh/config",
                        "redacted_lines": rcount,
                        "executable": False,
                        "content": clean,
                    }
                )
        except (OSError, UnicodeDecodeError):
            pass

    return {
        "ssh_hosts": ssh_hosts,
        "custom_etc_hosts": _scan_etc_hosts(hosts_path),
        "user_font_families": _scan_user_fonts(home_dir),
        "exported_configs": exported_configs,
    }
