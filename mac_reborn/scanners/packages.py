from __future__ import annotations

import plistlib
from pathlib import Path
from typing import Any

from mac_reborn.models import command_exists, run_cmd


def _read_app_bundle_info(app_path: Path) -> dict[str, Any]:
    info_plist = app_path / "Contents" / "Info.plist"
    bundle_id = None
    version = None
    if info_plist.is_file():
        try:
            with info_plist.open("rb") as fh:
                data = plistlib.load(fh)
            bundle_id = data.get("CFBundleIdentifier")
            version = data.get("CFBundleShortVersionString") or data.get("CFBundleVersion")
        except Exception:
            pass
    has_mas_receipt = (app_path / "Contents" / "_MASReceipt" / "receipt").is_file()
    return {
        "name": app_path.name,
        "bundle_id": bundle_id,
        "version": str(version) if version is not None else None,
        "app_store_receipt": has_mas_receipt,
    }


def _scan_applications(app_dirs: list[Path], cask_names: set[str]) -> list[dict[str, Any]]:
    apps: list[dict[str, Any]] = []
    seen: set[str] = set()
    normalized_casks = {c.lower().replace("-", "").replace("_", "") for c in cask_names}

    for directory in app_dirs:
        if not directory.is_dir():
            continue
        try:
            entries = sorted(directory.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for entry in entries:
            if not entry.name.endswith(".app") or not entry.is_dir():
                continue
            if entry.name in seen:
                continue
            seen.add(entry.name)
            info = _read_app_bundle_info(entry)
            stem_norm = entry.stem.lower().replace(" ", "").replace("-", "").replace("_", "")
            if info["app_store_receipt"]:
                source = "app_store"
            elif stem_norm in normalized_casks or any(
                c and (c in stem_norm or stem_norm in c) for c in normalized_casks if len(c) >= 4
            ):
                source = "homebrew_cask_likely"
            else:
                source = "manual_or_direct"
            info["source_hint"] = source
            info["location"] = str(directory)
            apps.append(info)
    return apps


def scan_packages(home: Path | None = None) -> dict[str, Any]:
    """Scan Homebrew taps/formulae/casks, Brewfile dump, mas apps, and /Applications."""
    home_dir = (home or Path.home()).resolve()
    brew_available = command_exists("brew")

    taps: list[str] = []
    formulae: list[str] = []
    casks: list[str] = []
    brewfile_text = ""

    if brew_available:
        taps_res = run_cmd(["brew", "tap"], timeout=15)
        if taps_res.ok and taps_res.stdout:
            taps = [line.strip() for line in taps_res.stdout.splitlines() if line.strip()]

        # Use --installed-on-request (leaves) so Brewfile stays clean & minimal
        leaves_res = run_cmd(["brew", "leaves", "--installed-on-request"], timeout=20)
        if not leaves_res.ok:
            leaves_res = run_cmd(["brew", "leaves"], timeout=20)
        if leaves_res.ok and leaves_res.stdout:
            formulae = [line.strip() for line in leaves_res.stdout.splitlines() if line.strip()]

        casks_res = run_cmd(["brew", "list", "--cask"], timeout=20)
        if casks_res.ok and casks_res.stdout:
            casks = [line.strip() for line in casks_res.stdout.splitlines() if line.strip()]

        dump_res = run_cmd(["brew", "bundle", "dump", "--file=-"], timeout=30)
        if dump_res.ok and dump_res.stdout:
            brewfile_text = dump_res.stdout + "\n"

    mas_apps: list[dict[str, str]] = []
    if command_exists("mas"):
        mas_res = run_cmd(["mas", "list"], timeout=15)
        if mas_res.ok and mas_res.stdout:
            for line in mas_res.stdout.splitlines():
                parts = line.strip().split(None, 1)
                if len(parts) == 2:
                    mas_apps.append({"id": parts[0], "name": parts[1].strip()})

    app_dirs = [Path("/Applications"), home_dir / "Applications"]
    applications = _scan_applications(app_dirs, set(casks))

    return {
        "homebrew": {
            "installed": brew_available,
            "taps": taps,
            "formulae_leaves": formulae,
            "casks": casks,
            "brewfile": brewfile_text,
        },
        "mas_apps": mas_apps,
        "applications": applications,
    }
