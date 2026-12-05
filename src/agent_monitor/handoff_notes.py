"""In-progress note candidates for project-path agent correlation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class HandoffNote:
    """One in-progress note that may correlate to a live agent by project path.

    Attributes:
        note_id: Stable in-progress note id.
        notes_file: Shared ``notes.json`` path (session working copy).
        project_path: Absolute tagged-repo path used to match tracker ``cwd``.
        text: Note text used to distinguish concurrent same-project prompts.
        agent_task: Persisted ACC title used to recover a displaced session link.
    """

    note_id: str
    notes_file: str
    project_path: str
    text: str = ""
    agent_task: str = ""


def normalize_project_path(path: str) -> str:
    """Return a resolved path key for project-path matching."""
    text = (path or "").strip()
    if not text:
        return ""
    try:
        return str(Path(text).expanduser().resolve())
    except OSError:
        return text.rstrip("/")


def agent_project_paths(agent: dict[str, Any]) -> set[str]:
    """Return normalized cwd/project paths declared on one tracker agent."""
    paths = {
        normalize_project_path(str(agent.get("cwd") or "")),
        normalize_project_path(str(agent.get("project_path") or "")),
    }
    paths.discard("")
    return paths


def handoff_notes_from_stores(
    notes_store,
    in_progress_store,
) -> list[HandoffNote]:
    """Build project-path handoff candidates from live in-progress notes.

    Args:
        notes_store: Shared notes document store (projects section).
        in_progress_store: In-progress collection on the session working copy.

    Returns:
        One :class:`HandoffNote` per in-progress row, including ``project_path``
        when the tagged project has a repository path configured.
    """
    projects = {project.id: project for project in notes_store.read_projects()}
    notes_file = str(in_progress_store.path)
    handoffs: list[HandoffNote] = []
    for entry in in_progress_store.read_entries_sorted():
        project_path = ""
        project_id = (entry.project or "").strip()
        if project_id:
            project = projects.get(project_id)
            if project is not None and project.path:
                project_path = project.path
        handoffs.append(
            HandoffNote(
                note_id=entry.id,
                notes_file=notes_file,
                project_path=project_path,
                text=entry.text,
                agent_task=entry.agent_task or "",
            )
        )
    return handoffs


def registry_project_paths(entry: dict[str, Any]) -> set[str]:
    """Return normalized project paths on one ACC registry row."""
    paths = {
        normalize_project_path(str(entry.get("project_path") or "")),
    }
    launch_env = entry.get("launch_env") or {}
    if isinstance(launch_env, dict):
        cwd = launch_env.get("PWD") or launch_env.get("OLDPWD") or ""
        if cwd:
            paths.add(normalize_project_path(str(cwd)))
    paths.discard("")
    return paths
