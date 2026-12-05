"""Manual ``pa find-duplicates`` scan over the shared notes document.

This bridges the terminal command to :meth:`NotesStore.find_duplicate_clusters`,
resolving the same notes storage the interceptor uses (active tmux worktree,
configured git document, or session working copy) so a user can list redundant
near-duplicate notes from any shell. It never mutates the notes document.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..debug_logger import DebugLogger
from .duplicate_detection import DEFAULT_THRESHOLD
from .git_sync import NotesGitConfig
from .in_progress_cli import (
    _build_store,
    _resolve_notes_storage,
    resolve_project_dir,
)
from .notes_store import NoteDuplicate, NotesStore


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


def _cluster_to_dict(cluster: list[NoteDuplicate]) -> dict[str, Any]:
    """Serialize one near-duplicate cluster into a machine-readable mapping."""
    return {
        "size": len(cluster),
        "notes": [
            {
                "id": member.note.id,
                "text": member.note.text,
                "collection": member.collection,
                "score": round(member.score, 3),
            }
            for member in cluster
        ],
    }


def find_duplicate_clusters(
    *,
    threshold: float = DEFAULT_THRESHOLD,
    notes_file: Path | None = None,
    project_dir: Path | None = None,
    logger: DebugLogger | None = None,
) -> list[dict[str, Any]]:
    """Return near-duplicate clusters from the resolved notes document.

    Args:
        threshold: Minimum content similarity (``0.0``-``1.0``) linking notes.
        notes_file: Optional explicit notes document; otherwise the standard
            storage resolution (tmux worktree/git/session copy) is used.
        project_dir: Optional Phrase Automation root for storage resolution.
        logger: Shared file logger for diagnostics.

    Returns:
        A list of serializable cluster mappings, largest cluster first.
    """
    active_logger = logger or DebugLogger(console_output=False)
    if notes_file is not None:
        store = _store_for_notes_file(Path(notes_file), active_logger)
        notes_path: Path = store.path
    else:
        root = resolve_project_dir(project_dir)
        notes_path, store = _resolve_notes_storage(root, logger=active_logger)
    clusters = store.find_duplicate_clusters(threshold=threshold)
    active_logger.file_log(
        "info",
        "duplicate_cli.py:find_duplicate_clusters",
        notes_file=str(notes_path),
        threshold=threshold,
        cluster_count=len(clusters),
    )
    return [_cluster_to_dict(cluster) for cluster in clusters]


def format_clusters(clusters: list[dict[str, Any]], *, threshold: float) -> str:
    """Render near-duplicate clusters as a human-readable terminal report.

    Args:
        clusters: Cluster mappings from :func:`find_duplicate_clusters`.
        threshold: The similarity threshold used, echoed in the header.

    Returns:
        A printable multi-line report; a friendly one-liner when nothing matched.
    """
    if not clusters:
        return f"No near-duplicate notes found (threshold {threshold:.2f})."
    lines = [
        f"Found {len(clusters)} near-duplicate group(s) "
        f"(threshold {threshold:.2f}):",
    ]
    for index, cluster in enumerate(clusters, start=1):
        lines.append("")
        lines.append(f"Group {index} ({cluster['size']} notes):")
        for member in cluster["notes"]:
            score = member["score"]
            marker = "•" if score >= 1.0 else f"~{score:.2f}"
            lines.append(f"  [{marker}] ({member['collection']}) {member['text']}")
    return "\n".join(lines)
