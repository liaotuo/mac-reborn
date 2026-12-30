from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from mac_reborn.models import command_exists, run_cmd
from mac_reborn.redaction import portable_path, redact_json_data, redact_text_content

MAX_CONFIG_BYTES = 256 * 1024


def _extract_mcp_servers_from_json(path: Path, source: str, home: Path) -> list[dict[str, Any]]:
    """Extract sanitized MCP server definitions from a JSON config file."""
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return []
    if not isinstance(data, dict):
        return []

    servers: list[dict[str, Any]] = []
    raw_map = data.get("mcpServers") or data.get("servers")
    if isinstance(raw_map, dict):
        for name, cfg in sorted(raw_map.items()):
            if not isinstance(cfg, dict):
                continue
            sanitized, _ = redact_json_data(cfg, home=home)
            servers.append(
                {
                    "source": source,
                    "name": str(name),
                    "command": sanitized.get("command"),
                    "args": sanitized.get("args"),
                    "url": sanitized.get("url") or sanitized.get("serverUrl"),
                    "type": sanitized.get("type") or ("http" if (sanitized.get("url") or sanitized.get("serverUrl")) else "stdio"),
                }
            )
    return servers


def _extract_codex_mcp_from_toml(path: Path, home: Path) -> list[dict[str, Any]]:
    """Minimal zero-dependency parser for `[mcp_servers.<name>]` blocks in ~/.codex/config.toml."""
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []

    clean_text, _ = redact_text_content(text, home=home)
    servers: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    for line in clean_text.splitlines():
        sec = re.match(r"^\s*\[mcp_servers\.([A-Za-z0-9_.-]+)\]\s*$", line)
        if sec:
            if current:
                servers.append(current)
            current = {"source": "codex", "name": sec.group(1), "command": None, "args": None, "url": None, "type": "stdio"}
            continue
        if re.match(r"^\s*\[", line):
            if current:
                servers.append(current)
                current = None
            continue
        if current is None:
            continue
        m_cmd = re.match(r'^\s*command\s*=\s*["\'](.+?)["\']', line)
        if m_cmd:
            current["command"] = m_cmd.group(1)
        m_url = re.match(r'^\s*url\s*=\s*["\'](.+?)["\']', line)
        if m_url:
            current["url"] = m_url.group(1)
            current["type"] = "http"

    if current:
        servers.append(current)
    return servers


def _scan_editor_extensions() -> dict[str, list[str]]:
    editors: dict[str, list[str]] = {}
    for name, cli in (("vscode", "code"), ("cursor", "cursor"), ("windsurf", "windsurf")):
        if not command_exists(cli):
            continue
        res = run_cmd([cli, "--list-extensions"], timeout=10)
        if res.ok and res.stdout:
            editors[name] = sorted(l.strip() for l in res.stdout.splitlines() if l.strip())
    return editors


