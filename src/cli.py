"""Command-line argument parsing for the hotkey interceptor."""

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

# Non-interactive notes project registration (path-tagged project catalog entry).
ADD_PROJECT_COMMAND = "add-project"

# Agent-callable, additive-only notes command.  There is intentionally no
# sibling delete command: agents may create and (separately) edit notes, never
# remove the user's note data through this surface.
NOTE_ADD_COMMAND = "note-add"
NOTE_UPDATE_COMMAND = "note-update"
NOTE_LAUNCH_COMMAND = "note-launch"
MARK_TRANSFERRED_COMMAND = "mark-in-progress-transferred"

# Subcommand printing the CLI usage overview, or one subcommand's own usage when
# a topic is given (``pa help env``). Exported so the parser, the
# machine-command detection, and the dispatch in ``app.py`` share one spelling.
HELP_COMMAND = "help"

# Subcommand printing the documented environment-variable reference. Exported so
# the parser, the machine-command detection, and the dispatch in ``app.py`` share
# one spelling.
ENV_COMMAND = "env"

# Short command that prints the configured change-directory shortcut for the
# current directory. Exported so the parser and ``app.py`` dispatch share one
# spelling for "Phrase Automation shortcut".
PROJECT_SHORTCUT_COMMAND = "sc"

FAST_ARCHIVE_PARTIAL_COMMAND = "fast-archive-partial"

# Subcommand that reads/writes the live duplicate-check refresh interval used by
# the compose editor. Exported so the parser, the machine-command detection, and
# the dispatch in ``app.py`` share one spelling.
DUPECHECK_INTERVAL_COMMAND = "dupecheck_interval"

# Short subcommand that shows or toggles notes-commit autopush (``auto_push`` in
# notes-git.conf). Exported so the parser, machine-command detection, and
# dispatch in ``app.py`` share one spelling.
AP_COMMAND = "ap"

# Tokens accepted by ``pa ap <mode>`` (case-insensitive) mapped to enabled.
_AP_ENABLE_TOKENS = frozenset({"on", "enable", "true", "1", "yes"})
_AP_DISABLE_TOKENS = frozenset({"off", "disable", "false", "0", "no"})

# Canonical spelling of the duplicate scan plus its short aliases. Exported as
# one tuple so the parser, the machine-command detection, and the dispatch in
# ``app.py`` all recognize exactly the same names instead of repeating literals.
FIND_DUPLICATES_COMMAND = "find-duplicates"
FIND_DUPLICATES_ALIASES = ("fd",)
FIND_DUPLICATES_NAMES = (FIND_DUPLICATES_COMMAND, *FIND_DUPLICATES_ALIASES)

# Canonical spelling of the AI-task-summary ownership audit plus its short
# alias, shared by the parser, machine-command detection, and dispatch.
AUDIT_AGENT_TASKS_COMMAND = "audit-agent-tasks"
AUDIT_AGENT_TASKS_ALIASES = ("ata",)
AUDIT_AGENT_TASKS_NAMES = (AUDIT_AGENT_TASKS_COMMAND, *AUDIT_AGENT_TASKS_ALIASES)


