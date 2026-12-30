from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path
from typing import Any

from mac_reborn.renderers.bootstrap_md import render_bootstrap_md
from mac_reborn.renderers.prompt_md import render_prompt_md
from mac_reborn.renderers.secrets_md import render_secrets_md
from mac_reborn.renderers.verify_sh import render_verify_sh


def write_blueprint(manifest: dict[str, Any], out_dir: Path) -> list[Path]:
    """Write the complete Agent-executable blueprint directory and return created file paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    # Extract Brewfile text and exported config contents out of manifest.json so JSON stays compact & diffable
    manifest_copy = copy.deepcopy(manifest)
    brewfile_text = manifest_copy.get("packages", {}).get("homebrew", {}).pop("brewfile", "")

    exported_entries = manifest_copy.get("exported_configs", [])
    configs_dir = out_dir / "configs"
    if exported_entries:
        if configs_dir.exists():
            shutil.rmtree(configs_dir)
        configs_dir.mkdir(parents=True, exist_ok=True)
        for entry in exported_entries:
            content = entry.pop("content", None)
            if content is None:
                continue
            target = configs_dir / entry["export_relpath"]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            if entry.get("executable"):
                target.chmod(0o755)
            written.append(target)
    elif configs_dir.exists():
        shutil.rmtree(configs_dir)

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest_copy, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    written.append(manifest_path)

    if brewfile_text:
        brewfile_path = out_dir / "Brewfile"
        brewfile_path.write_text(brewfile_text, encoding="utf-8")
        written.append(brewfile_path)

    repos_path = out_dir / "repos.json"
    repos_path.write_text(
        json.dumps(manifest_copy.get("repos", {}), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    written.append(repos_path)

    bootstrap_path = out_dir / "BOOTSTRAP.md"
    bootstrap_path.write_text(
        render_bootstrap_md(manifest_copy, has_brewfile=bool(brewfile_text)),
        encoding="utf-8",
    )
    written.append(bootstrap_path)

    prompt_path = out_dir / "PROMPT.md"
    prompt_path.write_text(render_prompt_md(manifest_copy), encoding="utf-8")
    written.append(prompt_path)

    secrets_path = out_dir / "SECRETS_CHECKLIST.md"
    secrets_path.write_text(render_secrets_md(manifest_copy), encoding="utf-8")
    written.append(secrets_path)

    verify_path = out_dir / "verify.sh"
    verify_path.write_text(render_verify_sh(manifest_copy), encoding="utf-8")
    verify_path.chmod(0o755)
    written.append(verify_path)

    return written
