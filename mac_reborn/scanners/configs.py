from __future__ import annotations

import json
import plistlib
from pathlib import Path
from typing import Any

from mac_reborn.redaction import (
    portable_path,
    redact_command_args,
    redact_env_map,
    redact_json_data,
    redact_text_content,
)

# Safe shell/git/editor dotfiles eligible for sanitized content export.
# Strictly excludes .npmrc, .netrc, .ssh, .kube, .aws, .aliyun, .secrets.
EXPORTABLE_DOTFILES = (
    ".zshrc",
    ".zprofile",
    ".zshenv",
    ".bashrc",
    ".bash_profile",
    ".gitconfig",
    ".gitignore_global",
    ".tmux.conf",
    ".vimrc",
    ".p10k.zsh",
)

# Skip vendor auto-updater LaunchAgents (reinstalled by their apps)
VENDOR_LAUNCHAGENT_PREFIXES = (
    "com.apple.",
    "com.google.",
    "com.citrolabs.",
    "com.microsoft.",
    "com.adobe.",
)

MAX_TEXT_FILE_BYTES = 256 * 1024  # 256 KiB


def _is_safe_text_file(path: Path) -> bool:
    """Return True if path is a regular, non-symlink, small UTF-8 text file (not binary)."""
    if path.is_symlink() or not path.is_file():
        return False
    try:
        size = path.stat().st_size
        if size == 0 or size > MAX_TEXT_FILE_BYTES:
            return False
        sample = path.read_bytes()
        if b"\x00" in sample:
            return False
        sample.decode("utf-8")
        return True
    except (OSError, UnicodeDecodeError):
        return False


def _sanitize_plist_dict(data: dict[str, Any], home: Path) -> tuple[dict[str, Any], int]:
    """Return a deep-sanitized copy of a LaunchAgent plist dict and redaction count."""
    redacted_count = 0
    cleaned: dict[str, Any] = {}
    home_variants = [str(home.expanduser()), str(home.expanduser().resolve())]

    def _norm_str(val: str) -> str:
        out = val
        for h in home_variants:
            if h and h != "/" and h in out:
                out = out.replace(h, "$HOME")
        return out

    for key, value in data.items():
        if key == "ProgramArguments" and isinstance(value, list):
            new_args = redact_command_args([str(x) for x in value], home=home)
            redacted_count += sum(1 for a in new_args if "<REDACTED>" in a)
            cleaned[key] = new_args
        elif key == "Program" and isinstance(value, str):
            new_args = redact_command_args([value], home=home)
            redacted_count += sum(1 for a in new_args if "<REDACTED>" in a)
            cleaned[key] = new_args[0]
        elif key == "EnvironmentVariables" and isinstance(value, dict):
            new_env = redact_env_map({str(k): str(v) for k, v in value.items()}, home=home)
            redacted_count += sum(1 for v in new_env.values() if v == "<REDACTED>")
            cleaned[key] = new_env
        elif isinstance(value, str):
            cleaned[key] = _norm_str(value)
        elif isinstance(value, list):
            cleaned[key] = [_norm_str(x) if isinstance(x, str) else x for x in value]
        else:
            cleaned[key] = value
    return cleaned, redacted_count


