"""Sibling module of /home/mk/projects/.worktrees/linux_keyboard_workflows/linux_keyboard_workflows_refactor-srp-src/src/notes/in_progress_cli.py (SRP split): linked.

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


def _package_checkout_root() -> Path:
    """Return the checkout this package was imported from.

    Split out from :func:`resolve_project_dir` so the last-resort fallback can
    be exercised (and canonicalized) independently of the explicit selectors.
    """
    return _facade().Path(__file__).resolve().parents[2]

def _project_id_for_path(store: NotesStore, project_path: str | None) -> str | None:
    """Match a launch directory or linked worktree to a configured project tag."""
    if not project_path:
        return None
    wanted = _facade().Path(project_path).expanduser().resolve()
    wanted_common = _facade()._git_common_root(wanted)
    for project in store.read_projects():
        if not project.path:
            continue
        candidate = _facade().Path(project.path).expanduser().resolve()
        if candidate == wanted:
            return project.id
        candidate_common = _facade()._git_common_root(candidate)
        if wanted_common is not None and candidate_common == wanted_common:
            return project.id
    return None

def _random_project_color() -> tuple[int, int, int]:
    """Return a random RGB triple suitable for a new project tag."""
    return (
        _facade().random.randint(0, 255),
        _facade().random.randint(0, 255),
        _facade().random.randint(0, 255),
    )

def _register_project_jump_binding(
    sequence: str,
    path: str,
    *,
    logger: DebugLogger,
) -> bool:
    """Persist ``§sequence`` → ``path`` in the live hotkey config (no push).

    Writes ``default.json`` directly so the installed ``pa`` entrypoint does not
    need ``scripts.bind_directory`` on ``sys.path`` (that import was failing in
    production and left projects without a jump sequence).

    Args:
        sequence: Shorthand typed after the law/§ key (e.g. ``kwad``).
        path: Absolute project directory to open.
        logger: Shared bridge logger.

    Returns:
        ``True`` when the binding was saved.
    """
    import json

    from ..sequence_generator import SequenceGenerator

    normalized = _facade()._jump_sequence_from_identifier(sequence)
    if not normalized:
        logger.file_log(
            "warning",
            "in_progress_cli.py:jump_sequence_empty",
            sequence=sequence,
            path=path,
        )
        return False
    expanded = str(_facade().Path(path).expanduser().resolve())
    if not _facade().Path(expanded).is_dir():
        logger.file_log(
            "warning",
            "in_progress_cli.py:jump_bind_missing_path",
            sequence=normalized,
            path=expanded,
        )
        return False
    config_path = _facade()._hotkey_config_path()
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.file_log(
            "warning",
            "in_progress_cli.py:jump_bind_read_failed",
            config=str(config_path),
            error=str(exc),
        )
        return False
    bindings = data.get("bindings")
    if not isinstance(bindings, list):
        bindings = []
        data["bindings"] = bindings

    # Drop any prior entry for this sequence or this path so replace is reliable.
    kept: list[object] = []
    for entry in bindings:
        if not isinstance(entry, dict):
            kept.append(entry)
            continue
        seq = str(entry.get("sequence") or "").lower()
        entry_path = entry.get("path") or ""
        try:
            entry_resolved = (
                str(_facade().Path(str(entry_path)).expanduser().resolve()) if entry_path else ""
            )
        except OSError:
            entry_resolved = str(entry_path)
        if seq == normalized or entry_resolved == expanded:
            continue
        kept.append(entry)
    bindings = kept
    data["bindings"] = bindings

    reserved = {
        str(entry.get("sequence") or "").lower()
        for entry in bindings
        if isinstance(entry, dict) and entry.get("sequence")
    }
    generator = SequenceGenerator(logger=None)
    if generator.has_prefix_conflict(normalized, reserved):
        logger.file_log(
            "warning",
            "in_progress_cli.py:jump_bind_prefix_conflict",
            sequence=normalized,
            path=expanded,
        )
        return False

    bindings.append(
        {
            "sequence": normalized,
            "description": f"Open {_facade().Path(expanded).name} directory",
            "action": "change_directory",
            "path": expanded,
            "project_name": _facade().Path(expanded).name,
        }
    )
    try:
        config_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        logger.file_log(
            "warning",
            "in_progress_cli.py:jump_bind_write_failed",
            config=str(config_path),
            error=str(exc),
        )
        return False

    # Commit config only (never push) when the live checkout is a git repo.
    try:
        repo = config_path.parent
        if (repo / ".git").exists() or (repo / ".git").is_file():
            _facade().subprocess.run(
                ["git", "add", "--", str(config_path)],
                cwd=repo,
                check=False,
                stdout=_facade().subprocess.DEVNULL,
                stderr=_facade().subprocess.DEVNULL,
                timeout=10,
            )
            _facade().subprocess.run(
                [
                    "git",
                    "commit",
                    "-m",
                    f"chore(bind-directory): bind {normalized} -> {expanded}",
                ],
                cwd=repo,
                check=False,
                stdout=_facade().subprocess.DEVNULL,
                stderr=_facade().subprocess.DEVNULL,
                timeout=15,
            )
    except (OSError, _facade().subprocess.SubprocessError):
        pass

    logger.file_log(
        "info",
        "in_progress_cli.py:jump_bind",
        sequence=normalized,
        path=expanded,
        config=str(config_path),
        ok=True,
    )
    return True

def register_project_for_path(
    project_path: str,
    *,
    name: str | None = None,
    label: str = "",
    project_dir: Path | None = None,
    random_color: RandomColor | None = None,
    bind_jump: bool = True,
    reload_bindings: bool = True,
    logger: DebugLogger | None = None,
) -> dict[str, Any]:
    """Register a notes project for a repository path without a UI dialog.

    Idempotent: when ``project_path`` (or a linked worktree of the same git
    common root) already matches a project tag, that existing project is
    returned with ``status="exists"`` and nothing is mutated.

    Args:
        project_path: Absolute or ``~``-relative directory to bind.
        name: Optional display name; defaults to PascalCase of the folder basename.
        label: Optional short external label left of the project color square.
        project_dir: Phrase Automation root for notes storage resolution.
        random_color: RGB factory; defaults to :func:`_random_project_color`.
        bind_jump: When True, also write a ``§`` jump binding into ``default.json``.
        reload_bindings: When True and a jump bind succeeds, soft-reload the app
            window so the new sequence is live (set False for bulk registration).
        logger: Shared bridge logger.

    Returns:
        Machine-readable mapping with at least ``status`` (``created``,
        ``exists``, or ``error``), plus project fields when successful.
    """
    active_logger = logger or _facade().DebugLogger(console_output=False)
    color_factory = random_color or _facade()._random_project_color
    root = _facade().resolve_project_dir(project_dir)
    notes_path, store = _facade()._resolve_notes_storage(root, logger=active_logger)

    try:
        wanted = _facade().Path(project_path).expanduser().resolve()
    except (OSError, RuntimeError) as exc:
        return {
            "status": "error",
            "detail": f"invalid path: {exc}",
            "notes_file": str(notes_path),
        }
    if not wanted.is_dir():
        active_logger.file_log(
            "warning",
            "in_progress_cli.py:register_project_missing_dir",
            project_path=str(wanted),
        )
        return {
            "status": "error",
            "detail": f"not a directory: {wanted}",
            "notes_file": str(notes_path),
        }

    existing_id = _facade()._project_id_for_path(store, str(wanted))
    if existing_id is not None:
        existing = next(
            (project for project in store.read_projects() if project.id == existing_id),
            None,
        )
        active_logger.file_log(
            "info",
            "in_progress_cli.py:register_project_exists",
            project_id=existing_id,
            project_path=str(wanted),
        )
        return {
            "status": "exists",
            "project_id": existing_id,
            "name": existing.name if existing is not None else None,
            "path": existing.path if existing is not None else str(wanted),
            "color": list(existing.color) if existing is not None else None,
            "label": existing.label if existing is not None else "",
            "jump_sequence": None,
            "jump_bound": False,
            "notes_file": str(notes_path),
        }

    bind_path = _facade()._canonical_project_path(str(wanted))
    display_name = (name or "").strip() or _facade().default_project_display_name(bind_path.name)
    if not display_name:
        return {
            "status": "error",
            "detail": "blank project name",
            "notes_file": str(notes_path),
        }

    color = color_factory()
    created = store.add_project(display_name, color, label=label)
    if created is None:
        active_logger.file_log(
            "warning",
            "in_progress_cli.py:register_project_create_failed",
            project_path=str(bind_path),
            name=display_name,
        )
        return {
            "status": "error",
            "detail": "project create failed (blank name or project list full)",
            "notes_file": str(notes_path),
        }
    updated = store.set_project_path(created.id, str(bind_path))
    project_id = updated.id if updated is not None else created.id
    jump = _facade()._suggest_jump_sequence(bind_path.name, logger=active_logger) if bind_jump else ""
    bound = False
    if bind_jump and jump:
        bound = _facade()._register_project_jump_binding(jump, str(bind_path), logger=active_logger)
        if bound and reload_bindings:
            _facade()._soft_reload_app_bindings(active_logger)
    active_logger.file_log(
        "info",
        "in_progress_cli.py:register_project_created",
        project_id=project_id,
        name=created.name,
        path=str(bind_path),
        color=list(color),
        label=label or None,
        jump_sequence=jump or None,
        jump_bound=bound,
    )
    return {
        "status": "created",
        "project_id": project_id,
        "name": created.name,
        "path": str(bind_path),
        "color": list(color),
        "label": label or "",
        "jump_sequence": jump or None,
        "jump_bound": bound,
        "notes_file": str(notes_path),
    }

def _offer_new_project_for_path(
    store: NotesStore,
    project_path: str,
    *,
    prompt_project_identifier: PromptProjectIdentifier,
    random_color: RandomColor,
    logger: DebugLogger,
) -> str | None:
    """Offer to register an unknown launch path as a project tag.

    Args:
        store: Live notes store receiving the optional new project.
        project_path: Launch directory that did not match any project.
        prompt_project_identifier: Modal callback returning the typed
            identifier, or ``None`` to skip (dialog by default).
        random_color: RGB factory for the new project.
        logger: Shared bridge logger.

    Returns:
        New project id when the user confirms and creation succeeds; otherwise
        ``None`` (cancel, blank, full list, or create failure).
    """
    bind_path = _facade()._canonical_project_path(project_path)
    suggested = bind_path.name
    if not suggested:
        logger.file_log(
            "warning",
            "in_progress_cli.py:offer_new_project_blank_name",
            project_path=project_path,
        )
        return None
    logger.file_log(
        "info",
        "in_progress_cli.py:offer_new_project",
        project_path=str(bind_path),
        suggested_name=suggested,
    )
    try:
        identifier = prompt_project_identifier(str(bind_path), suggested)
    except Exception as exc:  # pragma: no cover - defensive boundary
        logger.file_log(
            "warning",
            "in_progress_cli.py:offer_new_project_confirm_failed",
            project_path=str(bind_path),
            error=str(exc),
        )
        return None
    if isinstance(identifier, bool):
        # Legacy yes/no callbacks: True keeps the basename, False cancels.
        name = suggested if identifier else None
    else:
        name = (identifier or "").strip() or None
    if not name:
        logger.file_log(
            "info",
            "in_progress_cli.py:offer_new_project_declined",
            project_path=str(bind_path),
            suggested_name=suggested,
        )
        return None
    color = random_color()
    created = store.add_project(name, color)
    if created is None:
        logger.file_log(
            "warning",
            "in_progress_cli.py:offer_new_project_create_failed",
            project_path=str(bind_path),
            name=name,
        )
        return None
    updated = store.set_project_path(created.id, str(bind_path))
    project_id = updated.id if updated is not None else created.id
    # Prefer the typed identifier as the § sequence (users often type a short
    # mnemonic such as ``kwad``); fall back to a path-derived sequence.
    jump = _facade()._jump_sequence_from_identifier(created.name) or _facade()._suggest_jump_sequence(
        bind_path.name, logger=logger
    )
    bound = _facade()._register_project_jump_binding(jump, str(bind_path), logger=logger)
    if bound:
        _facade()._soft_reload_app_bindings(logger)
    logger.file_log(
        "info",
        "in_progress_cli.py:offer_new_project_created",
        project_id=project_id,
        name=created.name,
        path=str(bind_path),
        color=list(color),
        jump_sequence=jump or None,
        jump_bound=bound,
    )
    return project_id

def mark_in_progress_done(
    note_id: str,
    *,
    notes_file: Path,
    done_max_entries: int | None = 200,
    logger: DebugLogger | None = None,
) -> bool:
    """Move one linked in-progress note to ``done_notes`` by stable id.

    Args:
        note_id: Stable id returned by :func:`add_in_progress_note`.
        notes_file: Exact JSON document returned with the note id.
        done_max_entries: Optional retention cap for ``done_notes``.
        logger: Shared file logger for bridge diagnostics.

    Returns:
        ``True`` when the note moved; ``False`` when it was absent or invalid.
    """
    path = _facade().Path(notes_file).expanduser()
    if path.suffix == ".txt":
        path = path.with_suffix(".json")
    active_logger = logger or _facade().DebugLogger(console_output=False)
    source = _facade()._linked_in_progress_store(path, active_logger)
    try:
        moved = source.move_by_id(
            note_id,
            "done_notes",
            target_cap=done_max_entries if done_max_entries and done_max_entries > 0 else None,
        )
    except (OSError, ValueError) as exc:
        active_logger.file_log(
            "error",
            "in_progress_cli.py:mark_in_progress_done",
            note_id=note_id,
            notes_file=str(path),
            moved=False,
            error=str(exc),
        )
        return False
    active_logger.file_log(
        "info" if moved is not None else "warning",
        "in_progress_cli.py:mark_in_progress_done",
        note_id=note_id,
        notes_file=str(path),
        moved=moved is not None,
    )
    return moved is not None

def mark_in_progress_transferred(
    note_id: str,
    *,
    notes_file: Path,
    harness: str | None = None,
    model: str | None = None,
    effort: str | None = None,
    codex_instance: int | None = None,
    worktree: str | None = None,
    logger: DebugLogger | None = None,
) -> bool:
    """Apply transfer provenance and optional receiver ownership to one note.

    Args:
        note_id: Stable id carried by the ACC source session.
        notes_file: Exact shared JSON document carried by that session.
        harness: Receiving launcher id. When omitted, retain the legacy
            provenance-only behavior.
        model: Receiving model id, or empty to clear its override.
        effort: Receiving reasoning effort, or empty to clear its override.
        codex_instance: Positive receiving CX instance, or ``None``.
        worktree: Receiving worktree path, or empty to clear its assignment.
        logger: Shared file logger for bridge diagnostics.

    Returns:
        ``True`` when the note was found and marked, otherwise ``False``.
    """
    path = _facade().Path(notes_file).expanduser()
    if path.suffix == ".txt":
        path = path.with_suffix(".json")
    active_logger = logger or _facade().DebugLogger(console_output=False)
    source = _facade()._linked_in_progress_store(path, active_logger)
    try:
        if str(harness or "").strip():
            updated = source.retarget_transferred_agent_by_id(
                note_id,
                harness=str(harness),
                model=model,
                effort=effort,
                codex_instance=codex_instance,
                worktree=worktree,
            )
        else:
            updated = source.set_agent_transferred_by_id(note_id, True)
    except (OSError, ValueError) as exc:
        active_logger.file_log(
            "error",
            "in_progress_cli.py:mark_in_progress_transferred",
            note_id=note_id,
            notes_file=str(path),
            marked=False,
            error=str(exc),
        )
        return False
    active_logger.file_log(
        "info" if updated is not None else "warning",
        "in_progress_cli.py:mark_in_progress_transferred",
        note_id=note_id,
        notes_file=str(path),
        marked=updated is not None,
        receiver_harness=str(harness or "").strip() or None,
        receiver_worktree=str(worktree or "").strip() or None,
    )
    return updated is not None

def _linked_in_progress_store(path: Path, logger: DebugLogger) -> NotesStore:
    """Build the Git-sync-aware store for an exact linked notes document."""
    project_dir = path.parent.parent if path.parent.name == ".notes-session" else path.parent
    config = _facade().NotesGitConfig.load()
    persisted_path = config.notes_path(project_dir / "notes.json")
    return _facade()._build_store(
        path,
        project_dir=project_dir,
        persisted_path=(
            persisted_path
            if config.mode == "git"
            and path.resolve() == _facade().resolve_session_working_copy_path(project_dir).resolve()
            else None
        ),
        legacy_current_path=project_dir / "notes.txt",
        config=config,
        logger=logger,
    )

