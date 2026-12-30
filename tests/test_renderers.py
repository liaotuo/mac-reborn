from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from mac_reborn.renderers import diff_manifests, format_diff, write_blueprint


def _sample_manifest() -> dict:
    return {
        "schema_version": "1.0",
        "generator": "mac-reborn/0.1.0",
        "scanned_at": "2026-12-29T04:00:00Z",
        "system": {
            "os": "macOS",
            "product_version": "15.4",
            "build_version": "24E248",
            "arch": "arm64",
            "chip": "Apple M4",
            "memory_gb": 32,
            "rosetta_installed": True,
            "shell": "/bin/zsh",
            "oh_my_zsh": True,
            "xcode_select_path": "/Applications/Xcode.app/Contents/Developer",
            "xcode_version": "Xcode 16.3",
            "git_global": {"user_name": "Alice", "user_email": "alice@example.com", "default_branch": "main"},
        },
        "packages": {
            "homebrew": {
                "installed": True,
                "taps": ["homebrew/bundle"],
                "formulae_leaves": ["git", "ripgrep", "age"],
                "casks": ["orbstack"],
                "brewfile": 'tap "homebrew/bundle"\nbrew "git"\nbrew "ripgrep"\ncask "orbstack"\n',
            },
            "mas_apps": [],
            "applications": [
                {
                    "name": "OrbStack.app",
                    "bundle_id": "dev.kdrag0n.MacVirt",
                    "version": "1.9",
                    "app_store_receipt": False,
                    "source_hint": "homebrew_cask_likely",
                    "location": "/Applications",
                },
                {
                    "name": "CustomTool.app",
                    "bundle_id": "com.example.custom",
                    "version": "2.0",
                    "app_store_receipt": False,
                    "source_hint": "manual_or_direct",
                    "location": "/Applications",
                },
            ],
        },
        "runtimes": {
            "node": {
                "active_version": "v24.0.0",
                "managers": {"fnm": ["v24.0.0"]},
                "package_managers": {"npm": "11.0.0", "pnpm": "10.0.0"},
                "global_npm_packages": ["typescript@5.8.0"],
            },
            "python": {
                "python3_version": "Python 3.12.0",
                "uv_version": "uv 0.6.0",
                "uv_tools": ["ruff v0.9.0"],
                "pipx_packages": [],
                "pyenv_versions": [],
            },
            "other": {"go": "go version go1.24.0 darwin/arm64", "gh": "gh version 2.68.0"},
            "rust_toolchains": [],
            "android": {"sdk_path": "~/Dev/android-sdk", "adb_version": "Android Debug Bridge 35.0", "avd_dir": "~/Dev/android-avd", "avds": ["Pixel_API_35"]},
            "containers": {"orbstack": "Version: 1.9"},
        },
        "repos": {
            "workspace_roots": ["~/Workspace"],
            "count": 1,
            "repos": [
                {
                    "path": "~/Workspace/demo",
                    "origin": "git@github.com:alice/demo.git",
                    "remotes": {"origin": "git@github.com:alice/demo.git"},
                    "branch": "main",
                    "is_linked_worktree": False,
                    "dirty_files": 2,
                    "unpushed_commits": 1,
                    "credentials_redacted": False,
                    "needs_backup_attention": True,
                }
            ],
            "attention_needed": ["~/Workspace/demo"],
        },
        "dotfiles": {
            "shell_and_rc": [{"path": "~/.zshrc", "is_symlink": False, "target": None}],
            "xdg_config_entries": ["git", "gh"],
            "script_dirs": {"~/bin": ["helper"]},
            "ai_agent_dirs": ["~/.claude"],
            "skills_symlinks": [
                {"link": "~/.claude/skills/my-skill", "target": "~/Workspace/vault/Skills/my-skill", "broken": False}
            ],
            "launch_agents": [
                {
                    "file": "~/Library/LaunchAgents/com.alice.job.plist",
                    "label": "com.alice.job",
                    "program_arguments": ["$HOME/bin/helper"],
                    "disabled": False,
                }
            ],
        },
        "exported_configs": [
            {
                "category": "dotfile",
                "source_path": "~/.zshrc",
                "export_relpath": "dotfiles/.zshrc",
                "redacted_lines": 1,
                "executable": False,
                "content": 'export PATH="$HOME/bin:$PATH"\nexport MY_TOKEN=<REDACTED>\n',
            }
        ],
        "secrets_inventory": {
            "note": "Path inventory only",
            "home_secrets": [
                {
                    "path": "~/.ssh",
                    "category": "ssh_keys",
                    "kind": "directory",
                    "entries": ["id_ed25519", "config"],
                    "recommendation": "Encrypted age archive",
                }
            ],
            "workspace_secrets": [{"path": "~/Workspace/demo/.env", "category": "workspace_env"}],
        },
        "preferences": [
            {"domain": "com.apple.dock", "key": "autohide", "value": "1", "description": "Auto-hide Dock"}
        ],
    }


class RendererTests(unittest.TestCase):
    def test_write_blueprint_and_verify_script_syntax(self) -> None:
        manifest = _sample_manifest()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "blueprint"
            written = write_blueprint(manifest, out)
            top_names = {p.name for p in written if p.parent == out}
            self.assertEqual(
                top_names,
                {
                    "manifest.json",
                    "Brewfile",
                    "repos.json",
                    "BOOTSTRAP.md",
                    "PROMPT.md",
                    "SECRETS_CHECKLIST.md",
                    "verify.sh",
                },
            )
            self.assertTrue((out / "configs" / "dotfiles" / ".zshrc").is_file())
            prompt_text = (out / "PROMPT.md").read_text(encoding="utf-8")
            self.assertIn("BOOTSTRAP.md", prompt_text)
            self.assertIn("verify.sh", prompt_text)

            # Brewfile & exported config content should be split out of manifest.json
            parsed_manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
            self.assertNotIn("brewfile", parsed_manifest["packages"]["homebrew"])
            self.assertNotIn("content", parsed_manifest["exported_configs"][0])

            bootstrap = (out / "BOOTSTRAP.md").read_text(encoding="utf-8")
            self.assertIn("[HUMAN CHECKPOINT]", bootstrap)
            self.assertIn("Pre-Migration Warning", bootstrap)
            self.assertIn("~/Workspace/demo", bootstrap)
            self.assertIn("CustomTool.app", bootstrap)
            self.assertIn("ln -sfn", bootstrap)
            self.assertIn("configs/dotfiles/.zshrc", bootstrap)

            secrets_md = (out / "SECRETS_CHECKLIST.md").read_text(encoding="utf-8")
            self.assertIn("~/.ssh", secrets_md)
            self.assertIn("~/Workspace/demo/.env", secrets_md)
            self.assertIn("age -p", secrets_md)

            # Verify generated bash script has valid syntax
            res = subprocess.run(["bash", "-n", str(out / "verify.sh")], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, msg=res.stderr)

    def test_diff_manifests(self) -> None:
        old = _sample_manifest()
        new = _sample_manifest()
        new["packages"]["homebrew"]["formulae_leaves"] = ["git", "ripgrep", "fd"]
        new["repos"]["repos"].append({"path": "~/Workspace/new-repo"})

        changes = diff_manifests(old, new)
        self.assertEqual(changes["homebrew_formulae"]["added"], ["fd"])
        self.assertEqual(changes["homebrew_formulae"]["removed"], ["age"])
        self.assertEqual(changes["repos"]["added"], ["~/Workspace/new-repo"])

        formatted = format_diff(changes)
        self.assertIn("+ fd", formatted)
        self.assertIn("- age", formatted)


if __name__ == "__main__":
    unittest.main()
