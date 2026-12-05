"""Invoke the shared Kitty/OpenRouter Qwen conventional-commit generator."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Callable

_SUBJECT_RE = re.compile(
    r"^(?:feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)"
    r"(?:\([a-zA-Z0-9._/-]+\))?!?: .{1,100}$"
)


class CommitMessageError(RuntimeError):
    """Raised when the required shared Qwen generator cannot return a subject."""


class OpenRouterCommitMessageGenerator:
    """Generate one commit subject through ``kitty-terminal-description``."""

    def __init__(
        self,
        *,
        timeout: float = 30.0,
        executable_resolver: Callable[[str], str | None] = shutil.which,
        runner=subprocess.run,
    ):
        self.timeout = max(float(timeout), 1.0)
        self._resolve = executable_resolver
        self._runner = runner

    def generate(self, worktree: str | os.PathLike[str], diff: str) -> str:
        """Send ``diff`` to the installed shared CLI and validate its subject."""
        executable = self._resolve("kitty-terminal-description")
        if not executable:
            raise CommitMessageError(
                "kitty-terminal-description is not installed; run its installer first"
            )
        try:
            result = self._runner(
                [
                    executable,
                    "commit-message",
                    "--project-path",
                    str(Path(worktree)),
                ],
                input=diff,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise CommitMessageError(f"Qwen commit-message request failed: {error}") from error
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "Qwen request failed").strip()
            raise CommitMessageError(detail[:300])
        subject = (result.stdout or "").strip()
        if "\n" in subject or not _SUBJECT_RE.fullmatch(subject):
            raise CommitMessageError("Qwen returned an invalid conventional commit subject")
        return subject
