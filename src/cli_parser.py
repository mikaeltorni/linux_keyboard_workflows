"""Sibling module of src/cli.py (SRP split): parser.

The facade cli.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""

import argparse
from contextlib import redirect_stdout
import json
import os
import sys
from pathlib import Path
from typing import Any
from .base_component import BaseComponent
from .command_list_formatter import format_command_list
from .env_reference import (
    ENVIRONMENT_VARIABLES,
    environment_reference_payload,
    render_environment_reference,
)
from .fast_archive import run_fast_archive, run_fast_archive_test
from .notes.dupecheck_settings import (
    MAX_DUPECHECK_INTERVAL_SECONDS,
    MIN_DUPECHECK_INTERVAL_SECONDS,
    dupecheck_settings_path,
    read_dupecheck_interval,
    write_dupecheck_interval,
)
from .notes.agent_task_audit import format_conflicts
from .notes.agent_task_cli import audit_agent_tasks, conflicts_payload
from .notes.duplicate_cli import find_duplicate_clusters, format_clusters
from .notes.duplicate_detection import DEFAULT_THRESHOLD as DUPLICATE_THRESHOLD
from .notes.git_sync import (
    notes_git_config_path,
    read_notes_auto_push,
    write_notes_auto_push,
)
from .notes.in_progress_cli import (
    add_in_progress_note,
    mark_in_progress_done,
    mark_in_progress_transferred,
    register_project_for_path,
)
from .notes.taskbar_completion import complete_registered_task, request_registered_task_review
from .notes.tool_cli import add_note_for_agent, update_note_for_agent

import importlib as _importlib


def _facade():
    """Return the facade module src.cli (lazy import avoids a cycle).

    Parameters: none.
    Returns: the src.cli module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'cli')


def _impl_CLIArgumentsParser___init__(self, logger=None, bindings=None):
    """
    Prepare the CLI parser.

    Args:
        logger: Debug logger instance used for entry logs.
        bindings: Optional list of HotkeyBinding objects for 'pa ls' command.
    """
    super(_facade().CLIArgumentsParser, self).__init__(logger)
    self._bindings = bindings or []
    # Live map of subcommand name (including aliases) -> its own parser,
    # populated by _build_parser and used to render ``pa help <command>``.
    self._subcommands: dict[str, _facade().argparse.ArgumentParser] = {}
    self._parser = self._build_parser()
    self.log_entry("cli.py_CLIArgumentsParser.__init__", bindings_count=len(self._bindings))


def _impl_CLIArgumentsParser__build_parser(self):
    """Create argument parsers for every supported CLI form, including scoped completion.

    Parameters: self - CLI parser owner with the subcommand registry.
    Returns: the root argparse parser.
    """
    print(f"self={object.__repr__(self)}", file=_facade().sys.stderr)
    self.log_entry("cli.py__build_parser")
    parser = _facade().argparse.ArgumentParser(
        prog="pa",
        description="Phrase Automation - Hotkey interceptor for terminal commands",
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    # ``choices`` is the live name -> parser map argparse keeps for dispatch;
    # reusing it keeps ``pa help <command>`` in sync with every subcommand
    # (and alias) registered below without a second hand-kept list.
    self._subcommands = subparsers.choices
    _build_parser_0(self, subparsers)
    _build_parser_1(self, subparsers)
    note_update = _build_parser_2(self, subparsers)
    audit_agent_tasks = _build_parser_3(self, note_update, subparsers)
    mark_done = _build_parser_4(self, audit_agent_tasks, subparsers)
    add_project = _build_parser_5(self, mark_done, subparsers)
    _build_parser_6(self, add_project, parser)
    return parser


def _build_parser_0(self, subparsers):
    """Chunk 0 of _impl_CLIArgumentsParser__build_parser (extracted per SRP).

    Parameters: self, subparsers.
    Returns: None.
    """
    help_command = subparsers.add_parser(
        _facade().HELP_COMMAND,
        help="Show this command list, or one command's options (pa help env)",
    )
    help_command.add_argument(
        "topic",
        nargs="?",
        default=None,
        help="Command name to describe in detail; omit for the full command list",
    )

    # 'ls' subcommand to list available bindings
    subparsers.add_parser("ls", help="List available phrase automation commands")

    subparsers.add_parser(
        _facade().PROJECT_SHORTCUT_COMMAND,
        help="Print the configured shortcut for the current directory",
    )

    # Fast 7z archive of the current directory (see §za / §zt / §zw hotkeys).
    subparsers.add_parser(
        "fast-archive",
        help="Fast 7z-archive the current directory into a timestamped file "
        "in the parent directory",
    )
    subparsers.add_parser(
        "fast-archive-noworktrees",
        help="Fast 7z-archive the current directory, excluding .worktrees",
    )
    subparsers.add_parser(
        _facade().FAST_ARCHIVE_PARTIAL_COMMAND,
        help="Make a full first backup, then archive only changed folders and files",
    )
    subparsers.add_parser(
        "fast-archive-test",
        help="Integrity-test the archives produced for the current directory",
    )

    env_reference = subparsers.add_parser(
        _facade().ENV_COMMAND,
        help=(
            "List every environment variable phrase automation reads, "
            f"grouped by purpose ({len(_facade().ENVIRONMENT_VARIABLES)} documented)"
        ),
    )
    env_reference.add_argument(
        "filter",
        nargs="?",
        default=None,
        help="Case-insensitive substring; only matching variable names are listed",
    )
    env_reference.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        help="Emit machine-readable JSON instead of a text report",
    )



