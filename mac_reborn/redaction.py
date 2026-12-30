from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

SENSITIVE_KEY_PATTERN = re.compile(
    r"(?:key|token|secret|pass(?:word)?|auth|cookie|cred(?:ential)?|private|bearer|api_?key|jwt|session|uuid|short[-_]?id|public[-_]?key|subscription|webdav)",
    re.IGNORECASE,
)

# Inline credential flags often seen in LaunchAgent args or CLI flags
INLINE_SECRET_ARG_PATTERN = re.compile(
    r"(--?(?:token|api[-_]?key|password|secret|auth|bearer)[=\s]+)([^\s'\"]+)",
    re.IGNORECASE,
)

# Shell/config key=value assignments with sensitive names
ASSIGNMENT_SECRET_PATTERN = re.compile(
    r"^(\s*(?:export\s+)?[A-Za-z_][A-Za-z0-9_.-]*(?:KEY|TOKEN|SECRET|PASS|PASSWORD|AUTH|COOKIE|CREDENTIAL|APIKEY|PRIVATE)[A-Za-z0-9_.-]*\s*[:=]\s*)(.+)$",
    re.IGNORECASE,
)

# Well-known token/key prefixes anywhere in a line
KNOWN_TOKEN_PATTERN = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{16,}|xox[baprs]-[A-Za-z0-9-]{12,}|AIza[0-9A-Za-z_-]{20,}|AKIA[0-9A-Z]{16}|LTAI[0-9A-Za-z]{12,})\b"
)

# Authorization header patterns (Bearer / Basic)
AUTH_HEADER_PATTERN = re.compile(
    r"(\b(?:Bearer|Basic)\s+)([A-Za-z0-9._~+/-]+=*)",
    re.IGNORECASE,
)

# Embedded credentials inside URLs (http(s)://user:pass@host)
URL_WITH_CREDS_PATTERN = re.compile(
    r"https?://[^\s'\"`<>@]+:[^\s'\"`<>@]+@[^\s'\"`<>]+"
)

PRIVATE_KEY_BEGIN_PATTERN = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
PRIVATE_KEY_END_PATTERN = re.compile(r"-----END [A-Z0-9 ]*PRIVATE KEY-----")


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
        return raw, False

    parsed = urlsplit(raw)
    if parsed.username is None and parsed.password is None:
        return raw, False

    host = parsed.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    netloc = f"{host}:{parsed.port}" if parsed.port else host
    cleaned = urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment))
    return cleaned, True


def _home_variants(home: Path | None) -> list[str]:
    raw = str((home or Path.home()).expanduser())
    resolved = str((home or Path.home()).expanduser().resolve())
    return [v for v in dict.fromkeys([raw, resolved]) if v and v != "/"]


def redact_env_map(env: dict[str, str], home: Path | None = None) -> dict[str, str]:
    """Redact values whose keys look sensitive, and normalize $HOME in safe values."""
    variants = _home_variants(home)
    result: dict[str, str] = {}
    for key, value in env.items():
        val_str = str(value)
        if SENSITIVE_KEY_PATTERN.search(key):
            result[key] = "<REDACTED>"
        else:
            for h in variants:
                if h in val_str:
                    val_str = val_str.replace(h, "$HOME")
            result[key] = val_str
    return result


def redact_command_args(args: list[str], home: Path | None = None) -> list[str]:
    """Sanitize CLI arguments from LaunchAgents without losing structure."""
    variants = _home_variants(home)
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
        cleaned = KNOWN_TOKEN_PATTERN.sub("<REDACTED>", cleaned)
        for h in variants:
            if h in cleaned:
                cleaned = cleaned.replace(h, "$HOME")
        sanitized.append(cleaned)

    return sanitized


