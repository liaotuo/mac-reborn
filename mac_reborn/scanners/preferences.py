from __future__ import annotations

from typing import Any

from mac_reborn.models import run_cmd

# Safe, developer-relevant macOS defaults keys (read-only)
DEFAULT_SPECS: list[tuple[str, str, str]] = [
    ("NSGlobalDomain", "AppleShowAllExtensions", "Show all filename extensions in Finder"),
    ("NSGlobalDomain", "KeyRepeat", "Keyboard key repeat speed"),
    ("NSGlobalDomain", "InitialKeyRepeat", "Delay until keyboard repeat"),
    ("com.apple.finder", "AppleShowAllFiles", "Show hidden files in Finder"),
    ("com.apple.finder", "ShowPathbar", "Show path bar in Finder"),
    ("com.apple.finder", "ShowStatusBar", "Show status bar in Finder"),
    ("com.apple.dock", "autohide", "Auto-hide Dock"),
    ("com.apple.dock", "tilesize", "Dock icon size"),
    ("com.apple.dock", "orientation", "Dock position"),
    ("com.apple.screencapture", "location", "Screenshot save folder"),
    ("com.apple.screencapture", "type", "Screenshot file format"),
]


def scan_preferences() -> list[dict[str, Any]]:
    """Read a curated set of developer-friendly macOS defaults."""
    items: list[dict[str, Any]] = []
    for domain, key, description in DEFAULT_SPECS:
        res = run_cmd(["defaults", "read", domain, key], timeout=5)
        if res.ok and res.stdout:
            items.append(
                {
                    "domain": domain,
                    "key": key,
                    "value": res.stdout,
                    "description": description,
                }
            )
    return items