class CLIArgumentsParser(BaseComponent):
    """Constructs and parses command-line arguments for the interceptor."""

    def __init__(self, logger=None, bindings=None):
        """
        Prepare the CLI parser.

        Args:
            logger: Debug logger instance used for entry logs.
            bindings: Optional list of HotkeyBinding objects for 'pa ls' command.
        """
        super().__init__(logger)
        self._bindings = bindings or []
        # Live map of subcommand name (including aliases) -> its own parser,
        # populated by _build_parser and used to render ``pa help <command>``.
        self._subcommands: dict[str, argparse.ArgumentParser] = {}
        self._parser = self._build_parser()
        self.log_entry("cli.py_CLIArgumentsParser.__init__", bindings_count=len(self._bindings))

    def _build_parser(self) -> argparse.ArgumentParser:
        """Create argument parsers for every supported CLI form, including scoped completion.

        Parameters: self - CLI parser owner with the subcommand registry.
        Returns: the root argparse parser.
        """
        print(f"self={object.__repr__(self)}", file=sys.stderr)
        self.log_entry("cli.py__build_parser")
        parser = argparse.ArgumentParser(
            prog="pa",
            description="Phrase Automation - Hotkey interceptor for terminal commands",
        )
        subparsers = parser.add_subparsers(dest="command", help="Available commands")
        # ``choices`` is the live name -> parser map argparse keeps for dispatch;
        # reusing it keeps ``pa help <command>`` in sync with every subcommand
        # (and alias) registered below without a second hand-kept list.
        self._subcommands = subparsers.choices

        help_command = subparsers.add_parser(
            HELP_COMMAND,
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
            PROJECT_SHORTCUT_COMMAND,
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
            FAST_ARCHIVE_PARTIAL_COMMAND,
            help="Make a full first backup, then archive only changed folders and files",
        )
        subparsers.add_parser(
            "fast-archive-test",
            help="Integrity-test the archives produced for the current directory",
        )

        env_reference = subparsers.add_parser(
            ENV_COMMAND,
            help=(
                "List every environment variable phrase automation reads, "
                f"grouped by purpose ({len(ENVIRONMENT_VARIABLES)} documented)"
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
            NOTE_LAUNCH_COMMAND,
            help="Launch a todo/in-progress task in a separate tracked agent terminal",
        )
        note_launch.add_argument("--id", dest="note_id", required=True, help="Stable todo or in-progress note id")
        note_launch.add_argument("--notes-file", default=None, help="Exact notes JSON document (default: live shared store)")
        note_launch.add_argument("--model", default=None, help="Launch-local model id (default: saved task model)")
        note_launch.add_argument("--effort", default=None, help="Launch-local reasoning level (default: saved task effort)")
        note_launch.add_argument("--codex-instance", type=int, default=None, help="Registered login override; otherwise saved task/project account or ACC default")

        note_add = subparsers.add_parser(
            NOTE_ADD_COMMAND,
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

        note_update = subparsers.add_parser(
            NOTE_UPDATE_COMMAND,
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
        note_update.add_argument(
            "--notes-file",
            default=None,
            help="Exact notes JSON document (default: resolved live store)",
        )

        find_duplicates = subparsers.add_parser(
            FIND_DUPLICATES_COMMAND,
            aliases=list(FIND_DUPLICATES_ALIASES),
            help=(
                "List near-duplicate notes (content similarity) in the notes "
                "list (alias: fd)"
            ),
        )
        find_duplicates.add_argument(
            "--threshold",
            type=float,
            default=DUPLICATE_THRESHOLD,
            help=(
                "Similarity 0.0-1.0 at or above which two notes are grouped "
                f"(default {DUPLICATE_THRESHOLD})"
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
            AUDIT_AGENT_TASKS_COMMAND,
            aliases=list(AUDIT_AGENT_TASKS_ALIASES),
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
        audit_agent_tasks.add_argument(
            "--json",
            dest="as_json",
            action="store_true",
            help="Emit machine-readable JSON instead of a text report",
        )

        dupecheck_interval = subparsers.add_parser(
            DUPECHECK_INTERVAL_COMMAND,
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
                f"({MIN_DUPECHECK_INTERVAL_SECONDS:g}-{MAX_DUPECHECK_INTERVAL_SECONDS:g}); "
                "omit to print the current value"
            ),
        )

        ap = subparsers.add_parser(
            AP_COMMAND,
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
        mark_done.add_argument(
            "--done-max-entries",
            type=int,
            default=200,
            help="Maximum done-note history size",
        )

        mark_transferred = subparsers.add_parser(
            MARK_TRANSFERRED_COMMAND,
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
            ADD_PROJECT_COMMAND,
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

        print(parser, file=sys.stderr)
        return parser

    def parse(self) -> argparse.Namespace:
        """Parse complete CLI forms, allowing session-only confirmed completion.

        Parameters: self - CLI parser owning the accepted command grammar.
        Returns: parsed arguments with complete explicit operands or a close-session selector.
        """
        print(f"self={object.__repr__(self)}", file=sys.stderr)
        self.log_entry("cli.py_parse")
        result = self._parser.parse_args()
        if result.command == "mark-in-progress-done":
            has_id = result.note_id is not None
            has_file = result.notes_file is not None
            if has_id != has_file or (not has_id and result.close_session is None):
                self._parser.error("provide --id and --notes-file together, or --close-session alone")
        print(result, file=sys.stderr)
        return result

    def command_names(self) -> list[str]:
        """Return every accepted subcommand name, aliases included, in order."""
        return list(self._subcommands)

    def format_help(self, topic: str | None = None) -> str:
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


def handle_print_commands(bindings: list, logger=None) -> None:
    """
    Print all configured bindings to console.

    Args:
        bindings: List of HotkeyBinding objects to display.
        logger: Optional debug logger for entry logs.
    """
    if logger:
        logger.log_entry("cli.py_handle_print_commands", bindings_count=len(bindings))

    print(format_command_list(bindings))


def _resolved_binding_path(binding: Any) -> Path | None:
    """Resolve a binding path for ancestor matching without requiring it to exist."""
    raw_path = getattr(binding, "path", None)
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None
    try:
        return Path(os.path.expandvars(raw_path)).expanduser().resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        return None


def _find_project_shortcut(bindings: list, current_directory: Path) -> str | None:
    """Return the deepest change-directory shortcut containing ``current_directory``."""
    resolved_current = current_directory.resolve(strict=False)
    best_depth = -1
    best_sequence: str | None = None

    for binding in bindings:
        if getattr(binding, "action", None) != "change_directory":
            continue
        sequence = getattr(binding, "sequence", None)
        binding_path = _resolved_binding_path(binding)
        if not isinstance(sequence, str) or not sequence or binding_path is None:
            continue
        try:
            resolved_current.relative_to(binding_path)
        except ValueError:
            continue
        if len(binding_path.parts) > best_depth:
            best_depth = len(binding_path.parts)
            best_sequence = sequence

    return best_sequence


def handle_project_shortcut(bindings: list, logger=None) -> None:
    """Print the configured Phrase Automation shortcut for the current directory.

    Directory bindings match both their own directory and descendants. If
    bindings overlap, the most specific (deepest) configured directory wins so
    a project shortcut such as ``kwad`` overrides a general ``~/projects``
    shortcut. The command emits only the shortcut on stdout for easy use in
    shell command substitutions.

    Args:
        bindings: Loaded hotkey bindings to search.
        logger: Optional shared debug logger for the lookup result.

    Raises:
        SystemExit: With status 1 when the current directory has no match.
    """
    try:
        current_directory = Path.cwd().resolve(strict=False)
    except (OSError, RuntimeError) as error:
        if logger:
            logger.log_entry("cli.py_handle_project_shortcut_cwd_error", error=str(error))
        print(f"pa sc: could not resolve the current directory ({error})", file=sys.stderr)
        raise SystemExit(1) from None

    shortcut = _find_project_shortcut(bindings, current_directory)
    if logger:
        logger.log_entry(
            "cli.py_handle_project_shortcut",
            current_directory=str(current_directory),
            matched=shortcut is not None,
        )
    if shortcut is None:
        print(
            f"pa sc: no configured shortcut for {current_directory}",
            file=sys.stderr,
        )
        raise SystemExit(1)

    print(shortcut)


def handle_help(
    args: argparse.Namespace,
    parser: "CLIArgumentsParser",
    logger=None,
) -> None:
    """
    Print CLI help for every command, or for one named command.

    Args:
        args: Parsed ``help`` arguments (``topic``).
        parser: The parser instance that built the command surface.
        logger: Optional debug logger for entry logs.

    Raises:
        SystemExit: With status 2 when ``topic`` names no known command.
    """
    topic = getattr(args, "topic", None)
    if logger:
        logger.log_entry("cli.py_handle_help", topic=topic)

    try:
        print(parser.format_help(topic), end="")
    except KeyError:
        known = ", ".join(parser.command_names())
        print(f"pa help: unknown command '{topic}' (known commands: {known})", file=sys.stderr)
        raise SystemExit(2) from None


def handle_add_project(args: argparse.Namespace, logger=None) -> None:
    """Register a notes project for ``--path`` and print JSON result.

    Args:
        args: Parsed ``add-project`` arguments.
        logger: Shared logger used for file-only bridge diagnostics.
    """
    result = register_project_for_path(
        args.path,
        name=args.name,
        label=args.label or "",
        bind_jump=not args.no_jump,
        reload_bindings=not args.no_reload,
        logger=logger,
    )
    print(json.dumps(result, ensure_ascii=False))
    if result.get("status") == "error":
        raise SystemExit(1)


def handle_add_in_progress_note(args: argparse.Namespace, logger=None) -> None:
    """Create an in-progress note and print its linkage JSON.

    The always-on similarity check result travels in ``similar_notes``; it is
    also echoed to stderr as a ranked ``score  text`` list so an interactive
    user sees how close the new note came to an existing one without the
    machine-readable stdout contract changing shape.

    Args:
        args: Parsed ``add-in-progress`` arguments.
        logger: Shared logger used for file-only bridge diagnostics.
    """
    result = add_in_progress_note(
        args.text,
        harness=args.harness,
        project_path=args.project_path,
        model=args.model,
        effort=args.effort,
        logger=logger,
    )
    print(json.dumps(result, ensure_ascii=False))
    _print_similar_notes(result.get("similar_notes") or [])


def handle_note_add(args: argparse.Namespace, logger=None) -> None:
    """Add one todo task through the machine-safe notes surface.

    Args:
        args: Parsed ``note-add`` arguments.
        logger: Shared file-only logger.
    """
    try:
        result = add_note_for_agent(
            args.text,
            notes_file=args.notes_file,
            project=args.project,
            deadline=args.deadline,
            priority=args.priority,
            skills=args.skills,
            logger=logger,
        )
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "error", "detail": str(exc)}), file=sys.stderr)
        raise SystemExit(1) from None
    print(json.dumps(result, ensure_ascii=False))
    _print_similar_notes(result.get("similar_notes") or [])


def handle_note_update(args: argparse.Namespace, logger=None) -> None:
    """Modify one stable todo note through the machine-safe notes surface.

    Args:
        args: Parsed ``note-update`` arguments.
        logger: Shared file-only logger.
    """
    changes: dict[str, Any] = {}
    if args.text is not None:
        changes["text"] = args.text
    if args.project is not None or args.clear_project:
        changes["project"] = None if args.clear_project else args.project
    if args.deadline is not None or args.clear_deadline:
        changes["deadline"] = None if args.clear_deadline else args.deadline
    if args.notify or args.clear_notify:
        changes["notify"] = not args.clear_notify
    if args.priority is not None or args.clear_priority:
        changes["priority"] = None if args.clear_priority else args.priority
    if args.skills is not None or args.clear_skills:
        changes["skills"] = [] if args.clear_skills else args.skills
    try:
        result = update_note_for_agent(
            args.note_id,
            notes_file=args.notes_file,
            logger=logger,
            **changes,
        )
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "error", "detail": str(exc)}), file=sys.stderr)
        raise SystemExit(1) from None
    print(json.dumps(result, ensure_ascii=False))


