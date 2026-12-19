"""Tests for test_default_branch_review: misc1 scenarios (moved from tests/test_default_branch_review.py)."""

from tests.test_default_branch_review_support import *  # noqa: F401,F403
from tests.test_default_branch_review_support import _git  # noqa: F401



def test_selected_worktree_publishes_its_merged_tip_only(deliveries):
    """Keep the later delivery out of the selected review and initial push.

    Parameters: deliveries - isolated origin, default branch and worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    primary, remote, earlier, _later, _base, earlier_merge, _later_merge = deliveries
    (earlier / "scratch.txt").write_text("dirty scratch\n")
    candidate, = build_session_review_candidates((earlier,))
    assert Path(candidate.repo_path) == earlier
    assert (candidate.push_ref, candidate.delivery_head) == ("refs/heads/master", earlier_merge)
    workspace = GitReviewRepository().load_unpushed_workspace(
        candidate.repo_path, branch=candidate.branch_name,
        base_ref=candidate.review_base, head_ref=candidate.review_head,
    )
    assert [file.path for file in workspace.files] == ["earlier.txt"]
    assert push_session_review_candidate(candidate) == [(candidate.push_key, True, "ok")]
    assert _git(remote, "rev-parse", "refs/heads/master") == earlier_merge
    assert _git(remote, "for-each-ref", "--format=%(refname)") == "refs/heads/master"
    assert _git(primary, "status", "--porcelain") == ""
    print(None)




def test_later_push_requires_earlier_review_of_exact_delivery(deliveries):
    """Allow a reviewed prefix to advance without separately pushing each merge.

    Parameters: deliveries - isolated origin, default branch and worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    from src.notes.default_branch_review import record_default_review

    _primary, remote, earlier, later, base, _earlier_merge, later_merge = deliveries
    earlier_review, = build_session_review_candidates((earlier,))
    later_review, = build_session_review_candidates((later,))
    assert not push_session_review_candidate(later_review)[0][1]
    assert _git(remote, "rev-parse", "refs/heads/master") == base

    assert record_default_review(earlier_review)
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    assert push_session_review_candidate(later_review) == [(later_review.push_key, True, "ok")]
    assert _git(remote, "rev-parse", "refs/heads/master") == later_merge
    print(None)




def test_generic_push_cannot_bypass_stack_review(deliveries):
    """Block the broad Notes push command when it would bypass review.

    Parameters: deliveries - isolated origin, default branch and worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    from src.notes.project_unpushed import UnpushedPushCandidate, push_unpushed_repos

    primary, remote, _earlier, _later, base, _earlier_merge, _later_merge = deliveries
    candidate = UnpushedPushCandidate(str(primary), "Managed", "managed", 2, "private", ())
    result, = push_unpushed_repos((candidate,))
    assert not result[1]
    assert "review" in result[2].lower()
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    print(None)




def test_queue_resumes_when_an_unchanged_worktree_is_merged(deliveries):
    """Keep an unmerged request pending and publish its identical integration later.

    Parameters: deliveries - isolated origin, default branch and worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    from src.notes.default_review_queue import advance_review_push_queue, request_review_push

    primary, remote, earlier, _later, base, earlier_merge, _later_merge = deliveries
    _git(primary, "reset", "--hard", base)
    candidate, = build_session_review_candidates((earlier,))
    assert not candidate.delivery_head
    assert "waiting for the reviewed worktree to merge" in request_review_push(candidate)
    workspace = GitReviewRepository().load_completion_workspace(earlier)
    assert not workspace.files and workspace.reviewed_head == candidate.review_head
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    _git(primary, "merge", "--no-ff", "earlier")
    merged = _git(primary, "rev-parse", "HEAD")
    assert _git(primary, "rev-parse", f"{earlier_merge}^2") == candidate.review_head
    assert advance_review_push_queue(str(primary)) == merged
    assert _git(remote, "rev-parse", "refs/heads/master") == merged
    print(None)




