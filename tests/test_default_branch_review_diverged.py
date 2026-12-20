"""Tests for test_default_branch_review: diverged scenarios (moved from tests/test_default_branch_review.py)."""

from tests.test_default_branch_review_support import *  # noqa: F401,F403
from tests.test_default_branch_review_support import _git  # noqa: F401



def test_diverged_remote_surfaces_failed_job_and_stops_push_retries(deliveries, tmp_path):
    """Refresh stale tracking ref on rejection, report divergence as failed, and skip futile pushes.

    Parameters: deliveries - isolated origin, default branch and worktrees; tmp_path - scratch dir for remote push.
    Returns: None.
    """
    print(f"deliveries={deliveries} tmp_path={tmp_path}")
    import subprocess
    from src.notes.default_review_queue import advance_review_push_queue, request_review_push, review_push_job
    from src.notes.job_queue import STATUS_FAILED

    primary, remote, earlier, _later, base, _earlier_merge, _later_merge = deliveries
    candidate, = build_session_review_candidates((earlier,))
    request_review_push(candidate, publish=False)

    # Simulate an out-of-band push to origin/master (like chore: ignore root tmp)
    # without updating primary's refs/remotes/origin/master tracking ref.
    side = tmp_path / "side"
    _git(tmp_path, "clone", str(remote), str(side))
    _git(side, "config", "user.name", "Test")
    _git(side, "config", "user.email", "test@example.com")
    (side / ".gitignore").write_text("tmp/\n")
    _git(side, "add", ".gitignore")
    _git(side, "commit", "-m", "chore: ignore root tmp directory")
    _git(side, "push", "origin", "HEAD:refs/heads/master")
    remote_tip = _git(remote, "rev-parse", "refs/heads/master")
    assert _git(primary, "rev-parse", "refs/remotes/origin/master") == base

    assert advance_review_push_queue(str(primary)) == ""
    assert _git(primary, "rev-parse", "refs/remotes/origin/master") == remote_tip
    job = review_push_job(str(primary), ())
    assert job is not None
    assert job.status == STATUS_FAILED
    assert "Diverged from origin/master" in job.message

    push_calls = []

    def tracking_runner(command, **kwargs):
        """Record any git push invocations after divergence is already known.

        Parameters: command - argv list; kwargs - subprocess options.
        Returns: subprocess CompletedProcess result.
        """
        print(f"command={command} kwargs={kwargs}")
        if "push" in command:
            push_calls.append(command)
        result = subprocess.run(command, **kwargs)
        print(result)
        return result

    assert advance_review_push_queue(str(primary), runner=tracking_runner) == ""
    assert push_calls == []
    _git(primary, "merge", "--no-ff", "--no-edit", "origin/master")
    merged = _git(primary, "rev-parse", "HEAD")
    from src.notes.review_reconciliation import reconcile_review_job
    from src.notes.default_branch_review import approval_prefix, read_default_branch

    # A previous approval for the local parent range must not cover the remote range.
    default = read_default_branch(str(primary), runner=subprocess.run)
    _git(primary, "update-ref", approval_prefix(default) + merged, merged)

    job = reconcile_review_job(str(primary), (), discover=True, refresh=False)
    assert job.status != STATUS_FAILED and job.review_blockers == (merged,)
    assert advance_review_push_queue(str(primary)) == ""
    assert _git(remote, "rev-parse", "master") == remote_tip
    combined, = build_session_review_candidates((primary,))
    assert (combined.review_base, combined.review_head) == (remote_tip, merged)
    assert not combined.delivery_already_reviewed
    assert request_review_push(combined).startswith("Pushed")
    assert _git(remote, "rev-parse", "master") == merged
    print(None)
