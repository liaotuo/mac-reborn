from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from mac_reborn.redaction import portable_path, redact_text_content

CLASH_CLIENT_CANDIDATES: list[tuple[str, str]] = [
    ("clash_verge_rev", "Library/Application Support/io.github.clash-verge-rev.clash-verge-rev"),
    ("mihomo_party", "Library/Application Support/mihomo-party"),
    ("clashx", ".config/clash"),
    ("mihomo", ".config/mihomo"),
]

# Profile types in Clash Verge Rev profiles.yaml that contain ONLY rules/scripts/groups (safe to export)
SAFE_PROFILE_TYPES = {"merge", "script", "rules", "groups"}

# Top-level YAML sections safe to extract from a local Clash/Mihomo profile (NEVER `proxies:`!)
SAFE_YAML_SECTIONS = {"rules", "rule-providers", "dns", "sniffer", "tun"}

# Sensitive keys inside Clash YAML that must always be redacted even in safe sections
CLASH_SECRET_LINE = re.compile(
    r"^(\s*(?:secret|password|uuid|private-key|short-id|public-key|sni|username|auth|token|url)\s*:\s*)(.+)$",
    re.IGNORECASE,
)

MAX_CLASH_FILE_BYTES = 512 * 1024


def _parse_verge_profiles_yaml(path: Path) -> list[dict[str, str]]:
    """Minimal zero-dependency parser for Clash Verge Rev's profiles.yaml `items:` list.

    Extracts ONLY uid, type, name, file (explicitly ignores `url:` subscription links).
    """
    items: list[dict[str, str]] = []
    if not path.is_file():
        return items
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return items

    current: dict[str, str] | None = None
    for line in lines:
        m_start = re.match(r"^\s*-\s+uid:\s*(.+?)\s*$", line)
        if m_start:
            if current:
                items.append(current)
            current = {"uid": m_start.group(1).strip("'\"")}
            continue
        if current is None:
            continue
        # Stop if a new top-level key starts (non-indented, non-list)
        if line and not line.startswith((" ", "\t", "-")):
            items.append(current)
            current = None
            continue
        for field in ("type", "name", "file"):
            m_field = re.match(rf"^\s+{field}:\s*(.*?)\s*$", line)
            if m_field:
                val = m_field.group(1).strip("'\"")
                if val and val.lower() != "null":
                    current[field] = val
                break

    if current:
        items.append(current)
    return items


def _extract_safe_yaml_sections(text: str) -> str:
    """Extract only `rules:` / `rule-providers:` / `dns:` top-level sections from a Clash YAML.

    Strictly drops `proxies:`, `proxy-providers:`, and `proxy-groups:` credentials/endpoints.
    """
    out: list[str] = []
    keep = False
    for line in text.splitlines():
        # Top-level key detection (column 0, not comment/blank/list)
        top_m = re.match(r"^([A-Za-z0-9_-]+)\s*:", line)
        if top_m:
            section = top_m.group(1).lower()
            keep = section in SAFE_YAML_SECTIONS
            if keep:
                out.append(line)
            continue
        if keep:
            out.append(line)
    return ("\n".join(out) + "\n") if out else ""


def _sanitize_clash_text(text: str, home: Path, *, redact_urls: bool = False) -> tuple[str, int]:
    """Sanitize a Clash YAML/JS file while keeping rules and DNS logic intact."""
    base_clean, count = redact_text_content(text, home=home)
    out_lines: list[str] = []
    extra = 0
    for line in base_clean.splitlines():
        stripped = line.lstrip()
        if not stripped.startswith("#"):
            m = CLASH_SECRET_LINE.match(line)
            if m:
                key_part = m.group(1).strip().lower().rstrip(":")
                val_part = m.group(2).strip()
                # Preserve public GitHub/CDN rule-provider URLs unless redact_urls=True
                if key_part == "url" and not redact_urls:
                    out_lines.append(line)
                    continue
                if val_part and val_part not in {'""', "''", "null", "~", "<REDACTED>"}:
                    out_lines.append(f"{m.group(1)}<REDACTED>")
                    extra += 1
                    continue
        out_lines.append(line)
    trailing = "\n" if base_clean.endswith("\n") else ""
    return "\n".join(out_lines) + trailing, count + extra


def _extract_clash_port(text: str) -> int | None:
    """Extract `mixed-port` (preferred) or `port` integer from Clash config.yaml."""
    mixed: int | None = None
    http_port: int | None = None
    for line in text.splitlines():
        m_mix = re.match(r"^\s*mixed-port\s*:\s*(\d+)\s*$", line)
        if m_mix:
            mixed = int(m_mix.group(1))
        m_http = re.match(r"^\s*port\s*:\s*(\d+)\s*$", line)
        if m_http:
            http_port = int(m_http.group(1))
    return mixed or http_port


