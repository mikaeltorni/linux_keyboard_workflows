#!/usr/bin/env python3
"""kitty_multi_launcher.py - open one kitty terminal per subfolder (§km).

Receives the command typed into the colored command overlay and opens one kitty
terminal for every immediate (non-hidden) subdirectory of the resolved working
directory that is a git repository (contains a ``.git`` entry), running the
command in each. Folders without ``.git`` merely group projects and are skipped,
so the command never runs inside directories that should not be touched. With a
projects folder containing four cloned repositories, ``ls`` opens four terminals
listing each project.

Usage example:
    python3 scripts/kitty_multi_launcher.py --command "ls"
    python3 scripts/kitty_multi_launcher.py --command ls --cwd ~/projects --dry-run
"""

from __future__ import annotations

import os
import re
import shlex
import sys

try:  # Support both package-style and direct-script execution.
    from . import launcher_common  # type: ignore
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import launcher_common


def parse_command_and_exclusions(
    command: str,
    project_names: set[str] | None = None,
) -> tuple[str, set[str]]:
    """Split spaced or compact project exclusions from a command."""
    command_text, separator, exclusion_text = command.partition(" -- ")
    if separator:
        try:
            exclusions = set(shlex.split(exclusion_text))
        except ValueError:
            exclusions = set(exclusion_text.split())
        return command_text.rstrip(), exclusions

    try:
        tokens = shlex.split(command)
    except ValueError:
        return command, set()
    known_projects = project_names or set()
    exclusions = {
        token[2:]
        for token in tokens
        if token.startswith("--") and token[2:] in known_projects
    }
    if not exclusions:
        return command, set()
    command_text = command
    for exclusion in exclusions:
        command_text = re.sub(
            rf"(?<!\S)--{re.escape(exclusion)}(?!\S)",
            "",
            command_text,
        )
    return command_text.strip(), exclusions


def build_launch_plans(
    command: str,
    cwd: str,
    *,
    skip_clean_git_for_commands: set[str] | None = None,
    logger=None,
) -> list[dict]:
    """Return one launch plan per non-hidden subdirectory of ``cwd``.

    Falls back to a single launch in ``cwd`` itself when it has no
    subdirectories, so the command is never silently dropped.

    Args:
        command: Shell command to run in each terminal.
        cwd: Resolved working directory whose subfolders are fanned out.
        skip_clean_git_for_commands: User-configured executable basenames that
            should run only in repositories with pending Git changes.
        logger: Optional centralized launcher logger for filtering decisions.

    Returns:
        A list of ``{"cwd", "command"}`` plans, sorted by directory name.
    """
    filter_clean = launcher_common.command_uses_clean_git_filter(
        command,
        skip_clean_git_for_commands,
    )

    def fallback_plan() -> list[dict]:
        """Return a cwd plan unless a configured clean repo suppresses it."""
        if (
            filter_clean
            and launcher_common.is_git_repository(cwd)
            and launcher_common.git_worktree_is_clean(cwd, logger)
        ):
            if logger:
                logger.info("Skipping terminal for clean Git worktree: %s", cwd)
            return []
        return [{"cwd": cwd, "command": command}]

    try:
        entries = sorted(os.scandir(cwd), key=lambda entry: entry.name)
    except OSError:
        return fallback_plan()
    visible_entries = [
        entry
        for entry in entries
        if entry.is_dir(follow_symlinks=False)
        and not entry.name.startswith(".")
        and launcher_common.is_git_repository(entry.path)
    ]
    command, exclusions = parse_command_and_exclusions(
        command,
        {entry.name for entry in visible_entries},
    )
    subdirs = [
        entry.path
        for entry in visible_entries
        if entry.name not in exclusions
        and not (
            filter_clean
            and launcher_common.git_worktree_is_clean(entry.path, logger)
        )
    ]
    if not visible_entries:
        return fallback_plan()
    if logger and filter_clean:
        skipped_count = len(visible_entries) - len(exclusions) - len(subdirs)
        logger.info("Skipped %d clean Git worktree(s)", max(0, skipped_count))
    return [{"cwd": path, "command": command} for path in subdirs]


def main() -> int:
    """CLI entry point."""
    return launcher_common.run_launcher(
        "kitty_multi_launcher",
        build_launch_plans,
        place_on_primary=True,
    )


if __name__ == "__main__":
    sys.exit(main())
