"""Shared helpers for tests/test_unpushed_push_hotkey_*.py (split from tests/test_unpushed_push_hotkey.py)."""
from __future__ import annotations



from pathlib import Path


from subprocess import CompletedProcess


from types import SimpleNamespace


from unittest.mock import MagicMock



import pytest


from evdev import ecodes



from src.hotkey.notes_mode import (
    NotesModeController,
    PUSH_RESULT_OVERLAY_COLOR,
    UNPUSHED_PUSH_KEYCODE,
)


from src.notes.job_queue import KIND_REPO_PUSH, KIND_REPO_SCAN


from src.overlay.commit_graph import COMMIT_GRID_WEEKDAY_LABELS


from src.notes.notes_store import NotesStore


from src.notes.project_unpushed import UnpushedCommit, UnpushedPushCandidate


from tests.test_notes_mode import RecordingOverlay, _TYPING_KEYS




class _ConfirmOverlay(RecordingOverlay):
    """Recording overlay that accepts set_color like the real confirm popup."""

    def set_color(self, color):
        self.calls.append(("set_color", color))




def _controller(
    tmp_path,
    *,
    notes=("task",),
    unpushed_push_runner=None,
    unpushed_push_thread_runner=None,
    confirm_overlay=None,
):
    """Build a notes controller with injectable unpushed-push collaborators."""
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    for note in notes:
        store.add(note)
    translator = MagicMock()
    translator.keycode_to_char.side_effect = _TYPING_KEYS.get
    translator.keycode_to_shifted_char.side_effect = lambda code: None
    overlay = RecordingOverlay()
    controller = NotesModeController(
        store=store,
        translator=translator,
        overlay=overlay,
        confirm_overlay=confirm_overlay,
        unpushed_push_runner=unpushed_push_runner,
        unpushed_push_thread_runner=unpushed_push_thread_runner
        or (lambda target: target()),
        session_open_thread_runner=lambda target: target(),
    )
    return controller, overlay, store




def _press(controller, code, *, ctrl=False, shift=False, alt=False):
    """Send a single key press through the browse handler."""
    shift_down = {ecodes.KEY_LEFTSHIFT} if shift else set()
    event = SimpleNamespace(code=code, value=1)
    return controller._handle_view(
        event,
        shift_down,
        ctrl_down=ctrl,
        alt_down=alt,
        meta_down=False,
    )




def _tag_project_with_path(store: NotesStore, repo: Path, name: str = "Demo"):
    """Create a project with a tagged path and attach the first note to it."""
    project = store.add_project(name, (40, 100, 180))
    assert project is not None
    store.set_project_path(project.id, str(repo))
    entries = store.read_entries_sorted()
    assert entries
    store.set_project_at(0, project.id)
    return project




def _visibility_runner(
    *,
    visibility: str = "PRIVATE",
    gh_ok: bool = True,
    log_lines: str = "abc1234\tfeat one\n",
    upstream_counts: str = "0\t1",
    push_ok: bool = True,
    push_calls: list | None = None,
):
    """Injectable runner covering gh visibility, identity, log, and git push."""

    def fake(
        command,
        *,
        cwd=None,
        text=None,
        capture_output=None,
        check=None,
        timeout=None,
    ):
        cmd = list(command)
        if push_calls is not None and cmd[:2] == ["git", "push"]:
            push_calls.append({"cwd": cwd, "command": cmd})
            code = 0 if push_ok else 1
            return CompletedProcess(cmd, code, stdout="", stderr="err" if not push_ok else "")
        if cmd and cmd[0] == "gh":
            if not gh_ok:
                return CompletedProcess(cmd, 1, stdout="", stderr="nope")
            return CompletedProcess(cmd, 0, stdout=f"{visibility}\n", stderr="")
        if "remote" in cmd and "get-url" in cmd:
            name = Path(cwd).name if cwd else "repo"
            return CompletedProcess(
                cmd, 0, stdout=f"git@github.com:acme/{name}.git\n", stderr=""
            )
        if cmd[:2] == ["git", "remote"]:
            return CompletedProcess(cmd, 0, stdout="origin\n", stderr="")
        if cmd[:2] == ["git", "branch"] and "--show-current" in cmd:
            return CompletedProcess(cmd, 0, stdout="main\n", stderr="")
        if cmd[:3] == ["git", "worktree", "list"]:
            return CompletedProcess(
                cmd,
                0,
                stdout=(
                    f"worktree {Path(cwd).resolve()}\nHEAD abc1234\n"
                    "branch refs/heads/main\n\n"
                ),
                stderr="",
            )
        if "for-each-ref" in cmd:
            return CompletedProcess(
                cmd, 0,
                stdout="main\torigin/main\torigin\trefs/heads/main\n",
                stderr="",
            )
        if "config" in cmd:
            return CompletedProcess(cmd, 1, stdout="", stderr="missing")
        if "symbolic-ref" in cmd:
            return CompletedProcess(cmd, 0, stdout="origin/main\n", stderr="")
        if "log" in cmd:
            return CompletedProcess(cmd, 0, stdout=log_lines, stderr="")
        if "rev-parse" in cmd:
            return CompletedProcess(cmd, 0, stdout="main\n", stderr="")
        if "rev-list" in cmd:
            return CompletedProcess(cmd, 0, stdout=f"{upstream_counts}\n", stderr="")
        return CompletedProcess(cmd, 1, stdout="", stderr="unknown")

    return fake




