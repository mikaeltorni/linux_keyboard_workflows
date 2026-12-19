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


@pytest.mark.parametrize("push_key", ["KEY_P"])
@pytest.mark.parametrize("blocked", [False, True])
def test_f4_offers_push_after_reviewing_the_only_delivery(deliveries, push_key, blocked):
    """Request the reviewed push from the final F4 screen without completing the task.

    Parameters: deliveries - isolated Git history; push_key - final action key;
        blocked - whether an earlier delivery still needs review.
    Returns: None.
    """
    print(f"deliveries={deliveries} push_key={push_key} blocked={blocked}")
    from unittest.mock import Mock

    from evdev import ecodes

    from tests.test_code_review_controller import _controller

    primary, remote, earlier, later, base, earlier_merge, later_merge = deliveries
    target, tip = (later, later_merge) if blocked else (earlier, earlier_merge)
    # Return the default branch to the first delivery in this isolated repository.
    if not blocked:
        _git(primary, "reset", "--hard", earlier_merge)
    controller, overlay, _state, _repository, _cursor, completed = _controller(target)
    controller.repository = GitReviewRepository()
    from src.code_review.models import ReviewSession

    selected = ReviewSession(
        "earlier", "note-1", str(target), "Managed", "codex", 1, "Earlier task",
        source_project_path=str(primary), tmux_name="acc-earlier",
    )
    controller.session_provider = lambda: [selected]
    controller.job_coordinator = Mock()
    from src.code_review.queued_review_hint import QueuedReviewHint
    controller.queued_review_hint = QueuedReviewHint(Mock())
    controller.focus_queued_review = Mock()
    controller.open_for_title("Earlier task", tmux_name="acc-earlier")
    controller.handle_key(ecodes.KEY_P)
    controller.job_coordinator.enqueue.assert_not_called()
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_ENTER)
    final_text = overlay.last_text()
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    controller.handle_key(ecodes.KEY_ENTER, ctrl_down=True)
    controller.job_coordinator.enqueue.assert_not_called()
    controller.handle_key(getattr(ecodes, push_key))
    request = controller.job_coordinator.enqueue.call_args.kwargs
    assert request["kind"] == "repo_push"
    assert "Enter = push or queue" in final_text
    assert "R = review earlier" not in final_text
    assert "C = move to Done" in final_text
    progress = Mock()
    request["work"](progress)
    assert _git(remote, "rev-parse", "refs/heads/master") == (base if blocked else tip)
    assert completed == []
    if blocked:
        assert progress.call_args.args[1].startswith("Queued")
        assert controller.handle_queued_review_hint(ecodes.KEY_F5)
        controller.focus_queued_review.assert_called_once()
        assert [file.path for file in controller.workspace.files] == ["earlier.txt"]
        controller.handle_key(ecodes.KEY_RIGHT)
        assert _git(remote, "rev-parse", "refs/heads/master") == tip
        assert completed == []
        controller.handle_key(ecodes.KEY_ESC)
    else:
        assert not controller.handle_queued_review_hint(ecodes.KEY_F5)
    assert "C = move to Done" in overlay.last_text()
    assert controller.sessions[controller.session_index].tmux_name == "acc-earlier"
    controller.handle_key(ecodes.KEY_C)
    completion = controller.job_coordinator.enqueue.call_args.kwargs
    assert completion["kind"] == "task_complete"
    completion["work"](lambda *_: None)
    assert completed == ["note-1"]
    print(None)


