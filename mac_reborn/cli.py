from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from mac_reborn import __version__
from mac_reborn.renderers import diff_manifests, format_diff, write_blueprint
from mac_reborn.scanners import run_full_scan


def _cmd_scan(args: argparse.Namespace) -> int:
    workspace_roots = [Path(w) for w in args.workspace] if args.workspace else None
    manifest = run_full_scan(
        workspace_roots=workspace_roots,
        repo_max_depth=args.max_depth,
        include_preferences=not args.no_preferences,
        export_configs=not args.no_export_configs,
    )

    out_dir = Path(args.output).expanduser().resolve()
    written = write_blueprint(manifest, out_dir)

    pkgs = manifest["packages"]
    brew = pkgs["homebrew"]
    repos = manifest["repos"]
    dotfiles = manifest["dotfiles"]
    exported = manifest.get("exported_configs", [])
    redacted_total = sum(e.get("redacted_lines", 0) for e in exported)
    secrets = manifest["secrets_inventory"]

    print(f"mac-reborn v{__version__} — blueprint generated at: {out_dir}")
    print(
        f"  Packages : {len(brew['formulae_leaves'])} brew leaves, "
        f"{len(brew['casks'])} casks, {len(pkgs['applications'])} apps"
    )
    print(
        f"  Repos    : {repos['count']} git repos "
        f"({len(repos['attention_needed'])} need backup attention)"
    )
    print(
        f"  Dotfiles : {len(dotfiles['shell_and_rc'])} rc files, "
        f"{len(dotfiles['skills_symlinks'])} skills symlinks, "
        f"{len(dotfiles['launch_agents'])} LaunchAgents"
    )
    print(
        f"  Configs  : {len(exported)} sanitized files exported to configs/ "
        f"({redacted_total} sensitive lines redacted)"
    )
    print(
        f"  Secrets  : {len(secrets['home_secrets'])} home locations, "
        f"{len(secrets['workspace_secrets'])} workspace .env/signing files (paths only — never read)"
    )
    print("  Files    :")
    top_files = [p for p in written if p.parent == out_dir]
    for path in top_files:
        print(f"    - {path.name}")
    if exported:
        print(f"    - configs/ ({len(exported)} files)")
    print("")
    print("Security reminder: Keep this output in a PRIVATE repo or encrypted drive, never public Git.")
    return 0


def _cmd_diff(args: argparse.Namespace) -> int:
    old_path = Path(args.old).expanduser()
    new_path = Path(args.new).expanduser()
    old_data = json.loads(old_path.read_text(encoding="utf-8"))
    new_data = json.loads(new_path.read_text(encoding="utf-8"))

    changes = diff_manifests(old_data, new_data)
    if args.json:
        print(json.dumps(changes, indent=2, ensure_ascii=False))
    else:
        print(format_diff(changes))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mac-reborn",
        description="Zero-dependency macOS scanner that generates an AI-Agent-executable rebuild blueprint.",
    )
    parser.add_argument("--version", action="version", version=f"mac-reborn {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    scan_p = sub.add_parser(
        "scan",
        help="Read-only scan of the current Mac; writes manifest.json, Brewfile, BOOTSTRAP.md, SECRETS_CHECKLIST.md, and verify.sh",
    )
    scan_p.add_argument(
        "-o",
        "--output",
        default="./mac-blueprint",
        help="Output directory for generated blueprint files (default: ./mac-blueprint)",
    )
    scan_p.add_argument(
        "-w",
        "--workspace",
        action="append",
        help="Workspace directory to scan for Git repos & .env inventory (repeatable; defaults to ~/Workspace, ~/Code, ~/Projects, etc.)",
    )
    scan_p.add_argument(
        "--max-depth",
        type=int,
        default=3,
        help="Max directory depth when searching for Git repositories (default: 3)",
    )
    scan_p.add_argument(
        "--no-preferences",
        action="store_true",
        help="Skip scanning macOS defaults preferences",
    )
    scan_p.add_argument(
        "--no-export-configs",
        action="store_true",
        help="Do not export sanitized copies of dotfiles, personal scripts, and custom LaunchAgents to configs/",
    )
    scan_p.set_defaults(func=_cmd_scan)

    diff_p = sub.add_parser(
        "diff",
        help="Compare two manifest.json snapshots to inspect environment drift",
    )
    diff_p.add_argument("old", help="Older manifest.json path")
    diff_p.add_argument("new", help="Newer manifest.json path")
    diff_p.add_argument("--json", action="store_true", help="Output diff as JSON")
    diff_p.set_defaults(func=_cmd_diff)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))
