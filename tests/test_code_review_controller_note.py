"""Tests for test_code_review_controller: note scenarios (moved from tests/test_code_review_controller.py)."""
from __future__ import annotations

from tests.test_code_review_controller_support import *  # noqa: F401,F403
from tests.test_code_review_controller_support import _Overlay, _Repository, _State, _archive_controller, _controller, _editor_checkout, _paged_workspace, _workspace, _wrapped_workspace  # noqa: F401



def test_note_review_does_not_expose_another_tasks_linked_worktree(tmp_path):
    controller, _overlay, state, repository, *_ = _controller(tmp_path)
    state.load = lambda: ReviewPosition(
        "one", str(tmp_path / "other"), "src/a.py", 0
    )

    controller.open_for_note("note-1")

    assert [item.path for item in controller.workspace.worktrees] == [tmp_path]
    assert repository.completion_loads == [tmp_path]
    controller.handle_key(ecodes.KEY_DOWN, ctrl_down=True, alt_down=True)
    assert repository.completion_loads == [tmp_path]
    assert controller._worktree_path() == tmp_path




def test_note_review_can_switch_between_its_own_multiple_worktrees(tmp_path):
    other_task_worktree = tmp_path / "second-task-worktree"
    unrelated_worktree = tmp_path / "unrelated-task-worktree"
    task_sessions = [
        ReviewSession(
            "task-one", "note-1", str(tmp_path), "Demo", "codex", 1, "first"
        ),
        ReviewSession(
            "task-two", "note-1", str(other_task_worktree), "Demo", "codex", 2, "second"
        ),
        ReviewSession(
            "other-note", "note-2", str(unrelated_worktree), "Demo", "claude", 1, "other"
        ),
    ]
    controller, overlay, _state, repository, *_ = _controller(tmp_path)
    controller.session_provider = lambda: task_sessions
    first = ReviewWorkspace(
        tmp_path,
        "feature/first",
        (
            DiffFile(
                "first.py",
                "first.py",
                "modified",
                (DiffLine("added", "first task", None, 1),),
            ),
        ),
        (
            WorktreeInfo(tmp_path, "feature/first"),
            WorktreeInfo(other_task_worktree, "feature/second"),
            WorktreeInfo(unrelated_worktree, "feature/unrelated"),
        ),
        "first-snapshot",
    )
    second = ReviewWorkspace(
        other_task_worktree,
        "feature/second",
        (
            DiffFile(
                "second.py",
                "second.py",
                "modified",
                (DiffLine("added", "second task", None, 1),),
            ),
        ),
        first.worktrees,
        "second-snapshot",
    )
    repository.completion_workspaces = {
        tmp_path.resolve(): first,
        other_task_worktree.resolve(): second,
    }

    controller.open_for_note("note-1")

    assert [item.path for item in controller.workspace.worktrees] == [
        tmp_path,
        other_task_worktree,
    ]
    assert [item.path for item in controller.workspace.files] == ["first.py"]
    assert "Review worktrees 1/2" in overlay.last_text()
    assert f"▶ {tmp_path.name}" in overlay.last_text()
    assert "second-task-worktree" in overlay.last_text()
    controller.handle_key(ecodes.KEY_DOWN, ctrl_down=True, alt_down=True)
    assert repository.completion_loads == [tmp_path, other_task_worktree]
    assert controller.workspace.root == other_task_worktree
    assert [item.path for item in controller.workspace.files] == ["second.py"]
    assert "Review worktrees 2/2" in overlay.last_text()
    assert "▶ second-task-worktree" in overlay.last_text()