@pytest.mark.parametrize("blocked,key_name", [(True, "KEY_ENTER"), (False, "KEY_KPENTER")])
def test_enter_queues_once_then_closes_before_offering_blocker(deliveries, blocked, key_name):
    """Confirm the exact close once and leave an earlier delivery's session untouched.

    Parameters: deliveries - isolated remote and task worktrees; blocked - whether a prior review is missing;
        key_name - Enter key variant used to confirm.
    Returns: None.
    """
    print(f"deliveries={deliveries} blocked={blocked} key_name={key_name}")
    from unittest.mock import Mock

    from evdev import ecodes

    from src.code_review.models import ReviewSession
    from src.code_review.queued_review_hint import QueuedReviewHint
    from tests.test_code_review_controller import _controller

    primary, remote, earlier, later, base, earlier_merge, later_merge = deliveries
    target, tip = (later, later_merge) if blocked else (earlier, earlier_merge)
    controller, overlay, *_ = _controller(target)
    controller.repository = GitReviewRepository()
    controller.session_provider = lambda: [
        ReviewSession("selected", "note-1", str(target), "Managed", "codex", 1, "Selected",
                      source_project_path=str(primary), tmux_name="acc-selected")
    ]
    controller.job_coordinator = Mock()
    toast = Mock()
    timer = Mock()
    controller.queued_review_hint = QueuedReviewHint(toast, timer_factory=timer)
    controller.focus_queued_review = Mock()

    def complete(action, note_id, tmux_name):
        """Check approval is durable before closing the original task.

        Parameters: action - requested Notes action; note_id - original note; tmux_name - exact CLI target.
        Returns: successful completion.
        """
        print(f"action={action} note_id={note_id} tmux_name={tmux_name}")
        assert note_id == "note-1" and tmux_name == "acc-selected"
        assert tip in _git(primary, "for-each-ref", "--format=%(objectname)", "refs/acc/push/")
        assert _git(remote, "rev-parse", "refs/heads/master") == base
        toast.present_corner_toast.assert_not_called()
        print(True)
        return True

    controller._apply_confirmed_note = Mock(side_effect=complete)
    controller.open_for_title("Selected", tmux_name="acc-selected")
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_ENTER)
    assert "Enter = push or queue" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ESC)
    assert not controller.active
    controller.job_coordinator.enqueue.assert_not_called()
    controller._apply_confirmed_note.assert_not_called()
    assert tip not in _git(primary, "for-each-ref", "--format=%(objectname)", "refs/acc/push/")
    controller.open_for_title("Selected", tmux_name="acc-selected")
    assert "Already reviewed" in overlay.last_text()
    assert "Enter = push or queue" in overlay.last_text()
    controller.job_coordinator.enqueue.assert_not_called()
    controller.handle_key(getattr(ecodes, key_name))
    controller.handle_key(getattr(ecodes, key_name))
    assert not controller.active
    controller.job_coordinator.enqueue.assert_called_once()
    request = controller.job_coordinator.enqueue.call_args.kwargs
    assert request["kind"] == "task_complete"
    request["work"](Mock())
    controller._apply_confirmed_note.assert_called_once()
    controller.focus_queued_review.assert_not_called()
    if blocked:
        assert str(earlier) in toast.present_corner_toast.call_args.args[0]
        assert timer.call_args.args[0] == 10.0
        assert controller.handle_queued_review_hint(ecodes.KEY_F5)
        controller.focus_queued_review.assert_called_once()
        assert [file.path for file in controller.workspace.files] == ["earlier.txt"]
        controller.handle_key(ecodes.KEY_RIGHT)
        controller.handle_key(ecodes.KEY_ESC)
    assert not controller.handle_queued_review_hint(ecodes.KEY_F5)
    assert _git(remote, "rev-parse", "refs/heads/master") == tip
    controller._apply_confirmed_note.assert_called_once()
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


