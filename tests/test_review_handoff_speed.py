"""Keep the step from one reviewed worktree to the next free of repeated history walks."""

import subprocess
from collections import Counter
from types import SimpleNamespace

from evdev import ecodes
import pytest

from src.notes import git_scan_cache
from src.notes.review_prepare import ReviewPreparer
from tests.test_default_branch_review_support import deliveries  # noqa: F401
from tests.test_queued_session_review import completed_cli, private_state  # noqa: F401
from tests.test_session_completion_review import session_review  # noqa: F401


@pytest.fixture
def ancestry_checks(monkeypatch):
    """Record every ancestry check that really starts a Git process.

    Parameters: monkeypatch - process substitute.
    Returns: a list of checkout and command pairs in start order.
    """
    print(f"monkeypatch={monkeypatch}")
    calls = []
    original = subprocess.Popen.__init__

    def record(self, args, *rest, **kwargs):
        """Note one process before starting it.

        Parameters: self - process; args - command; rest - positional options; kwargs - options.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} args={args} rest={len(rest)} kwargs={sorted(kwargs)}")
        if "--is-ancestor" in args:
            calls.append((str(kwargs.get("cwd")), *map(str, args)))
        original(self, args, *rest, **kwargs)
        print(None)

    monkeypatch.setattr(subprocess.Popen, "__init__", record)
    git_scan_cache._lasting.clear()
    print(calls)
    return calls


def test_handoff_asks_git_about_pinned_history_once(session_review, ancestry_checks):  # noqa: F811
    """Finish one checkout and open the next without repeating an unchanging answer.

    Parameters: session_review - F4 session with two checkouts; ancestry_checks - started Git checks.
    Returns: None.
    """
    print(f"session_review=<test session> ancestry_checks={len(ancestry_checks)}")
    review, _, _, linked, later = session_review
    review.open_for_title("Demo", tmux_name="acc-selected")
    assert review.workspace.root == linked
    while review.workspace.root == linked:
        review.handle_key(ecodes.KEY_RIGHT)
    assert review.workspace.root == later
    assert ancestry_checks
    repeated = {call: count for call, count in Counter(ancestry_checks).items() if count > 1}
    assert not repeated
    print(None)


def test_closing_mid_accept_releases_background_preparation(session_review):  # noqa: F811
    """Let preparation continue after the window closes during an unfinished accept.

    Parameters: session_review - F4 session with two checkouts.
    Returns: None.
    """
    print(f"session_review={session_review}")
    review, *_ = session_review
    review.open_for_title("Demo", tmux_name="acc-selected")
    service = ReviewPreparer(SimpleNamespace(panel=None), review)
    review.accepting = True
    assert service._reviewer_busy()
    review.close()
    assert not service._reviewer_busy()
    print(None)