def _print_similar_notes(similar: list[dict[str, Any]]) -> None:
    """Print the ranked closest existing notes with their similarity values.

    Args:
        similar: ``score``/``collection``/``text`` mappings, most similar
            first; nothing is printed when the list is empty.
    """
    if not similar:
        return
    print("Closest existing notes:", file=sys.stderr)
    for match in similar:
        print(
            f"  {match['score']:.3f}  [{match['collection']}] {match['text']}",
            file=sys.stderr,
        )


def handle_mark_in_progress_done(args: argparse.Namespace, logger=None) -> None:
    """Move a linked note to Done, optionally backing up and closing its confirmed CLI.

    Parameters: args - parsed completion arguments including optional close_session;
        logger - existing store diagnostic owner. Session-only closes resolve their own stable note id.
    Returns: None after printing the machine-readable result.
    """
    print(f"args={args} logger={logger}", file=sys.stderr)
    close_session = getattr(args, "close_session", None)
    reported_id = args.note_id
    if close_session is not None and reported_id is None:
        try:
            with redirect_stdout(sys.stderr):
                reported_id = request_registered_task_review(close_session, logger=logger)
        except (OSError, ValueError) as error:
            print(str(error), file=sys.stderr)
            print(json.dumps({"review_requested": False, "note_id": None}))
            raise SystemExit(1) from None
        print(json.dumps({"review_requested": True, "note_id": reported_id}))
        print(None, file=sys.stderr)
        return
    with redirect_stdout(sys.stderr):
        if close_session is None:
            moved = mark_in_progress_done(
                args.note_id,
                notes_file=Path(args.notes_file),
                done_max_entries=args.done_max_entries,
                logger=logger,
            )
        else:
            try:
                moved, reported_id = complete_registered_task(
                    args.note_id, Path(args.notes_file) if args.notes_file is not None else None, close_session,
                    done_max_entries=args.done_max_entries, logger=logger,
                )
            except (OSError, ValueError) as error:
                print(str(error), file=sys.stderr)
                moved = False
    print(json.dumps({"moved": moved, "note_id": reported_id}, ensure_ascii=False))
    if not moved:
        raise SystemExit(1)
    print(None, file=sys.stderr)


