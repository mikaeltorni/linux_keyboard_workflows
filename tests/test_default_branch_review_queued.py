"""Tests for test_default_branch_review: queued scenarios (moved from tests/test_default_branch_review.py)."""

from tests.test_default_branch_review_support import *  # noqa: F401,F403
from tests.test_default_branch_review_support import _git  # noqa: F401



def test_queued_later_push_resumes_after_an_earlier_review(deliveries):
    """Persist the user's request and publish the reviewed prefix on a later scan.

    Parameters: deliveries - isolated origin, default branch and worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    from src.notes.default_branch_review import record_default_review
    from src.notes.default_review_queue import advance_review_push_queue, request_review_push

    primary, remote, earlier, later, base, _earlier_merge, later_merge = deliveries
    earlier_review, = build_session_review_candidates((earlier,))
    later_review, = build_session_review_candidates((later,))
    assert request_review_push(later_review).startswith("Queued")
    assert not advance_review_push_queue(str(primary))
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    assert record_default_review(earlier_review)
    assert advance_review_push_queue(str(primary)) == later_merge
    assert _git(remote, "rev-parse", "refs/heads/master") == later_merge
    assert not advance_review_push_queue(str(primary))
    print(None)




@pytest.mark.parametrize("remove_worktree", [False, True])
def test_queued_hint_loads_only_the_preceding_delivery(deliveries, remove_worktree):
    """Open the preceding diff even after its worktree has been removed.

    Parameters: deliveries - isolated origin and worktrees; remove_worktree - remove the earlier checkout first.
    Returns: None.
    """
    print(f"deliveries={deliveries} remove_worktree={remove_worktree}")
    from unittest.mock import Mock

    from evdev import ecodes

    from tests.test_code_review_controller import _controller

    primary, _remote, earlier, later, _base, earlier_merge, _later_merge = deliveries
    if remove_worktree:
        _git(primary, "worktree", "remove", str(earlier))
    candidate, = build_session_review_candidates((later,))
    controller, overlay, _state, _repository, _cursor, _completed = _controller(later)
    controller.repository = GitReviewRepository()
    from src.code_review.queued_review_hint import QueuedReviewHint
    from src.notes.default_review_queue import request_review_push

    pushed, reviewed = Mock(), Mock()
    controller.queued_review_hint = QueuedReviewHint(Mock())
    controller.open_for_unpushed_project(
        candidate, on_reviewed=reviewed, on_push=pushed, on_close=lambda: None,
    )
    controller.handle_key(ecodes.KEY_RIGHT)
    assert "R = review earlier" not in overlay.last_text()
    assert not controller.handle_queued_review_hint(ecodes.KEY_F5)
    assert controller._push_candidate.delivery_head == candidate.delivery_head
    reviewed(candidate)
    assert request_review_push(candidate).startswith("Queued")
    controller.refresh_queued_review_hint(str(primary))
    assert controller.handle_queued_review_hint(ecodes.KEY_F5)
    assert controller._push_candidate.delivery_head == earlier_merge
    assert controller.workspace.root == (primary if remove_worktree else earlier)
    assert [file.path for file in controller.workspace.files] == ["earlier.txt"]
    pushed.assert_not_called()
    print(None)




def test_queued_hint_walks_oldest_blockers_and_publishes(deliveries):
    """Follow a queued push through two earlier deliveries using the same reviewer.

    Parameters: deliveries - isolated origin and two integrated worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    from unittest.mock import Mock

    from evdev import ecodes

    from src.code_review.queued_review_hint import QueuedReviewHint
    from tests.test_code_review_controller import _controller

    from src.code_review.models import ReviewSession

    primary, remote, earlier, later, base, earlier_merge, later_merge = deliveries
    (primary / "last.txt").write_text("last\n")
    _git(primary, "add", "last.txt")
    _git(primary, "commit", "-m", "last delivery")
    last = _git(primary, "rev-parse", "HEAD")
    controller, overlay, _state, _repository, _cursor, completed = _controller(primary)
    controller.repository = GitReviewRepository()
    controller.job_coordinator = Mock()
    toast, focus = Mock(), Mock()
    controller.queued_review_hint = QueuedReviewHint(toast)
    controller.focus_queued_review = focus
    original = ReviewSession(
        "last", "note-1", str(primary), "Managed", "codex", 1, "Last task",
        source_project_path=str(primary), tmux_name="acc-last",
    )
    controller.session_provider = lambda: [original]
    controller.open_for_title("Last task", tmux_name="acc-last")
    controller.handle_key(ecodes.KEY_RIGHT)
    assert "C = move to Done" in overlay.last_text()
    controller.handle_key(ecodes.KEY_P)
    progress = Mock()
    controller.job_coordinator.enqueue.call_args.kwargs["work"](progress)
    assert progress.call_args.args[1].startswith("Queued")
    toast.present_corner_toast.assert_not_called()
    assert controller.queued_review_hint.candidate is not None
    focus.assert_not_called()
    assert _git(remote, "rev-parse", "refs/heads/master") == base

    for checkout, tip in ((earlier, earlier_merge), (later, later_merge)):
        assert controller.handle_queued_review_hint(ecodes.KEY_F5)
        assert focus.call_args.args[0].repo_path == str(checkout)
        assert controller._push_candidate.delivery_head == tip
        controller.handle_key(ecodes.KEY_RIGHT)
        if checkout == earlier:
            assert _git(remote, "rev-parse", "refs/heads/master") == base
            toast.present_corner_toast.assert_not_called()

    assert _git(remote, "rev-parse", "refs/heads/master") == last
    assert not controller.handle_queued_review_hint(ecodes.KEY_F5)
    assert completed == []
    controller.handle_key(ecodes.KEY_ESC)
    assert not controller.active
    controller.open_for_title("Last task", tmux_name="acc-last")
    assert controller.sessions[controller.session_index].tmux_name == "acc-last"
    assert "No remaining task diff" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ENTER)
    assert "Enter = move to Done" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ENTER)
    completion = controller.job_coordinator.enqueue.call_args.kwargs
    assert completion["kind"] == "task_complete"
    completion["work"](lambda *_: None)
    assert completed == ["note-1"]
    print(None)




