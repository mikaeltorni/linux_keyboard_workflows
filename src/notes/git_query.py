"""Shared best-effort Git query for the notes status views."""

from __future__ import annotations

import subprocess
import sys
from typing import Callable

# Cap a single Git lookup so a stuck subprocess cannot freeze a worker.
GIT_TIMEOUT_SECONDS = 1.0


def run_git(
    runner: Callable[..., subprocess.CompletedProcess[str]],
    repo_dir: str,
    args: list[str],
    *,
    timeout: float = GIT_TIMEOUT_SECONDS,
) -> str:
    """Run one Git command and return its stripped output, best effort.

    Parameters: runner - subprocess runner (injectable for tests); repo_dir -
        working directory; args - arguments after ``git``; timeout - seconds
        before the command is abandoned.
    Returns: stripped stdout, or ``""`` on a non-zero exit, timeout or error.
    """
    # Traces use stderr because command-line callers write data to stdout.
    print(
        f"runner={object.__repr__(runner)}, repo_dir={repo_dir!r}, "
        f"args={args!r}, timeout={timeout!r}",
        file=sys.stderr,
    )
    try:
        completed = runner(
            ["git", *args],
            cwd=repo_dir,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout,
        )
        output = "" if completed.returncode != 0 else (completed.stdout or "").strip()
    except Exception:
        output = ""
    print(f"output_chars={len(output)}", file=sys.stderr)
    return output
