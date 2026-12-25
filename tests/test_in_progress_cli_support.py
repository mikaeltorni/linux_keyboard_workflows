"""Shared helpers for tests/test_in_progress_cli_*.py (split from tests/test_in_progress_cli.py)."""
from __future__ import annotations



import json
import os
import tempfile


import subprocess


from pathlib import Path



import src.notes.in_progress_cli as in_progress_cli


from src.notes.browse_filter import FILTER_NONE, BrowseFilterState, filter_browse_entries


from src.notes.in_progress_cli import in_progress_options
from tests.native_tools import run_pa


from src.notes.notes_store import MAX_PROJECTS, NotesStore




def _seed_project(path, project_path):
    """Create a project tag whose path can be matched by a terminal launch."""
    store = NotesStore(path=path, collection="in_progress_notes")
    project = store.add_project("Demo", (200, 100, 30))
    store.set_project_path(project.id, str(project_path))
    return project.id




class _ReloadLogger:
    """Capture file_log kwargs from a soft-reload."""

    def __init__(self) -> None:
        self.events: list[tuple[str, str, dict]] = []

    def file_log(self, level, event, **fields):
        self.events.append((level, event, fields))


def fake_tmux(folder, active=None):
    """Hide the real tmux server from a command.

    Parameters: folder - where to write the program; active - worktree it reports, or None for no server.
    Returns: a PATH that finds it first.
    """
    print(f"folder={folder} active={active}")
    program = Path(folder) / "tmux"
    program.write_text(f"#!/bin/sh\necho 'KBW_ACTIVE_WORKTREE={active}'\n" if active else "#!/bin/sh\nexit 1\n")
    program.chmod(0o755)
    result = f"{folder}:{os.environ['PATH']}"
    print(result)
    return result


def add_in_progress_note(text, *, project_dir=None, active=None, **launch):
    """Record a prompt the way the launcher does, with a scripted project dialog.

    Parameters: text - prompt; project_dir - application folder; active - worktree reported by tmux;
        launch - launch metadata and dialog replacements.
    Returns: the decoded answer of the native command.
    """
    print(f"text={text} project_dir={project_dir} active={active} launch={launch}")
    options = in_progress_options(text, project_dir=project_dir, **launch)
    settings = {"KBW_PROJECT_DIR": str(project_dir)} if project_dir else {}
    if "KBW_PROJECT_DIR" in os.environ:
        settings.setdefault("KBW_PROJECT_DIR", os.environ["KBW_PROJECT_DIR"])
    with tempfile.TemporaryDirectory() as folder:
        path = fake_tmux(folder, active)
        finished = run_pa(folder, Path(folder) / "cache", "add-in-progress", *options, path=path, **settings)
    assert finished.returncode == 0, finished.stderr
    result = json.loads(finished.stdout)
    print(result)
    return result