def _build_parser_1(self, subparsers):
    """Chunk 1 of _impl_CLIArgumentsParser__build_parser (extracted per SRP).

    Parameters: self, subparsers.
    Returns: None.
    """
    add_in_progress = subparsers.add_parser(
        "add-in-progress",
        help="Add a terminal-launched prompt to the in-progress notes list",
    )
    add_in_progress.add_argument("--text", required=True, help="Prompt text to record")
    add_in_progress.add_argument("--harness", default=None, help="Launcher front-end")
    add_in_progress.add_argument(
        "--project-path",
        default=None,
        help="Agent launch directory used to match a project tag",
    )
    add_in_progress.add_argument("--model", default=None, help="Agent model id")
    add_in_progress.add_argument("--effort", default=None, help="Reasoning effort")

    note_launch = subparsers.add_parser(
        _facade().NOTE_LAUNCH_COMMAND,
        help="Launch a todo/in-progress task in a separate tracked agent terminal",
    )
    note_launch.add_argument("--id", dest="note_id", required=True, help="Stable todo or in-progress note id")
    note_launch.add_argument("--notes-file", default=None, help="Exact notes JSON document (default: live shared store)")
    note_launch.add_argument("--model", default=None, help="Launch-local model id (default: saved task model)")
    note_launch.add_argument("--effort", default=None, help="Launch-local reasoning level (default: saved task effort)")
    note_launch.add_argument("--codex-instance", type=int, default=None, help="Registered login override; otherwise saved task/project account or ACC default")

    note_add = subparsers.add_parser(
        _facade().NOTE_ADD_COMMAND,
        help="Add one todo note and print its stable-id JSON result",
    )
    note_add.add_argument("--text", required=True, help="Complete task text")
    note_add.add_argument(
        "--project",
        default=None,
        help="Configured project id, display name, or repository path",
    )
    note_add.add_argument(
        "--deadline",
        default=None,
        help="ISO-8601 or natural deadline (today, tomorrow, monday, next sunday)",
    )
    note_add.add_argument(
        "--priority",
        choices=("high", "medium", "low"),
        default=None,
        help="Optional task priority",
    )
    note_add.add_argument(
        "--notes-file",
        default=None,
        help="Exact notes JSON document (default: resolved live store)",
    )
    note_add.add_argument(
        "--skill",
        dest="skills",
        action="append",
        default=None,
        help="Dispatch skill to attach; repeat for multiple skills",
    )



