from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


@dataclass(frozen=True)
class CmdResult:
    ok: bool
    stdout: str
    stderr: str
    returncode: int


def command_exists(name: str) -> bool:
    return shutil.which(name) is not None


def run_cmd(
    args: Sequence[str],
    *,
    timeout: float = 15.0,
    cwd: Path | str | None = None,
) -> CmdResult:
    """Run a read-only command safely, never raising on non-zero exit or timeout."""
    try:
        proc = subprocess.run(
            list(args),
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return CmdResult(
            ok=proc.returncode == 0,
            stdout=proc.stdout.strip(),
            stderr=proc.stderr.strip(),
            returncode=proc.returncode,
        )
    except FileNotFoundError:
        return CmdResult(ok=False, stdout="", stderr=f"command not found: {args[0]}", returncode=127)
    except subprocess.TimeoutExpired:
        return CmdResult(ok=False, stdout="", stderr=f"timeout after {timeout}s", returncode=124)
    except OSError as exc:
        return CmdResult(ok=False, stdout="", stderr=str(exc), returncode=1)
