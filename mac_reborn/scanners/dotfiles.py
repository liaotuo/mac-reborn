from __future__ import annotations

import plistlib
from pathlib import Path
from typing import Any

from mac_reborn.redaction import portable_path, redact_command_args, redact_env_map

SHELL_FILES = (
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
    ".npmrc",
)

AI_AGENT_DIRS = (
    ".claude",
    ".codex",
    ".gemini",
    ".agents",
    ".t3",
    ".cursor",
    ".config/opencode",
)


def _scan_skills_symlinks(home: Path) -> list[dict[str, Any]]:
    skill_roots = [
        home / ".claude" / "skills",
        home / ".codex" / "skills",
        home / ".gemini" / "config" / "skills",
        home / ".gemini" / "skills",
        home / ".agents" / "skills",
    ]
    links: list[dict[str, Any]] = []
    for root in skill_roots:
        if not root.exists():
            continue
        # Root itself may be a symlink (e.g. ~/.gemini/skills -> ~/.gemini/config/skills)
        if root.is_symlink():
            target = root.readlink()
            links.append(
                {
                    "link": portable_path(root, home=home),
                    "target": portable_path(target, home=home),
                    "broken": not root.exists(),
                }
            )
            continue
        if not root.is_dir():
            continue
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for entry in entries:
            if entry.is_symlink():
                target = entry.readlink()
                links.append(
                    {
                        "link": portable_path(entry, home=home),
                        "target": portable_path(target, home=home),
                        "broken": not entry.exists(),
                    }
                )
    return links


def _scan_launch_agents(home: Path) -> list[dict[str, Any]]:
    la_dir = home / "Library" / "LaunchAgents"
    if not la_dir.is_dir():
        return []
    agents: list[dict[str, Any]] = []
    try:
        entries = sorted(la_dir.glob("*.plist"), key=lambda p: p.name.lower())
    except OSError:
        return []
    for plist_path in entries:
        item: dict[str, Any] = {
            "file": portable_path(plist_path, home=home),
            "label": plist_path.stem,
            "program_arguments": [],
            "run_at_load": None,
            "keep_alive": None,
            "disabled": False,
        }
        try:
            with plist_path.open("rb") as fh:
                data = plistlib.load(fh)
            if isinstance(data, dict):
                item["label"] = str(data.get("Label") or plist_path.stem)
                prog = data.get("ProgramArguments")
                if isinstance(prog, list):
                    item["program_arguments"] = redact_command_args([str(x) for x in prog], home=home)
                elif isinstance(data.get("Program"), str):
                    item["program_arguments"] = redact_command_args([data["Program"]], home=home)
                item["run_at_load"] = data.get("RunAtLoad")
                item["keep_alive"] = bool(data.get("KeepAlive")) if "KeepAlive" in data else None
                item["disabled"] = bool(data.get("Disabled", False))
                if isinstance(data.get("EnvironmentVariables"), dict):
                    item["environment_variables"] = redact_env_map(
                        {str(k): str(v) for k, v in data["EnvironmentVariables"].items()},
                        home=home,
                    )
        except Exception:
            item["parse_error"] = True
        agents.append(item)
    return agents


def annotate_launch_agent_dependencies(
    launch_agents: list[dict[str, Any]],
    *,
    repo_paths: list[str],
    workspace_roots: list[str],
) -> None:
    """Annotate LaunchAgents with dependency warnings if they point to .venv, ~/.local/share, or non-Git workspace dirs."""
    norm_repos = sorted({p.rstrip("/") for p in repo_paths}, key=len, reverse=True)
    norm_roots = [r.rstrip("/") for r in workspace_roots]

    for la in launch_agents:
        warnings: list[str] = []
        args = la.get("program_arguments") or []
        for arg in args:
            s = str(arg)
            if not s.startswith("$HOME/"):
                continue
            tilde_path = "~/" + s[len("$HOME/") :]
            if "/.venv/" in tilde_path or "/venv/" in tilde_path:
                warnings.append(f"references virtual environment (`{tilde_path}`) — recreate `.venv` before enabling")
            if tilde_path.startswith("~/.local/share/"):
                warnings.append(f"depends on installed artifact (`{tilde_path}`) — run its repo install script first")
            for root in norm_roots:
                if tilde_path.startswith(root + "/"):
                    in_repo = any(tilde_path == rp or tilde_path.startswith(rp + "/") for rp in norm_repos)
                    if not in_repo:
                        warnings.append(f"path `{tilde_path}` is not inside any discovered Git repository in repos.json")
                    break
        if warnings:
            la["dependency_warnings"] = list(dict.fromkeys(warnings))


def scan_dotfiles(
    home: Path | None = None,
    *,
    ignore_launch_agents: list[str] | None = None,
) -> dict[str, Any]:
    """Inventory shell rc files, ~/.config entries, personal script dirs, AI agent skills symlinks, and LaunchAgents."""
    home_dir = (home or Path.home()).resolve()
    ignored_agents = {a.lower() for a in (ignore_launch_agents or [])}

    rc_files: list[dict[str, Any]] = []
    for name in SHELL_FILES:
        path = home_dir / name
        if path.exists() or path.is_symlink():
            rc_files.append(
                {
                    "path": f"~/{name}",
                    "is_symlink": path.is_symlink(),
                    "target": portable_path(path.readlink(), home=home_dir) if path.is_symlink() else None,
                }
            )

    config_dir = home_dir / ".config"
    config_entries: list[str] = []
    if config_dir.is_dir():
        try:
            config_entries = sorted(
                p.name for p in config_dir.iterdir() if not p.name.startswith(".")
            )
        except OSError:
            pass

    script_dirs: dict[str, list[str]] = {}
    for rel in ("bin", "scripts", ".local/bin"):
        d = home_dir / rel
        if d.is_dir():
            try:
                script_dirs[f"~/{rel}"] = sorted(
                    p.name for p in d.iterdir() if not p.name.startswith(".")
                )[:50]
            except OSError:
                pass

    ai_dirs = [f"~/{rel}" for rel in AI_AGENT_DIRS if (home_dir / rel).exists()]

    launch_agents = [
        la
        for la in _scan_launch_agents(home_dir)
        if la["label"].lower() not in ignored_agents and Path(la["file"]).name.lower() not in ignored_agents
    ]

    return {
        "shell_and_rc": rc_files,
        "xdg_config_entries": config_entries,
        "script_dirs": script_dirs,
        "ai_agent_dirs": ai_dirs,
        "skills_symlinks": _scan_skills_symlinks(home_dir),
        "launch_agents": launch_agents,
    }
