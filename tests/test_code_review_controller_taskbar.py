"""Tests for test_code_review_controller: taskbar scenarios (moved from tests/test_code_review_controller.py)."""
from __future__ import annotations

from tests.test_code_review_controller_support import *  # noqa: F401,F403
from tests.test_code_review_controller_support import _Overlay, _Repository, _State, _archive_controller, _controller, _editor_checkout, _paged_workspace, _workspace, _wrapped_workspace  # noqa: F401



def test_taskbar_review_and_note_confirmation_select_the_exact_tmux_session(tmp_path):
    """Distinguish two same-title review sessions and decline a missing hover target.
    Parameters: tmp_path - isolated review checkout.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from dataclasses import replace

    controller, _overlay, archived = _archive_controller(tmp_path)
    seed = controller.session_provider()[0]
    focused = replace(seed, tmux_name="acc-focused")
    hovered = replace(seed, tmux_name="acc-hovered", note_id="hovered-note")
    controller.session_provider = lambda: [focused, hovered]
    title = "first - Demo - feature/review"

    assert controller.open_for_title(title, tmux_name="acc-hovered") == (False, None, None)
    assert controller.sessions == [hovered]
    controller.close()
    assert controller.open_for_title_action(title, "archive", tmux_name="missing") is None
    assert controller.open_for_title_action(title, "archive", tmux_name="acc-hovered") == (False, None, None)
    assert controller.pending_vibe_complete == ("hovered-note",)
    assert archived == []
    print(None)




@pytest.mark.parametrize("observation", ["duplicate", "scan-only", "other-pid", "other-note"])
def test_taskbar_close_resolves_one_live_launch(tmp_path, observation):
    """Review a live launch observed by both the wrapper and the process scan.

    Parameters: tmp_path - isolated checkout; observation - tracker observation scenario.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} observation={observation}")
    from unittest.mock import Mock

    from src.code_review.sessions import build_review_sessions

    controller, overlay, *_ = _controller(tmp_path)
    controller.job_coordinator = Mock()
    controller.apply_reviewed_note = Mock(return_value=True)
    name = "acc-codex-selected"
    launch = {
        "kind": "codex", "project_path": str(tmp_path), "feature_key": "launch-selected",
        "pid": 42,
    }
    wrapped = {**launch, "token": "codex-42-turn", "phrase_automation_note_id": "note-1"}
    scanned = {**launch, "token": "scan-42-start", "discovered": True}
    if observation == "other-pid":
        scanned.update(pid=43, token="scan-43-start")
    if observation == "other-note":
        scanned["phrase_automation_note_id"] = "note-2"
    agents = [scanned] if observation == "scan-only" else [scanned, wrapped]
    sessions = build_review_sessions(
        agents,
        registry=[{
            "id": "selected", "kind": "codex", "project_path": str(tmp_path),
            "tmux_name": name, "summary": "Selected task",
            "launch_env": {
                "CODEX_AGENT_FEATURE_KEY": "launch-selected",
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-1",
            },
        }],
        tmux_sessions=[name],
        in_progress_note_ids={"note-1", "note-2"},
    )
    controller.session_provider = lambda: [replace(session, review_worktrees=()) for session in sessions]
    controller.open_for_title(name, tmux_name=name)
    if observation in {"duplicate", "scan-only"}:
        assert [session.token for session in controller.sessions] == [
            "codex-42-turn" if observation == "duplicate" else "scan-42-start"
        ]
        assert "No edited worktrees" in overlay.last_text()
        controller.job_coordinator.enqueue.assert_not_called()
        controller.handle_key(ecodes.KEY_P)
        controller.job_coordinator.enqueue.assert_not_called()
        controller.handle_key(ecodes.KEY_ENTER)
        assert not controller.active
        controller.job_coordinator.enqueue.assert_called_once()
        controller.job_coordinator.enqueue.call_args.kwargs["work"](Mock())
        controller.apply_reviewed_note.assert_called_once_with("complete", "note-1", name)
    else:
        assert "No live agent session matches" in overlay.last_text()
        controller.handle_key(ecodes.KEY_ENTER)
        controller.job_coordinator.enqueue.assert_not_called()
        controller.apply_reviewed_note.assert_not_called()
    print(None)
