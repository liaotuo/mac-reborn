from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mac_reborn import __version__
from mac_reborn.scanners.configs import collect_exportable_configs
from mac_reborn.scanners.dotfiles import scan_dotfiles
from mac_reborn.scanners.packages import scan_packages
from mac_reborn.scanners.preferences import scan_preferences
from mac_reborn.scanners.repos import scan_repos
from mac_reborn.scanners.runtimes import scan_runtimes
from mac_reborn.scanners.secrets import scan_secrets_inventory
from mac_reborn.scanners.system import scan_system


def run_full_scan(
    *,
    home: Path | None = None,
    workspace_roots: list[Path] | None = None,
    repo_max_depth: int = 3,
    include_preferences: bool = True,
    export_configs: bool = True,
) -> dict[str, Any]:
    """Run all read-only scanners and return the unified manifest dictionary."""
    home_dir = (home or Path.home()).resolve()
    return {
        "schema_version": "1.1",
        "generator": f"mac-reborn/{__version__}",
        "scanned_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "system": scan_system(home=home_dir),
        "packages": scan_packages(home=home_dir),
        "runtimes": scan_runtimes(home=home_dir),
        "repos": scan_repos(home=home_dir, workspace_roots=workspace_roots, max_depth=repo_max_depth),
        "dotfiles": scan_dotfiles(home=home_dir),
        "exported_configs": collect_exportable_configs(home=home_dir) if export_configs else [],
        "secrets_inventory": scan_secrets_inventory(home=home_dir, workspace_roots=workspace_roots),
        "preferences": scan_preferences() if include_preferences else [],
    }
