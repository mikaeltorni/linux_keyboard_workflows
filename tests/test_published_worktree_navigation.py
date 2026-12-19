"""F4 navigation when only part of the task has reached the remote."""

from dataclasses import replace

import pytest
from evdev import ecodes

from src.code_review.repository import GitReviewRepository
from tests.test_acc_terminal_review import _git, _group_cells
from tests.test_code_review_controller import _controller
from tests.test_default_branch_review import deliveries
from tests.test_review_reconciliation import scan


def _task_review(primary, paths):
    """Connect the session close handler to the selected Git checkouts.

    Parameters: primary - main checkout; paths - ordered task checkouts.
    Returns: controller, overlay and captured editor and completion calls.
    """
    print(f"primary={primary} paths={paths}")
    review, overlay, _, _, editor, completed = _controller(primary)
    review.repository = GitReviewRepository()
    session = replace(review.session_provider()[0], tmux_name="acc-task",
                      review_worktrees=tuple(map(str, paths)))
    review.session_provider = lambda: [session]
    result = review, overlay, editor, completed
    print(result)
    return result


@pytest.mark.parametrize("route", ["right", "ctrl", "first", "changed"])
def test_mixed_completion_keeps_published_worktree_reachable(deliveries, route):
    """Skip published checkouts automatically and keep history available by selection.

    Parameters: deliveries - isolated linked repositories; route - how to reach published history.
    Returns: None.
    """
    print(f"deliveries={deliveries} route={route}")
    primary, remote, published, last, _, merge, _ = deliveries
    _git(primary, "push", "origin", f"{merge}:refs/heads/master")
    first = primary.parent / "first"
    _git(primary, "worktree", "add", "-b", "first", str(first))
    (first / "earlier.txt").write_text("different change\n")
    _git(first, "commit", "-am", "another change to the same filename")
    paths = (published, last) if route in ("first", "changed") else (first, published, last)
    review, overlay, editor, completed = _task_review(primary, paths)
    review.open_for_title("Task", tmux_name="acc-task")
    if route == "right":
        assert "different change" in overlay.last_text()
        review.handle_key(ecodes.KEY_RIGHT)
        review.handle_key(ecodes.KEY_RIGHT)
    elif route == "ctrl":
        review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    if route != "ctrl":
        assert review.workspace.root == last and "later change" in overlay.last_text()
        assert review.pending_completion is None
        review.handle_key(ecodes.KEY_UP, ctrl_down=True)
    assert review.workspace.root == published
    assert "Already published on origin/master" in overlay.last_text()
    assert "H = view published diff" in overlay.last_text()
    assert review.pending_completion is None
    review.handle_key(ecodes.KEY_H)
    assert "Published task diff (read-only)" in overlay.last_text()
    assert "earlier change" in overlay.last_text()
    for key in (ecodes.KEY_ENTER, ecodes.KEY_RIGHT, ecodes.KEY_P, ecodes.KEY_D):
        review.handle_key(key)
    assert not review.reviewed_files and not completed and not editor
    review.handle_key(ecodes.KEY_ESC)
    assert "Already published on origin/master" in overlay.last_text()
    if route == "changed":
        (published / "earlier.txt").write_text("new local edit\n")
        review.handle_key(ecodes.KEY_RIGHT)
        assert review.workspace.root == published and "new local edit" in overlay.last_text()
        assert "Published" not in _group_cells(overlay, published.name)[0]
        assert not review.reviewed_files and review.pending_completion is None
        review.handle_key(ecodes.KEY_ESC)
        assert (published / "earlier.txt").read_text() == "new local edit\n"
        assert not completed and _git(remote, "rev-parse", "master") == merge
        print(None)
        return
    if route == "ctrl":
        review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    else:
        review.handle_key(ecodes.KEY_RIGHT if route == "right" else ecodes.KEY_ENTER)
    assert review.workspace.root == last and "later change" in overlay.last_text()
    cells = _group_cells(overlay, published.name)
    assert "Published" in cells[0] and "earlier.txt" in cells[1]
    assert all("✓" not in cell for cell in cells)
    if route == "right":
        assert all("✓" in cell for cell in _group_cells(overlay, first.name))
    assert not review.reviewed_files and review.pending_completion is None
    review.handle_key(ecodes.KEY_UP, ctrl_down=True)
    assert review.workspace.root == published
    review.handle_key(ecodes.KEY_ESC)
    assert not completed and _git(remote, "rev-parse", "master") == merge
    print(None)


def test_close_after_taskbar_submission_opens_only_pending_changes(deliveries):
    """Reopen a partially published task without showing a clean diff or closing it.

    Parameters: deliveries - isolated main, remote and linked task checkouts.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    primary, remote, published, pending, _, merge, _ = deliveries
    notes, _ = scan(primary)
    notes.open_queued_push_review()
    queue = notes.review_controller
    assert queue._push_candidate.delivery_head == merge
    queue.handle_key(ecodes.KEY_RIGHT)
    queue.handle_key(ecodes.KEY_P)
    queue.handle_key(ecodes.KEY_ESC)
    assert _git(remote, "rev-parse", "master") == merge

    review, overlay, _, completed = _task_review(primary, (published, pending))
    for reopening in (False, True):
        review.open_for_title("Task", tmux_name="acc-task")
        assert review.workspace.root == pending and "later change" in overlay.last_text()
        assert review.pending_completion is None and not review.reviewed_files
        assert all("Already published on" not in call[1] and "Working tree is clean" not in call[1]
                   for call in overlay.calls if call[0] in ("show", "update"))
        if reopening:
            review.handle_key(ecodes.KEY_RIGHT)
            assert review.confirm_accept and review.pending_completion is None
            review.handle_key(ecodes.KEY_ENTER)
            assert review.pending_completion is not None and not completed
        review.handle_key(ecodes.KEY_ESC)
    assert not completed and _git(remote, "rev-parse", "master") == merge
    print(None)
