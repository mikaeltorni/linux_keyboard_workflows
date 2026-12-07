"""Review and publish exact deliveries using isolated Git repositories."""

from pathlib import Path

import pytest

from src.code_review.repository import GitReviewRepository
from src.notes.project_unpushed import build_session_review_candidates, push_session_review_candidate
from tests.test_acc_terminal_review import _git


@pytest.fixture
def deliveries(tmp_path, monkeypatch):
    """Create one stack repository with two independent worktree deliveries.

    Parameters: tmp_path - isolated workspace; monkeypatch - environment isolation.
    Returns: the primary, remote and two linked worktrees and the merge tips.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    monkeypatch.setenv("MT_STACK_PROJECTS_DIR", str(tmp_path))
    hub = tmp_path / "mt_stack"
    hub.mkdir()
    (hub / "workstation.json").write_text('[{"name":"managed"}]')
    primary, remote, earlier, later = (
        tmp_path / name for name in ("managed", "remote", "earlier", "later")
    )
    primary.mkdir()
    remote.mkdir()
    _git(primary, "init", "-b", "master")
    _git(remote, "init", "--bare", "-b", "master")
    _git(primary, "config", "user.name", "Test")
    _git(primary, "config", "user.email", "test@example.com")
    _git(primary, "commit", "--allow-empty", "-m", "base")
    _git(primary, "remote", "add", "origin", str(remote))
    _git(primary, "push", "-u", "origin", "master")
    _git(primary, "remote", "set-head", "origin", "master")
    base = _git(primary, "rev-parse", "HEAD")
    for linked in (earlier, later):
        _git(primary, "worktree", "add", "-b", linked.name, str(linked))
        (linked / f"{linked.name}.txt").write_text(f"{linked.name} change\n")
        _git(linked, "add", ".")
        _git(linked, "commit", "-m", f"{linked.name} change")
    _git(primary, "merge", "--no-ff", "earlier")
    earlier_merge = _git(primary, "rev-parse", "HEAD")
    _git(primary, "merge", "--no-ff", "later")
    later_merge = _git(primary, "rev-parse", "HEAD")
    result = primary, remote, earlier, later, base, earlier_merge, later_merge
    print(result)
    return result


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


def test_f4_offers_push_after_reviewing_the_only_delivery(deliveries):
    """Offer the existing P action after the exact task diff has been reviewed.

    Parameters: deliveries - isolated origin, default branch and worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    from unittest.mock import Mock

    from evdev import ecodes

    from tests.test_code_review_controller import _controller

    primary, remote, earlier, _later, base, earlier_merge, _later_merge = deliveries
    # Return the default branch to the first delivery in this isolated repository.
    _git(primary, "reset", "--hard", earlier_merge)
    controller, overlay, _state, _repository, _cursor, completed = _controller(earlier)
    controller.repository = GitReviewRepository()
    from src.code_review.models import ReviewSession

    selected = ReviewSession(
        "earlier", "note-1", str(earlier), "Managed", "codex", 1, "Earlier task",
        source_project_path=str(primary), tmux_name="acc-earlier",
    )
    controller.session_provider = lambda: [selected]
    controller.job_coordinator = Mock()
    controller.open_for_title("Earlier task", tmux_name="acc-earlier")
    controller.handle_key(ecodes.KEY_P)
    controller.job_coordinator.enqueue.assert_not_called()
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_ENTER)
    assert "P =" in overlay.last_text()
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    controller.handle_key(ecodes.KEY_P)
    controller.job_coordinator.enqueue.call_args.kwargs["work"](lambda *_: None)
    assert _git(remote, "rev-parse", "refs/heads/master") == earlier_merge
    assert completed == []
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