def handle_mark_in_progress_transferred(
    args: argparse.Namespace, logger=None
) -> None:
    """Mark one linked note as transferred and print a JSON result.

    Args:
        args: Parsed ``mark-in-progress-transferred`` arguments.
        logger: Shared logger used for file-only bridge diagnostics.
    """
    marked = mark_in_progress_transferred(
        args.note_id,
        notes_file=Path(args.notes_file),
        harness=getattr(args, "harness", None),
        model=getattr(args, "model", ""),
        effort=getattr(args, "effort", ""),
        codex_instance=(getattr(args, "codex_instance", 0) or None),
        worktree=getattr(args, "worktree", ""),
        logger=logger,
    )
    print(json.dumps({"marked": marked, "note_id": args.note_id}, ensure_ascii=False))
    if not marked:
        raise SystemExit(1)


def handle_env(args: argparse.Namespace, logger=None) -> None:
    """Print the documented environment-variable reference.

    Args:
        args: Parsed ``env`` arguments (``filter``, ``as_json``).
        logger: Shared logger used for file-only diagnostics.
    """
    name_filter = getattr(args, "filter", None)
    if logger is not None:
        logger.log_entry("cli.py_handle_env", name_filter=name_filter, as_json=args.as_json)
    if args.as_json:
        print(json.dumps(environment_reference_payload(name_filter), ensure_ascii=False))
    else:
        print(render_environment_reference(name_filter))


