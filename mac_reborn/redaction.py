from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

SENSITIVE_KEY_PATTERN = re.compile(
    r"(?:key|token|secret|pass(?:word)?|auth|cookie|cred(?:ential)?|private|bearer|api_?key|jwt|session)",
    re.IGNORECASE,
)

# Inline credential flags often seen in LaunchAgent args or CLI flags
INLINE_SECRET_ARG_PATTERN = re.compile(
    r"(--?(?:token|api[-_]?key|password|secret|auth|bearer)[=\s]+)([^\s'\"]+)",
    re.IGNORECASE,
)


def portable_path(path: str | Path, home: Path | None = None) -> str:
    """Convert an absolute path inside $HOME to a portable `~/...` path."""
    raw_home = (home or Path.home()).expanduser()
    resolved_home = raw_home.resolve()
    raw = str(path)
    p = Path(raw).expanduser()

    candidates = [p]
    try:
        # Resolve parent symlinks (e.g. macOS /var -> /private/var) without dereferencing leaf symlink
        candidates.append(p.parent.resolve() / p.name if p.name else p.resolve())
    except OSError:
        pass

    for cand in candidates:
        for base in (raw_home, resolved_home):
            try:
                rel = cand.relative_to(base)
                return "~" if str(rel) == "." else f"~/{rel.as_posix()}"
            except ValueError:
                continue

    return raw


def scrub_git_url(url: str) -> tuple[str, bool]:
    """Strip embedded credentials (user:token@host) from HTTP(S) Git remote URLs.

    SSH URLs like `git@github.com:org/repo.git` are preserved untouched.
    Returns `(cleaned_url, was_redacted)`.
    """
    raw = url.strip()
    if not raw:
        return raw, False
    if "://" not in raw:
        # SCP-style SSH URL (git@github.com:user/repo.git) has no embedded secret
        return raw, False

    parsed = urlsplit(raw)
    if parsed.username is None and parsed.password is None:
        return raw, False

    # Reconstruct netloc without userinfo
    host = parsed.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    netloc = f"{host}:{parsed.port}" if parsed.port else host
    cleaned = urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment))
    return cleaned, True


def redact_env_map(env: dict[str, str], home: Path | None = None) -> dict[str, str]:
    """Redact values whose keys look sensitive, and normalize $HOME in safe values."""
    result: dict[str, str] = {}
    for key, value in env.items():
        val_str = str(value)
        if SENSITIVE_KEY_PATTERN.search(key):
            result[key] = "<REDACTED>"
        else:
            result[key] = portable_path(val_str, home=home) if home and str(home) in val_str else val_str
    return result


def redact_command_args(args: list[str], home: Path | None = None) -> list[str]:
    """Sanitize CLI arguments from LaunchAgents without losing structure."""
    home_dir = (home or Path.home()).resolve()
    home_str = str(home_dir)
    sanitized: list[str] = []
    redact_next = False

    for arg in args:
        if redact_next:
            sanitized.append("<REDACTED>")
            redact_next = False
            continue

        lower = arg.lower()
        if lower in {"--token", "--api-key", "--apikey", "--password", "--secret", "--auth", "-p"}:
            sanitized.append(arg)
            redact_next = True
            continue

        if "=" in arg:
            k, _ = arg.split("=", 1)
            if SENSITIVE_KEY_PATTERN.search(k):
                sanitized.append(f"{k}=<REDACTED>")
                continue

        cleaned = INLINE_SECRET_ARG_PATTERN.sub(r"\1<REDACTED>", arg)
        if home_str in cleaned:
            cleaned = cleaned.replace(home_str, "$HOME")
        sanitized.append(cleaned)

    return sanitized
