from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# Built-in Chromium component extensions to omit from user extension lists
BUILTIN_EXTENSION_IDS = {
    "nmmhkkegccagdldgiimedpiccmgmieda",  # Chrome Web Store Payments
    "ghbmnnjooekpmoecnnnilnnbdlolhkhi",  # Google Docs Offline
    "pkedcjkdefgpdelpbcmbmeomcjbeemfm",  # Chrome Media Router
    "aapocclcgogkmnckokdopfmhonfmgoek",  # Slides
    "aohghmighlieiainnegkcijnfilokake",  # Docs
    "felcaaldnbdncclmgdcncolpebgiejap",  # Sheets
}

BROWSER_ROOTS: list[tuple[str, str]] = [
    ("chrome", "Library/Application Support/Google/Chrome"),
    ("arc", "Library/Application Support/Arc/User Data"),
    ("brave", "Library/Application Support/BraveSoftware/Brave-Browser"),
    ("edge", "Library/Application Support/Microsoft Edge"),
]


def _resolve_ext_name(raw_name: str, version_dir: Path) -> str:
    if not raw_name.startswith("__MSG_") or not raw_name.endswith("__"):
        return raw_name
    msg_key = raw_name[len("__MSG_") : -2]
    for locale in ("en", "en_US", "zh_CN"):
        msg_file = version_dir / "_locales" / locale / "messages.json"
        if not msg_file.is_file():
            continue
        try:
            msgs = json.loads(msg_file.read_text(encoding="utf-8"))
            for k, v in msgs.items():
                if k.lower() == msg_key.lower() and isinstance(v, dict) and v.get("message"):
                    return str(v["message"])
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            continue
    return raw_name


def scan_browser_extensions(home: Path | None = None) -> dict[str, list[dict[str, str]]]:
    """Scan Chromium-based browser extension IDs and display names (read-only, no cookies/history)."""
    home_dir = (home or Path.home()).expanduser().resolve()
    result: dict[str, list[dict[str, str]]] = {}

    for browser_name, rel_root in BROWSER_ROOTS:
        root = home_dir / rel_root
        if not root.is_dir():
            continue

        seen_ids: set[str] = set()
        exts: list[dict[str, str]] = []

        profile_dirs = [root / "Default"]
        try:
            profile_dirs.extend(sorted(p for p in root.glob("Profile *") if p.is_dir()))
        except OSError:
            pass

        for pdir in profile_dirs:
            ext_root = pdir / "Extensions"
            if not ext_root.is_dir():
                continue
            try:
                ext_dirs = sorted(ext_root.iterdir(), key=lambda p: p.name.lower())
            except OSError:
                continue
            for ext_dir in ext_dirs:
                ext_id = ext_dir.name
                if not ext_dir.is_dir() or ext_id in BUILTIN_EXTENSION_IDS or ext_id in seen_ids or ext_id.startswith("."):
                    continue
                versions = sorted((v for v in ext_dir.iterdir() if v.is_dir()), key=lambda p: p.name)
                if not versions:
                    continue
                latest = versions[-1]
                manifest_file = latest / "manifest.json"
                if not manifest_file.is_file():
                    continue
                try:
                    meta = json.loads(manifest_file.read_text(encoding="utf-8"))
                    raw_name = str(meta.get("name") or ext_id)
                    name = _resolve_ext_name(raw_name, latest)
                    version = str(meta.get("version") or "")
                    seen_ids.add(ext_id)
                    exts.append({"id": ext_id, "name": name, "version": version, "profile": pdir.name})
                except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                    continue

        if exts:
            exts.sort(key=lambda e: e["name"].lower())
            result[browser_name] = exts

    return result
