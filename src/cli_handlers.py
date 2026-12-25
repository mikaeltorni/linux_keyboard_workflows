"""Sibling module of src/cli.py (SRP split): handlers.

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
from .notes.agent_task_audit import format_conflicts
from .notes.agent_task_cli import audit_agent_tasks, conflicts_payload
from .notes.duplicate_detection import DEFAULT_THRESHOLD as DUPLICATE_THRESHOLD
from .notes.in_progress_cli import (
    add_in_progress_note,
    mark_in_progress_done,
    mark_in_progress_transferred,
    register_project_for_path,
)
from .notes.taskbar_completion import complete_registered_task, request_registered_task_review
from .notes.tool_cli import add_note_for_agent, update_note_for_agent

from .lazy_facade import facade_loader

_facade = facade_loader(__package__, "cli")


def handle_print_commands(bindings: list, logger=None) -> None:
    """
    Print all configured bindings to console.

    Args:
        bindings: List of HotkeyBinding objects to display.
        logger: Optional debug logger for entry logs.
    """
    if logger:
        logger.log_entry("cli.py_handle_print_commands", bindings_count=len(bindings))

    print(_facade().format_command_list(bindings))

def _resolved_binding_path(binding: Any) -> Path | None:
    """Resolve a binding path for ancestor matching without requiring it to exist."""
    raw_path = getattr(binding, "path", None)
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None
    try:
        return _facade().Path(_facade().os.path.expandvars(raw_path)).expanduser().resolve(strict=False)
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
        binding_path = _facade()._resolved_binding_path(binding)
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
        current_directory = _facade().Path.cwd().resolve(strict=False)
    except (OSError, RuntimeError) as error:
        if logger:
            logger.log_entry("cli.py_handle_project_shortcut_cwd_error", error=str(error))
        print(f"pa sc: could not resolve the current directory ({error})", file=_facade().sys.stderr)
        raise SystemExit(1) from None

    shortcut = _facade()._find_project_shortcut(bindings, current_directory)
    if logger:
        logger.log_entry(
            "cli.py_handle_project_shortcut",
            current_directory=str(current_directory),
            matched=shortcut is not None,
        )
    if shortcut is None:
        print(
            f"pa sc: no configured shortcut for {current_directory}",
            file=_facade().sys.stderr,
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
        print(f"pa help: unknown command '{topic}' (known commands: {known})", file=_facade().sys.stderr)
        raise SystemExit(2) from None

def handle_add_project(args: argparse.Namespace, logger=None) -> None:
    """Register a notes project for ``--path`` and print JSON result.

    Args:
        args: Parsed ``add-project`` arguments.
        logger: Shared logger used for file-only bridge diagnostics.
    """
    result = _facade().register_project_for_path(
        args.path,
        name=args.name,
        label=args.label or "",
        bind_jump=not args.no_jump,
        reload_bindings=not args.no_reload,
        logger=logger,
    )
    print(_facade().json.dumps(result, ensure_ascii=False))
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
    result = _facade().add_in_progress_note(
        args.text,
        harness=args.harness,
        project_path=args.project_path,
        model=args.model,
        effort=args.effort,
        logger=logger,
    )
    print(_facade().json.dumps(result, ensure_ascii=False))
    _facade()._print_similar_notes(result.get("similar_notes") or [])

def handle_note_add(args: argparse.Namespace, logger=None) -> None:
    """Add one todo task through the machine-safe notes surface.

    Args:
        args: Parsed ``note-add`` arguments.
        logger: Shared file-only logger.
    """
    try:
        result = _facade().add_note_for_agent(
            args.text,
            notes_file=args.notes_file,
            project=args.project,
            deadline=args.deadline,
            priority=args.priority,
            skills=args.skills,
            logger=logger,
        )
    except (OSError, ValueError) as exc:
        print(_facade().json.dumps({"status": "error", "detail": str(exc)}), file=_facade().sys.stderr)
        raise SystemExit(1) from None
    print(_facade().json.dumps(result, ensure_ascii=False))
    _facade()._print_similar_notes(result.get("similar_notes") or [])

def handle_note_update(args: argparse.Namespace, logger=None) -> None:
    """Modify one stable todo note through the machine-safe notes surface.

    Args:
        args: Parsed ``note-update`` arguments.
        logger: Shared file-only logger.
    """
    changes: dict[str, _facade().Any] = {}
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
        result = _facade().update_note_for_agent(
            args.note_id,
            notes_file=args.notes_file,
            logger=logger,
            **changes,
        )
    except (OSError, ValueError) as exc:
        print(_facade().json.dumps({"status": "error", "detail": str(exc)}), file=_facade().sys.stderr)
        raise SystemExit(1) from None
    print(_facade().json.dumps(result, ensure_ascii=False))

def _print_similar_notes(similar: list[dict[str, Any]]) -> None:
    """Print the ranked closest existing notes with their similarity values.

    Args:
        similar: ``score``/``collection``/``text`` mappings, most similar
            first; nothing is printed when the list is empty.
    """
    if not similar:
        return
    print("Closest existing notes:", file=_facade().sys.stderr)
    for match in similar:
        print(
            f"  {match['score']:.3f}  [{match['collection']}] {match['text']}",
            file=_facade().sys.stderr,
        )

def handle_mark_in_progress_done(args: argparse.Namespace, logger=None) -> None:
    """Move a linked note to Done, optionally backing up and closing its confirmed CLI.

    Parameters: args - parsed completion arguments including optional close_session;
        logger - existing store diagnostic owner. Session-only closes resolve their own stable note id.
    Returns: None after printing the machine-readable result.
    """
    print(f"args={args} logger={logger}", file=_facade().sys.stderr)
    close_session = getattr(args, "close_session", None)
    reported_id = args.note_id
    if close_session is not None and reported_id is None:
        try:
            with _facade().redirect_stdout(_facade().sys.stderr):
                reported_id = _facade().request_registered_task_review(close_session, logger=logger)
        except (OSError, ValueError) as error:
            print(str(error), file=_facade().sys.stderr)
            print(_facade().json.dumps({"review_requested": False, "note_id": None}))
            raise SystemExit(1) from None
        print(_facade().json.dumps({"review_requested": True, "note_id": reported_id}))
        print(None, file=_facade().sys.stderr)
        return
    with _facade().redirect_stdout(_facade().sys.stderr):
        if close_session is None:
            moved = _facade().mark_in_progress_done(
                args.note_id,
                notes_file=_facade().Path(args.notes_file),
                done_max_entries=args.done_max_entries,
                logger=logger,
            )
        else:
            try:
                moved, reported_id = _facade().complete_registered_task(
                    args.note_id, _facade().Path(args.notes_file) if args.notes_file is not None else None, close_session,
                    done_max_entries=args.done_max_entries, logger=logger,
                )
            except (OSError, ValueError) as error:
                print(str(error), file=_facade().sys.stderr)
                moved = False
    print(_facade().json.dumps({"moved": moved, "note_id": reported_id}, ensure_ascii=False))
    if not moved:
        raise SystemExit(1)
    print(None, file=_facade().sys.stderr)

def handle_mark_in_progress_transferred(
    args: argparse.Namespace, logger=None
) -> None:
    """Mark one linked note as transferred and print a JSON result.

    Args:
        args: Parsed ``mark-in-progress-transferred`` arguments.
        logger: Shared logger used for file-only bridge diagnostics.
    """
    marked = _facade().mark_in_progress_transferred(
        args.note_id,
        notes_file=_facade().Path(args.notes_file),
        harness=getattr(args, "harness", None),
        model=getattr(args, "model", ""),
        effort=getattr(args, "effort", ""),
        codex_instance=(getattr(args, "codex_instance", 0) or None),
        worktree=getattr(args, "worktree", ""),
        logger=logger,
    )
    print(_facade().json.dumps({"marked": marked, "note_id": args.note_id}, ensure_ascii=False))
    if not marked:
        raise SystemExit(1)

def handle_env(args: argparse.Namespace, logger=None) -> None:
    """Hand a parsed ``env`` command to the native ``pa``.

    Parameters: args - parsed ``filter`` and ``as_json``; logger - existing diagnostics.
    Returns: None; the process is replaced or exits.
    """
    print(f"args={args} logger={logger}", file=_facade().sys.stderr)
    options = ["--json"] if args.as_json else []
    if args.filter is not None:
        options += ["--", args.filter]
    run_native_command(_facade().ENV_COMMAND, *options)
    print(None, file=_facade().sys.stderr)


def handle_find_duplicates(args: argparse.Namespace, logger=None) -> None:
    """Hand a parsed ``find-duplicates`` command to the native ``pa``.

    Parameters: args - parsed command options; logger - existing diagnostics.
    Returns: None; the process is replaced or exits.
    """
    print(f"args={args} logger={logger}", file=_facade().sys.stderr)
    options = [f"--threshold={args.threshold}"]
    if args.notes_file:
        options.append(f"--notes-file={args.notes_file}")
    if args.as_json:
        options.append("--json")
    run_native_command(_facade().FIND_DUPLICATES_COMMAND, *options)
    print(None, file=_facade().sys.stderr)


def handle_audit_agent_tasks(args: argparse.Namespace, logger=None) -> None:
    """Report — and with ``--fix`` repair — AI summaries shared by two notes.

    Args:
        args: Parsed ``audit-agent-tasks`` (or ``ata``) arguments (``fix``,
            ``notes_file``, ``as_json``).
        logger: Shared logger used for file-only diagnostics.
    """
    conflicts = _facade().audit_agent_tasks(
        fix=args.fix,
        notes_file=_facade().Path(args.notes_file) if args.notes_file else None,
        logger=logger,
    )
    if args.as_json:
        print(_facade().json.dumps(_facade().conflicts_payload(conflicts, fixed=args.fix), ensure_ascii=False))
    else:
        print(_facade().format_conflicts(conflicts, fixed=args.fix))

def handle_dupecheck_interval(args: argparse.Namespace, logger=None) -> None:
    """Hand a parsed ``dupecheck_interval`` command to the native ``pa``.

    Parameters: args - parsed optional ``seconds``; logger - existing diagnostics.
    Returns: None; the process is replaced or exits.
    """
    print(f"args={args} logger={logger}", file=_facade().sys.stderr)
    options = [] if args.seconds is None else [str(args.seconds)]
    run_native_command(_facade().DUPECHECK_INTERVAL_COMMAND, *options)
    print(None, file=_facade().sys.stderr)


def handle_ap(args: argparse.Namespace, logger=None) -> None:
    """Hand a parsed ``ap`` command to the native ``pa``.

    Parameters: args - parsed optional ``mode``; logger - existing diagnostics.
    Returns: None; the process is replaced or exits.
    """
    print(f"args={args} logger={logger}", file=_facade().sys.stderr)
    options = [] if args.mode is None else ["--", args.mode]
    run_native_command(_facade().AP_COMMAND, *options)
    print(None, file=_facade().sys.stderr)


def run_native_command(command: str, *options: str) -> None:
    """Replace this process with the native ``pa`` for a converted command.

    Parameters: command - converted subcommand name; options - its options.
    Returns: None; exits with an explanation when the program is not built.
    """
    print(f"command={command} options={options}", file=sys.stderr)
    # The native program returns text it cannot read here, which would never end.
    if any("\ud800" <= character <= "\udfff" for option in options for character in option):
        raise SystemExit("pa: arguments must be valid UTF-8")
    program = Path(__file__).resolve().parents[1] / "dist" / "pa"
    sys.stdout.flush()
    try:
        os.execv(program, ["pa", command, *options])
    except OSError as error:
        raise SystemExit(f"pa: {program} is not available ({error}). Run install.sh again.") from error

def handle_note_launch(args, logger=None):
    """Forward converted task launch options and emit one machine-readable result.

    Parameters: args - parsed launch options; logger - existing diagnostics.
    Returns: None.
    """
    print(f"args={args}, logger={logger}", file=_facade().sys.stderr)
    from .notes.note_launch_cli import launch_note_for_agent

    try:
        with _facade().redirect_stdout(_facade().sys.stderr):
            result = launch_note_for_agent(
                args.note_id, notes_file=args.notes_file, model=args.model,
                effort=args.effort, codex_instance=args.codex_instance, logger=logger,
            )
    except (OSError, ValueError) as error:
        print(_facade().json.dumps({"status": "error", "detail": str(error)}))
        raise SystemExit(1) from None
    print(_facade().json.dumps(result, ensure_ascii=False))
    print(None, file=_facade().sys.stderr)

