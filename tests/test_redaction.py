from __future__ import annotations

import unittest
from pathlib import Path

from mac_reborn.redaction import (
    portable_path,
    redact_command_args,
    redact_env_map,
    redact_text_content,
    scrub_git_url,
)


class RedactionTests(unittest.TestCase):
    def test_portable_path(self) -> None:
        home = Path("/Users/alice")
        self.assertEqual(portable_path("/Users/alice/Workspace/app", home=home), "~/Workspace/app")
        self.assertEqual(portable_path("/Users/alice", home=home), "~")
        self.assertEqual(portable_path("/Applications/Xcode.app", home=home), "/Applications/Xcode.app")

    def test_scrub_git_url_strips_http_credentials(self) -> None:
        cleaned, redacted = scrub_git_url("https://alice:ghp_secret123@github.com/acme/app.git")
        self.assertEqual(cleaned, "https://github.com/acme/app.git")
        self.assertTrue(redacted)

        cleaned2, redacted2 = scrub_git_url("https://oauth2:tok@gitlab.example.com:8443/team/repo.git")
        self.assertEqual(cleaned2, "https://gitlab.example.com:8443/team/repo.git")
        self.assertTrue(redacted2)

    def test_scrub_git_url_preserves_clean_urls(self) -> None:
        ssh_url = "git@github.com:liaotuo/mac-reborn.git"
        self.assertEqual(scrub_git_url(ssh_url), (ssh_url, False))

        https_url = "https://github.com/liaotuo/mac-reborn.git"
        self.assertEqual(scrub_git_url(https_url), (https_url, False))

    def test_redact_env_map(self) -> None:
        home = Path("/Users/alice")
        env = {
            "OPENAI_API_KEY": "sk-12345",
            "GITHUB_TOKEN": "ghp_999",
            "DB_PASSWORD": "pw",
            "PATH": "/Users/alice/bin:/usr/bin",
            "LOG_LEVEL": "info",
        }
        redacted = redact_env_map(env, home=home)
        self.assertEqual(redacted["OPENAI_API_KEY"], "<REDACTED>")
        self.assertEqual(redacted["GITHUB_TOKEN"], "<REDACTED>")
        self.assertEqual(redacted["DB_PASSWORD"], "<REDACTED>")
        self.assertEqual(redacted["LOG_LEVEL"], "info")
        self.assertNotIn("sk-12345", str(redacted))

    def test_redact_command_args(self) -> None:
        home = Path("/Users/alice")
        args = [
            "/Users/alice/bin/daemon",
            "--token",
            "supersecret",
            "--api-key=abc123",
            "--config",
            "/Users/alice/.config/app.json",
        ]
        cleaned = redact_command_args(args, home=home)
        self.assertEqual(cleaned[0], "$HOME/bin/daemon")
        self.assertEqual(cleaned[1:3], ["--token", "<REDACTED>"])
        self.assertEqual(cleaned[3], "--api-key=<REDACTED>")
        self.assertEqual(cleaned[5], "$HOME/.config/app.json")
        self.assertNotIn("supersecret", " ".join(cleaned))
        self.assertNotIn("abc123", " ".join(cleaned))

    def test_redact_text_content(self) -> None:
        home = Path("/Users/alice")
        raw = "\n".join(
            [
                'export PATH="/Users/alice/bin:$PATH"',
                'export OPENAI_API_KEY="sk-proj-1234567890abcdef123456"',
                'export PROXY_URL="https://alice:topsecret@proxy.example.com:8080"',
                'export REF_KEY="$OTHER_VAR"',
                "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig",
                "-----BEGIN OPENSSH PRIVATE KEY-----",
                "b3BlbnNzaC1rZXktdjE=",
                "-----END OPENSSH PRIVATE KEY-----",
                "alias ll='ls -la'",
            ]
        ) + "\n"

        cleaned, count = redact_text_content(raw, home=home)
        self.assertGreaterEqual(count, 4)
        self.assertIn('export PATH="$HOME/bin:$PATH"', cleaned)
        self.assertIn('export REF_KEY="$OTHER_VAR"', cleaned)
        self.assertIn("alias ll='ls -la'", cleaned)
        self.assertIn("https://proxy.example.com:8080", cleaned)
        self.assertNotIn("sk-proj-1234567890abcdef123456", cleaned)
        self.assertNotIn("topsecret", cleaned)
        self.assertNotIn("eyJhbGciOiJIUzI1NiJ9", cleaned)
        self.assertNotIn("b3BlbnNzaC1rZXktdjE=", cleaned)


if __name__ == "__main__":
    unittest.main()