def test_failed_transport_retains_push_request(deliveries):
    """Retry an authorized push after a transient process failure.

    Parameters: deliveries - isolated origin, default branch and worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    import subprocess

    from src.notes.default_review_queue import advance_review_push_queue, request_review_push

    primary, remote, earlier, _later, base, earlier_merge, _later_merge = deliveries
    candidate, = build_session_review_candidates((earlier,))
    unavailable = lambda command, **kwargs: (
        subprocess.CompletedProcess(command, 1, "", "offline")
        if "push" in command else subprocess.run(command, **kwargs)
    )
    assert request_review_push(candidate, runner=unavailable).startswith("Queued")
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    assert advance_review_push_queue(str(primary)) == earlier_merge
    assert _git(remote, "rev-parse", "refs/heads/master") == earlier_merge
    print(None)




def test_stack_destination_survives_nondefault_primary_checkout(deliveries):
    """Use the declared default line when another branch is checked out.

    Parameters: deliveries - isolated origin, default branch and worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    primary, remote, earlier, _later, base, earlier_merge, _later_merge = deliveries
    _git(primary, "switch", "-c", "operator")
    _git(primary, "update-ref", "refs/remotes/origin/operator", base)
    _git(primary, "remote", "set-head", "origin", "operator")
    candidate, = build_session_review_candidates((earlier,))
    assert (candidate.push_ref, candidate.delivery_head) == ("refs/heads/master", earlier_merge)
    assert push_session_review_candidate(candidate)[0][1]
    assert _git(remote, "rev-parse", "refs/heads/master") == earlier_merge
    assert _git(primary, "branch", "--show-current") == "operator"
    print(None)




def test_close_review_on_primary_shows_only_current_delivery(deliveries):
    """Keep earlier integrations out of the selected default checkout review.

    Parameters: deliveries - isolated origin, default branch and worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    from src.code_review.models import ReviewSession
    from tests.test_code_review_controller import _controller

    primary, _remote, _earlier, _later, _base, _earlier_merge, _later_merge = deliveries
    controller, _overlay, _state, _repository, _cursor, _completed = _controller(primary)
    controller.repository = GitReviewRepository()
    controller.session_provider = lambda: [
        ReviewSession("primary", "", str(primary), "Managed", "codex", 1, "Later task",
                      source_project_path=str(primary), tmux_name="acc-later")
    ]
    controller.open_for_title("Later task", tmux_name="acc-later")
    assert [file.path for file in controller.workspace.files] == ["later.txt"]
    print(None)




def test_saved_push_jobs_show_blocker_identity_after_rebuild(deliveries, monkeypatch):
    """Render a persisted request without depending on its originating terminal.

    Parameters: deliveries - test remote and two exact deliveries; monkeypatch - isolated ACC snapshot.
    Returns: None.
    """
    print(f"deliveries={deliveries} monkeypatch={monkeypatch}")
    from src.notes.default_branch_review import record_default_review
    from src.notes.default_review_queue import request_review_push, advance_review_push_queue
    from src.notes.job_panel import JobPanel
    from src.notes.job_queue import JobQueue
    from tests.test_job_panel import RecordingOverlay

    primary, _remote, earlier, later, *_ = deliveries
    candidate, = build_session_review_candidates((later,))
    request_review_push(candidate, publish=False)
    rows = [{"tmux_name": "acc-codex-blocker", "codex_instance": 3,
             "review_worktrees": [str(earlier)]},
            {"tmux_name": "acc-codex-request", "review_worktrees": [str(later)]}]
    monkeypatch.setattr("src.notes.default_review_queue.cli_window_display_ids",
                        lambda: {"acc-codex-blocker": 999, "acc-codex-request": 1000})
    monkeypatch.setattr("src.agent_monitor.published_status.read_published_snapshot", lambda: {"entries": rows})
    monkeypatch.setattr("src.agent_monitor.published_status.snapshot_is_fresh", lambda _: True)
    overlay = RecordingOverlay()
    presenter = JobPanel(overlay, JobQueue())
    assert presenter.sync_review_push(str(primary))
    body = overlay.calls[-1][1]
    assert "1 queued" in body
    assert "managed · 1000  #1 in queue — Waiting on 999 (CX3)" in body
    assert candidate.delivery_head[:8] not in body and "acc-codex-" not in body
    presenter._auto_hide()
    assert overlay.calls[-1] == ("update", body)
    assert presenter.sync_review_push(str(primary), publishing=True)
    assert "1 running" in overlay.calls[-1][1]
    blocker, = build_session_review_candidates((earlier,))
    assert record_default_review(blocker)
    assert advance_review_push_queue(str(primary)) == candidate.delivery_head
    assert not presenter.sync_review_push(str(primary))
    assert overlay.calls[-1] == ("hide",)
    print(None)




def test_new_worktree_cannot_queue_the_delivery_it_started_from(deliveries):
    """Keep earlier pending commits out of a newly created worktree's review.

    Parameters: deliveries - isolated remote and task worktrees with unpublished merges.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    primary, _remote, _earlier, later, _base, _earlier_merge, later_merge = deliveries
    fresh = primary.parent / "fresh"
    _git(primary, "worktree", "add", "-b", "fresh", str(fresh))
    assert _git(fresh, "rev-parse", "HEAD") == later_merge

    assert build_session_review_candidates((fresh,), exact_checkout=True) == ()
    assert build_session_review_candidates((later,), exact_checkout=True)[0].delivery_head == later_merge
    assert GitReviewRepository().load_completion_workspace(fresh).files == ()
    print(None)




