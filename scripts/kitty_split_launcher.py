#!/usr/bin/env python3
"""kitty_split_launcher.py - split project fan-out between cca and ca (§ks)."""

from __future__ import annotations

import os
import sys

try:  # Support both package-style and direct-script execution.
    from . import launcher_common  # type: ignore
    from .kitty_multi_launcher import parse_command_and_exclusions  # type: ignore
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import launcher_common
    from kitty_multi_launcher import parse_command_and_exclusions


def _prefix_command(prefix: str, command: str) -> str:
    """Return ``command`` with the requested agent command prefix."""
    command = command.strip()
    if not command:
        return prefix
    return f"{prefix} {command}"


def build_launch_plans(
    command: str,
    cwd: str,
    *,
    skip_clean_git_for_commands: set[str] | None = None,
    logger=None,
) -> list[dict]:
    """Return split launch plans for git-repository subdirectories of ``cwd``.

    Only non-hidden subdirectories containing a ``.git`` entry are considered, so
    folders that merely group projects are never opened. Directories are sorted
    by name. The first half receive ``cca`` and the second half receive ``ca``.
    Project exclusions match ``§km``.

    ``skip_clean_git_for_commands`` and ``logger`` are accepted for the shared
    launcher contract. Split mode prefixes normal agent launch commands and
    therefore does not apply commit-only clean-tree filtering itself.
    """
    try:
        entries = sorted(os.scandir(cwd), key=lambda entry: entry.name)
    except OSError:
        return [{"cwd": cwd, "command": _prefix_command("cca", command)}]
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
    ]
    if not visible_entries:
        return [{"cwd": cwd, "command": _prefix_command("cca", command)}]

    split_at = len(subdirs) // 2
    plans = []
    for index, path in enumerate(subdirs):
        prefix = "cca" if index < split_at else "ca"
        plans.append({"cwd": path, "command": _prefix_command(prefix, command)})
    return plans


def main() -> int:
    """CLI entry point."""
    return launcher_common.run_launcher(
        "kitty_split_launcher",
        build_launch_plans,
        place_on_primary=True,
    )


if __name__ == "__main__":
    sys.exit(main())
