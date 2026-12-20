"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/in_progress_cli.py (SRP split): resolve.

The facade in_progress_cli.py re-exports these names so existing
imports keep working; cross-module lookups go through the facade so
monkeypatching the facade module keeps affecting callers.
"""
from __future__ import annotations

import os
import random
import re
import subprocess
import sys
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any
from ..debug_logger import DebugLogger
from ..keyboard_passthrough import (
    disable_keyboard_passthrough,
    enable_keyboard_passthrough,
)
from .browse_filter import FILTER_NONE, BrowseFilterState
from .git_sync import NotesGitConfig, NotesGitSync
from .notes_store import NotesStore
from .session_working_copy import (
    flush_session_working_copy,
    resolve_session_working_copy_path,
    seed_session_working_copy,
)

import importlib as _importlib


def _facade():
    """Return the facade module notes.in_progress_cli (lazy import avoids a cycle).

    Parameters: none.
    Returns: the notes.in_progress_cli module, which re-exports every name moved out of it.
    """
    return _importlib.import_module(__package__ + "." + 'in_progress_cli')

from .in_progress_cli_constants import PromptProjectIdentifier, RandomColor


def _tmux_environment_dir(variable: str) -> Path | None:
    """Return a directory stored in the Phrase Automation tmux session env.

    Args:
        variable: Session environment variable name.

    Returns:
        The resolved directory when the variable is set to an existing path.
    """
    session = _facade().os.environ.get("PHRASE_AUTOMATION_TMUX_SESSION", "phrase_automation")
    try:
        result = _facade().subprocess.run(
            [
                "tmux",
                "show-environment",
                "-t",
                session,
                variable,
            ],
            stdout=_facade().subprocess.PIPE,
            stderr=_facade().subprocess.DEVNULL,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, _facade().subprocess.SubprocessError):
        return None
    prefix = f"{variable}="
    value = result.stdout.strip() if result.returncode == 0 else ""
    if not value.startswith(prefix):
        return None
    candidate = _facade().Path(value.removeprefix(prefix)).expanduser()
    return candidate.resolve() if candidate.is_dir() else None

def _tmux_active_project_dir() -> Path | None:
    """Return the worktree used as the launch directory for agent terminals."""
    return _facade()._tmux_environment_dir("PHRASE_AUTOMATION_ACTIVE_WORKTREE")

def _tmux_interceptor_project_dir() -> Path | None:
    """Return the service checkout that owns the desktop interceptor."""
    return _facade()._tmux_environment_dir("PHRASE_AUTOMATION_PROJECT_DIR")

def resolve_project_dir(project_dir: Path | None = None) -> Path:
    """Resolve the Phrase Automation root used by terminal bridge commands.

    The last resort — the checkout this package was imported from — is mapped
    back to the canonical repository root when it is a linked git worktree. The
    installed ``pa`` console script is an editable install pinned to whatever
    checkout it was created from, so a `pa` installed from a task worktree kept
    resolving that worktree even after it went stale. Terminal ``ca``/``cca``
    launches then wrote their in-progress note into the worktree's own
    ``.notes-session`` document and never showed up in the running app.
    Explicit selections (an in-process root, the tmux active worktree, or
    ``PHRASE_AUTOMATION_PROJECT_DIR``) are deliberate and stay untouched.

    Args:
        project_dir: Explicit root supplied by an in-process caller.

    Returns:
        The explicit root, active tmux worktree, or configured root when one is
        given; otherwise the canonical repository root of the package checkout.
    """
    explicit_root = (
        project_dir
        or _facade()._tmux_active_project_dir()
        or _facade()._env_project_dir()
    )
    if explicit_root is not None:
        return explicit_root.expanduser().resolve()

    checkout = _facade()._package_checkout_root()
    canonical = _facade()._git_common_root(checkout)
    if canonical is not None and canonical != checkout and canonical.is_dir():
        _facade().DebugLogger(console_output=False).file_log(
            "info",
            "in_progress_cli.py:resolve_project_dir_canonicalized",
            package_checkout=str(checkout),
            canonical_root=str(canonical),
        )
        return canonical
    return checkout

def _zenity_project_identifier_dialog(path: str, suggested_name: str) -> str | None:
    """Fallback Zenity entry dialog when GTK is unavailable.

    Args:
        path: Absolute directory that would be bound.
        suggested_name: Basename pre-filled in the entry.

    Returns:
        Typed identifier, or ``None`` when cancelled/unavailable.
    """
    body = (
        f"Unknown project path:\n{path}\n\n"
        "Type a project identifier and press Enter "
        "(random color). Cancel or clear to skip."
    )
    try:
        result = _facade().subprocess.run(
            [
                "zenity",
                "--entry",
                "--title=New project",
                f"--text={body}",
                f"--entry-text={suggested_name}",
                "--width=560",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=_facade()._PROJECT_IDENTIFIER_DIALOG_TIMEOUT_S,
        )
    except (FileNotFoundError, OSError, _facade().subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return (result.stdout or "").strip() or None

def _soft_reload_app_bindings(logger: DebugLogger) -> None:
    """Do not respawn the interceptor; a tmux restart destroys uinput.

    Jump bindings are read at interceptor start. Respawning ``phrase_automation:app``
    to pick up a new bind hotplugs ``section-interceptor`` into Xorg and starts
    mutter's NVIDIA RandR probe loop. Log only; the next natural start loads
    the bind. Failures never raise.

    Args:
        logger: Shared bridge logger.
    """
    logger.file_log(
        "info",
        "in_progress_cli.py:soft_reload_app_skipped",
        reason="respawn_creates_uinput_nvidia_dfp_loop",
    )

def _suggest_jump_sequence(folder_name: str, *, logger: DebugLogger) -> str:
    """Pick a short § jump sequence from a folder name using SequenceGenerator.

    Falls back to the alphanumeric slug of ``folder_name`` when generation
    cannot reserve a short candidate against the live config (e.g. empty name).

    Args:
        folder_name: Checkout basename used for tokenization.
        logger: Shared bridge logger.

    Returns:
        Lowercase alphanumeric sequence (may still conflict; binding validates).
    """
    import json

    from ..sequence_generator import SequenceGenerator

    reserved: set[str] = set()
    config_path = _facade()._hotkey_config_path()
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
        for entry in data.get("bindings") or []:
            if isinstance(entry, dict) and entry.get("sequence"):
                reserved.add(str(entry["sequence"]).lower())
    except (OSError, json.JSONDecodeError, TypeError):
        reserved = set()
    generator = SequenceGenerator(logger=None)
    generated = generator.generate_sequence(folder_name, reserved)
    if generated:
        return generated
    fallback = _facade()._jump_sequence_from_identifier(folder_name)
    logger.file_log(
        "info",
        "in_progress_cli.py:jump_sequence_fallback",
        folder_name=folder_name,
        sequence=fallback or None,
    )
    return fallback

def _resolve_project_id_for_launch(
    store: NotesStore,
    project_path: str | None,
    *,
    prompt_project_identifier: PromptProjectIdentifier,
    random_color: RandomColor,
    logger: DebugLogger,
) -> str | None:
    """Match or optionally create a project tag for a console launch path.

    Args:
        store: Notes store with the shared projects catalog.
        project_path: Launch cwd from the terminal bridge, or ``None``.
        prompt_project_identifier: Modal identifier callback used only when
            the path matches no existing project.
        random_color: RGB factory used when the user confirms a new project.
        logger: Shared bridge logger.

    Returns:
        Matching or newly created project id, or ``None`` when untagged.
    """
    if not project_path:
        return None
    matched = _facade()._project_id_for_path(store, project_path)
    if matched is not None:
        return matched
    # Only offer when the path exists as a directory; garbage paths stay silent.
    try:
        resolved = _facade().Path(project_path).expanduser().resolve()
    except (OSError, RuntimeError):
        return None
    if not resolved.is_dir():
        logger.file_log(
            "info",
            "in_progress_cli.py:unknown_project_path_missing",
            project_path=project_path,
        )
        return None
    return _facade()._offer_new_project_for_path(
        store,
        str(resolved),
        prompt_project_identifier=prompt_project_identifier,
        random_color=random_color,
        logger=logger,
    )

def _resolve_notes_storage(
    project_dir: Path,
    *,
    logger: DebugLogger,
) -> tuple[Path, NotesStore]:
    """Resolve explicit or managed notes storage with its configured Git sync.

    Parameters: project_dir - physical Phrase Automation service checkout; logger - shared diagnostics.
    Returns: exact document path and its in-progress store, with sync for a managed session path.
    """
    print(f"project_dir={project_dir}, logger={logger}", file=_facade().sys.stderr)
    override = _facade().os.environ.get(_facade().PHRASE_AUTOMATION_NOTES_FILE_ENV)
    if override:
        override_path = _facade().Path(override).expanduser()
        if (
            override_path.parent.name == ".notes-session"
            and override_path.parent.parent.resolve() != project_dir.resolve()
        ):
            override = None
    config = _facade().NotesGitConfig.load()
    session_path = _facade().resolve_session_working_copy_path(project_dir)
    if override:
        legacy_current_path = _facade().Path(override).expanduser()
        notes_path = legacy_current_path
        if notes_path.suffix == ".txt":
            notes_path = notes_path.with_suffix(".json")
        managed_session = notes_path.resolve() == session_path.resolve()
        result = notes_path, _facade()._build_store(
            notes_path,
            project_dir=project_dir,
            persisted_path=config.notes_path(project_dir / "notes.json") if managed_session else None,
            legacy_current_path=legacy_current_path,
            config=config,
            logger=logger,
        )
        print(result, file=_facade().sys.stderr)
        return result

    persisted_path = config.notes_path(project_dir / "notes.json")
    # Synchronize the assigned repository before seeding the session copy, so
    # this machine command sees the same remote state as the interactive app.
    if config.mode == "git":
        _facade().NotesGitSync(config, logger=logger).pull()
    if not session_path.exists():
        _facade().seed_session_working_copy(persisted_path, session_path, logger=logger)
    result = session_path, _facade()._build_store(
        session_path,
        project_dir=project_dir,
        persisted_path=persisted_path,
        legacy_current_path=project_dir / "notes.txt",
        config=config,
        logger=logger,
    )
    print(result, file=_facade().sys.stderr)
    return result