@pytest.mark.parametrize("prior_approval", [False, True])
def test_editor_commit_replaces_merged_delivery_with_exact_task_range(deliveries, monkeypatch, prior_approval):
    """Review the changed worktree without approving the previous merge or a sibling.
    Parameters: deliveries - two merged task branches; monkeypatch - subject prompt; prior_approval - reuse an existing delivery.
    Returns: None.
    """
    print(f"{deliveries=} {monkeypatch=} {prior_approval=}")
    from evdev import ecodes
    from tests.test_code_review_controller import _controller

    primary, remote, earlier, later, base, first, second = deliveries
    candidate, = build_session_review_candidates((later,), exact_checkout=True)
    if prior_approval:
        from src.notes.default_branch_review import record_default_review
        assert record_default_review(candidate)
        candidate, = build_session_review_candidates((later,), exact_checkout=True)
    assert candidate.delivery_head == second
    review, overlay, _, _, calls, _ = _controller(later)
    review.repository = GitReviewRepository()
    monkeypatch.setattr("src.code_review.editor_changes.prompt_subject", lambda root, paths: "fix: later")
    approved, pushed = [], []
    review.open_for_unpushed_project(candidate, on_reviewed=approved.append, on_push=pushed.append,
                                     on_close=lambda: None)
    review.open_editor()
    assert calls[0][0] == later / "later.txt"
    (later / "later.txt").write_text("edited task\n")
    assert review.return_to_review()
    assert "-later change" in overlay.last_text()
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_ENTER)
    assert not approved and not pushed
    assert not review.confirm_accept and not review.reviewed_files
    assert [item.path for item in review.workspace.files] == ["later.txt"]
    assert "+edited task" in overlay.last_text() and "-later change" not in overlay.last_text()
    review.handle_key(ecodes.KEY_RIGHT)
    assert len(approved) == 1 and not approved[0].delivery_head
    assert approved[0].review_head == _git(later, "rev-parse", "HEAD")
    assert approved[0].review_base == base
    assert _git(primary, "rev-parse", "HEAD") == second
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    print(None)