def scan_ai_and_editors(home: Path | None = None, *, export_configs: bool = True) -> dict[str, Any]:
    """Scan AI coding tools (MCP servers, rules/CLAUDE.md/AGENTS.md, sanitized settings) and editors/terminals."""
    raw_home = (home or Path.home()).expanduser()
    home_dir = raw_home.resolve()

    mcp_servers: list[dict[str, Any]] = []
    mcp_servers.extend(_extract_mcp_servers_from_json(home_dir / ".claude.json", "claude_code", raw_home))
    mcp_servers.extend(_extract_mcp_servers_from_json(home_dir / ".claude" / "settings.json", "claude_settings", raw_home))
    mcp_servers.extend(_extract_codex_mcp_from_toml(home_dir / ".codex" / "config.toml", raw_home))
    mcp_servers.extend(_extract_mcp_servers_from_json(home_dir / ".gemini" / "settings.json", "gemini", raw_home))
    mcp_servers.extend(
        _extract_mcp_servers_from_json(home_dir / ".gemini" / "antigravity" / "mcp_config.json", "antigravity", raw_home)
    )
    mcp_servers.extend(_extract_mcp_servers_from_json(home_dir / ".cursor" / "mcp.json", "cursor", raw_home))
    mcp_servers.extend(
        _extract_mcp_servers_from_json(
            home_dir / "Library" / "Application Support" / "Code" / "User" / "mcp.json", "vscode", raw_home
        )
    )

    exported_configs: list[dict[str, Any]] = []

    if export_configs:
        # 1. Markdown / TOML AI rule & config files
        ai_text_files = [
            (".claude/CLAUDE.md", "ai/claude/CLAUDE.md"),
            (".codex/AGENTS.md", "ai/codex/AGENTS.md"),
            (".codex/config.toml", "ai/codex/config.toml"),
            (".gemini/GEMINI.md", "ai/gemini/GEMINI.md"),
            (".config/ghostty/config", "editors/ghostty-config"),
            (".config/starship.toml", "editors/starship.toml"),
            (".config/wezterm/wezterm.lua", "editors/wezterm.lua"),
        ]
        for rel_src, rel_out in ai_text_files:
            src = home_dir / rel_src
            if src.is_file() and not src.is_symlink() and src.stat().st_size <= MAX_CONFIG_BYTES:
                try:
                    raw = src.read_text(encoding="utf-8")
                    clean, rcount = redact_text_content(raw, home=raw_home)
                    exported_configs.append(
                        {
                            "category": "ai_config" if rel_out.startswith("ai/") else "editor_config",
                            "source_path": f"~/{rel_src}",
                            "export_relpath": rel_out,
                            "redacted_lines": rcount,
                            "executable": False,
                            "content": clean,
                        }
                    )
                except (OSError, UnicodeDecodeError):
                    pass

        # 2. ~/.claude/rules/*.md
        claude_rules_dir = home_dir / ".claude" / "rules"
        if claude_rules_dir.is_dir():
            for rule_file in sorted(claude_rules_dir.glob("*.md")):
                if rule_file.is_file() and rule_file.stat().st_size <= MAX_CONFIG_BYTES:
                    try:
                        raw = rule_file.read_text(encoding="utf-8")
                        clean, rcount = redact_text_content(raw, home=raw_home)
                        exported_configs.append(
                            {
                                "category": "ai_config",
                                "source_path": portable_path(rule_file, home=raw_home),
                                "export_relpath": f"ai/claude/rules/{rule_file.name}",
                                "redacted_lines": rcount,
                                "executable": False,
                                "content": clean,
                            }
                        )
                    except (OSError, UnicodeDecodeError):
                        pass

        # 3. JSON configs with deep JSON-aware redaction
        json_files = [
            (".claude/settings.json", "ai/claude/settings.json", "ai_config"),
            (".gemini/settings.json", "ai/gemini/settings.json", "ai_config"),
            ("Library/Application Support/Code/User/settings.json", "editors/vscode-settings.json", "editor_config"),
            ("Library/Application Support/Cursor/User/settings.json", "editors/cursor-settings.json", "editor_config"),
            (".config/zed/settings.json", "editors/zed-settings.json", "editor_config"),
        ]
        for rel_src, rel_out, cat in json_files:
            src = home_dir / rel_src
            if src.is_file() and not src.is_symlink() and src.stat().st_size <= MAX_CONFIG_BYTES:
                try:
                    parsed = json.loads(src.read_text(encoding="utf-8"))
                    sanitized, rcount = redact_json_data(parsed, home=raw_home)
                    exported_configs.append(
                        {
                            "category": cat,
                            "source_path": f"~/{rel_src}",
                            "export_relpath": rel_out,
                            "redacted_lines": rcount,
                            "executable": False,
                            "content": json.dumps(sanitized, indent=2, ensure_ascii=False) + "\n",
                        }
                    )
                except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                    pass

    return {
        "mcp_servers": mcp_servers,
        "editor_extensions": _scan_editor_extensions(),
        "exported_configs": exported_configs,
    }