class _FakeCoordinator:
    """Records enqueued jobs; runs them inline only when asked.

    Mirrors the ``enqueue(kind=, label=, work=)`` surface of
    :class:`src.notes.job_panel.JobCoordinator` without a GTK panel.
    """

    def __init__(self, *, autorun: bool = False):
        self.jobs: list[dict] = []
        self.autorun = autorun
        self.progress: list[tuple[str, int, str]] = []

    def enqueue(self, *, kind, label, work):
        """Store the job and optionally run it immediately."""
        self.jobs.append({"kind": kind, "label": label, "work": work})
        if self.autorun:
            self.run(len(self.jobs) - 1)

    def run(self, index: int) -> None:
        """Execute one recorded job with a recording progress sink."""
        job = self.jobs[index]

        def progress(percent, message=""):
            self.progress.append((job["label"], percent, message))

        job["work"](progress)

    def run_all(self) -> None:
        """Execute every recorded job in enqueue order."""
        for index in range(len(self.jobs)):
            self.run(index)




def _coordinator_controller(tmp_path, *, runner, coordinator, confirm=None):
    """Controller wired to a fake job coordinator (no live panel)."""
    controller, overlay, store = _controller(
        tmp_path, unpushed_push_runner=runner, confirm_overlay=confirm
    )
    controller.job_coordinator = coordinator
    return controller, overlay, store




def _mixed_visibility_runner(push_calls: list):
    """Runner where repo ``priv`` is PRIVATE and repo ``pub`` is PUBLIC."""

    def fake(command, *, cwd=None, **kwargs):
        cmd = list(command)
        name = Path(cwd).name if cwd else "repo"
        if cmd[:2] == ["git", "push"]:
            push_calls.append({"cwd": cwd, "command": cmd})
            return CompletedProcess(cmd, 0, stdout="", stderr="")
        if cmd and cmd[0] == "gh":
            visibility = "PUBLIC" if name.startswith("pub") else "PRIVATE"
            return CompletedProcess(cmd, 0, stdout=f"{visibility}\n", stderr="")
        if "remote" in cmd and "get-url" in cmd:
            return CompletedProcess(
                cmd, 0, stdout=f"git@github.com:acme/{name}.git\n", stderr=""
            )
        if cmd[:2] == ["git", "remote"]:
            return CompletedProcess(cmd, 0, stdout="origin\n", stderr="")
        if cmd[:2] == ["git", "branch"] and "--show-current" in cmd:
            return CompletedProcess(cmd, 0, stdout="main\n", stderr="")
        if cmd[:3] == ["git", "worktree", "list"]:
            return CompletedProcess(
                cmd,
                0,
                stdout=(
                    f"worktree {Path(cwd).resolve()}\nHEAD abc1234\n"
                    "branch refs/heads/main\n\n"
                ),
                stderr="",
            )
        if "for-each-ref" in cmd:
            return CompletedProcess(
                cmd, 0,
                stdout="main\torigin/main\torigin\trefs/heads/main\n",
                stderr="",
            )
        if "config" in cmd:
            return CompletedProcess(cmd, 1, stdout="", stderr="missing")
        if "symbolic-ref" in cmd:
            return CompletedProcess(cmd, 0, stdout="origin/main\n", stderr="")
        if "log" in cmd:
            return CompletedProcess(cmd, 0, stdout=f"abc1234\tfeat {name}\n", stderr="")
        if "rev-parse" in cmd:
            return CompletedProcess(cmd, 0, stdout="main\n", stderr="")
        if "rev-list" in cmd:
            return CompletedProcess(cmd, 0, stdout="0\t1\n", stderr="")
        return CompletedProcess(cmd, 1, stdout="", stderr="unknown")

    return fake