def test_stale_tracking_ref_prunes_published_and_orphaned_merged_requests(deliveries, tmp_path):
    """Prune already-published refs after remote refresh and drop orphaned merged refs after reset.

    Parameters: deliveries - isolated origin, default branch and worktrees; tmp_path - scratch dir.
    Returns: None.
    """
    print(f"deliveries={deliveries} tmp_path={tmp_path}")
    from src.notes.default_review_queue import advance_review_push_queue, request_review_push, review_push_job

    primary, remote, earlier, later, base, earlier_merge, later_merge = deliveries
    earlier_cand, = build_session_review_candidates((earlier,))
    request_review_push(earlier_cand, publish=False)

    # Publish earlier_merge directly by URL so primary's refs/remotes/origin/master stays stale.
    _git(primary, "push", str(remote), f"{earlier_merge}:refs/heads/master")
    assert _git(primary, "rev-parse", "refs/remotes/origin/master") == base

    assert advance_review_push_queue(str(primary)) == earlier_merge
    assert _git(primary, "rev-parse", "refs/remotes/origin/master") == earlier_merge
    assert review_push_job(str(primary), ()) is None

    # Queue later_merge, then rewind master back to earlier_merge so later_merge is orphaned.
    later_cand, = build_session_review_candidates((later,))
    request_review_push(later_cand, publish=False)
    assert review_push_job(str(primary), ()) is not None
    _git(primary, "reset", "--hard", earlier_merge)
    assert review_push_job(str(primary), ()) is None
    assert advance_review_push_queue(str(primary)) == ""
    assert _git(primary, "for-each-ref", "refs/acc/push/") == ""
    print(None)




def test_earlier_delivery_review_selects_earliest_unreviewed_delivery(deliveries):
    """Return the oldest unreviewed predecessor first so pushes can advance gradually.

    Parameters: deliveries - isolated origin, default branch and worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    from src.notes.default_branch_review import record_default_review
    from src.notes.default_review_queue import earlier_delivery_review

    primary, _remote, earlier, later, _base, earlier_merge, later_merge = deliveries
    (primary / "third.txt").write_text("third\n")
    _git(primary, "add", "third.txt")
    _git(primary, "commit", "-m", "third delivery")
    third_cand, = build_session_review_candidates((primary,))

    first_missing = earlier_delivery_review(third_cand)
    assert first_missing is not None
    assert first_missing.delivery_head == earlier_merge

    earlier_cand, = build_session_review_candidates((earlier,))
    assert record_default_review(earlier_cand)
    second_missing = earlier_delivery_review(third_cand)
    assert second_missing is not None
    assert second_missing.delivery_head == later_merge

    later_cand, = build_session_review_candidates((later,))
    assert record_default_review(later_cand)
    assert earlier_delivery_review(third_cand) is None
    print(None)




def test_clear_failed_review_push_requests_removes_diverged_only_and_keeps_reviews(deliveries, tmp_path):
    """Clear failed push refs on a diverged repo while refusing non-diverged queues and keeping reviews.

    Parameters: deliveries - isolated origin, default branch and worktrees; tmp_path - scratch dir.
    Returns: None.
    """
    print(f"deliveries={deliveries} tmp_path={tmp_path}")
    from src.notes.default_review_queue import (
        advance_review_push_queue,
        clear_failed_review_push_requests,
        request_review_push,
        review_push_job,
    )

    primary, remote, earlier, _later, _base, _earlier_merge, _later_merge = deliveries
    candidate, = build_session_review_candidates((earlier,))
    request_review_push(candidate, publish=False)

    # Non-diverged queued repo must NOT be cleared.
    assert not clear_failed_review_push_requests(str(primary))
    assert _git(primary, "for-each-ref", "refs/acc/push/") != ""

    # Diverge remote and refresh tracking ref so the repo becomes failed.
    side = tmp_path / "diverged-side"
    _git(tmp_path, "clone", str(remote), str(side))
    _git(side, "config", "user.name", "Test")
    _git(side, "config", "user.email", "test@example.com")
    (side / ".gitignore").write_text("tmp/\n")
    _git(side, "add", ".gitignore")
    _git(side, "commit", "-m", "chore: ignore root tmp directory")
    _git(side, "push", "origin", "HEAD:refs/heads/master")
    assert advance_review_push_queue(str(primary)) == ""
    reviews_before = _git(primary, "for-each-ref", "refs/acc/review/")
    assert reviews_before != ""

    assert clear_failed_review_push_requests(str(primary)) is True
    assert _git(primary, "for-each-ref", "refs/acc/push/") == ""
    assert _git(primary, "for-each-ref", "refs/acc/review/") == reviews_before
    assert review_push_job(str(primary), ()) is None
    assert clear_failed_review_push_requests(str(primary)) is False
    print(None)
