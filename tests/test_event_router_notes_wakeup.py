"""Tests for test_event_router_notes: wakeup scenarios (moved from tests/test_event_router_notes.py)."""

from tests.test_event_router_notes_support import *  # noqa: F401,F403
from tests.test_event_router_notes_support import _RecordingOverlay, _button_event, _event, _format_history_timestamp, _router, _router_with_chars, _tag_note_with_repo_project, _wheel_event  # noqa: F401



def test_wakeup_drain_applies_goal_refinement_progress(tmp_path):
    """The wakeup pipe must apply goal-refinement progress, not just key events.

    Regression: the F8 refinement worker queued 9% -> 100% while the only
    drain_goal_refinement_progress caller lived in notes_mode.handle, so the
    overlay froze on the last keystroke's frame ("Reading existing prompt…"
    at 9%) even though the pipeline had already finished.
    """
    from src.notes.goal_refinement import GoalRefinementProgress

    router, _ = _router(tmp_path, notes=["refine me"])
    notes = router._notes

    notes._queue_goal_refinement_progress(
        GoalRefinementProgress(55, "Asking model for a summary…")
    )
    assert notes._goal_refinement_pending is not None

    # This is exactly what interceptor's wakeup-pipe branch calls.
    router.drain_external_edit_completion()

    assert notes._goal_refinement_pending is None
    assert notes._goal_refinement_progress.percent == 55
    assert notes._goal_refinement_progress.message == "Asking model for a summary…"




def test_wakeup_drain_applies_task_split_result(tmp_path):
    """A completed task split must repaint without waiting for another key event."""
    from src.notes.task_split import TaskSplitResult

    router, _ = _router(tmp_path, notes=["split me"])
    notes = router._notes
    notes.active = True
    notes.mode = "task_split"
    notes._task_split_running = True
    notes._task_split_request_id = 1
    notes._task_split_pending = (
        1,
        TaskSplitResult("ready", tasks=("First task", "Second task")),
    )

    router.drain_external_edit_completion()

    assert notes._task_split_pending is None
    assert notes._task_split_running is False
    assert notes._task_split_result.status == "ready"
