from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from mac_reborn.renderers.bootstrap_md import render_bootstrap_md
from mac_reborn.renderers.verify_sh import render_verify_sh
from mac_reborn.scanners.browsers import scan_browser_extensions
from mac_reborn.scanners.clash import scan_clash
from mac_reborn.scanners.configs import collect_exportable_configs
from mac_reborn.scanners.dotfiles import annotate_launch_agent_dependencies
from mac_reborn.user_config import load_user_config


class V04FeatureTests(unittest.TestCase):
    def test_user_config_yaml_and_extra_configs_and_ignores(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".config").mkdir()
            (home / ".config" / "mac-reborn.yml").write_text(
                "\n".join(
                    [
                        "extra_configs:",
                        "  - ~/.config/custom-app.json",
                        "ignore_scripts:",
                        "  - old-script.sh",
                        "ignore_apps:",
                        "  - Unused.app",
                        "ignore_launch_agents:",
                        "  - com.old.agent",
                        "post_steps:",
                        "  - repo: ~/Workspace/gemini-host-bridge",
                        "    command: bash install.sh",
                        "    note: Register LaunchAgent daemon",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            (home / ".config" / "custom-app.json").write_text(
                json.dumps({"endpoint": "https://api.example.com", "api_key": "sk-secret1234567890abcdef"}),
                encoding="utf-8",
            )
            scripts_dir = home / "scripts"
            scripts_dir.mkdir()
            (scripts_dir / "old-script.sh").write_text("#!/bin/sh\necho old\n", encoding="utf-8")
            (scripts_dir / "keep.sh").write_text("#!/bin/sh\necho keep\n", encoding="utf-8")

            cfg = load_user_config(home=home)
            self.assertEqual(cfg["extra_configs"], ["~/.config/custom-app.json"])
            self.assertEqual(cfg["ignore_scripts"], ["old-script.sh"])
            self.assertEqual(len(cfg["post_steps"]), 1)
            self.assertEqual(cfg["post_steps"][0]["command"], "bash install.sh")

            exported = collect_exportable_configs(
                home=home,
                extra_configs=cfg["extra_configs"],
                ignore_scripts=cfg["ignore_scripts"],
                ignore_launch_agents=cfg["ignore_launch_agents"],
            )
            by_rel = {e["export_relpath"]: e for e in exported}
            self.assertIn("scripts/scripts/keep.sh", by_rel)
            self.assertNotIn("scripts/scripts/old-script.sh", by_rel)
            self.assertIn("custom/.config/custom-app.json", by_rel)
            self.assertNotIn("sk-secret1234567890abcdef", by_rel["custom/.config/custom-app.json"]["content"])
            self.assertIn("<REDACTED>", by_rel["custom/.config/custom-app.json"]["content"])

    def test_browser_extensions_scanner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            ext_dir = (
                home
                / "Library"
                / "Application Support"
                / "Google"
                / "Chrome"
                / "Default"
                / "Extensions"
                / "abcdefghijklmnop"
                / "1.2.3_0"
            )
            (ext_dir / "_locales" / "en").mkdir(parents=True)
            (ext_dir / "manifest.json").write_text(
                json.dumps({"name": "__MSG_extName__", "version": "1.2.3"}),
                encoding="utf-8",
            )
            (ext_dir / "_locales" / "en" / "messages.json").write_text(
                json.dumps({"extName": {"message": "Demo Extension"}}),
                encoding="utf-8",
            )

            exts = scan_browser_extensions(home=home)
            self.assertIn("chrome", exts)
            self.assertEqual(exts["chrome"][0]["name"], "Demo Extension")
            self.assertEqual(exts["chrome"][0]["id"], "abcdefghijklmnop")

    def test_launch_agent_dependency_warnings(self) -> None:
        agents = [
            {
                "label": "com.lt.tts",
                "program_arguments": ["$HOME/Workspace/voice-clone-test/edge-tts/.venv/bin/uvicorn"],
            },
            {
                "label": "com.lt.bridge",
                "program_arguments": ["/usr/bin/python3", "$HOME/.local/share/gemini-host-bridge/daemon.py"],
            },
            {
                "label": "com.lt.clean",
                "program_arguments": ["$HOME/Workspace/mac-reborn/run.sh"],
            },
        ]
        annotate_launch_agent_dependencies(
            agents,
            repo_paths=["~/Workspace/mac-reborn"],
            workspace_roots=["~/Workspace"],
        )
        self.assertIn("dependency_warnings", agents[0])
        self.assertEqual(len(agents[0]["dependency_warnings"]), 2)
        self.assertIn("dependency_warnings", agents[1])
        self.assertNotIn("dependency_warnings", agents[2])

    def test_clash_phase_05_ordering_and_phased_verify_sh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            clash_dir = home / "Library" / "Application Support" / "io.github.clash-verge-rev.clash-verge-rev"
            clash_dir.mkdir(parents=True)
            (clash_dir / "config.yaml").write_text("mixed-port: 7897\n", encoding="utf-8")

            clash_data = scan_clash(home=home, export_configs=False)
            self.assertEqual(clash_data["mixed_port"], 7897)

            manifest = {
                "generator": "mac-reborn/0.4.0",
                "scanned_at": "2026-12-30T06:00:00Z",
                "user_config": {"post_steps": [{"repo": "~/Workspace/demo", "command": "bash install.sh"}]},
                "system": {"product_version": "15.4", "arch": "arm64"},
                "packages": {
                    "homebrew": {"installed": True, "taps": [], "formulae_leaves": ["git"], "casks": []},
                    "mas_apps": [],
                    "applications": [],
                    "input_methods": [
                        {"name": "WeType.app", "bundle_id": "com.tencent.wetype", "version": "3.0", "location": "/Library/Input Methods"}
                    ],
                },
                "runtimes": {"node": {"active_version": "v24.0.0", "package_managers": {"npm": "11"}}},
                "repos": {"workspace_roots": ["~/Workspace"], "count": 0, "repos": [], "attention_needed": []},
                "dotfiles": {"shell_and_rc": [], "xdg_config_entries": [], "skills_symlinks": [], "launch_agents": []},
                "clash": clash_data,
                "exported_configs": [{"source_path": "~/.zshrc", "export_relpath": "dotfiles/.zshrc", "category": "dotfile", "redacted_lines": 0}],
            }

            md = render_bootstrap_md(manifest, has_brewfile=False)
            self.assertIn("Phase 0.5 — Proxy & Clash Rules", md)
            self.assertLess(md.index("Phase 0.5 — Proxy & Clash Rules"), md.index("Phase 1 — Homebrew"))
            self.assertIn("export http_proxy=http://127.0.0.1:7897", md)
            self.assertIn("WeType.app", md)
            self.assertIn("reborn-progress.json", md)
            self.assertIn("bash install.sh", md)

            verify_src = render_verify_sh(manifest)
            verify_file = home / "verify.sh"
            verify_file.write_text(verify_src, encoding="utf-8")
            res = subprocess.run(["bash", "-n", str(verify_file)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            self.assertIn("--phase", verify_src)
            self.assertIn("WeType.app", verify_src)
            self.assertIn("127.0.0.1 7897", verify_src)


if __name__ == "__main__":
    unittest.main()
