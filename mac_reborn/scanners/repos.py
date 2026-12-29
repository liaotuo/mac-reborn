from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from mac_reborn.models import run_cmd
from mac_reborn.redaction import portable_path, scrub_git_url

DEFAULT_WORKSPACE_NAMES = ("Workspace", "Code", "Projects", "Developer", "src", "repos")

SKIP_DIR_NAMES = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "Pods",
    "DerivedData",
    "build",
    "dist",
    "target",
    ".next",
    ".nuxt",
    ".gradle",
    ".cache",
    "worktrees",
    ".worktrees",
    "vendor",
}


def discover_workspace_roots(home: Path, explicit_roots: list[Path] | None = None) -> list[Path]:
    if explicit_roots:
        return [p.expanduser().resolve() for p in explicit_roots if p.expanduser().is_dir()]
    roots: list[Path] = []
    for name in DEFAULT_WORKSPACE_NAMES:
        cand = home / name
        if cand.is_dir() and not cand.is_symlink():
            roots.append(cand.resolve())
    return roots


def _inspect_repo(repo_dir: Path, home: Path) -> dict[str, Any]:
    git_marker = repo_dir / ".git"
    is_linked_worktree = git_marker.is_file()

    remotes_res = run_cmd(["git", "remote", "-v"], cwd=repo_dir, timeout=8)
    remotes: dict[str, str] = {}
    credentials_redacted = False
    if remotes_res.ok and remotes_res.stdout:
        for line in remotes_res.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] not in remotes:
                cleaned, redacted = scrub_git_url(parts[1])
                remotes[parts[0]] = cleaned
                credentials_redacted = credentials_redacted or redacted

    branch_res = run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_dir, timeout=5)
    branch = branch_res.stdout if branch_res.ok else None

    status_res = run_cmd(["git", "status", "--porcelain"], cwd=repo_dir, timeout=10)
    dirty_count = len(status_res.stdout.splitlines()) if status_res.ok and status_res.stdout else 0

    ahead_res = run_cmd(
        ["git", "rev-list", "--count", "@{u}..HEAD"],
        cwd=repo_dir,
        timeout=5,
    )
    unpushed_commits: int | None = None
    if ahead_res.ok and ahead_res.stdout.isdigit():
        unpushed_commits = int(ahead_res.stdout)

    return {
        "path": portable_path(repo_dir, home=home),
        "origin": remotes.get("origin") or (next(iter(remotes.values())) if remotes else None),
        "remotes": remotes,
        "branch": branch,
        "is_linked_worktree": is_linked_worktree,
        "dirty_files": dirty_count,
        "unpushed_commits": unpushed_commits,
        "credentials_redacted": credentials_redacted,
        "needs_backup_attention": dirty_count > 0 or (unpushed_commits or 0) > 0 or not remotes,
    }


def scan_repos(
    home: Path | None = None,
    workspace_roots: list[Path] | None = None,
    max_depth: int = 3,
) -> dict[str, Any]:
    """Discover Git repositories under workspace roots without recursing into build/dep trees."""
    home_dir = (home or Path.home()).resolve()
    roots = discover_workspace_roots(home_dir, workspace_roots)
    repos: list[dict[str, Any]] = []
    seen: set[Path] = set()

    for root in roots:
        root_depth = len(root.parts)
        for current, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
            curr_path = Path(current)
            depth = len(curr_path.parts) - root_depth

            # Check if current directory is a Git repo (normal `.git` dir or worktree `.git` file)
            is_repo = ".git" in dirnames or ".git" in filenames
            if is_repo:
                resolved = curr_path.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    repos.append(_inspect_repo(curr_path, home_dir))

            if depth >= max_depth:
                dirnames[:] = []
                continue

            # Continue descending (up to max_depth) to catch multi-repo workspace wrappers,
            # while skipping dependency/build/hidden trees for speed.
            dirnames[:] = sorted(
                d
                for d in dirnames
                if d not in SKIP_DIR_NAMES and not d.startswith(".")
            )

    repos.sort(key=lambda r: r["path"])
    attention = [r["path"] for r in repos if r["needs_backup_attention"]]

    return {
        "workspace_roots": [portable_path(r, home=home_dir) for r in roots],
        "count": len(repos),
        "repos": repos,
        "attention_needed": attention,
    }
