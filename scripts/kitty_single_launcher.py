#!/usr/bin/env python3
"""kitty_single_launcher.py - open one kitty terminal running a command (§ki).

Receives the command typed into the colored command overlay and opens a single
kitty terminal in the resolved working directory, running that command with
``--hold`` so the output stays visible.

Usage example:
    python3 scripts/kitty_single_launcher.py --command "ls -la"
    python3 scripts/kitty_single_launcher.py --command ls --cwd /tmp --dry-run
"""

from __future__ import annotations

import sys

try:  # Support both package-style and direct-script execution.
    from . import launcher_common  # type: ignore
except ImportError:
    import os

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import launcher_common


def build_launch_plans(
    command: str,
    cwd: str,
    *,
    skip_clean_git_for_commands: set[str] | None = None,
    logger=None,
) -> list[dict]:
    """Return the single launch plan for the resolved directory.

    Args:
        command: Shell command to run in the terminal.
        cwd: Resolved working directory.
        skip_clean_git_for_commands: User-configured executable basenames that
            should run only in repositories with pending Git changes.
        logger: Optional centralized launcher logger for filtering decisions.

    Returns:
        A one-element list of ``{"cwd", "command"}`` plans, or an empty list
        when the configured command targets a clean Git repository.
    """
    if (
        launcher_common.command_uses_clean_git_filter(
            command,
            skip_clean_git_for_commands,
        )
        and launcher_common.is_git_repository(cwd)
        and launcher_common.git_worktree_is_clean(cwd, logger)
    ):
        if logger:
            logger.info("Skipping terminal for clean Git worktree: %s", cwd)
        return []
    return [{"cwd": cwd, "command": command}]


def main() -> int:
    """CLI entry point."""
    return launcher_common.run_launcher("kitty_single_launcher", build_launch_plans)


if __name__ == "__main__":
    sys.exit(main())
