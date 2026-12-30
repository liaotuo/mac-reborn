from __future__ import annotations

import datetime
import plistlib
from pathlib import Path
from typing import Any

from mac_reborn.models import command_exists, run_cmd


def _classify_app_usage(app_path: Path, now: datetime.datetime | None = None) -> tuple[str | None, str]:
    """Read Spotlight kMDItemLastUsedDate via mdls to classify active vs stale apps."""
    res = run_cmd(["mdls", "-name", "kMDItemLastUsedDate", "-raw", str(app_path)], timeout=4)
    if not res.ok or not res.stdout or res.stdout == "(null)":
        return None, "unknown"
    # Example output: "2026-12-30 05:45:51 +0000"
    raw = res.stdout.strip()
    try:
        dt = datetime.datetime.strptime(raw, "%Y-%m-%d %H:%M:%S %z")
        ref = now or datetime.datetime.now(datetime.timezone.utc)
        days = (ref - dt).days
        if days <= 30:
            tier = "active"
        elif days <= 90:
            tier = "occasional"
        else:
            tier = "stale"
        return dt.date().isoformat(), tier
    except ValueError:
        return None, "unknown"


def _read_app_bundle_info(app_path: Path) -> dict[str, Any]:
    info_plist = app_path / "Contents" / "Info.plist"
    bundle_id = None
    version = None
    feed_url = None
    if info_plist.is_file():
        try:
            with info_plist.open("rb") as fh:
                data = plistlib.load(fh)
            bundle_id = data.get("CFBundleIdentifier")
            version = data.get("CFBundleShortVersionString") or data.get("CFBundleVersion")
            feed_url = data.get("SUFeedURL")
        except Exception:
            pass
    has_mas_receipt = (app_path / "Contents" / "_MASReceipt" / "receipt").is_file()
    last_used, usage_tier = _classify_app_usage(app_path)
    return {
        "name": app_path.name,
        "bundle_id": bundle_id,
        "version": str(version) if version is not None else None,
        "app_store_receipt": has_mas_receipt,
        "feed_url": str(feed_url) if isinstance(feed_url, str) and feed_url.startswith("http") else None,
        "last_used_at": last_used,
        "usage_tier": usage_tier,
    }


# Apple built-in apps in /Applications that come preinstalled with macOS
BUILTIN_APPLE_BUNDLE_IDS = {
    "com.apple.Safari",
    "com.apple.Mail",
    "com.apple.Notes",
    "com.apple.Reminders",
    "com.apple.Calendar",
    "com.apple.Music",
    "com.apple.TV",
    "com.apple.Photos",
    "com.apple.Maps",
    "com.apple.Messages",
    "com.apple.FaceTime",
    "com.apple.Preview",
    "com.apple.TextEdit",
    "com.apple.Calculator",
    "com.apple.Dictionary",
    "com.apple.FontBook",
    "com.apple.Home",
    "com.apple.News",
    "com.apple.Podcasts",
    "com.apple.Stocks",
    "com.apple.VoiceMemos",
    "com.apple.Weather",
    "com.apple.Books",
    "com.apple.AppStore",
    "com.apple.SystemSettings",
    "com.apple.Passwords",
}


def _scan_input_methods(home: Path) -> list[dict[str, Any]]:
    """Scan third-party macOS Input Methods in /Library/Input Methods and ~/Library/Input Methods."""
    methods: list[dict[str, Any]] = []
    seen: set[str] = set()
    for directory in (Path("/Library/Input Methods"), home / "Library" / "Input Methods"):
        if not directory.is_dir():
            continue
        try:
            entries = sorted(directory.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for entry in entries:
            if not entry.name.endswith(".app") or not entry.is_dir() or entry.name in seen:
                continue
            seen.add(entry.name)
            info = _read_app_bundle_info(entry)
            if info.get("bundle_id") and str(info["bundle_id"]).startswith("com.apple."):
                continue
            methods.append(
                {
                    "name": entry.name,
                    "bundle_id": info.get("bundle_id"),
                    "version": info.get("version"),
                    "location": str(directory),
                }
            )
    return methods


def _scan_applications(
    app_dirs: list[Path],
    cask_names: set[str],
    ignore_apps: set[str] | None = None,
) -> list[dict[str, Any]]:
    apps: list[dict[str, Any]] = []
    seen: set[str] = set()
    ignored = {a.lower() for a in (ignore_apps or set())}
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
            if entry.name in seen or entry.name.lower() in ignored or entry.stem.lower() in ignored:
                continue
            seen.add(entry.name)
            info = _read_app_bundle_info(entry)
            if info.get("bundle_id") in BUILTIN_APPLE_BUNDLE_IDS:
                continue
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


def scan_packages(
    home: Path | None = None,
    *,
    ignore_apps: list[str] | None = None,
) -> dict[str, Any]:
    """Scan Homebrew taps/formulae/casks, Brewfile dump, mas apps, /Applications, and Input Methods."""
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

        leaves_res = run_cmd(["brew", "leaves", "--installed-on-request"], timeout=20)
        if not leaves_res.ok:
            leaves_res = run_cmd(["brew", "leaves"], timeout=20)
        if leaves_res.ok and leaves_res.stdout:
            formulae = [line.strip() for line in leaves_res.stdout.splitlines() if line.strip()]

        casks_res = run_cmd(["brew", "list", "--cask"], timeout=20)
        if casks_res.ok and casks_res.stdout:
            casks = [line.strip() for line in casks_res.stdout.splitlines() if line.strip()]

        dump_res = run_cmd(
            [
                "brew",
                "bundle",
                "dump",
                "--file=-",
                "--no-npm",
                "--no-uv",
                "--no-cargo",
                "--no-go",
                "--no-vscode",
            ],
            timeout=30,
        )
        if not dump_res.ok:
            # Fallback for older Homebrew versions that do not support the --no-* dump flags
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
    applications = _scan_applications(app_dirs, set(casks), set(ignore_apps or []))
    input_methods = _scan_input_methods(home_dir)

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
        "input_methods": input_methods,
    }
