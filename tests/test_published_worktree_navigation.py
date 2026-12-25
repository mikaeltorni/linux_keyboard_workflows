"""F4 navigation when only part of the task has reached the remote."""

from dataclasses import replace

import pytest
from evdev import ecodes

from src.code_review.controller import CODE_REVIEW_OVERLAY_COLOR, VIBE_COMPLETE_OVERLAY_COLOR
from src.code_review.repository import GitReviewRepository
from src.code_review.state import ReviewStateStore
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
    if route == "ctrl":
        review.handle_key(ecodes.KEY_RIGHT, ctrl_down=True)
        assert review.workspace.root == last and not review.reviewed_files and not completed
        review.handle_key(ecodes.KEY_UP, ctrl_down=True)
        review.handle_key(ecodes.KEY_H)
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
            assert "review session" not in overlay.last_text() and "REVIEW MAP" not in overlay.last_text()
            assert overlay.last_color() == VIBE_COMPLETE_OVERLAY_COLOR
        review.handle_key(ecodes.KEY_ESC)
    assert not completed and _git(remote, "rev-parse", "master") == merge
    print(None)


@pytest.mark.parametrize("change", [
    "none", "resume", "local", "remote", "destination", "edit", "staged", "untracked", "unmerged", "uncleared", "request",
])
def test_close_after_queue_respects_exact_dismissed_merge(deliveries, change):
    """Keep cleared merged work out of close review without approving any push.

    Parameters: deliveries - isolated checkouts sharing a remote; change - drift after dismissal.
    Returns: None.
    """
    print(f"deliveries={deliveries} change={change}")
    primary, remote, published, merged, _, first, _ = deliveries
    other = _git(primary, "commit-tree", f"{first}^{{tree}}", "-p", first, "-m", "remote only")
    _git(primary, "push", "origin", f"{other}:master")
    notes, panel = scan(primary)
    assert str(primary) in panel.review_push_jobs
    state = ReviewStateStore(primary.parent / "review.json")
    if change == "resume":
        previous, _, _, _ = _task_review(primary, (published, merged))
        previous.state_store = state
        previous.open_for_title("Task", tmux_name="acc-task")
        assert previous.workspace.root == merged
        previous.handle_key(ecodes.KEY_RIGHT)
        previous.handle_key(ecodes.KEY_ESC)
    if change != "uncleared":
        notes.clear_failed_jobs()
        notes, panel = scan(primary)
        assert str(primary) not in panel.review_push_jobs
    notes.open_queued_push_review()
    assert not notes.review_controller.active

    if change == "local":
        _git(primary, "commit", "--allow-empty", "-m", "new delivery")
    elif change == "remote":
        other = _git(primary, "commit-tree", f"{other}^{{tree}}", "-p", other, "-m", "remote moved")
        _git(primary, "push", "origin", f"{other}:master")
    elif change == "destination":
        _git(primary, "remote", "set-url", "--push", "origin", str(remote.parent / "other.git"))
    elif change == "request":
        prefix = _git(primary, "config", "--get", "phraseautomation.dismissedDivergence").split()[0]
        _git(primary, "update-ref", f"{prefix}merged/{first}", first)
    elif change == "untracked":
        (merged / "draft.txt").write_text("new draft\n")
    elif change in ("edit", "unmerged", "staged"):
        (merged / "later.txt").write_text("new edit\n")
        if change == "staged":
            _git(merged, "add", "later.txt")
        if change == "unmerged":
            _git(merged, "commit", "-am", "another edit")

    requests = _git(primary, "for-each-ref", "refs/acc/push")
    review, overlay, _, completed = _task_review(primary, (published, merged))
    review.state_store = state
    review.job_coordinator = notes.job_coordinator
    review.open_for_title("Task", tmux_name="acc-task")
    if change in ("none", "resume"):
        assert review.pending_completion is not None
        assert "move to Done" in overlay.last_text() and "REVIEW MAP" not in overlay.last_text()
        assert "review session" not in overlay.last_text() and "push" not in overlay.last_text()
        assert "dismissed from queue" in overlay.last_text()
        assert overlay.last_color() == VIBE_COMPLETE_OVERLAY_COLOR
        assert ("color", CODE_REVIEW_OVERLAY_COLOR) not in overlay.calls
        assert all("later.txt" not in call[1] for call in overlay.calls if call[0] == "update")
        if change == "resume":
            review.handle_key(ecodes.KEY_H)
            assert overlay.last_color() == CODE_REVIEW_OVERLAY_COLOR
            review.handle_key(ecodes.KEY_ESC)
            assert overlay.last_color() == VIBE_COMPLETE_OVERLAY_COLOR
    else:
        assert review.pending_completion is None and review.workspace.root == merged
        assert overlay.last_color() == CODE_REVIEW_OVERLAY_COLOR
        expected = "new edit" if change in ("edit", "unmerged", "staged") else "later change"
        if change == "untracked":
            assert "draft.txt" in overlay.last_text()
            expected = "new draft"
        assert expected in overlay.last_text()
    review.handle_key(ecodes.KEY_ESC)
    assert not completed and _git(remote, "rev-parse", "master") == other
    assert not _git(primary, "for-each-ref", "refs/acc/review")
    assert _git(primary, "for-each-ref", "refs/acc/push") == requests
    print(None)