def _build_parser_2(self, subparsers):
    """Chunk 2 of _impl_CLIArgumentsParser__build_parser (extracted per SRP).

    Parameters: self, subparsers.
    Returns: note_update.
    """
    note_update = subparsers.add_parser(
        _facade().NOTE_UPDATE_COMMAND,
        help="Modify one todo note by stable id and print JSON (never deletes)",
    )
    note_update.add_argument("--id", dest="note_id", required=True, help="Stable note id")
    note_update.add_argument("--text", default=None, help="Replacement task text")
    project_group = note_update.add_mutually_exclusive_group()
    project_group.add_argument(
        "--project",
        default=None,
        help="Configured project id, display name, or repository path",
    )
    project_group.add_argument(
        "--clear-project", action="store_true", help="Clear the project tag"
    )
    deadline_group = note_update.add_mutually_exclusive_group()
    deadline_group.add_argument(
        "--deadline",
        default=None,
        help="ISO-8601 or natural deadline (today, tomorrow, monday, next sunday)",
    )
    deadline_group.add_argument(
        "--clear-deadline", action="store_true", help="Clear the deadline"
    )
    priority_group = note_update.add_mutually_exclusive_group()
    priority_group.add_argument(
        "--priority", choices=("high", "medium", "low"), default=None
    )
    priority_group.add_argument(
        "--clear-priority", action="store_true", help="Clear the priority"
    )
    skills_group = note_update.add_mutually_exclusive_group()
    skills_group.add_argument(
        "--skill",
        dest="skills",
        action="append",
        default=None,
        help="Replacement dispatch skill; repeat for multiple skills",
    )
    skills_group.add_argument(
        "--clear-skills", action="store_true", help="Clear dispatch skills"
    )
    notify_group = note_update.add_mutually_exclusive_group()
    notify_group.add_argument(
        "--notify",
        action="store_true",
        help="Enable the deadline notification bell",
    )
    notify_group.add_argument(
        "--clear-notify",
        action="store_true",
        help="Disable the deadline notification bell",
    )
    return note_update



def _build_parser_3(self, note_update, subparsers):
    """Chunk 3 of _impl_CLIArgumentsParser__build_parser (extracted per SRP).

    Parameters: self, note_update, subparsers.
    Returns: audit_agent_tasks.
    """
    note_update.add_argument(
        "--notes-file",
        default=None,
        help="Exact notes JSON document (default: resolved live store)",
    )

    find_duplicates = subparsers.add_parser(
        _facade().FIND_DUPLICATES_COMMAND,
        aliases=list(_facade().FIND_DUPLICATES_ALIASES),
        help=(
            "List near-duplicate notes (content similarity) in the notes "
            "list (alias: fd)"
        ),
    )
    find_duplicates.add_argument(
        "--threshold",
        type=float,
        default=_facade().DUPLICATE_THRESHOLD,
        help=(
            "Similarity 0.0-1.0 at or above which two notes are grouped "
            f"(default {_facade().DUPLICATE_THRESHOLD})"
        ),
    )
    find_duplicates.add_argument(
        "--notes-file",
        default=None,
        help="Explicit notes JSON document to scan (default: resolved store)",
    )
    find_duplicates.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        help="Emit machine-readable JSON instead of a text report",
    )

    audit_agent_tasks = subparsers.add_parser(
        _facade().AUDIT_AGENT_TASKS_COMMAND,
        aliases=list(_facade().AUDIT_AGENT_TASKS_ALIASES),
        help=(
            "Report AI task summaries (and their worktree) shown on more "
            "than one note; --fix keeps a single owner (alias: ata)"
        ),
    )
    audit_agent_tasks.add_argument(
        "--fix",
        action="store_true",
        help="Clear the shared summary from every note but its owner",
    )
    audit_agent_tasks.add_argument(
        "--notes-file",
        default=None,
        help="Explicit notes JSON document to audit (default: resolved store)",
    )
    return audit_agent_tasks



def _build_parser_4(self, audit_agent_tasks, subparsers):
    """Chunk 4 of _impl_CLIArgumentsParser__build_parser (extracted per SRP).

    Parameters: self, audit_agent_tasks, subparsers.
    Returns: mark_done.
    """
    audit_agent_tasks.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        help="Emit machine-readable JSON instead of a text report",
    )

    dupecheck_interval = subparsers.add_parser(
        _facade().DUPECHECK_INTERVAL_COMMAND,
        help=(
            "Show or set how often (seconds) the compose editor refreshes "
            "its live duplicate-check list"
        ),
    )
    dupecheck_interval.add_argument(
        "seconds",
        nargs="?",
        type=float,
        default=None,
        help=(
            "New interval in seconds "
            f"({_facade().MIN_DUPECHECK_INTERVAL_SECONDS:g}-{_facade().MAX_DUPECHECK_INTERVAL_SECONDS:g}); "
            "omit to print the current value"
        ),
    )

    ap = subparsers.add_parser(
        _facade().AP_COMMAND,
        help=(
            "Show or set notes-commit autopush "
            "(on/off; omit mode to print enabled/disabled status)"
        ),
    )
    ap.add_argument(
        "mode",
        nargs="?",
        default=None,
        help=(
            "on/enable/true/1 to enable autopush, "
            "off/disable/false/0 to disable; omit to print status"
        ),
    )

    mark_done = subparsers.add_parser(
        "mark-in-progress-done",
        help="Move a linked terminal-launched note to done",
    )
    mark_done.add_argument(
        "--close-session",
        default=None,
        metavar="SESSION_ID",
        help="Request desktop review for this session; with explicit --id and --notes-file, backup and close the confirmed task and CLI",
    )
    mark_done.add_argument("--id", dest="note_id", default=None, help="Stable note id; supply together with --notes-file")
    mark_done.add_argument(
        "--notes-file", default=None, help="Exact notes JSON; optional with --close-session when --id is omitted"
    )
    return mark_done