def test_terminal_review_keys_queue_and_publish_after_preceding_review(deliveries, monkeypatch):
    """Drive exact selection, push request and earlier approval through one overlay.

    Parameters: deliveries - isolated origin and worktrees; monkeypatch - ACC status isolation.
    Returns: None.
    """
    print(f"deliveries={deliveries} monkeypatch={monkeypatch}")
    import subprocess
    from unittest.mock import Mock

    from evdev import ecodes

    from src.hotkey import notes_mode_push
    from tests.test_code_review_controller import _controller

    primary, remote, earlier, later, base, _earlier_merge, later_merge = deliveries
    monkeypatch.setattr(notes_mode_push, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-later", "worktree_path": str(later),
                     "project_path": str(primary), "review_worktrees": [str(later)]}],
    })
    monkeypatch.setattr(notes_mode_push, "snapshot_is_fresh", lambda _: True)
    controller, overlay, _state, _repository, _cursor, _completed = _controller(later)
    controller.repository = GitReviewRepository()
    from src.code_review.queued_review_hint import QueuedReviewHint

    toast = Mock()
    controller.queued_review_hint = QueuedReviewHint(toast)
    controller.focus_queued_review = Mock()
    notes = notes_mode_push.NotesPushMixin()
    notes.active = False
    notes.review_controller = controller
    notes._unpushed_push_runner = subprocess.run
    notes._unpushed_push_thread_runner = lambda work: work()
    notes._notify_unpushed_push = Mock()

    notes.open_acc_session_review("acc-later")
    assert [file.path for file in controller.workspace.files] == ["later.txt"]
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_P)
    assert "Push queued" in toast.present_corner_toast.call_args.args[0]
    assert _git(remote, "rev-parse", "refs/heads/master") == base

    assert controller.handle_queued_review_hint(ecodes.KEY_F5)
    controller.focus_queued_review.assert_called_once()
    assert controller.workspace.root == earlier
    assert [file.path for file in controller.workspace.files] == ["earlier.txt"]
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    controller.handle_key(ecodes.KEY_RIGHT)
    assert "reviewed" in overlay.last_text()
    assert _git(remote, "rev-parse", "refs/heads/master") == later_merge
    assert "Queued push published" in toast.present_corner_toast.call_args.args[0]
    print(None)


@pytest.mark.parametrize("revisions", [0, 1, 2])
def test_single_worktree_can_review_consecutive_deliveries_together(deliveries, revisions):
    """Offer one push even when earlier deliveries edited the same file.

    Parameters: deliveries - isolated origin, default branch and worktrees; revisions - repeated edits before docs.
    Returns: None.
    """
    print(f"deliveries={deliveries} revisions={revisions}")
    from unittest.mock import Mock

    from evdev import ecodes

    from src.code_review.models import ReviewSession
    from tests.test_code_review_controller import _controller

    primary, remote, earlier, _later, base, earlier_merge, _later_merge = deliveries
    _git(primary, "reset", "--hard", earlier_merge)
    for revision in range(revisions):
        (earlier / "earlier.txt").write_text(f"revision {revision}\n")
        _git(earlier, "commit", "-am", "revise implementation")
        _git(primary, "merge", "--no-ff", "earlier")
    (earlier / "guide.txt").write_text("guide\n")
    _git(earlier, "add", "guide.txt")
    _git(earlier, "commit", "-m", "docs: add guide")
    _git(primary, "merge", "--no-ff", "earlier")
    tip = _git(primary, "rev-parse", "HEAD")
    candidate, = build_session_review_candidates((earlier,))
    assert candidate.review_base == base
    assert candidate.delivery_head == tip
    controller, overlay, _state, _repository, _cursor, _completed = _controller(earlier)
    controller.repository = GitReviewRepository()
    controller.session_provider = lambda: [
        ReviewSession("earlier", "note-1", str(earlier), "Managed", "codex", 1, "Earlier task",
                      source_project_path=str(primary), tmux_name="acc-earlier")
    ]
    controller.job_coordinator = Mock()
    controller.open_for_title("Earlier task", tmux_name="acc-earlier")
    assert [file.path for file in controller.workspace.files] == ["earlier.txt", "guide.txt"]
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_ENTER)
    assert "Enter = push or queue" in overlay.last_text()
    controller._apply_confirmed_note = Mock(return_value=True)
    controller.handle_key(ecodes.KEY_ENTER if revisions else ecodes.KEY_P)
    controller.job_coordinator.enqueue.assert_called_once()
    request = controller.job_coordinator.enqueue.call_args.kwargs
    assert request["kind"] == ("task_complete" if revisions else "repo_push")
    assert controller.active is (not revisions)
    request["work"](Mock())
    assert _git(remote, "rev-parse", "refs/heads/master") == tip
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


