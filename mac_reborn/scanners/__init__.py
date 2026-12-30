from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mac_reborn import __version__
from mac_reborn.redaction import portable_path
from mac_reborn.scanners.ai_tools import scan_ai_and_editors
from mac_reborn.scanners.browsers import scan_browser_extensions
from mac_reborn.scanners.clash import scan_clash
from mac_reborn.scanners.configs import collect_exportable_configs
from mac_reborn.scanners.dotfiles import annotate_launch_agent_dependencies, scan_dotfiles
from mac_reborn.scanners.network import scan_network_and_fonts
from mac_reborn.scanners.packages import scan_packages
from mac_reborn.scanners.preferences import scan_preferences
from mac_reborn.scanners.repos import scan_repos
from mac_reborn.scanners.runtimes import scan_runtimes
from mac_reborn.scanners.secrets import scan_secrets_inventory
from mac_reborn.scanners.system import scan_system
from mac_reborn.user_config import load_user_config


def run_full_scan(
    *,
    home: Path | None = None,
    workspace_roots: list[Path] | None = None,
    repo_max_depth: int = 3,
    include_preferences: bool = True,
    export_configs: bool = True,
    config_path: Path | None = None,
) -> dict[str, Any]:
    """Run all read-only scanners and return the unified manifest dictionary."""
    raw_home = (home or Path.home()).expanduser()
    home_dir = raw_home.resolve()
    ucfg = load_user_config(home=raw_home, explicit_path=config_path)

    repos_data = scan_repos(home=home_dir, workspace_roots=workspace_roots, max_depth=repo_max_depth)
    dotfiles_data = scan_dotfiles(home=home_dir, ignore_launch_agents=ucfg["ignore_launch_agents"])
    annotate_launch_agent_dependencies(
        dotfiles_data["launch_agents"],
        repo_paths=[r["path"] for r in repos_data["repos"]],
        workspace_roots=repos_data["workspace_roots"],
    )

    ai_data = scan_ai_and_editors(home=raw_home, export_configs=export_configs)
    clash_data = scan_clash(home=raw_home, export_configs=export_configs)
    net_data = scan_network_and_fonts(home=raw_home, export_configs=export_configs)
    browser_exts = scan_browser_extensions(home=raw_home)

    exported_configs: list[dict[str, Any]] = []
    if export_configs:
        exported_configs.extend(
            collect_exportable_configs(
                home=raw_home,
                extra_configs=ucfg["extra_configs"],
                ignore_scripts=ucfg["ignore_scripts"],
                ignore_launch_agents=ucfg["ignore_launch_agents"],
            )
        )
        exported_configs.extend(ai_data.pop("exported_configs", []))
        exported_configs.extend(clash_data.pop("exported_configs", []))
        exported_configs.extend(net_data.pop("exported_configs", []))
    else:
        ai_data.pop("exported_configs", None)
        clash_data.pop("exported_configs", None)
        net_data.pop("exported_configs", None)

    secrets_inv = scan_secrets_inventory(home=home_dir, workspace_roots=workspace_roots)
    secrets_inv["clash_profiles"] = clash_data.pop("sensitive_profiles", [])

    return {
        "schema_version": "1.3",
        "generator": f"mac-reborn/{__version__}",
        "scanned_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "user_config": {
            "source_path": portable_path(ucfg["source_path"], home=raw_home) if ucfg["source_path"] else None,
            "post_steps": ucfg["post_steps"],
        },
        "system": scan_system(home=home_dir),
        "packages": scan_packages(home=home_dir, ignore_apps=ucfg["ignore_apps"]),
        "runtimes": scan_runtimes(home=home_dir),
        "repos": repos_data,
        "dotfiles": dotfiles_data,
        "ai_and_editors": ai_data,
        "browser_extensions": browser_exts,
        "clash": clash_data,
        "network_and_fonts": net_data,
        "exported_configs": exported_configs,
        "secrets_inventory": secrets_inv,
        "preferences": scan_preferences() if include_preferences else [],
    }