def handle_find_duplicates(args: argparse.Namespace, logger=None) -> None:
    """Scan the notes document for near-duplicates and print the report.

    Args:
        args: Parsed ``find-duplicates`` (or ``fd``) arguments (``threshold``,
            ``notes_file``, ``as_json``).
        logger: Shared logger used for file-only diagnostics.
    """
    threshold = args.threshold
    if not 0.0 <= threshold <= 1.0:
        raise SystemExit("--threshold must be between 0.0 and 1.0")
    clusters = find_duplicate_clusters(
        threshold=threshold,
        notes_file=Path(args.notes_file) if args.notes_file else None,
        logger=logger,
    )
    if args.as_json:
        print(json.dumps({"threshold": threshold, "clusters": clusters}, ensure_ascii=False))
    else:
        print(format_clusters(clusters, threshold=threshold))


def handle_audit_agent_tasks(args: argparse.Namespace, logger=None) -> None:
    """Report — and with ``--fix`` repair — AI summaries shared by two notes.

    Args:
        args: Parsed ``audit-agent-tasks`` (or ``ata``) arguments (``fix``,
            ``notes_file``, ``as_json``).
        logger: Shared logger used for file-only diagnostics.
    """
    conflicts = audit_agent_tasks(
        fix=args.fix,
        notes_file=Path(args.notes_file) if args.notes_file else None,
        logger=logger,
    )
    if args.as_json:
        print(json.dumps(conflicts_payload(conflicts, fixed=args.fix), ensure_ascii=False))
    else:
        print(format_conflicts(conflicts, fixed=args.fix))


