from __future__ import annotations

import os
import platform
from pathlib import Path
from typing import Any

from mac_reborn.models import run_cmd
from mac_reborn.redaction import portable_path


def scan_system(home: Path | None = None) -> dict[str, Any]:
    """Collect OS, hardware architecture, Xcode/CLT, shell, and global git metadata."""
    home_dir = (home or Path.home()).resolve()

    product_version = run_cmd(["sw_vers", "-productVersion"]).stdout or platform.mac_ver()[0]
    build_version = run_cmd(["sw_vers", "-buildVersion"]).stdout
    chip = run_cmd(["sysctl", "-n", "machdep.cpu.brand_string"]).stdout
    hw_model = run_cmd(["sysctl", "-n", "hw.model"]).stdout
    mem_bytes_raw = run_cmd(["sysctl", "-n", "hw.memsize"]).stdout
    mem_gb = round(int(mem_bytes_raw) / (1024**3)) if mem_bytes_raw.isdigit() else None

    xcode_path = run_cmd(["xcode-select", "-p"]).stdout
    xcode_ver_res = run_cmd(["xcodebuild", "-version"])
    xcode_version = xcode_ver_res.stdout.splitlines()[0] if xcode_ver_res.ok and xcode_ver_res.stdout else None

    rosetta_installed = Path("/Library/Apple/usr/share/rosetta/rosetta").exists()

    git_name = run_cmd(["git", "config", "--global", "user.name"]).stdout or None
    git_email = run_cmd(["git", "config", "--global", "user.email"]).stdout or None
    git_default_branch = run_cmd(["git", "config", "--global", "init.defaultBranch"]).stdout or None

    shell = os.environ.get("SHELL", "")
    oh_my_zsh = (home_dir / ".oh-my-zsh").is_dir()

    return {
        "os": "macOS",
        "product_version": product_version or None,
        "build_version": build_version or None,
        "arch": platform.machine(),
        "chip": chip or None,
        "hardware_model": hw_model or None,
        "memory_gb": mem_gb,
        "rosetta_installed": rosetta_installed,
        "shell": shell or None,
        "oh_my_zsh": oh_my_zsh,
        "xcode_select_path": portable_path(xcode_path, home=home_dir) if xcode_path else None,
        "xcode_version": xcode_version,
        "git_global": {
            "user_name": git_name,
            "user_email": git_email,
            "default_branch": git_default_branch,
        },
    }
