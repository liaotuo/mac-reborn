from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from mac_reborn.models import command_exists, run_cmd
from mac_reborn.redaction import portable_path


def _scan_node(home: Path) -> dict[str, Any]:
    info: dict[str, Any] = {
        "active_version": run_cmd(["node", "--version"]).stdout or None if command_exists("node") else None,
        "managers": {},
        "global_npm_packages": [],
        "package_managers": {},
    }

    if command_exists("fnm"):
        res = run_cmd(["fnm", "list"])
        if res.ok and res.stdout:
            versions = [line.lstrip("* ").strip() for line in res.stdout.splitlines() if line.strip()]
            info["managers"]["fnm"] = versions

    nvm_dir = home / ".nvm" / "versions" / "node"
    if nvm_dir.is_dir():
        info["managers"]["nvm"] = sorted(p.name for p in nvm_dir.iterdir() if p.is_dir())

    if command_exists("volta"):
        res = run_cmd(["volta", "list", "--format=plain"])
        if res.ok and res.stdout:
            info["managers"]["volta"] = [l.strip() for l in res.stdout.splitlines() if l.strip()]

    for pm in ("npm", "pnpm", "yarn", "bun"):
        if command_exists(pm):
            ver = run_cmd([pm, "--version"]).stdout
            info["package_managers"][pm] = ver or "installed"

    if command_exists("npm"):
        npm_res = run_cmd(["npm", "list", "-g", "--depth=0", "--json"], timeout=15)
        if npm_res.stdout:
            try:
                parsed = json.loads(npm_res.stdout)
                deps = parsed.get("dependencies", {})
                info["global_npm_packages"] = sorted(
                    f"{name}@{meta.get('version', '')}".rstrip("@")
                    for name, meta in deps.items()
                    if name not in {"npm", "corepack"}
                )
            except json.JSONDecodeError:
                pass

    return info


def _scan_python(home: Path) -> dict[str, Any]:
    info: dict[str, Any] = {
        "python3_version": run_cmd(["python3", "--version"]).stdout or None if command_exists("python3") else None,
        "uv_version": run_cmd(["uv", "--version"]).stdout or None if command_exists("uv") else None,
        "uv_tools": [],
        "pipx_packages": [],
        "pyenv_versions": [],
    }
    if command_exists("uv"):
        res = run_cmd(["uv", "tool", "list"], timeout=15)
        if res.ok and res.stdout:
            tools = [
                line.strip()
                for line in res.stdout.splitlines()
                if line.strip() and not line.startswith("-")
            ]
            info["uv_tools"] = tools

    if command_exists("pipx"):
        res = run_cmd(["pipx", "list", "--short"], timeout=15)
        if res.ok and res.stdout:
            info["pipx_packages"] = [l.strip() for l in res.stdout.splitlines() if l.strip()]

    pyenv_dir = home / ".pyenv" / "versions"
    if pyenv_dir.is_dir():
        info["pyenv_versions"] = sorted(p.name for p in pyenv_dir.iterdir() if p.is_dir())

    return info


def _scan_mobile_and_containers(home: Path) -> dict[str, Any]:
    # Android SDK detection across common locations
    android_candidates = [
        home / "Dev" / "android-sdk",
        home / "Library" / "Android" / "sdk",
    ]
    android_sdk = next((p for p in android_candidates if p.is_dir()), None)

    avd_candidates: list[Path] = []
    env_avd = os.environ.get("ANDROID_AVD_HOME")
    if env_avd:
        avd_candidates.append(Path(env_avd).expanduser())
    avd_candidates.extend(
        [
            home / "Dev" / "android-avd",
            home / ".android" / "avd",
        ]
    )
    avds: list[str] = []
    avd_dirs_found: list[str] = []
    seen_dirs: set[Path] = set()
    for cand in avd_candidates:
        if not cand.is_dir():
            continue
        resolved = cand.resolve()
        if resolved in seen_dirs:
            continue
        seen_dirs.add(resolved)
        avd_dirs_found.append(portable_path(cand, home=home))
        for ini in sorted(cand.glob("*.ini")):
            if ini.stem not in avds:
                avds.append(ini.stem)

    containers: dict[str, Any] = {}
    for tool, cmd in (
        ("orbstack", ["orb", "version"]),
        ("colima", ["colima", "version"]),
        ("docker", ["docker", "--version"]),
    ):
        if command_exists(cmd[0]):
            res = run_cmd(cmd, timeout=8)
            containers[tool] = res.stdout.splitlines()[0] if res.stdout else "installed"

    return {
        "android": {
            "sdk_path": portable_path(android_sdk, home=home) if android_sdk else None,
            "adb_version": (
                run_cmd(["adb", "--version"]).stdout.splitlines()[0]
                if command_exists("adb") and run_cmd(["adb", "--version"]).stdout
                else None
            ),
            "avd_dir": avd_dirs_found[0] if avd_dirs_found else None,
            "avd_dirs": avd_dirs_found,
            "avds": avds,
        },
        "containers": containers,
    }


def scan_runtimes(home: Path | None = None) -> dict[str, Any]:
    """Scan language runtimes, version managers, mobile SDKs, and container runtimes."""
    home_dir = (home or Path.home()).resolve()

    other: dict[str, str | None] = {}
    for name, cmd in (
        ("go", ["go", "version"]),
        ("rustc", ["rustc", "--version"]),
        ("cargo", ["cargo", "--version"]),
        ("ruby", ["ruby", "--version"]),
        ("java", ["java", "-version"]),
        ("gh", ["gh", "--version"]),
    ):
        if command_exists(cmd[0]):
            res = run_cmd(cmd, timeout=8)
            out = res.stdout or res.stderr
            other[name] = out.splitlines()[0] if out else "installed"

    rust_toolchains: list[str] = []
    if command_exists("rustup"):
        res = run_cmd(["rustup", "toolchain", "list"], timeout=8)
        if res.ok and res.stdout:
            rust_toolchains = [l.strip() for l in res.stdout.splitlines() if l.strip()]

    mobile_containers = _scan_mobile_and_containers(home_dir)

    return {
        "node": _scan_node(home_dir),
        "python": _scan_python(home_dir),
        "other": other,
        "rust_toolchains": rust_toolchains,
        "android": mobile_containers["android"],
        "containers": mobile_containers["containers"],
    }