def handle_dupecheck_interval(args: argparse.Namespace, logger=None) -> None:
    """Show or persist the live duplicate-check refresh interval.

    With no ``seconds`` argument the currently configured interval is printed;
    otherwise the value is clamped to the supported range, written to the
    settings file, and the stored result is echoed back.

    Args:
        args: Parsed ``dupecheck_interval`` arguments (optional ``seconds``).
        logger: Shared logger used for file-only diagnostics.
    """
    if args.seconds is None:
        current = read_dupecheck_interval(logger=logger)
        print(f"{current:g}")
        return
    stored = write_dupecheck_interval(args.seconds, logger=logger)
    print(f"{stored:g}")
    if stored != args.seconds:
        print(
            "clamped to "
            f"{MIN_DUPECHECK_INTERVAL_SECONDS:g}-{MAX_DUPECHECK_INTERVAL_SECONDS:g}s",
            file=sys.stderr,
        )
    print(f"saved to {dupecheck_settings_path()}", file=sys.stderr)


def _format_ap_status(enabled: bool) -> str:
    """Return the human-readable notes-commit autopush status line.

    Args:
        enabled: Whether autopush is currently configured on.
    """
    state = "enabled" if enabled else "disabled"
    return f"Notes commit autopush is {state}"


def handle_ap(args: argparse.Namespace, logger=None) -> None:
    """Show or set notes-commit autopush (``auto_push`` in notes-git.conf).

    With no ``mode`` argument the current enabled/disabled status is printed.
    With a recognized on/off token the conf is updated and the new status is
    printed. Unknown tokens exit non-zero.

    Args:
        args: Parsed ``ap`` arguments (optional ``mode``).
        logger: Shared logger used for file-only diagnostics.
    """
    if args.mode is None:
        enabled = read_notes_auto_push(logger=logger)
        print(_format_ap_status(enabled))
        return
    token = str(args.mode).strip().lower()
    if token in _AP_ENABLE_TOKENS:
        enabled = True
    elif token in _AP_DISABLE_TOKENS:
        enabled = False
    else:
        print(
            "usage: pa ap [on|off|enable|disable|true|false|1|0]",
            file=sys.stderr,
        )
        raise SystemExit(2)
    write_notes_auto_push(enabled, logger=logger)
    print(_format_ap_status(enabled))
    print(f"saved to {notes_git_config_path()}", file=sys.stderr)


def handle_fast_archive(logger=None, *, exclude_worktrees: bool = False) -> None:
    """Archive the current directory into a timestamped 7z in its parent.

    Args:
        logger: Shared logger used for diagnostics.
        exclude_worktrees: When True, omit ``.worktrees`` from the archive
            (``pa fast-archive-noworktrees`` / §zw). Default False so §za
            still includes every folder.
    """
    run_fast_archive(logger=logger, exclude_worktrees=exclude_worktrees)


def handle_fast_archive_test(logger=None) -> None:
    """Integrity-test archives produced for the current directory.

    Exits non-zero when no archives are found so the failure is visible in the
    terminal.

    Args:
        logger: Shared logger used for diagnostics.
    """
    tested = run_fast_archive_test(logger=logger)
    if tested == 0:
        raise SystemExit(1)


def handle_note_launch(args, logger=None):
    """Forward converted task launch options and emit one machine-readable result.

    Parameters: args - parsed launch options; logger - existing diagnostics.
    Returns: None.
    """
    print(f"args={args}, logger={logger}", file=sys.stderr)
    from .notes.note_launch_cli import launch_note_for_agent

    try:
        with redirect_stdout(sys.stderr):
            result = launch_note_for_agent(
                args.note_id, notes_file=args.notes_file, model=args.model,
                effort=args.effort, codex_instance=args.codex_instance, logger=logger,
            )
    except (OSError, ValueError) as error:
        print(json.dumps({"status": "error", "detail": str(error)}))
        raise SystemExit(1) from None
    print(json.dumps(result, ensure_ascii=False))
    print(None, file=sys.stderr)