def collect_exportable_configs(
    home: Path | None = None,
    *,
    extra_configs: list[str] | None = None,
    ignore_scripts: list[str] | None = None,
    ignore_launch_agents: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Collect sanitized text copies of dotfiles, personal scripts, custom LaunchAgents, and user extra_configs.

    Returns a list of entries with keys:
      - category: "dotfile" | "script" | "launch_agent" | "custom"
      - source_path: portable source path (e.g. "~/.zshrc")
      - export_relpath: relative path inside `<out_dir>/configs/`
      - redacted_lines: number of redacted lines/fields
      - executable: bool
      - content: sanitized text content (removed before serializing manifest.json)
    """
    raw_home = (home or Path.home()).expanduser()
    home_dir = raw_home.resolve()
    ignored_scripts = {s.lower() for s in (ignore_scripts or [])}
    ignored_agents = {a.lower() for a in (ignore_launch_agents or [])}
    exported: list[dict[str, Any]] = []

    # 1. Safe dotfiles
    for name in EXPORTABLE_DOTFILES:
        src = home_dir / name
        if not _is_safe_text_file(src):
            continue
        raw = src.read_text(encoding="utf-8")
        sanitized, count = redact_text_content(raw, home=raw_home)
        exported.append(
            {
                "category": "dotfile",
                "source_path": f"~/{name}",
                "export_relpath": f"dotfiles/{name}",
                "redacted_lines": count,
                "executable": False,
                "content": sanitized,
            }
        )

    # 2. Small text personal scripts in ~/bin, ~/scripts, ~/.local/bin
    for rel_dir, sub_out in (
        ("bin", "scripts/bin"),
        ("scripts", "scripts/scripts"),
        (".local/bin", "scripts/local-bin"),
    ):
        d = home_dir / rel_dir
        if not d.is_dir():
            continue
        try:
            entries = sorted(d.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for entry in entries:
            if entry.name.startswith(".") or entry.name.lower() in ignored_scripts:
                continue
            if not _is_safe_text_file(entry):
                continue
            raw = entry.read_text(encoding="utf-8")
            sanitized, count = redact_text_content(raw, home=raw_home)
            is_exec = bool(entry.stat().st_mode & 0o111)
            exported.append(
                {
                    "category": "script",
                    "source_path": portable_path(entry, home=home_dir),
                    "export_relpath": f"{sub_out}/{entry.name}",
                    "redacted_lines": count,
                    "executable": is_exec,
                    "content": sanitized,
                }
            )

    # 3. Custom (non-vendor) LaunchAgents
    la_dir = home_dir / "Library" / "LaunchAgents"
    if la_dir.is_dir():
        try:
            plists = sorted(la_dir.glob("*.plist"), key=lambda p: p.name.lower())
        except OSError:
            plists = []
        for plist_path in plists:
            lower_name = plist_path.name.lower()
            if any(lower_name.startswith(prefix) for prefix in VENDOR_LAUNCHAGENT_PREFIXES):
                continue
            if lower_name in ignored_agents or plist_path.stem.lower() in ignored_agents:
                continue
            try:
                with plist_path.open("rb") as fh:
                    data = plistlib.load(fh)
                if not isinstance(data, dict):
                    continue
                label = str(data.get("Label") or plist_path.stem).lower()
                if label in ignored_agents:
                    continue
                sanitized_dict, count = _sanitize_plist_dict(data, home=raw_home)
                xml_bytes = plistlib.dumps(sanitized_dict, fmt=plistlib.FMT_XML, sort_keys=True)
                exported.append(
                    {
                        "category": "launch_agent",
                        "source_path": portable_path(plist_path, home=raw_home),
                        "export_relpath": f"launchagents/{plist_path.name}",
                        "redacted_lines": count,
                        "executable": False,
                        "content": xml_bytes.decode("utf-8"),
                    }
                )
            except Exception:
                continue

    # 4. User-specified extra_configs from .mac-reborn.yml
    for raw_spec in extra_configs or []:
        spec = raw_spec.strip()
        if not spec:
            continue
        if spec.startswith("~/"):
            p = home_dir / spec[2:]
        else:
            p = Path(spec).expanduser()
            if not p.is_absolute():
                p = home_dir / p
        if not _is_safe_text_file(p):
            continue
        rel_portable = portable_path(p, home=raw_home)
        rel_out = rel_portable.lstrip("~/").replace("..", "_").lstrip("/")
        try:
            raw_text = p.read_text(encoding="utf-8")
            if p.suffix.lower() == ".json":
                parsed = json.loads(raw_text)
                sanitized_obj, count = redact_json_data(parsed, home=raw_home)
                content = json.dumps(sanitized_obj, indent=2, ensure_ascii=False) + "\n"
            else:
                content, count = redact_text_content(raw_text, home=raw_home)
            exported.append(
                {
                    "category": "custom",
                    "source_path": rel_portable,
                    "export_relpath": f"custom/{rel_out}",
                    "redacted_lines": count,
                    "executable": bool(p.stat().st_mode & 0o111),
                    "content": content,
                }
            )
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            continue

    return exported
