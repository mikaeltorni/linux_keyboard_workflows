"""Tests for test_notes_mode: f scenarios (moved from tests/test_notes_mode.py)."""

from tests.test_notes_mode_support_base import *  # noqa: F401,F403
from tests.test_notes_mode_support_base import _ARCHIVE_HINT_TOKENS, _COMPOSE_HINT_TOKENS, _DONE_HINT_TOKENS, _FAKE_WORKTREES, _FILTER_CATEGORY_INDEX, _FILTER_PICKER_HINT_TOKENS, _MAIN_BROWSE_HINT_TOKENS, _PIXELS_PER_CHAR, _REASONING_EFFORT_LEVELS, _SHIFT, _SHIPPED_BASE_WIDTH, _SHIPPED_MONITOR, _SHIPPED_WRAP, _TYPING_KEYS, _agent_launch_env, _default_agent_launcher, _make_reusable_overlay  # noqa: F401
from tests.test_notes_mode_support_1 import *  # noqa: F401,F403
from tests.test_notes_mode_support_1 import _CompletionReviewOpener, _FakeResetProvider, _QueuedGoalRefinementService, _add_labeled_project, _add_project, _add_projects, _add_tag, _add_tags, _arming_status, _assert_help_documents, _assert_hint_tokens, _assert_key_grid, _assert_main_help_sheet, _assert_scheduled_at, _assert_selected_line_visible, _controller, _digit_event, _event, _expanded_overlay, _filter_setup, _group_filter_setup, _help_catalog_text, _index_of, _long_note, _move_project_cursor_to, _open_and_press_r, _project_metric_plain, _repo_controller, _row_bodies, _seed_fable_astra_oa_presets, _selected_line, _shipped_display, _switch_filter_category, _twenty_project_names, _type, _visible_width, _wait_help_render, _workflow_notifier, _worktree_controller, _wrapped_note_body  # noqa: F401
from tests.test_notes_mode_support_2 import *  # noqa: F401,F403
from tests.test_notes_mode_support_2 import _ClipboardManagerSpy, _PasteClipboardSpy, _ReadableClipboard, _arm_paste, _await_commit_log, _ca_effort_labels, _chronotype_sorted_controller, _color_hex, _commit_log_fixture, _complete_default_handoff, _completion_gauge_in_overlay, _compose_send_controller, _configured_controller, _copy_notifier, _cycle, _dispatch_ready_note, _dispatch_run_controller, _done_note_ready_for_continue, _enable_workspace_filter, _event_day, _full_release_browse_move, _git_repo_with_shared_worktree, _handoff_controller, _park_and_resume_on, _picker_controller, _press_ctrl_w, _project_menu_dispatch_controller, _project_with_repo, _recurring_controller, _refined_note, _reopen_on, _retry_ready_controller, _rule_editor, _select_note, _settle_dispatch_run, _shutdown_controller, _tag_filter_setup, _wait_browse_move_cooldown, _wait_for_copy, _wait_for_paste_footer, _wait_for_paste_prompt, _wait_for_pending_paste, _week_label, _weekdays_in_shown_month, _workspace_filter_setup  # noqa: F401
from tests.test_notes_mode_support_3 import *  # noqa: F401,F403
from tests.test_notes_mode_support_3 import _StubDatePhraseService, _autopush_footer_controller, _open_event_popup, _workspace_top_setup  # noqa: F401



def test_f_on_todo_marks_done_without_pasting(tmp_path):
    controller, overlay, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" (newest)
    forward, binding, flush = controller.handle(
        _event(TODO_DONE_KEYCODE), shift_down=set()
    )
    # No paste binding: the note leaves the active list, lands in done, and
    # the view stays open showing the remaining notes.
    assert (forward, binding, flush) == (False, None, None)
    assert store.read_newest_first() == ["b", "a"]
    assert controller.done_store.read_newest_first() == ["c"]
    assert controller.active is True
    assert "▶ c" not in overlay.last_update()




