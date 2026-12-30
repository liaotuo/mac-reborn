from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from mac_reborn.audit import audit_blueprint
from mac_reborn.redaction import redact_json_data
from mac_reborn.scanners.ai_tools import scan_ai_and_editors
from mac_reborn.scanners.clash import scan_clash
from mac_reborn.scanners.network import scan_network_and_fonts


class V03FeatureTests(unittest.TestCase):
    def test_redact_json_data_nested(self) -> None:
        home = Path("/Users/alice")
        data = {
            "apiKey": "sk-proj-1234567890abcdef123456",
            "mcpServers": {
                "demo": {
                    "command": "/Users/alice/bin/mcp",
                    "env": {"AUTH_TOKEN": "secret-tok", "NORMAL_VAR": "ok"},
                }
            },
        }
        cleaned, count = redact_json_data(data, home=home)
        self.assertGreaterEqual(count, 2)
        self.assertEqual(cleaned["apiKey"], "<REDACTED>")
        self.assertEqual(cleaned["mcpServers"]["demo"]["command"], "$HOME/bin/mcp")
        self.assertEqual(cleaned["mcpServers"]["demo"]["env"]["AUTH_TOKEN"], "<REDACTED>")
        self.assertEqual(cleaned["mcpServers"]["demo"]["env"]["NORMAL_VAR"], "ok")

    def test_clash_scanner_exports_rules_and_strips_proxies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            clash_dir = home / "Library" / "Application Support" / "io.github.clash-verge-rev.clash-verge-rev"
            profiles_dir = clash_dir / "profiles"
            profiles_dir.mkdir(parents=True)

            (clash_dir / "dns_config.yaml").write_text("enable: true\nnameserver:\n  - 223.5.5.5\n", encoding="utf-8")
            (clash_dir / "config.yaml").write_text("mixed-port: 7897\nsecret: my-controller-secret\n", encoding="utf-8")
            (clash_dir / "profiles.yaml").write_text(
                "\n".join(
                    [
                        "current: Llocal1",
                        "items:",
                        "- uid: Merge",
                        "  type: merge",
                        "  file: Merge.yaml",
                        "- uid: Script",
                        "  type: script",
                        "  file: Script.js",
                        "- uid: Rsub1",
                        "  type: remote",
                        "  name: MyAirport",
                        "  file: Rsub1.yaml",
                        "  url: https://sub.example.com/api/v1/client/subscribe?token=SUPERSECRET",
                        "- uid: Llocal1",
                        "  type: local",
                        "  name: SelfHost",
                        "  file: Llocal1.yaml",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            (profiles_dir / "Merge.yaml").write_text("prepend-rules:\n  - DOMAIN-SUFFIX,openai.com,PROXY\n", encoding="utf-8")
            (profiles_dir / "Script.js").write_text("function main(config) { return config; }\n", encoding="utf-8")
            (profiles_dir / "Rsub1.yaml").write_text("proxies:\n  - {name: hk, password: sub-password-123}\n", encoding="utf-8")
            (profiles_dir / "Llocal1.yaml").write_text(
                "\n".join(
                    [
                        "proxies:",
                        "  - name: vps-reality",
                        "    type: vless",
                        "    server: 1.2.3.4",
                        "    uuid: 11111111-2222-3333-4444-555555555555",
                        "    password: super-secret-hy2-password",
                        "    reality-opts:",
                        "      public-key: secret-pubkey-xyz",
                        "      short-id: abcd1234",
                        "rules:",
                        "  - DOMAIN-SUFFIX,github.com,PROXY",
                        "  - GEOIP,CN,DIRECT",
                        "  - MATCH,PROXY",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            res = scan_clash(home=home, export_configs=True)
            self.assertTrue(res["detected"])
            serialized = str(res)
            # Zero credentials / subscription URLs / UUIDs leaked!
            self.assertNotIn("SUPERSECRET", serialized)
            self.assertNotIn("sub-password-123", serialized)
            self.assertNotIn("super-secret-hy2-password", serialized)
            self.assertNotIn("11111111-2222-3333-4444-555555555555", serialized)
            self.assertNotIn("my-controller-secret", serialized)

            by_rel = {e["export_relpath"]: e["content"] for e in res["exported_configs"]}
            self.assertIn("clash/dns_config.yaml", by_rel)
            self.assertIn("clash/profiles/Merge.yaml", by_rel)
            self.assertIn("clash/profiles/Script.js", by_rel)
            self.assertIn("clash/extracted-rules-Llocal1.yaml", by_rel)
            self.assertIn("DOMAIN-SUFFIX,github.com,PROXY", by_rel["clash/extracted-rules-Llocal1.yaml"])
            self.assertNotIn("vps-reality", by_rel["clash/extracted-rules-Llocal1.yaml"])
            self.assertEqual(len(res["sensitive_profiles"]), 2)

    def test_ai_and_editors_scanner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".claude" / "rules").mkdir(parents=True)
            (home / ".claude" / "CLAUDE.md").write_text("# My Rules\nBe concise.\n", encoding="utf-8")
            (home / ".claude" / "rules" / "style.md").write_text("Use Python stdlib.\n", encoding="utf-8")
            (home / ".claude" / "settings.json").write_text(
                json.dumps({"env": {"ANTHROPIC_API_KEY": "sk-ant-1234567890abcdef123456"}, "theme": "dark"}),
                encoding="utf-8",
            )
            (home / ".claude.json").write_text(
                json.dumps({"mcpServers": {"fetch": {"command": "uvx", "args": ["mcp-server-fetch"]}}}),
                encoding="utf-8",
            )
            (home / ".codex").mkdir()
            (home / ".codex" / "config.toml").write_text(
                'model = "gpt-5"\n[mcp_servers.context7]\ncommand = "npx"\nurl = "https://mcp.example.com"\n',
                encoding="utf-8",
            )

            res = scan_ai_and_editors(home=home, export_configs=True)
            self.assertNotIn("sk-ant-1234567890abcdef123456", str(res))
            names = {(s["source"], s["name"]) for s in res["mcp_servers"]}
            self.assertIn(("claude_code", "fetch"), names)
            self.assertIn(("codex", "context7"), names)

            rels = {e["export_relpath"] for e in res["exported_configs"]}
            self.assertIn("ai/claude/CLAUDE.md", rels)
            self.assertIn("ai/claude/rules/style.md", rels)
            self.assertIn("ai/claude/settings.json", rels)
            self.assertIn("ai/codex/config.toml", rels)

    def test_network_and_fonts_scanner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".ssh").mkdir()
            (home / ".ssh" / "config").write_text(
                f"Host dev\n  HostName 10.0.0.5\n  User alice\n  IdentityFile {home}/.ssh/id_ed25519\n",
                encoding="utf-8",
            )
            fonts = home / "Library" / "Fonts"
            fonts.mkdir(parents=True)
            (fonts / "JetBrainsMono-Regular.ttf").write_bytes(b"font")
            (fonts / "JetBrainsMono-Bold.ttf").write_bytes(b"font")

            hosts_file = home / "etc_hosts"
            hosts_file.write_text("127.0.0.1 localhost\n10.0.0.99 my-dev.local\n", encoding="utf-8")

            res = scan_network_and_fonts(home=home, export_configs=True, hosts_path=hosts_file)
            self.assertEqual(res["ssh_hosts"], ["dev"])
            self.assertEqual(res["custom_etc_hosts"], ["10.0.0.99 my-dev.local"])
            self.assertEqual(res["user_font_families"], ["JetBrainsMono"])
            self.assertEqual(len(res["exported_configs"]), 1)
            self.assertIn("$HOME/.ssh/id_ed25519", res["exported_configs"][0]["content"])

    def test_audit_blueprint_catches_leaks_and_passes_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bp = Path(tmp) / "bp"
            (bp / "configs" / "clash").mkdir(parents=True)
            (bp / "BOOTSTRAP.md").write_text("# Clean\nNo secrets here.\n", encoding="utf-8")
            (bp / "configs" / "clash" / "rules.yaml").write_text("secret: <REDACTED>\nrules:\n  - GEOIP,CN,DIRECT\n", encoding="utf-8")
            self.assertEqual(audit_blueprint(bp), [])

            # Inject a Clash credential leak and a GitHub token
            (bp / "configs" / "clash" / "bad.yaml").write_text("password: leaked-pass\n", encoding="utf-8")
            (bp / "configs" / "leaked.txt").write_text("token = ghp_1234567890abcdefghijklmno\n", encoding="utf-8")
            findings = audit_blueprint(bp)
            errors = [f for f in findings if f["severity"] == "error"]
            self.assertGreaterEqual(len(errors), 2)


if __name__ == "__main__":
    unittest.main()