def scan_clash(home: Path | None = None, *, export_configs: bool = True) -> dict[str, Any]:
    """Scan Clash Verge Rev / Mihomo / ClashX custom rules, scripts, and DNS configs.

    SECURITY INVARIANT: Never exports remote subscription URLs or raw `proxies:` node credentials.
    Returns `{"detected": bool, "clients": [...], "sensitive_profiles": [...], "exported_configs": [...]}`.
    """
    raw_home = (home or Path.home()).expanduser()
    home_dir = raw_home.resolve()

    clients: list[dict[str, Any]] = []
    sensitive_profiles: list[dict[str, str]] = []
    exported_configs: list[dict[str, Any]] = []

    for client_name, rel_dir in CLASH_CLIENT_CANDIDATES:
        base = home_dir / rel_dir
        if not base.is_dir():
            continue

        client_info: dict[str, Any] = {
            "client": client_name,
            "path": portable_path(base, home=raw_home),
            "mixed_port": None,
            "safe_rule_files": [],
            "subscriptions_or_node_profiles": [],
        }

        if client_name == "clash_verge_rev":
            # 1. dns_config.yaml & core config.yaml (sanitized)
            for fname in ("dns_config.yaml", "config.yaml"):
                fpath = base / fname
                if fpath.is_file() and fpath.stat().st_size <= MAX_CLASH_FILE_BYTES:
                    client_info["safe_rule_files"].append(portable_path(fpath, home=raw_home))
                    try:
                        raw = fpath.read_text(encoding="utf-8")
                        if fname == "config.yaml":
                            client_info["mixed_port"] = _extract_clash_port(raw)
                        if export_configs:
                            clean, rcount = _sanitize_clash_text(raw, raw_home)
                            exported_configs.append(
                                {
                                    "category": "clash",
                                    "source_path": portable_path(fpath, home=raw_home),
                                    "export_relpath": f"clash/{fname}",
                                    "redacted_lines": rcount,
                                    "executable": False,
                                    "content": clean,
                                }
                            )
                    except (OSError, UnicodeDecodeError):
                        pass

            # 2. profiles.yaml metadata
            profiles_dir = base / "profiles"
            items = _parse_verge_profiles_yaml(base / "profiles.yaml")
            for item in items:
                ptype = item.get("type", "").lower()
                pfile = item.get("file", "")
                uid = item.get("uid", "")
                pname = item.get("name") or uid
                full_pfile = profiles_dir / pfile if pfile else None

                if ptype in SAFE_PROFILE_TYPES and full_pfile and full_pfile.is_file():
                    if full_pfile.stat().st_size <= MAX_CLASH_FILE_BYTES:
                        client_info["safe_rule_files"].append(portable_path(full_pfile, home=raw_home))
                        if export_configs:
                            try:
                                raw = full_pfile.read_text(encoding="utf-8")
                                clean, rcount = _sanitize_clash_text(raw, raw_home)
                                exported_configs.append(
                                    {
                                        "category": "clash",
                                        "source_path": portable_path(full_pfile, home=raw_home),
                                        "export_relpath": f"clash/profiles/{pfile}",
                                        "redacted_lines": rcount,
                                        "executable": False,
                                        "content": clean,
                                    }
                                )
                            except (OSError, UnicodeDecodeError):
                                pass
                elif ptype in {"remote", "local", "proxies"}:
                    entry = {
                        "uid": uid,
                        "type": ptype,
                        "name": pname,
                        "file": portable_path(full_pfile, home=raw_home) if full_pfile else None,
                    }
                    client_info["subscriptions_or_node_profiles"].append(entry)
                    sensitive_profiles.append(
                        {
                            "path": entry["file"] or portable_path(base / "profiles.yaml", home=raw_home),
                            "category": f"clash_{ptype}_profile",
                            "name": pname,
                        }
                    )
                    # For local custom profiles, extract ONLY safe `rules:` / `rule-providers:` / `dns:` (NEVER `proxies:`!)
                    if ptype == "local" and export_configs and full_pfile and full_pfile.is_file():
                        if full_pfile.stat().st_size <= MAX_CLASH_FILE_BYTES:
                            try:
                                raw = full_pfile.read_text(encoding="utf-8")
                                extracted = _extract_safe_yaml_sections(raw)
                                if extracted.strip():
                                    clean, rcount = _sanitize_clash_text(extracted, raw_home)
                                    exported_configs.append(
                                        {
                                            "category": "clash",
                                            "source_path": f"{portable_path(full_pfile, home=raw_home)} (rules/dns only)",
                                            "export_relpath": f"clash/extracted-rules-{uid}.yaml",
                                            "redacted_lines": rcount,
                                            "executable": False,
                                            "content": f"# Extracted safe rules/dns sections from local profile '{pname}' (proxies stripped)\n{clean}",
                                        }
                                    )
                            except (OSError, UnicodeDecodeError):
                                pass
        else:
            # Generic ClashX / Mihomo config.yaml: extract safe rules/dns only, never raw proxies
            cfg = base / "config.yaml"
            if cfg.is_file() and cfg.stat().st_size <= MAX_CLASH_FILE_BYTES:
                sensitive_profiles.append(
                    {
                        "path": portable_path(cfg, home=raw_home),
                        "category": f"{client_name}_config",
                        "name": cfg.name,
                    }
                )
                if export_configs:
                    try:
                        raw = cfg.read_text(encoding="utf-8")
                        extracted = _extract_safe_yaml_sections(raw)
                        if extracted.strip():
                            clean, rcount = _sanitize_clash_text(extracted, raw_home)
                            exported_configs.append(
                                {
                                    "category": "clash",
                                    "source_path": f"{portable_path(cfg, home=raw_home)} (rules/dns only)",
                                    "export_relpath": f"clash/{client_name}-rules.yaml",
                                    "redacted_lines": rcount,
                                    "executable": False,
                                    "content": clean,
                                }
                            )
                    except (OSError, UnicodeDecodeError):
                        pass

        clients.append(client_info)

    primary_port = next((c["mixed_port"] for c in clients if c.get("mixed_port")), None)
    return {
        "detected": bool(clients),
        "mixed_port": primary_port,
        "clients": clients,
        "sensitive_profiles": sensitive_profiles,
        "exported_configs": exported_configs,
    }
