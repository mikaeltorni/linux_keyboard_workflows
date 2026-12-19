"""Tests for test_code_review_controller: push scenarios (moved from tests/test_code_review_controller.py)."""
from __future__ import annotations

from tests.test_code_review_controller_support import *  # noqa: F401,F403
from tests.test_code_review_controller_support import _Overlay, _Repository, _State, _archive_controller, _controller, _editor_checkout, _paged_workspace, _workspace, _wrapped_workspace  # noqa: F401



def test_push_review_replaces_approval_with_full_new_range(tmp_path, monkeypatch):
    """Pin the revised branch only after the combined committed range is walked.
    Parameters: tmp_path - checkout; monkeypatch - subject prompt.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=}")
    git = _editor_checkout(tmp_path)
    base = git("rev-parse", "HEAD")
    git("commit", "-qm", "task")
    head = git("rev-parse", "HEAD")
    candidate = controller_module.UnpushedPushCandidate(
        str(tmp_path), "Project", "origin/main", 1, "public", (),
        branch_name="main", review_base=base, review_head=head,
    )
    review, _, *_ = _controller(tmp_path)
    review.repository = controller_module.GitReviewRepository()
    monkeypatch.setattr("src.code_review.editor_changes.prompt_subject", lambda root, paths: "fix: edit")
    pushed, approved = [], []
    review.open_for_unpushed_project(candidate, on_push=pushed.append, on_reviewed=approved.append,
                                     on_close=lambda: None)
    review.open_editor()
    (tmp_path / "file").write_text("revised\n")
    assert review.return_to_review()
    review.handle_key(ecodes.KEY_RIGHT)
    assert not approved and not pushed
    review.handle_key(ecodes.KEY_ENTER)
    assert review.active and not approved and not pushed
    assert [item.path for item in review.workspace.files] == ["existing", "file"]
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_ENTER)
    assert not approved and not pushed
    review.handle_key(ecodes.KEY_RIGHT)
    assert len(approved) == 1 and approved[0].review_head == git("rev-parse", "HEAD") != head
    assert approved[0].count == 2 and approved[0].review_base == base
    review.handle_key(ecodes.KEY_ENTER)
    assert pushed == approved
    print(None)




def test_push_detects_saved_changes_even_without_editor_button(tmp_path, monkeypatch):
    """Keep a concurrent save from being skipped by approval of a prior push range.
    Parameters: tmp_path - checkout; monkeypatch - message dialog.
    Returns: None.
    """
    print(f"{tmp_path=} {monkeypatch=}")
    git = _editor_checkout(tmp_path)
    base = git("rev-parse", "HEAD")
    git("commit", "-qm", "task")
    candidate = controller_module.UnpushedPushCandidate(
        str(tmp_path), "Project", "origin/main", 1, "public", (),
        branch_name="main", review_base=base, review_head=git("rev-parse", "HEAD"),
    )
    review, overlay, *_ = _controller(tmp_path)
    review.repository = controller_module.GitReviewRepository()
    monkeypatch.setattr("src.code_review.editor_changes.prompt_subject", lambda root, paths: "fix: concurrent")
    pushed, approved = [], []
    review.open_for_unpushed_project(candidate, on_push=pushed.append, on_reviewed=approved.append,
                                     on_close=lambda: None)
    (tmp_path / "file").write_text("concurrent\n")
    review.handle_key(ecodes.KEY_RIGHT)
    assert not approved and not pushed
    assert "fix: concurrent" in overlay.last_text()
    print(None)