def _build_parser_5(self, mark_done, subparsers):
    """Chunk 5 of _impl_CLIArgumentsParser__build_parser (extracted per SRP).

    Parameters: self, mark_done, subparsers.
    Returns: add_project.
    """
    mark_done.add_argument(
        "--done-max-entries",
        type=int,
        default=200,
        help="Maximum done-note history size",
    )

    mark_transferred = subparsers.add_parser(
        _facade().MARK_TRANSFERRED_COMMAND,
        help="Apply internal transfer provenance to a linked in-progress note",
    )
    mark_transferred.add_argument(
        "--id", dest="note_id", required=True, help="Stable note id"
    )
    mark_transferred.add_argument(
        "--notes-file",
        required=True,
        help="Exact JSON document containing the note",
    )
    mark_transferred.add_argument(
        "--harness",
        default=None,
        help="Receiving ACC harness; when present, retarget note ownership",
    )
    mark_transferred.add_argument(
        "--model", default="", help="Receiving model id (empty clears the override)"
    )
    mark_transferred.add_argument(
        "--effort",
        default="",
        help="Receiving reasoning effort (empty clears the override)",
    )
    mark_transferred.add_argument(
        "--codex-instance",
        type=int,
        default=0,
        help="Receiving CX instance; 0 clears the override",
    )
    mark_transferred.add_argument(
        "--worktree",
        default="",
        help="Receiving agent worktree (empty clears the assignment)",
    )

    add_project = subparsers.add_parser(
        _facade().ADD_PROJECT_COMMAND,
        help=(
            "Register a notes project tag for a repository path "
            "(idempotent; optional § jump binding)"
        ),
    )
    add_project.add_argument(
        "--path",
        required=True,
        help="Absolute or ~-relative checkout directory to tag",
    )
    return add_project



def _build_parser_6(self, add_project, parser):
    """Chunk 6 of _impl_CLIArgumentsParser__build_parser (extracted per SRP).

    Parameters: self, add_project, parser.
    Returns: None.
    """
    add_project.add_argument(
        "--name",
        default=None,
        help="Display name (default: PascalCase of the folder basename)",
    )
    add_project.add_argument(
        "--label",
        default="",
        help="Optional short label shown left of the project color square",
    )
    add_project.add_argument(
        "--no-jump",
        action="store_true",
        help="Skip writing a § jump binding into default.json",
    )
    add_project.add_argument(
        "--no-reload",
        action="store_true",
        help="Skip soft-reloading the app window after a new jump binding",
    )

    print(parser, file=_facade().sys.stderr)



def _impl_CLIArgumentsParser_parse(self):
    """Parse complete CLI forms, allowing session-only confirmed completion.

    Parameters: self - CLI parser owning the accepted command grammar.
    Returns: parsed arguments with complete explicit operands or a close-session selector.
    """
    print(f"self={object.__repr__(self)}", file=_facade().sys.stderr)
    self.log_entry("cli.py_parse")
    result = self._parser.parse_args()
    if result.command == "mark-in-progress-done":
        has_id = result.note_id is not None
        has_file = result.notes_file is not None
        if has_id != has_file or (not has_id and result.close_session is None):
            self._parser.error("provide --id and --notes-file together, or --close-session alone")
    print(result, file=_facade().sys.stderr)
    return result


def _impl_CLIArgumentsParser_command_names(self):
    """Return every accepted subcommand name, aliases included, in order."""
    return list(self._subcommands)


def _impl_CLIArgumentsParser_format_help(self, topic: str | None=None):
    """
    Render the CLI help text.

    Args:
        topic: Optional subcommand name (or alias). When omitted, the
            top-level usage with the full command list is returned.

    Returns:
        The formatted help text for the parser or the named subcommand.

    Raises:
        KeyError: If ``topic`` is not a known subcommand or alias.
    """
    self.log_entry("cli.py_format_help", topic=topic)
    if not topic:
        return self._parser.format_help()
    return self._subcommands[topic].format_help()


