"""Tests for test_default_branch_review: push scenarios (moved from tests/test_default_branch_review.py)."""

from tests.test_default_branch_review_support import *  # noqa: F401,F403
from tests.test_default_branch_review_support import _git  # noqa: F401



def test_push_review_cannot_skip_a_file_with_alt_navigation(tmp_path):
    """Require every file before the reviewed callback can approve a delivery.

    Parameters: tmp_path - isolated review checkout.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from unittest.mock import Mock

    from evdev import ecodes

    from src.notes.project_unpushed import UnpushedPushCandidate
    from tests.test_code_review_controller import _controller, _workspace

    controller, overlay, _state, _repository, _cursor, _completed = _controller(tmp_path)
    controller.repository = Mock()
    controller.repository.load_unpushed_workspace.return_value = _workspace(tmp_path)
    reviewed, pushed = Mock(), Mock()
    candidate = UnpushedPushCandidate(str(tmp_path), "Demo", "demo", 1, "unknown", ())
    controller.open_for_unpushed_project(
        candidate, on_reviewed=reviewed, on_push=pushed, on_close=lambda: None,
    )
    controller.handle_key(ecodes.KEY_RIGHT, alt_down=True)
    controller.handle_key(ecodes.KEY_RIGHT)
    reviewed.assert_not_called()
    controller.handle_key(ecodes.KEY_ENTER)
    pushed.assert_not_called()
    assert "src/a.py" in overlay.last_text()
    controller.handle_key(ecodes.KEY_RIGHT)
    reviewed.assert_called_once_with(candidate)
    controller.handle_key(ecodes.KEY_ENTER)
    pushed.assert_called_once_with(candidate)
    print(None)




def test_push_review_skips_untracked_scratch(deliveries):
    """Open a committed patch without importing scratch artifacts into Git.
    Parameters: deliveries - local repository and merged worktrees.
    Returns: None.
    """
    print(f"{deliveries=}")
    import subprocess
    from tests.test_code_review_controller import _controller

    later = deliveries[3]
    candidate, = build_session_review_candidates((later,), exact_checkout=True)
    scratch = later / "tmp" / "build"
    scratch.mkdir(parents=True)
    artifact = scratch / "payload"
    artifact.write_text("untracked build output")
    blob = _git(later, "hash-object", str(artifact))
    review = _controller(later)[0]
    review.repository = GitReviewRepository()
    review.open_for_unpushed_project(candidate, on_reviewed=lambda _: None,
                                     on_push=lambda _: None, on_close=lambda: None)
    assert [file.path for file in review.workspace.files] == ["later.txt"]
    assert subprocess.run(["git", "cat-file", "-e", blob], cwd=later).returncode != 0
    assert _git(later, "status", "--short") == "?? tmp/"
    print(None)
