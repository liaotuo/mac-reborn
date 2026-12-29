from __future__ import annotations

from typing import Any


def _set_diff(old_items: list[str], new_items: list[str]) -> dict[str, list[str]]:
    old_set, new_set = set(old_items), set(new_items)
    return {
        "added": sorted(new_set - old_set),
        "removed": sorted(old_set - new_set),
    }


def diff_manifests(old: dict[str, Any], new: dict[str, Any]) -> dict[str, dict[str, list[str]]]:
    """Compute human-friendly drift between two mac-reborn manifest.json snapshots."""
    old_brew = old.get("packages", {}).get("homebrew", {})
    new_brew = new.get("packages", {}).get("homebrew", {})

    sections = {
        "homebrew_taps": _set_diff(old_brew.get("taps", []), new_brew.get("taps", [])),
        "homebrew_formulae": _set_diff(
            old_brew.get("formulae_leaves", []), new_brew.get("formulae_leaves", [])
        ),
        "homebrew_casks": _set_diff(old_brew.get("casks", []), new_brew.get("casks", [])),
        "applications": _set_diff(
            [a["name"] for a in old.get("packages", {}).get("applications", [])],
            [a["name"] for a in new.get("packages", {}).get("applications", [])],
        ),
        "repos": _set_diff(
            [r["path"] for r in old.get("repos", {}).get("repos", [])],
            [r["path"] for r in new.get("repos", {}).get("repos", [])],
        ),
        "skills_symlinks": _set_diff(
            [s["link"] for s in old.get("dotfiles", {}).get("skills_symlinks", [])],
            [s["link"] for s in new.get("dotfiles", {}).get("skills_symlinks", [])],
        ),
        "launch_agents": _set_diff(
            [l["label"] for l in old.get("dotfiles", {}).get("launch_agents", [])],
            [l["label"] for l in new.get("dotfiles", {}).get("launch_agents", [])],
        ),
    }
    return {k: v for k, v in sections.items() if v["added"] or v["removed"]}


def format_diff(changes: dict[str, dict[str, list[str]]]) -> str:
    if not changes:
        return "No environment drift detected between the two manifests."
    lines: list[str] = []
    for section, delta in changes.items():
        lines.append(f"[{section}]")
        for item in delta["added"]:
            lines.append(f"  + {item}")
        for item in delta["removed"]:
            lines.append(f"  - {item}")
    return "\n".join(lines)
