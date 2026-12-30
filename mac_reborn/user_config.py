from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_CANDIDATES = (
    ".config/mac-reborn.yml",
    ".config/mac-reborn.yaml",
    ".config/mac-reborn.json",
    ".mac-reborn.yml",
    ".mac-reborn.json",
)


def _empty_config() -> dict[str, Any]:
    return {
        "source_path": None,
        "extra_configs": [],
        "ignore_apps": [],
        "ignore_scripts": [],
        "ignore_launch_agents": [],
        "post_steps": [],
    }


def _parse_simple_yaml(text: str) -> dict[str, Any]:
    """Minimal zero-dependency parser for flat lists and post_steps dicts in .mac-reborn.yml."""
    data: dict[str, Any] = {}
    current_key: str | None = None
    current_obj: dict[str, str] | None = None

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        # Top-level key: value or key:
        if not raw_line.startswith((" ", "\t", "-")):
            current_obj = None
            m = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", stripped)
            if m:
                current_key = m.group(1)
                rest = m.group(2).strip()
                if rest == "[]":
                    data[current_key] = []
                elif rest:
                    data[current_key] = rest.strip("'\"")
                else:
                    data[current_key] = []
            continue

        if current_key is None:
            continue

        # List item
        m_item = re.match(r"^\s*-\s+(.*)$", raw_line)
        if m_item:
            val = m_item.group(1).strip()
            # Dict list item: `- repo: ...`
            m_kv = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.+)$", val)
            if m_kv:
                current_obj = {m_kv.group(1): m_kv.group(2).strip().strip("'\"")}
                data.setdefault(current_key, []).append(current_obj)
            else:
                current_obj = None
                data.setdefault(current_key, []).append(val.strip("'\""))
            continue

        # Continuation key inside dict list item
        if current_obj is not None:
            m_sub = re.match(r"^\s+([A-Za-z0-9_-]+)\s*:\s*(.+)$", raw_line)
            if m_sub:
                current_obj[m_sub.group(1)] = m_sub.group(2).strip().strip("'\"")

    return data


def load_user_config(
    *,
    home: Path | None = None,
    explicit_path: Path | None = None,
) -> dict[str, Any]:
    """Load optional user rules from ~/.config/mac-reborn.{yml,json} or --config."""
    home_dir = (home or Path.home()).expanduser().resolve()
    cfg = _empty_config()

    target: Path | None = None
    if explicit_path is not None:
        cand = explicit_path.expanduser()
        if cand.is_file():
            target = cand
    else:
        for rel in DEFAULT_CONFIG_CANDIDATES:
            cand = home_dir / rel
            if cand.is_file():
                target = cand
                break

    if target is None:
        return cfg

    try:
        raw = target.read_text(encoding="utf-8")
        if target.suffix.lower() == ".json":
            parsed = json.loads(raw)
        else:
            parsed = _parse_simple_yaml(raw)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return cfg

    if not isinstance(parsed, dict):
        return cfg

    cfg["source_path"] = str(target)
    for key in ("extra_configs", "ignore_apps", "ignore_scripts", "ignore_launch_agents"):
        val = parsed.get(key)
        if isinstance(val, list):
            cfg[key] = [str(x) for x in val if str(x).strip()]
    if isinstance(parsed.get("post_steps"), list):
        cfg["post_steps"] = [x for x in parsed["post_steps"] if isinstance(x, dict) and x.get("command")]
    return cfg
