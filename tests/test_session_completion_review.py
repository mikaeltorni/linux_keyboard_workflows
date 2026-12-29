"""One F4 decision for a CLI that delivered work in two repositories."""

from dataclasses import replace
from unittest.mock import Mock, patch

from evdev import ecodes
import pytest

from src.code_review import editor_changes
from src.code_review.resume import ReviewStateStore
from src.overlay.notes_display import notes_overlay_markup
from tests.test_acc_terminal_review import _git
from tests.test_default_branch_review_support import deliveries
from tests.test_queued_session_review import completed_cli, private_state


@pytest.fixture
def session_review(completed_cli, deliveries, tmp_path):
    """Open a managed two-repository session beside an older unrelated merge.
    Parameters: completed_cli - grouped queue fixture; deliveries - local Git roots; tmp_path - isolated state.
    Returns: controller, both primary checkouts and their selected branches.
    """
    print(f"completed_cli=<test session> deliveries={deliveries} tmp_path={tmp_path}")
    notes, other, linked = completed_cli
    primary, _, _, later, *_ = deliveries
    (tmp_path / "mt_stack/workstation.json").write_text('[{"name":"managed"},{"name":"other"}]')
    review = notes.review_controller
    review.state_store = ReviewStateStore(tmp_path / "review.json")
    review.job_coordinator = Mock()
    review.apply_reviewed_note = Mock(return_value=True)
    session = replace(review.session_provider()[0], project_path=str(primary), tmux_name="acc-selected",
                      review_worktrees=(str(linked), str(later)))
    review.session_provider = lambda: [session]
    review.open_for_title("Demo", tmux_name="acc-selected")
    print(object.__repr__(review), other, primary, linked, later)
    return review, other, primary, linked, later


def reopen_approved(review, linked, later, *, queued):
    """Reopen two approved checkouts and inspect all close frames.
    Parameters: review - isolated F4 reviewer; linked - first checkout; later - second checkout;
        queued - also request pushes without publishing.
    Returns: None.
    """
    print(f"review={object.__repr__(review)} linked={linked} later={later} queued={queued}")
    from src.notes.default_branch_review import record_default_review
    from src.notes.default_review_queue import request_review_push
    from src.notes.project_unpushed import build_session_review_candidates
    from src.overlay.review_button import REVIEW_FOOTER

    review.handle_key(ecodes.KEY_ESC)
    for root in (linked, later):
        target, = build_session_review_candidates((root,))
        if queued:
            request_review_push(target, publish=False)
        else:
            assert record_default_review(target)
    start = len(review.overlay.calls)
    review.open_for_title("Demo", tmux_name="acc-selected")
    frames = [call[1] for call in review.overlay.calls[start:] if call[0] == "update"]
    assert frames and "Already reviewed" in review.overlay.last_text()
    assert review.pending_completion
    for frame in frames:
        assert REVIEW_FOOTER not in frame
        assert "WORKTREES" not in frame and "review session" not in frame
        assert "other.txt" not in frame and "later.txt" not in frame
    print(None)


def test_close_after_queue_only_reopens_for_local_changes(session_review):
    """Skip the queued patches, then show a new untracked link in the second checkout.
    Parameters: session_review - managed repositories and isolated F4 controller.
    Returns: None.
    """
    print("session_review=<test session>")
    review, other, primary, linked, later = session_review
    reopen_approved(review, linked, later, queued=True)
    review.handle_key(ecodes.KEY_ESC)
    (later / "target").symlink_to("scratch-build")
    review.open_for_title("Demo", tmux_name="acc-selected")
    assert review.pending_completion is None
    assert review.workspace.root == later
    assert [item.path for item in review.workspace.files] == ["target"]
    for root in (other, primary):
        assert _git(root, "for-each-ref", "--format=%(objectname)", "refs/acc/push/")
    review.job_coordinator.enqueue.assert_not_called()
    print(None)


def finish_checklist(review, linked, later, route):
    """Review both checkouts or reopen their verified Git approvals.
    Parameters: review - isolated reviewer; linked - first checkout; later - second checkout;
        route - progression through the session.
    Returns: None.
    """
    print(f"review={object.__repr__(review)} linked={linked} later={later} route={route}")
    reopen = lambda: review.open_for_title("Demo", tmux_name="acc-selected")
    if route == "approved":
        reopen_approved(review, linked, later, queued=False)
    else:
        assert review.workspace.root == linked
        with (
            patch.object(review.repository, "load_completion_workspace",
                         wraps=review.repository.load_completion_workspace) as load,
            patch.object(editor_changes, "capture", wraps=editor_changes.capture) as capture,
        ):
            review.handle_key(ecodes.KEY_RIGHT)
        assert later not in [call.args[0] for call in load.call_args_list]
        assert later not in [call.args[0] for call in capture.call_args_list]
        assert review._baseline.root == later
        assert "2/3 files left" in review.overlay.last_text()
        assert "Enter = push or queue" not in review.overlay.last_text()
        assert review.workspace.root == later and not review.reviewed_files
        if route == "switch":
            review.handle_key(ecodes.KEY_UP, ctrl_down=True)
            assert review.workspace.root == linked
            review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
        assert review.workspace.root == later
        review.handle_key(ecodes.KEY_RIGHT)
        review.handle_key(ecodes.KEY_RIGHT)
        if route == "resume":
            review.handle_key(ecodes.KEY_ESC)
            reopen()
        plain, _ = notes_overlay_markup(review.overlay.last_text())
        assert "WORKTREES 2/2" in plain and "✓ linked" in plain and "✓ later" in plain
        assert "0/3 files left" in plain and "file 3/3" in plain and "03 later.txt" in plain
        review.handle_key(ecodes.KEY_RIGHT)
        assert review.workspace.root == later and not review.pending_completion
    assert "Enter = push or queue 2 worktrees" in review.overlay.last_text()
    print(None)