def test_f_on_todo_moves_note_into_done(tmp_path):
    controller, _, store = _controller(tmp_path, notes=["a", "b", "c"])
    controller.open_for_trigger(ecodes.KEY_DOWN)  # cursor on "c" in Todo
    controller.handle(_event(TODO_DONE_KEYCODE), shift_down=set())
    assert store.read_newest_first() == ["b", "a"]
    assert controller.done_store.read_newest_first() == ["c"]
    assert controller.history_store.read_newest_first() == []




def test_f_marks_selected_todo_done_on_vibe_project(tmp_path):
    """F marks the keyboard-selected todo done even when its project is vibe.

    Regression for the § browse path: open with Down, move the cursor onto a
    non-default row whose project has vibe=True, press F. Only that highlighted
    note must land in done_notes; vibe must not block or divert todo→done
    (vibe only skips §+Right code review).
    """
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    # Plain project first so its notes sort above the vibe-tagged one (project
    # slot is a sort key), guaranteeing the vibe row is not the default cursor.
    plain_project = store.add_project("PlainShip", color=(10, 20, 30))
    vibe_project = store.add_project("VibeShip", color=(40, 80, 120))
    assert vibe_project is not None and plain_project is not None
    store.set_project_vibe(vibe_project.id, True)
    store.add("other plain A", project=plain_project.id)
    store.add("selected vibe", project=vibe_project.id)
    store.add("other plain B", project=plain_project.id)
    done_store = NotesStore(path=path, collection="done_notes", max_entries=200)
    controller = NotesModeController(
        store=store,
        translator=MagicMock(),
        overlay=RecordingOverlay(),
        in_progress_store=NotesStore(path=path, collection="in_progress_notes"),
        done_store=done_store,
    )
    assert TODO_DONE_KEYCODE == ecodes.KEY_F
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert len(controller.notes) == 3
    target = "selected vibe"
    # Default open lands on the top row, which must not be the vibe note.
    assert controller.notes[controller.cursor] != target
    while controller.notes[controller.cursor] != target:
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert controller.notes[controller.cursor] == target
    assert controller.cursor != 0
    assert controller._cursor_section() == "todo"
    decision = controller.handle(_event(TODO_DONE_KEYCODE), shift_down=set())
    assert decision == (False, None, None)
    active = store.read_newest_first()
    done = done_store.read_newest_first()
    assert done == ["selected vibe"]
    assert sorted(active) == ["other plain A", "other plain B"]
    assert "selected vibe" not in active
    # Vibe flag still set on the project after the mark-done move.
    reloaded = next(p for p in store.read_projects() if p.id == vibe_project.id)
    assert reloaded.vibe is True




def test_f_on_todo_shows_green_workflow_notification_with_progress(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    project = store.add_project("Ship", color=(40, 80, 120))
    assert project is not None
    store.add("close it", project=project.id)
    notifier = _workflow_notifier()
    controller = NotesModeController(
        store=store,
        translator=MagicMock(),
        overlay=RecordingOverlay(),
        in_progress_store=NotesStore(path=path, collection="in_progress_notes"),
        done_store=NotesStore(path=path, collection="done_notes", max_entries=200),
        workflow_notifier=notifier,
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(TODO_DONE_KEYCODE), shift_down=set())
    completion = store.project_completion()[project.id]
    gauge = format_progress_bar(completion.percent)
    assert len(gauge) == 8
    update_text = next(
        call[1] for call in notifier.overlay.calls if call[0] == "update"
    )
    assert "close it" in update_text
    assert f"{gauge} {completion.percent}% {completion.done}/{completion.total}" in update_text




def test_f_on_blocked_marks_done(tmp_path):
    """The Blocked tab shares the todo tab's f key: it marks the task done."""
    controller, overlay, store = _controller(tmp_path, blocked=["stuck"])
    controller.open_for_trigger(ecodes.KEY_DOWN)
    while controller._cursor_section() != "blocked":
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    controller.handle(_event(TODO_DONE_KEYCODE), shift_down=set())
    assert controller.blocked_store.read_newest_first() == []
    assert controller.done_store.read_newest_first() == ["stuck"]
