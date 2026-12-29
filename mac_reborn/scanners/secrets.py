from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from mac_reborn.redaction import portable_path
from mac_reborn.scanners.repos import SKIP_DIR_NAMES, discover_workspace_roots

# Known sensitive locations: we ONLY record path metadata (never read contents!).
KNOWN_SECRET_LOCATIONS: list[tuple[str, str, str]] = [
    (".ssh", "ssh_keys", "Password manager or encrypted age archive (chmod 700/600 on restore)"),
    (".gnupg", "gpg_keys", "Encrypted age archive or offline backup"),
    (".kube", "kubernetes_config", "Encrypted age archive or regenerate from cluster admin"),
    (".aws", "cloud_credentials", "Password manager or regenerate IAM / SSO"),
    (".aliyun", "cloud_credentials", "Password manager or re-run `aliyun configure`"),
    (".config/gh", "github_cli_auth", "Re-run `gh auth login` on the new Mac (no need to copy token)"),
    (".secrets", "local_secrets", "Encrypted age archive or password manager"),
    (".npmrc", "registry_auth", "Check for auth tokens; restore via password manager if present"),
    (".netrc", "credentials", "Password manager or encrypted age archive"),
]

SECRET_FILENAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    ".env.staging",
}

SECRET_EXTENSIONS = {
    ".p12",
    ".pfx",
    ".jks",
    ".keystore",
    ".mobileprovision",
    ".pem",
    ".p8",
    ".cer",
}


def scan_secrets_inventory(
    home: Path | None = None,
    workspace_roots: list[Path] | None = None,
    max_depth: int = 4,
) -> dict[str, Any]:
    """Inventory paths of sensitive files that require encrypted backup.

    SECURITY INVARIANT: This scanner NEVER opens or reads the contents of any secret file.
    """
    home_dir = (home or Path.home()).resolve()
    home_items: list[dict[str, Any]] = []

    for rel, category, recommendation in KNOWN_SECRET_LOCATIONS:
        path = home_dir / rel
        if not path.exists():
            continue
        entry: dict[str, Any] = {
            "path": f"~/{rel}",
            "category": category,
            "kind": "directory" if path.is_dir() else "file",
            "recommendation": recommendation,
        }
        if path.is_dir():
            try:
                entry["entries"] = sorted(
                    p.name for p in path.iterdir() if not p.name.startswith(".DS_Store")
                )[:30]
            except OSError:
                entry["entries"] = []
        home_items.append(entry)

    # Scan workspace roots for local `.env*` and signing artifacts (filenames ONLY!)
    workspace_secrets: list[dict[str, str]] = []
    roots = discover_workspace_roots(home_dir, workspace_roots)
    for root in roots:
        root_depth = len(root.parts)
        for current, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
            curr_path = Path(current)
            depth = len(curr_path.parts) - root_depth
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIR_NAMES)
            if depth > max_depth:
                dirnames[:] = []
                continue

            for fname in sorted(filenames):
                lower = fname.lower()
                ext = Path(fname).suffix.lower()
                if lower in SECRET_FILENAMES or (
                    lower.startswith(".env.") and not lower.endswith((".example", ".sample", ".template"))
                ):
                    workspace_secrets.append(
                        {
                            "path": portable_path(curr_path / fname, home=home_dir),
                            "category": "workspace_env",
                        }
                    )
                elif ext in SECRET_EXTENSIONS:
                    workspace_secrets.append(
                        {
                            "path": portable_path(curr_path / fname, home=home_dir),
                            "category": "signing_or_cert",
                        }
                    )

    return {
        "note": "Path inventory only — mac-reborn never reads or stores secret file contents.",
        "home_secrets": home_items,
        "workspace_secrets": workspace_secrets,
    }
