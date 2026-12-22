"""Keep one F4 review window visible while its worktree changes."""

from evdev import ecodes
import pytest

from tests.test_default_branch_review_support import deliveries  # noqa: F401
from tests.test_queued_session_review import completed_cli, private_state  # noqa: F401
from tests.test_session_completion_review import session_review  # noqa: F401


def _frames(review, action):
    """Collect overlay calls from every intermediate presentation of one action.

    Parameters: review - open controller; action - key press that schedules loading.
    Returns: overlay calls in display order.
    """
    print(f"review={object.__repr__(review)} action={action}")
    pending = []
    review.submit = lambda work, name=None: pending.append(work)
    start = len(review.overlay.calls)
    action()
    while pending:
        pending.pop(0)()
    result = review.overlay.calls[start:]
    print(f"frames={len(result)}")
    return result


@pytest.mark.parametrize("approved", [False, True])
@pytest.mark.parametrize("key", [ecodes.KEY_DOWN, ecodes.KEY_UP])
def test_switch_keeps_review_window(session_review, key, approved):  # noqa: F811
    """Show the grouped review in every frame, including while Git is loading.

    Parameters: session_review - F4 session with two checkouts; key - switch direction;
        approved - whether the first checkout was fully checked before leaving it.
    Returns: None.
    """
    print(f"session_review=<test session> key={key} approved={approved}")
    review, _, _, linked, later = session_review
    assert review.workspace.root == linked
    if approved:
        while review.workspace.root == linked:
            review.handle_key(ecodes.KEY_RIGHT)
        review.handle_key(ecodes.KEY_UP, ctrl_down=True)
        assert review.workspace.root == linked

    calls = _frames(review, lambda: review.handle_key(key, ctrl_down=True))

    updates = [call[1] for call in calls if call[0] == "update"]
    assert review.active and review.workspace.root == later
    assert len(updates) >= 2 and "Loading linked worktree diff" in updates[0]
    assert all("WORKTREES 2/2" in text for text in updates)
    assert {call[0] for call in calls}.isdisjoint({"show", "hide", "color"})
    print(None)


@pytest.mark.parametrize("key", [ecodes.KEY_RIGHT, ecodes.KEY_ENTER])
def test_checked_worktree_stays_selected_until_continue(session_review, key):  # noqa: F811
    """Stay on a revisited checkout, then continue to the unfinished one.

    Parameters: session_review - F4 session with two checkouts; key - continue key.
    Returns: None.
    """
    print(f"session_review=<test session> key={key}")
    review, _, _, linked, later = session_review
    while review.workspace.root == linked:
        review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_UP, ctrl_down=True)
    text = review.overlay.last_text()
    assert review.workspace.root == linked and review.pending_completion is None
    assert "Already reviewed" in text and "WORKTREES 1/2" in text and "Enter continue" in text
    review.job_coordinator.enqueue.assert_not_called()
    review.handle_key(key)
    assert review.workspace.root == later and review.pending_completion is None
    assert "WORKTREES 2/2" in review.overlay.last_text()
    print(None)


def test_first_load_and_reopen_use_the_compact_check(session_review):  # noqa: F811
    """Keep the small progress card when no review is on screen yet.

    Parameters: session_review - F4 session with two checkouts.
    Returns: None.
    """
    print("session_review=<test session>")
    review, *_ = session_review
    review.handle_key(ecodes.KEY_ESC)
    calls = _frames(review, lambda: review.open_for_title("Demo", tmux_name="acc-selected"))
    updates = [call[1] for call in calls if call[0] == "update"]
    assert "Checking session changes" in updates[0]
    assert "WORKTREES 1/2" in updates[-1]
    print(None)
