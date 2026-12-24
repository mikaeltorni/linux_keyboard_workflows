"""Application entry point for the phrase automation service and CLI."""

from contextlib import ExitStack, redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import sys

from .cli import (
    ADD_PROJECT_COMMAND,
    AP_COMMAND,
    DUPECHECK_INTERVAL_COMMAND,
    ENV_COMMAND,
    AUDIT_AGENT_TASKS_NAMES,
    FIND_DUPLICATES_NAMES,
    FAST_ARCHIVE_PARTIAL_COMMAND,
    HELP_COMMAND,
    MARK_TRANSFERRED_COMMAND,
    NOTE_ADD_COMMAND,
    NOTE_LAUNCH_COMMAND,
    NOTE_UPDATE_COMMAND,
    PROJECT_SHORTCUT_COMMAND,
    CLIArgumentsParser,
    handle_add_in_progress_note,
    handle_add_project,
    handle_ap,
    handle_fast_archive,
    handle_fast_archive_test,
    handle_dupecheck_interval,
    handle_env,
    handle_audit_agent_tasks,
    handle_find_duplicates,
    handle_help,
    handle_mark_in_progress_done,
    handle_mark_in_progress_transferred,
    handle_note_add,
    handle_note_launch,
    handle_note_update,
    handle_project_shortcut,
    handle_print_commands,
)
from .debug_logger import DebugLogger
from .hotkey.settings import HotkeySettings
from .interceptor import HotkeyInterceptor
from .interceptor_builder import HotkeyInterceptorBuilder
from .notes.in_progress_cli import resolve_project_dir
from .partial_archive import run_partial_archive
from .service_console import drop_routine_traces


def _key_logging_enabled() -> bool:
    """Return whether sensitive key-event logging was explicitly enabled.

    The environment variable is a developer override. Otherwise, the value is
    read from the installer-managed ``key-logging.conf`` file. Missing or
    malformed settings fail closed.
    """
    environment_value = os.environ.get("KBW_KEYSTROKE_LOGGING")
    if environment_value is not None:
        return environment_value.strip().lower() in {"1", "true", "yes", "on"}

    config_dir = Path(
        os.environ.get(
            "KBW_CONFIG_DIR",
            Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
            / "phrase-automation",
        )
    )
    try:
        return (config_dir / "key-logging.conf").read_text(encoding="utf-8").strip() == "enabled=true"
    except OSError:
        return False


def build_debug_logger(
    project_dir: Path | None = None,
    *,
    console_output: bool = True,
) -> DebugLogger:
    """Create the shared application logger from environment settings.

    Args:
        project_dir: Repository root whose ``.log`` directory receives logs.
        console_output: Whether diagnostics are mirrored to stdout.
    """
    resolved_project_dir = project_dir or Path(os.environ.get("KBW_PROJECT_DIR", Path.cwd()))
    return DebugLogger(
        enabled=os.environ.get("KBW_DEBUG", "") == "1",
        keystroke_logging=_key_logging_enabled(),
        log_path=resolved_project_dir / ".log" / "phrase_automation.log",
        console_output=console_output,
    )


def build_interceptor(logger: DebugLogger) -> HotkeyInterceptor:
    """Build a configured hotkey interceptor."""
    logger.log_entry(
        "app.py_build_interceptor",
        logger=logger,
        resolved_logger=logger.__class__.__name__,
    )
    builder = HotkeyInterceptorBuilder(logger=logger)
    return builder.build()


def _run_interceptor(interceptor: HotkeyInterceptor) -> None:
    """Keep terminal backpressure and routine traces off the evdev thread and its workers.

    Parameters: interceptor - configured keyboard service.
    Returns: None.
    """
    print(f"interceptor={object.__repr__(interceptor)}", file=sys.stderr)
    with ExitStack() as stack:
        for output, redirect in ((sys.stdout, redirect_stdout), (sys.stderr, redirect_stderr)):
            if output is None or not output.isatty():
                continue
            # Reopen the tty instead of changing flags shared with tmux
            # and child processes. Write through to a nonblocking raw
            # stream so a full terminal can drop diagnostics without waiting.
            try:
                fd = os.open(
                    f"/proc/self/fd/{output.fileno()}",
                    os.O_WRONLY | os.O_NONBLOCK | os.O_NOCTTY,
                )
            except OSError:
                # A missing procfs must not leave a blocking tty on the input path.
                console = stack.enter_context(open(os.devnull, "w", encoding="utf-8"))
            else:
                console = stack.enter_context(io.TextIOWrapper(
                    io.FileIO(fd, "w"), encoding=output.encoding, errors=output.errors,
                    write_through=True,
                ))
            stack.enter_context(redirect(console))
        if os.environ.get("KBW_DEBUG", "") != "1":
            stack.enter_context(drop_routine_traces())
        interceptor.run()
    print(None, file=sys.stderr)