def test_changed_merge_offers_committed_review_before_push(deliveries):
    """Offer the exact committed patch when the aggregate cannot authorize it.

    Parameters: deliveries - isolated origin, default branch and worktrees.
    Returns: None.
    """
    print(f"deliveries={deliveries}")
    from unittest.mock import Mock

    from evdev import ecodes

    from src.code_review.models import ReviewSession
    from tests.test_code_review_controller import _controller

    primary, remote, earlier, _later, base, earlier_merge, _later_merge = deliveries
    _git(primary, "reset", "--hard", earlier_merge)
    (earlier / "earlier.txt").write_text("revised\n")
    _git(earlier, "commit", "-am", "revise earlier")
    _git(primary, "merge", "--no-ff", "--no-commit", "earlier")
    (primary / "earlier.txt").write_text("different integration result\n")
    _git(primary, "commit", "-am", "resolve during integration")
    tip = _git(primary, "rev-parse", "HEAD")
    controller, overlay, _state, _repository, _cursor, _completed = _controller(earlier)
    controller.repository = GitReviewRepository()
    controller.session_provider = lambda: [
        ReviewSession("earlier", "note-1", str(earlier), "Managed", "codex", 1, "Earlier task",
                      source_project_path=str(primary), tmux_name="acc-earlier")
    ]
    controller.job_coordinator = Mock()
    controller.open_for_title("Earlier task", tmux_name="acc-earlier")
    controller.handle_key(ecodes.KEY_RIGHT)
    controller.handle_key(ecodes.KEY_ENTER)
    assert "Enter = review push" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ENTER)
    assert controller._push_candidate.delivery_head == tip
    controller.handle_key(ecodes.KEY_P)
    assert _git(remote, "rev-parse", "refs/heads/master") == base
    controller.job_coordinator.enqueue.assert_not_called()
    completed = Mock(return_value=True)
    controller._apply_confirmed_note = completed
    controller.handle_key(ecodes.KEY_RIGHT)
    assert "queue and close" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ENTER)
    assert not controller.active
    controller.job_coordinator.enqueue.assert_called_once()
    request = controller.job_coordinator.enqueue.call_args.kwargs
    assert request["kind"] == "task_complete"
    request["work"](Mock())
    assert completed.call_args.args[1:] == ("note-1", "acc-earlier")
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
    controller.handle_key(ecodes.KEY_ENTER)
    assert "C = move to Done" in overlay.last_text()
    controller.handle_key(ecodes.KEY_P)
    progress = Mock()
    controller.job_coordinator.enqueue.call_args.kwargs["work"](progress)
    assert progress.call_args.args[1].startswith("Queued")
    assert str(earlier) in toast.present_corner_toast.call_args.args[0]
    focus.assert_not_called()
    assert _git(remote, "rev-parse", "refs/heads/master") == base

    for checkout, tip in ((earlier, earlier_merge), (later, later_merge)):
        assert controller.handle_queued_review_hint(ecodes.KEY_F5)
        assert focus.call_args.args[0].repo_path == str(checkout)
        assert controller._push_candidate.delivery_head == tip
        controller.handle_key(ecodes.KEY_RIGHT)
        if checkout == earlier:
            assert _git(remote, "rev-parse", "refs/heads/master") == base
            assert str(later) in toast.present_corner_toast.call_args.args[0]

    assert _git(remote, "rev-parse", "refs/heads/master") == last
    assert not controller.handle_queued_review_hint(ecodes.KEY_F5)
    assert completed == []
    controller.handle_key(ecodes.KEY_ESC)
    assert controller.sessions[controller.session_index].tmux_name == "acc-last"
    assert "C = move to Done" in overlay.last_text()
    controller.handle_key(ecodes.KEY_C)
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
