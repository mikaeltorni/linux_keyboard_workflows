"""Manual ``pa audit-agent-tasks`` scan for AI summaries shared by two notes.

This bridges the terminal command to :mod:`src.notes.agent_task_audit`,
resolving the same notes storage the interceptor uses (active tmux worktree,
configured git document, or session working copy) so the audit reads the very
document the overlay renders. Reporting never mutates the notes document;
only ``--fix`` clears the duplicated summaries.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..debug_logger import DebugLogger
from .agent_task_audit import AgentTaskConflict, repair_agent_task_conflicts
from .git_sync import NotesGitConfig
from .in_progress_cli import _build_store, _resolve_notes_storage, resolve_project_dir
from .notes_store import NotesStore


def _store_for_notes_file(notes_file: Path, logger: DebugLogger) -> NotesStore:
    """Build a read-only store bound to an explicit notes document path."""
    path = notes_file.expanduser()
    if path.suffix == ".txt":
        path = path.with_suffix(".json")
    project_dir = path.parent.parent if path.parent.name == ".notes-session" else path.parent
    return _build_store(
        path,
        project_dir=project_dir,
        persisted_path=None,
        legacy_current_path=project_dir / "notes.txt",
        config=NotesGitConfig.load(),
        logger=logger,
    )


def _conflict_to_dict(conflict: AgentTaskConflict) -> dict[str, Any]:
    """Serialize one conflict into a machine-readable mapping."""
    return {
        "title": conflict.title,
        "owner_id": conflict.owner_id,
        "duplicate_ids": list(conflict.duplicate_ids),
        "scores": {note_id: round(score, 3) for note_id, score in conflict.scores.items()},
    }


def audit_agent_tasks(
    *,
    fix: bool = False,
    notes_file: Path | None = None,
    project_dir: Path | None = None,
    logger: DebugLogger | None = None,
) -> list[AgentTaskConflict]:
    """Return (and optionally repair) AI summaries held by several notes.

    Args:
        fix: When true, clear the summary from every note but the owner.
        notes_file: Optional explicit notes document; otherwise the standard
            storage resolution (tmux worktree/git/session copy) is used.
        project_dir: Optional Phrase Automation root for storage resolution.
        logger: Shared file logger for diagnostics.

    Returns:
        The conflicts found, owner first in each.
    """
    active_logger = logger or DebugLogger(console_output=False)
    if notes_file is not None:
        store = _store_for_notes_file(Path(notes_file), active_logger)
        notes_path: Path = store.path
    else:
        root = resolve_project_dir(project_dir)
        notes_path, store = _resolve_notes_storage(root, logger=active_logger)
    conflicts = repair_agent_task_conflicts(store, dry_run=not fix, logger=active_logger)
    active_logger.file_log(
        "info",
        "agent_task_cli.py:audit_agent_tasks",
        notes_file=str(notes_path),
        fix=fix,
        conflict_count=len(conflicts),
    )
    return conflicts


def conflicts_payload(conflicts: list[AgentTaskConflict], *, fixed: bool) -> dict[str, Any]:
    """Return the JSON payload for ``pa audit-agent-tasks --json``.

    Args:
        conflicts: Conflicts from :func:`audit_agent_tasks`.
        fixed: Whether the duplicates were cleared.

    Returns:
        A serializable mapping with the repair mode and every conflict.
    """
    return {
        "fixed": fixed,
        "conflicts": [_conflict_to_dict(conflict) for conflict in conflicts],
    }


__all__ = ["audit_agent_tasks", "conflicts_payload"]
