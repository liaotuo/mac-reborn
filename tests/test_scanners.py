from __future__ import annotations

import plistlib
import subprocess
import tempfile
import unittest
from pathlib import Path

from mac_reborn.scanners.dotfiles import scan_dotfiles
from mac_reborn.scanners.repos import scan_repos
from mac_reborn.scanners.secrets import scan_secrets_inventory


class ScannerFixtureTests(unittest.TestCase):
    def test_scan_repos_detects_dirty_and_scrubs_token(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            ws = home / "Workspace"
            repo = ws / "demo-app"
            repo.mkdir(parents=True)

            subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
            subprocess.run(
                ["git", "remote", "add", "origin", "https://user:ghp_topsecret@github.com/acme/demo-app.git"],
                cwd=repo,
                check=True,
                capture_output=True,
            )
            (repo / "README.md").write_text("hello\n", encoding="utf-8")

            # Nested child repo inside a parent workspace repo should also be discovered
            nested = repo / "sub-service"
            nested.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=nested, check=True, capture_output=True)
            subprocess.run(
                ["git", "remote", "add", "origin", "git@github.com:acme/sub-service.git"],
                cwd=nested,
                check=True,
                capture_output=True,
            )

            # Nested node_modules should be skipped even if it has fake .git
            nm = ws / "node_modules" / "fake-pkg"
            (nm / ".git").mkdir(parents=True)

            res = scan_repos(home=home, workspace_roots=[ws])
            self.assertEqual(res["count"], 2)
            by_path = {r["path"]: r for r in res["repos"]}
            self.assertIn("~/Workspace/demo-app/sub-service", by_path)
            item = by_path["~/Workspace/demo-app"]
            self.assertEqual(item["origin"], "https://github.com/acme/demo-app.git")
            self.assertTrue(item["credentials_redacted"])
            self.assertEqual(item["dirty_files"], 2)
            self.assertTrue(item["needs_backup_attention"])
            self.assertNotIn("ghp_topsecret", str(res))

    def test_scan_secrets_never_exposes_contents(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            ssh_dir = home / ".ssh"
            ssh_dir.mkdir()
            (ssh_dir / "id_ed25519").write_text("PRIVATE_KEY_DO_NOT_LEAK", encoding="utf-8")

            ws = home / "Workspace" / "proj"
            ws.mkdir(parents=True)
            (ws / ".env").write_text("API_SECRET=ULTRA_SECRET_VALUE", encoding="utf-8")
            (ws / ".env.example").write_text("API_SECRET=placeholder", encoding="utf-8")
            (ws / "release.keystore").write_bytes(b"KEYSTORE_BYTES")

            inv = scan_secrets_inventory(home=home, workspace_roots=[home / "Workspace"])
            serialized = str(inv)

            self.assertNotIn("PRIVATE_KEY_DO_NOT_LEAK", serialized)
            self.assertNotIn("ULTRA_SECRET_VALUE", serialized)
            self.assertNotIn("KEYSTORE_BYTES", serialized)

            home_paths = [x["path"] for x in inv["home_secrets"]]
            self.assertIn("~/.ssh", home_paths)

            ws_paths = [x["path"] for x in inv["workspace_secrets"]]
            self.assertIn("~/Workspace/proj/.env", ws_paths)
            self.assertIn("~/Workspace/proj/release.keystore", ws_paths)
            self.assertNotIn("~/Workspace/proj/.env.example", ws_paths)

    def test_scan_dotfiles_symlinks_and_launch_agents(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".zshrc").write_text("export FOO=bar\n", encoding="utf-8")
            target = home / "Workspace" / "vault" / "Skills" / "demo"
            target.mkdir(parents=True)
            skills_dir = home / ".claude" / "skills"
            skills_dir.mkdir(parents=True)
            (skills_dir / "demo").symlink_to(target)

            la_dir = home / "Library" / "LaunchAgents"
            la_dir.mkdir(parents=True)
            plist_data = {
                "Label": "com.example.sync",
                "ProgramArguments": [str(home / "bin" / "sync"), "--token", "secret-val"],
                "RunAtLoad": True,
                "EnvironmentVariables": {
                    "MY_SECRET_TOKEN": "should-not-appear",
                    "APP_HOME": str(home / "app"),
                },
            }
            with (la_dir / "com.example.sync.plist").open("wb") as fh:
                plistlib.dump(plist_data, fh)

            res = scan_dotfiles(home=home)
            self.assertEqual(len(res["skills_symlinks"]), 1)
            self.assertEqual(res["skills_symlinks"][0]["link"], "~/.claude/skills/demo")
            self.assertEqual(res["skills_symlinks"][0]["target"], "~/Workspace/vault/Skills/demo")
            self.assertFalse(res["skills_symlinks"][0]["broken"])

            self.assertEqual(len(res["launch_agents"]), 1)
            la = res["launch_agents"][0]
            self.assertEqual(la["label"], "com.example.sync")
            self.assertNotIn("secret-val", str(la))
            self.assertNotIn("should-not-appear", str(la))
            self.assertEqual(la["environment_variables"]["MY_SECRET_TOKEN"], "<REDACTED>")


if __name__ == "__main__":
    unittest.main()