class _StubCommitDaysCache:
    """Canned commits-per-day histograms, so the render never touches Git.

    Mirrors the render-thread half of :class:`ProjectCommitDaysCache`: ``peek``
    returns what is warm (``None`` for an unknown path, exactly as a cold cache
    does) and ``prime`` records the paths the caller asked to schedule without
    spawning a worker.
    """

    def __init__(self, counts_by_path: dict[str, dict[str, int]]):
        """Store the canned histograms keyed by repository path."""
        self.counts_by_path = counts_by_path
        self.primed: list[list[str | None]] = []

    def peek(self, repo_path):
        """Return the canned histogram for ``repo_path``, or None when cold."""
        if not repo_path:
            return None
        return self.counts_by_path.get(str(repo_path))

    def prime(self, repo_paths):
        """Record the scheduling request; never runs Git."""
        self.primed.append(list(repo_paths))




# Everything a rendered grid line may consist of: the blanks of idle days,
# future days and the row indent, the per-day commit counts (digits plus the
# "too many to spell out" marker), the axis captions -- the weekday names
# down the left edge and the week numbers along the top -- and the token
# meter suffix the week header paints when a token map is present (`0K`).
# Idle days carry no glyph because the cell's square is painted as the
# span's background, not written as text.
_GRID_CHARS = " 0123456789+.KMBTP>" + "".join(
    sorted({char for label in COMMIT_GRID_WEEKDAY_LABELS for char in label})
)




def _is_grid_row(line: str) -> bool:
    """Return whether one rendered overlay line carries commit-graph cells.

    The cells are painted squares, so a grid row has no glyph of its own in the
    plain text; the wire line still carries one
    :data:`COMMIT_CELL_MARKER` token per drawn day, which is what identifies it.

    Args:
        line: One line as produced by ``format_notes_overlay_text``.

    Returns:
        ``True`` when the line holds at least one commit-graph cell token.
    """
    from src.overlay.notes_display import COMMIT_CELL_MARKER

    return COMMIT_CELL_MARKER in line




def _busy_day_counts(days: int = 40) -> dict[str, int]:
    """Return a non-zero commits-per-day histogram ending today.

    Args:
        days: How far back the activity runs.

    Returns:
        A ``{"YYYY-MM-DD": count}`` mapping with a varying, non-zero count so
        the rendered grid exercises more than one opacity step.
    """
    from datetime import date, timedelta

    today = date.today()
    return {
        (today - timedelta(days=offset)).isoformat(): (offset % 4) + 1
        for offset in range(days)
    }




def _project_menu_controller(tmp_path, *, names_and_paths, hidden=()):
    """Return a controller parked in the projects submenu with tagged projects.

    Args:
        tmp_path: Pytest temp dir the fake repositories are created under.
        names_and_paths: ``(project name, repo dir name or None)`` in menu order.
        hidden: Project names to mark hidden.

    Returns:
        ``(controller, store, {name: repo path string or None})``.
    """
    controller, _overlay, store = _controller(tmp_path)
    paths: dict[str, str | None] = {}
    for name, repo_name in names_and_paths:
        project = store.add_project(name, (40, 100, 180))
        assert project is not None
        if repo_name is None:
            paths[name] = None
        else:
            repo = tmp_path / repo_name
            repo.mkdir()
            store.set_project_path(project.id, str(repo))
            paths[name] = str(repo)
        if name in hidden:
            store.set_project_hidden(project.id, True)
    controller.enter_view(from_top=True, paginated=False)
    controller._projects = store.read_projects()
    controller._project_return = "view"
    controller.mode = "project"
    # Pin the row budget so the graphs a test expects do not depend on the
    # monitor the suite happens to run on (see _project_commit_graph_budget).
    controller._max_visible_rows = 200
    return controller, store, paths
