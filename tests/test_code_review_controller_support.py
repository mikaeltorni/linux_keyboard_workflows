"""Shared helpers for tests/test_code_review_controller_*.py (split from tests/test_code_review_controller.py)."""
from __future__ import annotations



import threading


import time


from dataclasses import replace


from pathlib import Path


from types import SimpleNamespace


from xml.etree import ElementTree



import pytest


from evdev import ecodes



import src.code_review.controller as controller_module


from src.code_review.controller import (
    CODE_REVIEW_OVERLAY_COLOR,
    CodeReviewController,
    visible_diff_rows_for_height,
)


from src.code_review.review_monitor import REVIEW_MONITOR_ENV, ReviewTarget


from src.code_review.models import (
    DiffFile,
    DiffLine,
    ReviewPosition,
    ReviewSession,
    ReviewWorkspace,
    WorktreeInfo,
)


from src.code_review.repository import parse_unified_diff


from src.overlay.notes_display import (
    REVIEW_ADDED_ROW_MARKER,
    REVIEW_CONTEXT_ROW_MARKER,
    format_notes_overlay_text,
    notes_overlay_markup,
    text_display_width,
)




class _Overlay:
    def __init__(self):
        self.calls = []

    def set_color(self, color):
        self.calls.append(("color", color))

    def set_center_at(self, x, y):
        self.calls.append(("center_at", x, y))

    def set_above_taskbar_at(self, x, y):
        """Record the taskbar placement request.

        Parameters: self - overlay double; x - taskbar X; y - taskbar Y.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} x={x} y={y}")
        self.calls.append(("above_taskbar_at", x, y))
        print(None)

    def show(self, initial_text="", centered=False):
        self.calls.append(("show", initial_text, centered))

    def update(self, text):
        self.calls.append(("update", text))

    def hide(self):
        self.calls.append(("hide",))

    def last_text(self):
        return next(call[1] for call in reversed(self.calls) if call[0] == "update")

    def last_color(self):
        return next(
            (call[1] for call in reversed(self.calls) if call[0] == "color"),
            None,
        )




class _State:
    def __init__(self):
        self.saved = []

    def load(self):
        return None

    def save(self, value):
        self.saved.append(value)

    def clear(self):
        self.saved.append(None)




class _Repository:
    def __init__(self, workspace):
        self.workspace = workspace
        self.commits = []
        self.completion_loads = []
        self.completion_workspaces = {}

    def load_workspace(self, path):
        return self.workspace

    def load_completion_workspace(self, path):
        path = Path(path).resolve()
        self.completion_loads.append(path)
        return self.completion_workspaces.get(path, self.workspace)

    def list_worktrees(self, path):
        return self.workspace.worktrees

    def diff_for_commit_message(self, path):
        return "diff payload"

    def commit_all(self, path, message, *, expected_snapshot=None):
        self.commits.append((path, message, expected_snapshot))
        return "abc123"

    def head_identity(self, path):
        return "abc123", "feat(review): already committed"




def _workspace(tmp_path):
    lines = (
        DiffLine("hunk", "@@ -1,2 +1,2 @@", None, None),
        DiffLine("context", "one", 1, 1),
        DiffLine("removed", "two", 2, None),
        DiffLine("added", "TWO", None, 2),
    )
    files = (
        DiffFile("src/a.py", "src/a.py", "modified", lines, additions=1, deletions=1),
        DiffFile("src/b.py", "src/b.py", "modified", lines, additions=1, deletions=1),
    )
    return ReviewWorkspace(
        root=tmp_path,
        branch="feature/review",
        files=files,
        worktrees=(
            WorktreeInfo(tmp_path, "feature/review"),
            WorktreeInfo(tmp_path / "other", "feature/other"),
        ),
        snapshot="reviewed-snapshot",
    )




def _paged_workspace(tmp_path, *, line_count=55):
    """Return two files large enough to exercise fixed review pages."""
    lines = tuple(
        DiffLine("context", f"line {index}", index, index)
        for index in range(1, line_count + 1)
    )
    files = tuple(
        DiffFile(path, path, "modified", lines)
        for path in ("src/long_a.py", "src/long_b.py")
    )
    return ReviewWorkspace(
        root=tmp_path,
        branch="feature/pages",
        files=files,
        worktrees=(WorktreeInfo(tmp_path, "feature/pages"),),
        snapshot="paged-snapshot",
    )




def _controller(tmp_path, *, submit=lambda work: work()):
    workspace = _workspace(tmp_path)
    overlay = _Overlay()
    state = _State()
    repository = _Repository(workspace)
    sessions = [
        ReviewSession("one", "note-1", str(tmp_path), "Demo", "codex", 1, "first"),
        ReviewSession("two", "note-2", str(tmp_path / "session-two"), "Other", "claude", 2, "second"),
    ]
    cursor_calls = []
    completed = []
    controller = CodeReviewController(
        overlay=overlay,
        session_provider=lambda: sessions,
        repository=repository,
        state_store=state,
        commit_message_generator=type("Generator", (), {"generate": lambda self, path, diff: "feat(review): generated by qwen"})(),
        cursor_launcher=lambda path, line: cursor_calls.append((path, line)),
        complete_note=lambda note_id: completed.append(note_id) or True,
        submit=submit,
    )
    return controller, overlay, state, repository, cursor_calls, completed




def _wrapped_workspace(tmp_path, *, long_line="x" * 300, prefix_lines=24):
    """Return a one-file workspace whose last line wraps into three rows."""
    lines = tuple(
        DiffLine("context", f"line {index}", index, index)
        for index in range(1, prefix_lines + 1)
    ) + (DiffLine("added", long_line, None, prefix_lines + 1),)
    files = (
        DiffFile("src/long.py", "src/long.py", "modified", lines, additions=1),
    )
    return ReviewWorkspace(
        root=tmp_path,
        branch="feature/wrap",
        files=files,
        worktrees=(WorktreeInfo(tmp_path, "feature/wrap"),),
        snapshot="wrap-snapshot",
    )




def _archive_controller(tmp_path, *, archive_note=None):
    """Return a controller whose focused window resolves to ``note-1``."""
    overlay = _Overlay()
    sessions = [
        ReviewSession("one", "note-1", str(tmp_path), "Demo", "codex", 1, "first"),
    ]
    archived: list[str] = []
    controller = CodeReviewController(
        overlay=overlay,
        session_provider=lambda: sessions,
        repository=_Repository(_workspace(tmp_path)),
        state_store=_State(),
        commit_message_generator=type(
            "Generator", (), {"generate": lambda self, path, diff: "unused"}
        )(),
        complete_note=lambda note_id: True,
        archive_note=(
            archive_note
            if archive_note is not None
            else (lambda note_id: archived.append(note_id) or True)
        ),
        resolve_note_ids_for_title=lambda title: ["note-1"],
        submit=lambda work: work(),
    )
    return controller, overlay, archived




def _editor_checkout(root):
    """Prepare a real repository with one pending staged change.
    Parameters: root - private checkout.
    Returns: Git command callable.
    """
    print(f"{root=}")
    import subprocess
    git = lambda *args: subprocess.check_output(["git", *args], cwd=root, text=True).strip()
    git("init", "-q", "-b", "main")
    git("config", "core.hooksPath", str(root / ".git/hooks"))
    git("config", "user.name", "Reviewer")
    git("config", "user.email", "test@example.org")
    (root / "existing").write_text("base\n")
    (root / "file").write_text("original\n")
    git("add", ".")
    git("commit", "-qm", "base")
    (root / "existing").write_text("pending\n")
    git("add", "existing")
    print(git)
    return git