def main() -> None:
    """Dispatch one parsed CLI request or start the hotkey interceptor.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none", file=sys.stderr)
    machine_command = len(sys.argv) > 1 and sys.argv[1] in {
        "add-in-progress",
        NOTE_ADD_COMMAND,
        NOTE_LAUNCH_COMMAND,
        NOTE_UPDATE_COMMAND,
        "mark-in-progress-done",
        MARK_TRANSFERRED_COMMAND,
        ADD_PROJECT_COMMAND,
        "fast-archive",
        "fast-archive-noworktrees",
        "fast-archive-test",
        FAST_ARCHIVE_PARTIAL_COMMAND,
        *FIND_DUPLICATES_NAMES,
        *AUDIT_AGENT_TASKS_NAMES,
        DUPECHECK_INTERVAL_COMMAND,
        AP_COMMAND,
        ENV_COMMAND,
        PROJECT_SHORTCUT_COMMAND,
        HELP_COMMAND,
    }
    project_dir = (
        resolve_project_dir()
        if machine_command
        else Path(os.environ.get("KBW_PROJECT_DIR", Path.cwd()))
    )
    logger = build_debug_logger(project_dir, console_output=not machine_command)
    logger.info(
        "app.py_main_start",
        project_dir=str(project_dir),
        key_logging_enabled=logger.keystroke_logging,
    )
    logger.log_entry("app.py_main")

    if not machine_command:
        settings = HotkeySettings(logger=logger)
    elif sys.argv[1] == PROJECT_SHORTCUT_COMMAND:
        # Config auto-generation can emit warnings. Keep ``pa sc`` stdout
        # machine-readable so command substitution returns only the shortcut.
        with redirect_stdout(sys.stderr):
            settings = HotkeySettings(logger=logger)
    else:
        settings = None
    bindings = [] if settings is None else settings.get_bindings()
    cli_parser = CLIArgumentsParser(logger=logger, bindings=bindings)
    args = cli_parser.parse()

    if args.command == HELP_COMMAND:
        handle_help(args, cli_parser, logger=logger)
        sys.exit(0)

    if args.command == "ls":
        if settings is None:  # pragma: no cover - guarded by machine_command
            raise RuntimeError("hotkey settings unavailable for command listing")
        handle_print_commands(settings.get_bindings(), logger=logger)
        sys.exit(0)

    if args.command == PROJECT_SHORTCUT_COMMAND:
        if settings is None:  # pragma: no cover - guarded by machine_command
            raise RuntimeError("hotkey settings unavailable for shortcut lookup")
        handle_project_shortcut(settings.get_bindings(), logger=logger)
        sys.exit(0)

    if args.command == "add-in-progress":
        handle_add_in_progress_note(args, logger=logger)
        sys.exit(0)

    if args.command == NOTE_LAUNCH_COMMAND:
        handle_note_launch(args, logger=logger)
        sys.exit(0)

    if args.command == NOTE_ADD_COMMAND:
        handle_note_add(args, logger=logger)
        sys.exit(0)

    if args.command == NOTE_UPDATE_COMMAND:
        handle_note_update(args, logger=logger)
        sys.exit(0)

    if args.command == ADD_PROJECT_COMMAND:
        handle_add_project(args, logger=logger)
        sys.exit(0)

    if args.command == "mark-in-progress-done":
        handle_mark_in_progress_done(args, logger=logger)
        sys.exit(0)

    if args.command == MARK_TRANSFERRED_COMMAND:
        handle_mark_in_progress_transferred(args, logger=logger)
        sys.exit(0)

    if args.command == DUPECHECK_INTERVAL_COMMAND:
        handle_dupecheck_interval(args, logger=logger)
        sys.exit(0)

    if args.command == AP_COMMAND:
        handle_ap(args, logger=logger)
        sys.exit(0)

    if args.command == ENV_COMMAND:
        handle_env(args, logger=logger)
        sys.exit(0)

    if args.command in FIND_DUPLICATES_NAMES:
        handle_find_duplicates(args, logger=logger)
        sys.exit(0)

    if args.command in AUDIT_AGENT_TASKS_NAMES:
        handle_audit_agent_tasks(args, logger=logger)
        sys.exit(0)

    if args.command == "fast-archive":
        handle_fast_archive(logger=logger)
        sys.exit(0)

    if args.command == "fast-archive-noworktrees":
        handle_fast_archive(logger=logger, exclude_worktrees=True)
        sys.exit(0)

    if args.command == FAST_ARCHIVE_PARTIAL_COMMAND:
        run_partial_archive(logger=logger)
        sys.exit(0)

    if args.command == "fast-archive-test":
        handle_fast_archive_test(logger=logger)
        sys.exit(0)

    _run_interceptor(build_interceptor(logger))
    print(None, file=sys.stderr)