def redact_text_content(text: str, home: Path | None = None) -> tuple[str, int]:
    """Sanitize a text config/script for portable export.

    Redacts secret assignments, known token prefixes, auth headers, URL credentials,
    and private key blocks, and replaces `$HOME` paths with `$HOME`.
    Returns `(sanitized_text, redacted_line_count)`.
    """
    raw_home = str((home or Path.home()).expanduser())
    resolved_home = str((home or Path.home()).expanduser().resolve())
    home_variants = [v for v in dict.fromkeys([raw_home, resolved_home]) if v and v != "/"]

    out_lines: list[str] = []
    redacted_count = 0
    in_private_key = False

    for line in text.splitlines():
        if PRIVATE_KEY_BEGIN_PATTERN.search(line):
            in_private_key = True
            redacted_count += 1
            out_lines.append("# <REDACTED PRIVATE KEY BLOCK>")
            continue
        if in_private_key:
            if PRIVATE_KEY_END_PATTERN.search(line):
                in_private_key = False
            continue

        updated = line
        line_redacted = False

        # Skip comment-only lines for assignment checks, still scrub known tokens
        stripped = updated.lstrip()
        if not stripped.startswith("#"):
            m = ASSIGNMENT_SECRET_PATTERN.match(updated)
            if m:
                val = m.group(2).strip()
                # Preserve pure variable indirection like $OTHER_VAR or empty values
                if val and not re.fullmatch(r'["\']?\$\{?[A-Za-z_][A-Za-z0-9_]*\}?["\']?', val):
                    updated = f"{m.group(1)}<REDACTED>"
                    line_redacted = True

        if URL_WITH_CREDS_PATTERN.search(updated):
            def _scrub_match(match: re.Match[str]) -> str:
                cleaned_url, _ = scrub_git_url(match.group(0))
                return cleaned_url

            new_val = URL_WITH_CREDS_PATTERN.sub(_scrub_match, updated)
            if new_val != updated:
                updated = new_val
                line_redacted = True

        for pat, repl in (
            (KNOWN_TOKEN_PATTERN, "<REDACTED>"),
            (AUTH_HEADER_PATTERN, r"\1<REDACTED>"),
            (INLINE_SECRET_ARG_PATTERN, r"\1<REDACTED>"),
        ):
            new_val = pat.sub(repl, updated)
            if new_val != updated:
                updated = new_val
                line_redacted = True

        for h in home_variants:
            if h in updated:
                updated = updated.replace(h, "$HOME")

        # Strip trailing spaces/tabs so exported configs pass `git diff --check`
        updated = updated.rstrip(" \t")

        if line_redacted:
            redacted_count += 1
        out_lines.append(updated)

    while out_lines and out_lines[-1] == "":
        out_lines.pop()
    trailing = "\n" if (text.endswith("\n") and out_lines) else ""
    return "\n".join(out_lines) + trailing, redacted_count


def redact_json_data(obj: Any, home: Path | None = None) -> tuple[Any, int]:
    """Recursively redact sensitive keys/values inside parsed JSON while preserving valid structure."""
    variants = _home_variants(home)
    redacted_count = 0

    def _walk(node: Any, parent_key: str = "") -> Any:
        nonlocal redacted_count
        if isinstance(node, dict):
            out: dict[str, Any] = {}
            for k, v in node.items():
                key_str = str(k)
                if SENSITIVE_KEY_PATTERN.search(key_str) and not isinstance(v, (dict, list, bool)) and v is not None:
                    if str(v).strip() and str(v).strip() != "<REDACTED>":
                        out[key_str] = "<REDACTED>"
                        redacted_count += 1
                        continue
                out[key_str] = _walk(v, parent_key=key_str)
            return out
        if isinstance(node, list):
            return [_walk(item, parent_key=parent_key) for item in node]
        if isinstance(node, str):
            val = node
            changed = False
            if URL_WITH_CREDS_PATTERN.search(val):
                val = URL_WITH_CREDS_PATTERN.sub(lambda m: scrub_git_url(m.group(0))[0], val)
                changed = True
            for pat, repl in (
                (KNOWN_TOKEN_PATTERN, "<REDACTED>"),
                (AUTH_HEADER_PATTERN, r"\1<REDACTED>"),
                (INLINE_SECRET_ARG_PATTERN, r"\1<REDACTED>"),
            ):
                new_v = pat.sub(repl, val)
                if new_v != val:
                    val = new_v
                    changed = True
            for h in variants:
                if h in val:
                    val = val.replace(h, "$HOME")
            if changed:
                redacted_count += 1
            return val
        return node

    return _walk(obj), redacted_count
