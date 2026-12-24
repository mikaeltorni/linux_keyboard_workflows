"""Approving one checkout must not undo the review of related checkouts in the same session."""

from dataclasses import replace
from pathlib import Path

from evdev import ecodes
import pytest

from src.code_review.models import PUSH_SNAPSHOT, DiffFile, ReviewPosition, ReviewWorkspace
from src.code_review.resume import matching_position
from src.notes.default_branch_review import record_default_review
from src.notes.delivery_approvals import moved_only_by_approval
from src.notes.project_unpushed import build_session_review_candidates
from tests.test_acc_terminal_review import _git
from tests.test_default_branch_review_support import deliveries
from tests.test_queued_session_review import completed_cli, private_state
from tests.test_session_completion_review import session_review


def commit_file(root, name):
    """Commit one new file in a checkout.

    Parameters: root - checkout; name - file stem and commit subject.
    Returns: None.
    """
    print(f"root={root} name={name}")
    (root / f"{name}.txt").write_text(f"{name}\n")
    _git(root, "add", ".")
    _git(root, "commit", "-m", name)
    print(None)


def finish_checkout(review, root):
    """Check every file of the selected checkout and move on to the next one.

    Parameters: review - isolated reviewer; root - checkout expected on screen.
    Returns: None.
    """
    print(f"review={object.__repr__(review)} root={root}")
    assert review.workspace.root == root
    for _ in range(10):
        review.handle_key(ecodes.KEY_RIGHT)
        if review.workspace.root != root:
            break
    assert review.workspace.root != root
    print(None)


@pytest.fixture
def stacked_review(session_review, tmp_path):
    """Open a session whose branches build on each other, the first one still unmerged.

    Parameters: session_review - two-repository reviewer; tmp_path - checkout parent.
    Returns: reviewer, both primary checkouts and the four worktrees in review order.
    """
    print(f"session_review=<test session> tmp_path={tmp_path}")
    review, other, primary, linked, later = session_review
    review.handle_key(ecodes.KEY_ESC)
    review.state_store.clear()
    follow, first = tmp_path / "follow", tmp_path / "first"
    _git(primary, "worktree", "add", "-b", "follow", str(follow), "later")
    commit_file(follow, "follow")
    _git(primary, "merge", "--no-ff", "follow")
    _git(primary, "worktree", "add", "-b", "first", str(first), "follow")
    commit_file(first, "first")
    roots = first, later, follow, linked
    session = replace(review.session_provider()[0], review_worktrees=tuple(map(str, roots)))
    review.session_provider = lambda: [session]
    review.open_for_title("Demo", tmux_name="acc-selected")
    result = review, other, primary, roots
    print(object.__repr__(review), other, primary, roots)
    return result


def test_final_enter_after_related_approvals(stacked_review):
    """One Enter submits every checkout although earlier approvals widened a pinned range.

    Parameters: stacked_review - session with branches built on each other.
    Returns: None.
    """
    print("stacked_review=<test session>")
    review, other, primary, roots = stacked_review
    for root in roots[:-1]:
        finish_checkout(review, root)
    review.handle_key(ecodes.KEY_RIGHT)
    assert "Enter = push or queue 4 worktrees" in review.overlay.last_text()
    review.handle_key(ecodes.KEY_ENTER)
    assert not review.active, review.overlay.last_text()
    review.job_coordinator.enqueue.assert_called_once()
    print(None)


def test_moved_range_needs_approved_commits(stacked_review):
    """A different range on the same tip is rejected until its extra commits are approved.

    Parameters: stacked_review - session with branches built on each other.
    Returns: None.
    """
    print("stacked_review=<test session>")
    _, _, primary, roots = stacked_review
    later, follow = roots[1:3]
    wide, = build_session_review_candidates((follow,), exact_checkout=True)
    base = _git(primary, "rev-parse", f"{wide.delivery_head}^1")
    narrow = replace(wide, review_base=base, count=1, commits=wide.commits[:1])
    assert not moved_only_by_approval(narrow, wide)
    earlier, = build_session_review_candidates((later,), exact_checkout=True)
    assert record_default_review(earlier)
    assert moved_only_by_approval(narrow, wide)
    assert not moved_only_by_approval(narrow, replace(wide, push_ref="refs/heads/other"))
    assert not moved_only_by_approval(narrow, replace(wide, review_head=base, delivery_head=base))
    print(None)


def test_reopened_first_checkout_keeps_checkmarks(stacked_review):
    """Closing on the last checkout keeps the first one checked although its baseline advanced.

    Parameters: stacked_review - session with branches built on each other.
    Returns: None.
    """
    print("stacked_review=<test session>")
    review, _, _, roots = stacked_review
    before = {file.path for file in review.workspace.files}
    for root in roots[:-1]:
        finish_checkout(review, root)
    review.handle_key(ecodes.KEY_ESC)
    review.open_for_title("Demo", tmux_name="acc-selected")
    assert review.workspace.root == roots[-1]
    review.handle_key(ecodes.KEY_RIGHT)
    assert "Enter = push or queue 4 worktrees" in review.overlay.last_text()
    review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    after = {file.path for file in review.workspace.files}
    assert review.workspace.root == roots[0] and after < before
    assert review.reviewed_files == after and review.confirm_accept
    print(None)


@pytest.mark.parametrize("change", ("edit", "commit"))
def test_reopened_checkout_drops_checks_after_a_real_change(stacked_review, change):
    """New work in the first checkout still needs a fresh review after approvals.

    Parameters: stacked_review - session with branches built on each other; change - kind of new work.
    Returns: None.
    """
    print(f"stacked_review=<test session> change={change}")
    review, _, _, roots = stacked_review
    for root in roots[:-1]:
        finish_checkout(review, root)
    review.handle_key(ecodes.KEY_ESC)
    if change == "edit":
        (roots[0] / "first.txt").write_text("changed\n")
    else:
        commit_file(roots[0], "extra")
    review.open_for_title("Demo", tmux_name="acc-selected")
    while review.workspace.root != roots[0]:
        review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    assert not review.reviewed_files and not review.confirm_accept
    print(None)


def test_changed_delivery_rows_need_a_new_check():
    """Approved baselines keep task checks but not checks of a different delivery range.

    Parameters: None.
    Returns: None.
    """
    print("parameters=none")
    task, push = DiffFile("a.txt", "a.txt", "M", ()), DiffFile("b.txt", "b.txt", "M", ())
    workspace = ReviewWorkspace(
        Path("/work"), "topic", (task, push), (), snapshot=f"same{PUSH_SNAPSHOT}new:tip",
        review_base="new", approved_bases=("old",), push_files=(push,),
    )
    saved = ReviewPosition(
        "one", "/work", "a.txt", 0, ("a.txt", "b.txt"), mode="task", branch="topic",
        snapshot=f"same{PUSH_SNAPSHOT}old:tip", review_base="old",
    )
    assert matching_position((saved,), workspace).reviewed_files == ("a.txt",)
    assert matching_position((replace(saved, snapshot="other"),), workspace) is None
    assert matching_position((replace(saved, review_base="unknown"),), workspace) is None
    assert matching_position((replace(saved, branch="other"),), workspace) is None
    print(None)
