"""Tests for test_default_branch_review: unmerged scenarios (moved from tests/test_default_branch_review.py)."""

from tests.test_default_branch_review_support import *  # noqa: F401,F403
from tests.test_default_branch_review_support import _git  # noqa: F401



def test_unmerged_worktree_does_not_create_remote_feature_branch(deliveries):
    """Review an unmerged worktree with its default-branch target unavailable.

    Parameters: deliveries - isolated origin, default branch and worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    primary, remote, _earlier, _later, base, _earlier_merge, _later_merge = deliveries
    pending = primary.parent / "pending"
    _git(primary, "worktree", "add", "-b", "pending", str(pending))
    (pending / "pending.txt").write_text("pending\n")
    _git(pending, "add", ".")
    _git(pending, "commit", "-m", "pending work")
    candidate, = build_session_review_candidates((pending,))
    assert Path(candidate.repo_path) == pending
    assert candidate.push_ref == "refs/heads/master"
    assert not candidate.delivery_head
    workspace = GitReviewRepository().load_unpushed_workspace(
        pending, branch=candidate.branch_name, base_ref=candidate.review_base,
        head_ref=candidate.review_head,
    )
    assert [file.path for file in workspace.files] == ["pending.txt"]
    assert not push_session_review_candidate(candidate)[0][1]
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    assert _git(remote, "for-each-ref", "--format=%(refname)") == "refs/heads/master"
    print(None)




def test_unmerged_worktree_request_reports_waiting_for_worktree_merge(deliveries):
    """Distinguish an unmerged worktree request from a publish-ready merged request.

    Parameters: deliveries - isolated origin, default branch and worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    from src.notes.default_review_queue import request_review_push, review_push_job
    from src.notes.job_queue import STATUS_QUEUED

    primary, _remote, earlier, _later, base, _earlier_merge, _later_merge = deliveries
    _git(primary, "reset", "--hard", base)
    candidate, = build_session_review_candidates((earlier,))
    request_review_push(candidate, publish=False)
    job = review_push_job(str(primary), ())
    assert job is not None
    assert job.status == STATUS_QUEUED
    assert job.message == "Waiting for worktree merge"
    print(None)