@pytest.mark.parametrize("route,key", [
    ("resume", ecodes.KEY_ENTER), ("straight", ecodes.KEY_P), ("switch", ecodes.KEY_C),
    ("approved", ecodes.KEY_ENTER), ("changed", ecodes.KEY_ENTER),
    ("changed_preload", ecodes.KEY_ENTER), ("cancel", ecodes.KEY_ENTER), ("retarget", ecodes.KEY_P),
])
def test_one_session_decision(session_review, deliveries, route, key):
    """Finish once from the last checklist or restored confirmation, rechecking earlier work.
    Parameters: session_review - isolated F4 session; deliveries - repository history;
        route - navigation or change before accepting; key - explicit final decision.
    Returns: None.
    """
    print(f"session_review=<test session> deliveries={deliveries} route={route} key={key}")
    review, other, primary, linked, later = session_review
    _, remote, _, _, base, *_ = deliveries
    requests = lambda path: _git(path, "for-each-ref", "--format=%(objectname)", "refs/acc/push/")
    if route == "changed_preload":
        (later / "later.txt").write_text("edited after preload\n")
    finish_checklist(review, linked, later, route)
    assert not requests(primary) and not requests(other)
    review.job_coordinator.enqueue.assert_not_called()
    review.handle_key(key, shift_down=True)
    review.job_coordinator.enqueue.assert_not_called()
    if route == "changed":
        (linked / "other.txt").write_text("new edit\n")
    elif route == "retarget":
        _git(other, "remote", "set-url", "origin", str(other.parent / "unrelated"))
    elif route == "cancel":
        pending = []
        review.submit = pending.append
    review.handle_key(key)
    if route == "cancel":
        assert pending
        review.handle_key(ecodes.KEY_ESC)
        while pending:
            pending.pop(0)()
        review.job_coordinator.enqueue.assert_not_called()
    elif route in ("changed", "changed_preload", "retarget"):
        assert review.active and "changed" in review.overlay.last_text().lower()
        review.job_coordinator.enqueue.assert_not_called()
        assert not requests(primary) and not requests(other)
        review.handle_key(ecodes.KEY_ESC)
    else:
        assert not review.active
        for call in review.job_coordinator.enqueue.call_args_list:
            call.kwargs["work"](Mock())
        if key != ecodes.KEY_C:
            assert _git(other, "rev-parse", "origin/master") == _git(other, "rev-parse", "HEAD")
            assert requests(primary) == _git(primary, "rev-parse", "HEAD")
    if key == ecodes.KEY_C or route in ("changed", "changed_preload", "retarget", "cancel"):
        assert _git(other, "rev-parse", "origin/master") == base and not requests(primary)
    assert _git(remote, "rev-parse", "master") == base
    if key == ecodes.KEY_P or route in ("changed", "changed_preload", "retarget", "cancel"):
        review.apply_reviewed_note.assert_not_called()
    else:
        review.apply_reviewed_note.assert_called_once_with("complete", "note-1", "acc-selected")
    print(None)


def test_second_save_failure_keeps_cli_open(session_review, monkeypatch):
    """Keep the original session open if one confirmed request cannot be stored.
    Parameters: session_review - managed repositories; monkeypatch - inject a failure at the second write.
    Returns: None.
    """
    print(f"session_review=<test session> monkeypatch={monkeypatch}")
    review, other, primary, linked, later = session_review
    finish_checklist(review, linked, later, "straight")
    request = Mock(side_effect=["Queued", RuntimeError("unavailable")])
    monkeypatch.setattr("src.code_review.controller.request_review_push", request)
    review.handle_key(ecodes.KEY_ENTER)
    review.job_coordinator.enqueue.assert_called_once()
    with pytest.raises(RuntimeError, match="unavailable"):
        review.job_coordinator.enqueue.call_args.kwargs["work"](Mock())
    assert [call.args[0].delivery_repo for call in request.call_args_list] == [str(other), str(primary)]
    assert all(call.kwargs == {"publish": False} for call in request.call_args_list)
    review.apply_reviewed_note.assert_not_called()
    print(None)
