from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from mac_reborn.redaction import (
    KNOWN_TOKEN_PATTERN,
    PRIVATE_KEY_BEGIN_PATTERN,
    URL_WITH_CREDS_PATTERN,
)

# Clash proxy credential lines that should never appear unredacted inside configs/clash/
CLASH_LEAK_PATTERN = re.compile(
    r"^\s*(?:password|uuid|private-key|short-id|secret)\s*:[ \t]+(?!<REDACTED>|\"<REDACTED>\"|'<REDACTED>'|\"\"|''|null|~|\s*$)(.+)$",
    re.IGNORECASE,
)

FORBIDDEN_FILENAMES = {
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "age-key.txt",
    "restic-password",
    ".env",
    ".env.local",
    ".env.production",
    ".npmrc",
    ".netrc",
}


def audit_blueprint(blueprint_dir: Path) -> list[dict[str, Any]]:
    """Audit a generated blueprint directory for leaked tokens, private keys, Clash secrets, or trailing whitespace."""
    findings: list[dict[str, Any]] = []
    root = blueprint_dir.expanduser().resolve()
    if not root.is_dir():
        return [{"severity": "error", "file": str(root), "line": 0, "message": "Blueprint directory does not exist"}]

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if path.name in FORBIDDEN_FILENAMES:
            findings.append(
                {
                    "severity": "error",
                    "file": rel,
                    "line": 0,
                    "message": f"Sensitive filename `{path.name}` should not be inside blueprint",
                }
            )
            continue

        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue

        is_clash = rel.startswith("configs/clash/")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if PRIVATE_KEY_BEGIN_PATTERN.search(line):
                findings.append(
                    {"severity": "error", "file": rel, "line": lineno, "message": "Private key block detected"}
                )
            if KNOWN_TOKEN_PATTERN.search(line):
                findings.append(
                    {"severity": "error", "file": rel, "line": lineno, "message": "Known API token prefix detected"}
                )
            if URL_WITH_CREDS_PATTERN.search(line):
                findings.append(
                    {"severity": "error", "file": rel, "line": lineno, "message": "Embedded credentials in URL detected"}
                )
            if is_clash and not line.lstrip().startswith("#") and CLASH_LEAK_PATTERN.match(line):
                findings.append(
                    {
                        "severity": "error",
                        "file": rel,
                        "line": lineno,
                        "message": "Unredacted Clash credential field detected",
                    }
                )
            if line.endswith((" ", "\t")):
                findings.append(
                    {"severity": "warn", "file": rel, "line": lineno, "message": "Trailing whitespace"}
                )

    return findings
