"""Regression checks for the §+0 task review skip chord."""

import pytest
from unittest.mock import Mock

from evdev import ecodes

from tests.test_code_review_controller import _controller, _Repository, _workspace
from tests.test_review_session_cleanup import review_context
from src.code_review.models import ReviewSession
from src.hotkey.notes_help import HELP_SECTIONS


@pytest.mark.parametrize("code", [ecodes.KEY_ENTER, ecodes.KEY_KPENTER])
def test_ctrl_enter_skips_scoped_review_and_enters_completion_confirmation(tmp_path, code):
    """Skip the scoped review walk, then retain the explicit Done confirmation.

    Parameters: tmp_path - the isolated review checkout root; code - Enter key variant.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} code={code}")
    controller, overlay, _state, repository, _cursor, completed = _controller(tmp_path)
    controller.vibe_project_names = set()
    controller.open_for_title("first - Demo - feature/review")

    initial_text = overlay.last_text()
    controller.repository = Mock(side_effect=AssertionError("skip must not call Git"))
    controller.commit_message_generator = Mock()
    controller.repository.load_completion_workspace.side_effect = AssertionError("skip must not reload Git")
    controller.repository.load_workspace.side_effect = AssertionError("skip must not scan scratch files")
    controller.repository.commit_all.side_effect = AssertionError("skip must not stage or commit")
    controller.commit_message_generator.generate.side_effect = AssertionError("skip must not generate a commit")

    controller.handle_key(code, ctrl_down=True)

    assert repository.commits == []
    assert controller.pending_completion is not None
    assert completed == []
    assert not controller.accepting
    assert "nothing committed or pushed" in overlay.last_text()
    assert "Enter = move to Done" in overlay.last_text()
    assert "Ctrl+Enter skip review" in initial_text
    assert controller.repository.mock_calls == []
    assert controller.commit_message_generator.mock_calls == []

    controller.handle_key(ecodes.KEY_ENTER)

    assert completed == ["note-1"]
    print(None)


@pytest.mark.parametrize("cancel", [ecodes.KEY_ESC, ecodes.KEY_BACKSPACE, ecodes.KEY_LEFT])
def test_skip_review_can_be_cancelled_without_commit_or_completion(tmp_path, cancel):
    """Leave the selected task and checkout unchanged when skipping is declined.

    Parameters: tmp_path - isolated checkout root; cancel - confirmation cancellation key.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} cancel={cancel}")
    controller, overlay, _state, repository, _cursor, completed = _controller(tmp_path)
    controller.vibe_project_names = set()
    controller.open_for_title("first - Demo - feature/review")
    controller.handle_key(ecodes.KEY_ENTER, ctrl_down=True)
    assert completed == []
    controller.handle_key(cancel)
    assert completed == []
    assert repository.commits == []
    assert controller.pending_completion is None
    if cancel == ecodes.KEY_ESC:
        assert not controller.active
    else:
        assert "kept in In Progress" in overlay.last_text()
    print(None)


def test_ctrl_enter_does_not_skip_an_unscoped_review(tmp_path):
    """Keep Ctrl+Enter inert in the ordinary file-by-file review.

    Parameters: tmp_path - the isolated review checkout root.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, _state, repository, _cursor, _completed = _controller(tmp_path)
    controller.open()

    controller.handle_key(ecodes.KEY_ENTER, ctrl_down=True)

    assert repository.commits == []
    assert controller.confirm_accept is False
    print(None)


def test_skip_returns_before_any_background_or_state_io(tmp_path):
    """Keep skip and cancellation responsive even when workers have not run.

    Parameters: tmp_path - isolated review checkout root.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    controller, _overlay, state, _repository, _cursor, completed = _controller(tmp_path)
    controller.open_for_title("first - Demo - feature/review")
    queued = []
    controller.submit = queued.append
    controller.repository = Mock()
    state.clear = Mock(side_effect=AssertionError("input must not clear state on disk"))
    assert controller.handle_key(ecodes.KEY_ENTER, ctrl_down=True) == (False, None, None)
    assert controller.pending_completion is not None
    assert not controller.accepting
    assert completed == []
    assert len(queued) == 1  # Overlay transport alone is deferred.
    controller.repository.assert_not_called()
    assert controller.repository.mock_calls == []
    state.clear.assert_not_called()
    controller.handle_key(ecodes.KEY_ESC)
    assert not controller.active
    assert completed == []
    state.clear.assert_not_called()
    print(None)


def test_skip_completion_uses_runtime_job_and_closes_only_selected_session(review_context, tmp_path):
    """Confirm skip through real notes completion and captured session cleanup.

    Parameters: review_context - runtime builder with temporary notes; tmp_path - isolated checkout root.
    Returns: None.
    """
    print(f"review_context={review_context} tmp_path={tmp_path}")
    _builder, controller, stores, selected, events, jobs = review_context
    controller.repository = _Repository(_workspace(tmp_path))
    controller.session_provider = lambda: [ReviewSession(
        "selected-session", selected.id, str(tmp_path), "Demo", "codex", 1,
        "Hotkey input blocking - no worktree",
    )]
    controller._vibe_project_provider = lambda: set()
    controller.open_for_note(selected.id)
    before = stores["in_progress_notes"].read_entries_sorted()
    controller.handle_key(ecodes.KEY_ENTER, ctrl_down=True)
    assert stores["in_progress_notes"].read_entries_sorted() == before
    assert stores["done_notes"].read_entries_sorted() == []
    assert events == []
    jobs.enqueue.assert_not_called()
    controller.handle_key(ecodes.KEY_ENTER)
    assert not controller.active
    jobs.enqueue.assert_called_once()
    assert stores["in_progress_notes"].read_entries_sorted() == before
    assert events == []
    jobs.enqueue.call_args.kwargs["work"](lambda percent, message: None)
    assert [entry.text for entry in stores["in_progress_notes"].read_entries_sorted()] == ["Keep sibling"]
    assert [entry.id for entry in stores["done_notes"].read_entries_sorted()] == [selected.id]
    assert events == [("resolve", "acc-selected"), ("retile", 111), ("kill", "acc-selected"), ("close", 111)]
    assert controller.repository.commits == []
    print(None)


def test_skip_shortcut_is_in_f1_help():
    """Expose the focused review shortcut in the categorized help catalog.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entries = [entry for section in HELP_SECTIONS for entry in section.entries]
    assert any(entry.keys == "  Ctrl+Enter (F4 review)" and "leaves Git changes in place" in entry.action for entry in entries)
    print(None)