def test_queued_review_focus_uses_exact_worktree_session(deliveries, monkeypatch):
    """Focus only the terminal whose resolved checkout matches the queued blocker.

    Parameters: deliveries - isolated origin and worktrees; monkeypatch - desktop call isolation.
    Returns: None.
    """
    print(f"deliveries={deliveries} monkeypatch={monkeypatch}")
    from unittest.mock import Mock

    from src.code_review.models import ReviewSession
    from tests.test_code_review_controller import _controller

    primary, _remote, earlier, later, *_ = deliveries
    candidate, = build_session_review_candidates((earlier,))
    controller, *_ = _controller(primary)
    controller.session_provider = lambda: [
        ReviewSession("later", "", str(earlier), "Managed", "codex", 1, "same title", tmux_name="acc-later", review_worktrees=(str(later),)),
        ReviewSession("earlier", "", str(primary), "Managed", "codex", 1, "same title", tmux_name="acc-earlier", review_worktrees=(str(earlier),)),
    ]
    resolver, activate = Mock(return_value=1234), Mock()
    monkeypatch.setattr("src.notes.workspace_runtime.resolve_tmux_kitty_platform_window_id", resolver)
    monkeypatch.setattr("src.notes.workspace_monitor_placement.activate_window", activate)
    controller.focus_queued_review(candidate)
    resolver.assert_called_once_with("acc-earlier", logger=controller.logger)
    activate.assert_called_once_with("1234", logger=controller.logger)
    print(None)




@pytest.mark.parametrize("kind", ["direct", "wrapped", "untracked", "mixed", "edited"])
def test_queued_release_import(deliveries, kind):
    """Filter fetched release integrations before opening the queued patches.
    Parameters: deliveries - local Git fixture; kind - import or local control topology.
    Returns: None.
    """
    print(f"deliveries={deliveries} kind={kind}")
    from src.notes.default_branch_review import record_default_review
    from src.notes.default_review_queue import (
        advance_review_push_queue, queued_review_candidates, request_review_push, review_push_job,
    )

    primary, remote, earlier, later, base, first, second = deliveries
    git = lambda *args: _git(primary, *args)
    git("switch", "-c", "vendor", base)
    (primary / "vendor").write_text("release\n")
    git("add", "vendor")
    git("commit", "-m", "upstream")
    if kind != "untracked":
        git("tag", "-a", "v1", "-m", "release")
        git("update-ref", "refs/remotes/upstream/releases/v1", "v1")
    git("switch", "master")
    if kind != "direct":
        git("switch", "-c", "integration")
    git("merge", "--no-ff", "vendor", "-m", "release")
    if kind != "direct":
        if kind == "mixed":
            (primary / "cli").write_text("local\n")
            git("add", "cli")
            git("commit", "-m", "local")
        git("switch", "master")
        git("merge", "--no-ff", "--no-commit", "integration")
        if kind == "edited":
            (primary / "edit").write_text("resolve\n")
            git("add", "edit")
        git("commit", "-m", "release")
    integration = git("rev-parse", "HEAD")
    (primary / "next").write_text("next\n")
    git("add", "next")
    git("commit", "-m", "next")
    tip = git("rev-parse", "HEAD")
    latest, = build_session_review_candidates((primary,))
    assert request_review_push(latest).startswith("Queued")
    patches = queued_review_candidates(str(primary))
    job = review_push_job(str(primary), ())
    assert job.review_blockers == tuple(item.review_head for item in patches)
    patches = queued_review_candidates(str(primary), snapshot=job)
    assert all(item.queued_request_heads == (tip,) for item in patches)
    expected = [first, second]
    if kind not in ("direct", "wrapped"):
        expected.append(integration)
    assert [item.review_head for item in patches] == expected
    if kind in ("mixed", "edited"):
        patch = patches[-1]
        assert git("diff", "--name-only", patch.review_base, patch.review_head) == ("cli" if kind == "mixed" else "edit")
    assert not advance_review_push_queue(str(primary))
    assert _git(remote, "rev-parse", "master") == base
    for patch in patches:
        assert record_default_review(patch)
    assert advance_review_push_queue(str(primary)) == tip
    print(None)
